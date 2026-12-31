"""Process ownership, persistent bans and loopback administration."""
from copy import copy
from datetime import datetime
import hmac
import ipaddress
import json
import os
from pathlib import Path
import queue
import socket
import socketserver
import subprocess
import threading
import time

from rotation import MAPS, MODES, RATES, Reports, daily_time, mission, mod_map, mod_names, playlist, save_text

ROOT = Path(__file__).resolve().parent
HOST = ROOT / "dist" / ("openbhd-host.exe" if os.name == "nt" else "openbhd-host")
SLOTS = {"coop": range(2, 5), "dm": range(2, 33), "tdm": range(4, 33, 2)}
PLAYER_IDS = frozenset(map(str, range(1, 33)))

HELP = ("status | players | inspect ID | violations | freeze ID | unfreeze ID | lock | unlock | "
        "kick ID | ban IP | unban IP | bans | rounds | restart | stop | "
        "bots [COUNT] | skill [LEVEL] | slots COUNT | rate HZ | frags LIMIT | minutes LIMIT | "
        "mode [coop, dm or tdm] | maps | map CODE | next | rotation [CODE,CODE or off] | mods | mod NAME | "
        "schedule MINUTES ACTION | cancel | daily HH:MM | daily off | help")


class Controller:
    def __init__(self, state):
        self.state = state
        state.mkdir(parents=True, exist_ok=True)
        self.file = state / "bans.txt"
        self.file.touch(mode=0o600, exist_ok=True)
        self.bans = {str(ipaddress.IPv4Address(s)) for s in self.file.read_text().splitlines() if s}
        self.events = queue.Queue(2048)
        self.lock = threading.RLock()
        self.process = None
        self.pending = None
        self.schedule = None
        self.last_daily = None
        self.settings = None
        self.reason = ""
        self.result = ""
        self.exit_code = 0
        self.reports = Reports(state)
        self.closing = False
        self.stats = {"state": "offline", "players": []}

    def emit(self, msg):
        try:
            self.events.put_nowait(msg)
        except queue.Full:
            pass

    def prepare(self, args):
        args = copy(args)
        args.mode = getattr(args, "mode", "coop")
        if args.mode not in MODES:
            raise ValueError("Choose coop, dm or tdm")
        args.frag_limit = int(getattr(args, "frag_limit", 10))
        args.time_limit = int(getattr(args, "time_limit", 15))
        if not 1 <= args.frag_limit <= 100 or not 1 <= args.time_limit <= 120:
            raise ValueError("Choose 1 to 100 frags and 1 to 120 minutes")
        args.mission = mission(args.mission, args.mode)
        args.rotation = ",".join(playlist(getattr(args, "rotation", ""), args.mode))
        args.mods = getattr(args, "mods", None)
        args.mod = getattr(args, "mod", "default")
        args.daily = daily_time(getattr(args, "daily", "off"))
        args.rate = getattr(args, "rate", None)
        if args.rate is not None and args.rate not in RATES:
            raise ValueError("Unsupported tick rate")
        args.players = int(args.players)
        args.bots = int(getattr(args, "bots", 0))
        args.skill = int(getattr(args, "skill", 2))
        if not 0 <= args.bots < args.players:
            raise ValueError("Leave at least one slot for a human")
        if args.skill not in (1, 2, 3):
            raise ValueError("Choose a bot skill from 1 to 3")
        if args.players not in SLOTS[args.mode]:
            raise ValueError({"coop": "Choose 2 to 4 players", "dm": "Choose 2 to 32 players",
                              "tdm": "Choose an even player count from 4 to 32"}[args.mode])
        if args.mode != "coop":
            if args.mod != "default":
                raise ValueError("Deathmatch uses stock maps only")
            if args.revive:
                raise ValueError("Deathmatch uses respawns. Disable revives.")
        mod_map(args.mods, args.mod, args.mission)
        return args

    def start(self, args):
        with self.lock:
            if self.process is not None:
                raise ValueError("Server is already running")
            if self.closing:
                raise ValueError("Server is shutting down")
            args = self.prepare(args)
            if not args.game or not Path(args.game).is_dir():
                raise ValueError("Choose your installed game directory")
            if not HOST.is_file():
                raise ValueError("Build the host first. See README.md")
            if not 1 <= int(args.port) <= 65535:
                raise ValueError("Invalid game port")
            code = args.mission if args.mode == "coop" else "BH00"
            cmd = [HOST, args.game, code, str(args.players), str(args.port),
                   "--bind", str(ipaddress.IPv4Address(args.bind)), "--bans", self.file]
            if args.mode != "coop":
                if args.mission != "BH00":
                    cmd.extend(("--arena", args.mission))
                cmd.extend(("--mode", args.mode, "--frag-limit", str(args.frag_limit),
                            "--time-limit", str(args.time_limit)))
            if args.bots:
                cmd.extend(("--bots", str(args.bots), "--skill", str(args.skill)))
            if args.revive:
                cmd.append("--revive")
            if args.rate is not None:
                cmd.extend(("--rate", str(args.rate)))
            path = mod_map(args.mods, args.mod, args.mission)
            if path:
                cmd.extend(("--map", path))
            p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, text=True, encoding="utf8",
                                 errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self.settings = args
            self.pending = self.schedule = None
            self.reason = self.result = ""
            self.process = p
            self.emit(f"Starting {MODES[args.mode]} on {args.mission} with {args.mod} for {args.players} players")
            self.stats = {"state": "starting", "players": []}
            threading.Thread(target=self.read, args=(p,), daemon=True).start()
            return p

    def read(self, p):
        with p.stdout:
            for line in p.stdout:
                try:
                    data = json.loads(line)
                except ValueError:
                    data = {"message": line.strip()}
                if isinstance(data, dict) and data.get("event") == "stats":
                    with self.lock:
                        self.stats = data
                        self.emit(data)
                        if not self.result and data.get("result") in ("victory", "defeat", "win", "draw"):
                            self.result = data["result"]
                            if self.result == "win":
                                side = "Team" if data["mode"] == "tdm" else "Player"
                                self.emit(f"{side} {data['winner']} won the match")
                            elif self.result == "draw":
                                self.emit("Match drawn")
                            if self.settings.rotation and not self.reason and not self.schedule:
                                self.schedule = (time.monotonic() + 15, "next")
                                if getattr(self.settings, "mode", "coop") == "coop":
                                    self.emit("Next lobby in 15 seconds. Type cancel to keep this round.")
                                else:
                                    self.emit("Round complete. Opening the next lobby.")
                else:
                    self.emit(data.get("message", "") if isinstance(data, dict) else str(data))
        code = p.wait()
        with self.lock:
            p.stdin.close()
            self.exit_code = code
            try:
                self.reports.record(self.settings, self.stats, self.result or self.reason or
                                    ("interrupted" if code else "stopped"))
            except OSError as exc:
                self.emit(f"Cannot save report: {exc}")
            pending = self.pending
            if self.result and self.schedule and self.schedule[1] == "next" and not self.reason:
                pending = self.next_settings("next")
            self.pending = self.schedule = None
            self.stats = {"state": "offline", "players": []}
            self.emit(f"Host exited with code {code}")
            self.process = None
            if pending and not self.closing:
                try:
                    self.start(pending)
                except (ValueError, OSError) as exc:
                    self.exit_code = 1
                    self.emit(f"Restart failed: {exc}")

    def next_settings(self, action, value=None):
        if not self.process or self.reason:
            raise ValueError("Start a server first")
        args = copy(self.settings)
        if action == "mode":
            if value != getattr(args, "mode", "coop"):
                args.mission = "BH00" if value != "coop" else "BH01"
                args.rotation = ""
            args.mode = value
            if value in ("dm", "tdm"):
                args.mod = "default"
                args.revive = False
            if value in SLOTS and args.players not in SLOTS[value]:
                args.players = min(SLOTS[value], key=lambda n: abs(n - args.players))
                args.bots = min(getattr(args, "bots", 0), args.players - 1)
        elif action in ("bots", "slots", "rate", "frags", "minutes"):
            if action in ("frags", "minutes") and getattr(args, "mode", "coop") == "coop":
                raise ValueError("Score and time limits require an arena")
            field = {"slots": "players", "frags": "frag_limit", "minutes": "time_limit"}.get(action, action)
            setattr(args, field, int(value))
        elif action == "map":
            args.mission = mission(value, getattr(args, "mode", "coop"))
        elif action == "mod":
            args.mod = value
        elif action == "next":
            codes = playlist(args.rotation, getattr(args, "mode", "coop"))
            if not codes:
                raise ValueError("Set a rotation first")
            i = codes.index(args.mission) + 1 if args.mission in codes else 0
            args.mission = codes[i % len(codes)]
        return args

    def transition(self, action, value=None):
        args = self.next_settings(action, value)
        if action != "stop":
            args = self.prepare(args)
        self.send("stop")
        self.reason = action
        self.pending = None if action == "stop" else args
        self.schedule = None
        return "Stopping server" if not self.pending else f"Opening a new lobby on {args.mission}"

    def send(self, line):
        if not self.process:
            raise ValueError("Host is offline")
        self.process.stdin.write(line + "\n")
        self.process.stdin.flush()

    def poll(self):
        with self.lock:
            now = datetime.now()
            daily = getattr(self.settings, "daily", "off")
            due = (self.process and not self.reason and daily == now.strftime("%H:%M")
                   and self.last_daily != now.date())
            if due:
                self.last_daily = now.date()
            if self.schedule and time.monotonic() >= self.schedule[0]:
                action = self.schedule[1]
                self.schedule = None
            elif due:
                action = "restart"
                self.emit(f"Daily restart at {daily}")
            else:
                return
            try:
                self.emit(self.transition(action))
            except (OSError, ValueError) as exc:
                self.emit(f"Scheduled action failed: {exc}")

    def active(self):
        with self.lock:
            return self.process is not None

    def snapshot(self):
        with self.lock:
            data = dict(self.stats)
            if self.settings:
                data.update(slots=int(self.settings.players), bots=getattr(self.settings, "bots", 0),
                            skill=getattr(self.settings, "skill", 2), mission=self.settings.mission, mod=self.settings.mod,
                            mode=getattr(self.settings, "mode", "coop"),
                            frag_limit=getattr(self.settings, "frag_limit", 10),
                            time_limit=getattr(self.settings, "time_limit", 15),
                            rotation=self.settings.rotation, daily=getattr(self.settings, "daily", "off"))
            if self.schedule:
                data["scheduled"] = self.schedule[1]
                data["remaining"] = max(0, int(self.schedule[0] - time.monotonic()))
            return data

    def command(self, text):
        with self.lock:
            parts = text.split()
            if not text.isprintable() or not parts or len(parts) > 3:
                raise ValueError(HELP)
            op = parts[0].lower()
            if len(parts) == 3:
                if op != "schedule" or parts[2] not in ("next", "restart", "stop"):
                    raise ValueError("Use schedule MINUTES next, restart or stop")
                self.next_settings(parts[2])
                minutes = int(parts[1])
                if not 1 <= minutes <= 1440:
                    raise ValueError("Choose 1 to 1440 minutes")
                self.schedule = (time.monotonic() + minutes * 60, parts[2])
                return f"Scheduled {parts[2]} in {minutes} minutes"
            if len(parts) == 1:
                if op in ("lock", "unlock"):
                    self.send(op)
                    return "Queued"
                if op == "violations":
                    return [p for p in self.stats["players"] if p.get("violations")]
                if op in ("bots", "skill"):
                    return getattr(self.settings, op, 0 if op == "bots" else 2)
                if op == "maps":
                    return list(MAPS[getattr(self.settings, "mode", "coop")])
                if op == "mode":
                    return getattr(self.settings, "mode", "coop")
                if op == "daily":
                    return getattr(self.settings, "daily", "off")
                if op == "cancel":
                    self.schedule = None
                    return "Schedule cleared"
                if op in ("restart", "next", "stop"):
                    return self.transition(op)
                if op == "rounds":
                    return self.reports.rows[-10:]
                if op == "rotation":
                    return list(playlist(self.settings.rotation, getattr(self.settings, "mode", "coop"))) if self.settings else []
                if op == "mods":
                    return ["default"] + (mod_names(self.settings.mods) if self.settings else [])
                if op == "help":
                    return HELP
                if op in ("status", "players"):
                    return self.snapshot() if op == "status" else self.stats["players"]
                if op == "bans":
                    return sorted(self.bans)
                raise ValueError(HELP)
            elif op in ("bots", "slots", "rate", "frags", "minutes"):
                return self.transition(op, parts[1])
            elif op == "skill" and parts[1] in ("1", "2", "3"):
                self.send("skill " + parts[1])
                self.settings.skill = int(parts[1])
                return "Queued"
            elif op in ("inspect", "freeze", "unfreeze"):
                player = next((p for p in self.stats["players"] if str(p["id"]) == parts[1]), None)
                if not player:
                    raise ValueError("Select a connected player")
                if op == "inspect":
                    return [player]
                if player.get("bot"):
                    raise ValueError("Choose a human slot")
                self.send(op + " " + parts[1])
                return "Queued"
            elif op == "daily":
                self.next_settings("restart")
                self.settings.daily = daily_time(parts[1])
                return "Daily restart " + self.settings.daily
            elif op in ("map", "mod", "mode"):
                return self.transition(op, parts[1])
            elif op == "rotation":
                self.next_settings("restart")
                codes = playlist("" if parts[1] == "off" else parts[1],
                                 getattr(self.settings, "mode", "coop"))
                for code in codes:
                    mod_map(self.settings.mods, self.settings.mod, code)
                self.settings.rotation = ",".join(codes)
                if not codes and self.schedule and self.schedule[1] == "next":
                    self.schedule = None
                return self.settings.rotation or "Rotation off"
            elif op in ("ban", "unban"):
                ip = str(ipaddress.IPv4Address(parts[1]))
                updated = self.bans | {ip} if op == "ban" else self.bans - {ip}
                save_text(self.file, "".join(x + "\n" for x in sorted(updated)))
                self.bans = updated
                op += " " + ip
                self.emit(op)
                if not self.process:
                    return "Saved"
            elif op == "kick" and parts[1] in PLAYER_IDS:
                op += " " + parts[1]
            else:
                raise ValueError(HELP)
            self.send(op)
            return "Queued"

    def close(self):
        with self.lock:
            self.closing = True
            self.pending = self.schedule = None
            p = self.process
        if p:
            try:
                self.command("stop")
                p.wait(timeout=3)
            except (ValueError, OSError, subprocess.TimeoutExpired):
                p.kill()
                p.wait()


def secret(path):
    value = path.read_bytes().strip()
    if not 32 <= len(value) <= 128 or not value.isalnum():
        raise ValueError("Use a random 32 to 128 character alphanumeric RCON token")
    return value


class Request(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(2)
        try:
            data = self.rfile.readline(1025)
            if len(data) > 1024 or not data.endswith(b"\n"):
                return
            key, _, cmd = data.partition(b" ")
            if not hmac.compare_digest(key, self.server.key):
                reply = {"error": "Unauthorized"}
            else:
                reply = {"result": self.server.control.command(cmd.decode("ascii").strip())}
        except (OSError, ValueError) as error:
            reply = {"error": str(error)}
        try:
            self.wfile.write(json.dumps(reply).encode() + b"\n")
        except OSError:
            pass


def listen(control, keyfile, port):
    key = secret(keyfile)
    server = socketserver.TCPServer(("127.0.0.1", port), Request)
    server.control, server.key = control, key
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def remote(keyfile, port, command):
    with socket.create_connection(("127.0.0.1", port), timeout=4) as conn:
        conn.sendall(secret(keyfile) + b" " + command.encode("ascii") + b"\n")
        with conn.makefile("rb") as stream:
            return json.loads(stream.readline(65536))
