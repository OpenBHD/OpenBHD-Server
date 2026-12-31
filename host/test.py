"""Run dedicated sessions with OpenBHD's real loopback QA clients."""
from contextlib import contextmanager, ExitStack
from pathlib import Path
import argparse
import json
import socket
import struct
import subprocess
import tempfile


@contextmanager
def session(options, mission, size, *flags):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    cmd = [options.host, options.game, mission, str(size), str(port), *flags]
    with subprocess.Popen(cmd, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as server:
        try:
            while True:
                line = server.stdout.readline()
                assert line, "Host ended during startup"
                msg = json.loads(line)
                if msg["event"] == "stats":
                    assert msg["state"] == "lobby" and not msg["players"]
                    break
                print(msg["message"], flush=True)
            yield server, port
        finally:
            if server.poll() is None:
                server.kill()


def roster(options, mission, size):
    with session(options, mission, size, "--revive", "--rate", str(options.rate)) as (server, port), ExitStack() as stack:
        cmd = [options.peer, options.game, "join", "127.0.0.1", str(port)]
        clients = [stack.enter_context(subprocess.Popen(cmd, text=True, stdout=subprocess.PIPE))
                   for _ in range(size)]
        for client in clients:
            stack.callback(client.kill)
        results = []
        slots = set()
        for client in clients:
            lines = client.communicate(timeout=60)[0].splitlines()
            assert client.returncode == 0, lines
            slots.add(int(lines[0].split()[1]))
            results.append(lines[-1])
        assert slots == set(range(size)), slots
        assert len(set(results)) == 1 and results[0].startswith(f"{mission} {size} 90 "), results
        events = [json.loads(line) for line in server.communicate(timeout=10)[0].splitlines()]
        assert any(e.get("state") == "playing" and e["tick"] == 1 and
                   e["rate"] == options.rate and len(e["players"]) == size for e in events)
        assert any(e.get("tick") == 90 for e in events)
        print(mission, size, "players agreed after 90 ticks", flush=True)


def controls(options):
    with tempfile.TemporaryDirectory() as temp:
        rules = Path(temp) / "bans"
        rules.write_text("127.0.0.1\n", encoding="ascii")
        with session(options, "BH00", 2, "--bans", rules) as (server, port):
            dest = ("127.0.0.1", port)
            with socket.create_connection(dest, timeout=5) as guest:
                assert guest.recv(1) == b""
            server.stdin.write("unban 127.0.0.1\nstatus\n")
            server.stdin.flush()
            while True:
                msg = json.loads(server.stdout.readline())
                if msg.get("message", "").startswith("Unbanned"):
                    break
            with socket.create_connection(dest, timeout=5) as guest:
                assert guest.recv(320)
                output = server.communicate("kick 1\n", timeout=5)[0]
                assert "Removed P1" in output and server.returncode == 0
    print("Ban, unban, status and removal passed", flush=True)


def invalid(options):
    with session(options, "BH00", 2) as (server, port):
        with socket.create_connection(("127.0.0.1", port), timeout=5) as guest:
            assert guest.recv(320)
            packet = struct.pack("<IIIddII", 0x02444842, 2, 0, 0., 0., 3, 0)
            guest.sendall(packet.ljust(320, b"\x00"))
            output = server.communicate(timeout=5)[0]
            assert server.returncode == 1 and "Invalid movement" in output
    print("Invalid movement rejected", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game")
    parser.add_argument("--host", default="dist/openbhd-host")
    parser.add_argument("--peer", default="dist/test-peer")
    parser.add_argument("--rate", type=int, choices=(32,40,64,125), default=40)
    parser.add_argument("--all-maps", action="store_true", help="Test the range and both campaigns")
    options = parser.parse_args()
    controls(options)
    invalid(options)
    maps = ["BH00", "TS01"]
    if options.all_maps:
        maps = [f"BH{i:02}" for i in (0, 1, 2, 3, 4, 6, 8, 10, 11, 13, 14, 15, 16, 17, 18, 19, 20)]
        maps.extend(f"TS{i:02}" for i in range(1, 12))
    for mission in maps:
        for size in range(2, 5):
            roster(options, mission, size)
