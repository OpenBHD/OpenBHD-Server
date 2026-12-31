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

from rotation import RATES, Reports, daily_time, mission, mod_map, mod_names, playlist, save_text

ROOT = Path(__file__).resolve().parent
HOST = ROOT / "dist" / ("openbhd-host.exe" if os.name == "nt" else "openbhd-host")
HELP = ("status | players | kick ID | ban IP | unban IP | bans | rounds | restart | stop | "
        "map CODE | next | rotation [CODE,CODE or off] | mods | mod NAME | "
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
        args.mission = mission(args.mission)
        args.rotation = ",".join(playlist(getattr(args, "rotation", "")))
        args.mods = getattr(args, "mods", None)
        args.mod = getattr(args, "mod", "default")
        args.daily = daily_time(getattr(args, "daily", "off"))
        args.rate = getattr(args, "rate", None)
        if args.rate is not None and args.rate not in RATES:
            raise ValueError("Unsupported tick rate")
        if int(args.players) not in (2, 3, 4):
            raise ValueError("Choose two to four players")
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
            cmd = [HOST, args.game, args.mission, str(args.players), str(args.port),
                   "--bind", str(ipaddress.IPv4Address(args.bind)), "--bans", self.file]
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
            self.emit(f"Starting {args.mission} with {args.mod} for {args.players} players")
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
                        if not self.result and data.get("result") in ("victory", "defeat"):
                            self.result = data["result"]
                            if self.settings.rotation and not self.reason and not self.schedule:
                                self.schedule = (time.monotonic() + 15, "next")
                                self.emit("Next lobby in 15 seconds. Type cancel to keep this round.")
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
        if action == "map":
            args.mission = mission(value)
        elif action == "mod":
            args.mod = value
        elif action == "next":
            codes = playlist(args.rotation)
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
                data.update(mission=self.settings.mission, mod=self.settings.mod,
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
                    return list(playlist(self.settings.rotation)) if self.settings else []
                if op == "mods":
                    return ["default"] + (mod_names(self.settings.mods) if self.settings else [])
                if op == "help":
                    return HELP
                if op in ("status", "players"):
                    return self.snapshot() if op == "status" else self.stats["players"]
                if op == "bans":
                    return sorted(self.bans)
                raise ValueError(HELP)
            elif op == "daily":
                self.next_settings("restart")
                self.settings.daily = daily_time(parts[1])
                return "Daily restart " + self.settings.daily
            elif op in ("map", "mod"):
                return self.transition(op, parts[1])
            elif op == "rotation":
                self.next_settings("restart")
                codes = playlist("" if parts[1] == "off" else parts[1])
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
            elif op == "kick" and parts[1] in ("1", "2", "3", "4"):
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
