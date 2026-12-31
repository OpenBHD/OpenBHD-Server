"""Process ownership, persistent bans and loopback administration."""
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

ROOT = Path(__file__).resolve().parent
HOST = ROOT / "dist" / ("openbhd-host.exe" if os.name == "nt" else "openbhd-host")
HELP = "status | players | kick ID | ban IP | unban IP | bans | stop | help"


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
        self.stats = {"state": "offline", "players": []}

    def emit(self, msg):
        try:
            self.events.put_nowait(msg)
        except queue.Full:
            pass

    def start(self, args):
        with self.lock:
            if self.process is not None:
                raise ValueError("Server is already running")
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
            p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, text=True, encoding="utf8",
                                 errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self.process = p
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
                if data.get("event") == "stats":
                    self.stats = data
                    self.emit(data)
                else:
                    self.emit(data.get("message", ""))
        code = p.wait()
        with self.lock:
            p.stdin.close()
            self.process = None
            self.stats = {"state": "offline", "players": []}
            self.emit(f"Host exited with code {code}")

    def command(self, text):
        with self.lock:
            parts = text.split()
            if not parts or len(parts) > 2:
                raise ValueError(HELP)
            op = parts[0].lower()
            if len(parts) == 1:
                if op == "help":
                    return HELP
                if op in ("status", "players"):
                    return self.stats if op == "status" else self.stats["players"]
                if op == "bans":
                    return sorted(self.bans)
                if op != "stop":
                    raise ValueError(HELP)
            elif op in ("ban", "unban"):
                ip = str(ipaddress.IPv4Address(parts[1]))
                updated = self.bans | {ip} if op == "ban" else self.bans - {ip}
                tmp = self.file.with_suffix(".new")
                tmp.write_text("".join(x + "\n" for x in sorted(updated)), encoding="ascii")
                tmp.replace(self.file)
                self.bans = updated
                op += " " + ip
                self.emit(op)
                if not self.process:
                    return "Saved"
            elif op == "kick" and parts[1] in ("1", "2", "3", "4"):
                op += " " + parts[1]
            else:
                raise ValueError(HELP)
            if not self.process:
                raise ValueError("Host is offline")
            self.process.stdin.write(op + "\n")
            self.process.stdin.flush()
            return "Queued"

    def close(self):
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
