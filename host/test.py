"""Run dedicated sessions with OpenBHD's real loopback QA clients."""
from contextlib import contextmanager, ExitStack
from pathlib import Path
import argparse
import json
import socket
import struct
import subprocess
import tempfile
import threading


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
                    assert msg["state"] == "lobby" and all(p.get("bot") for p in msg["players"])
                    break
                print(msg["message"], flush=True)
            yield server, port
        finally:
            if server.poll() is None:
                server.kill()


def capture(server):
    # A 32-player lobby can fill the output pipe before the first
    # simulation tick. Drain stats while the QA clients are running.
    events = []

    def collect():
        events.extend(server.stdout)

    reader = threading.Thread(target=collect, daemon=True)
    reader.start()

    def finish():
        server.wait(timeout=10)
        reader.join(timeout=5)
        assert not reader.is_alive()
        return [json.loads(line) for line in events]

    return finish


def roster(options, mission, size, mode="coop", bots=0):
    code = mission if mode == "coop" else "BH00"
    flags = ["--revive"] if mode == "coop" else ["--mode", mode, "--arena", mission]
    flags.extend(("--rate", str(options.rate), "--bots", str(bots)))
    with session(options, code, size, *flags) as (server, port), ExitStack() as stack:
        cmd = [options.peer, options.game, "join", "127.0.0.1", str(port)]
        finish = capture(server)
        clients = [stack.enter_context(subprocess.Popen(cmd, text=True, stdout=subprocess.PIPE))
                   for _ in range(size - bots)]
        for client in clients:
            stack.callback(client.kill)
        results = []
        slots = set()
        for client in clients:
            lines = client.communicate(timeout=60)[0].splitlines()
            assert client.returncode == 0, lines
            slots.add(int(lines[0].split()[1]))
            results.append(lines[-1])
        assert slots == set(range(size - bots)), slots
        assert len(set(results)) == 1 and results[0].upper().startswith(f"{mission} {size} 90 "), results
        events = finish()
        assert any(e.get("state") == "playing" and e["tick"] == 1 and
                   e["rate"] == options.rate and len(e["players"]) == size for e in events)
        assert any(e.get("tick") == 90 and e["mode"] == mode and
                   (mode == "coop" or e["arena"].upper() == mission) for e in events)
        report = next(e for e in events if e.get("tick") == 90)
        assert [p["id"] for p in report["players"]] == list(range(1, size + 1))
        assert [p["team"] for p in report["players"]] == ([1, 2] * (size // 2) if mode == "tdm" else [0] * size)
        if bots:
            assert [p["id"] for p in report["players"] if p["bot"]] == list(range(size-bots+1, size+1))
        print(mission, size - bots, "clients and", bots, "bots agreed after 90 ticks", flush=True)


def versus(options, mode, size, limit):
    flags = ("--mode", mode, "--frag-limit", str(limit), "--time-limit", "1",
             "--rate", str(options.rate))
    with session(options, "BH00", size, *flags) as (server, port), ExitStack() as stack:
        cmd = [options.peer, options.game, "join", "127.0.0.1", str(port)]
        finish = capture(server)
        clients = [stack.enter_context(subprocess.Popen(cmd, text=True, stdout=subprocess.PIPE))
                   for _ in range(size)]
        for client in clients:
            stack.callback(client.kill)
        expected = f"arena {1 if mode == 'dm' else 2} {size} 1 {limit} {limit}"
        for client in clients:
            lines = client.communicate(timeout=65)[0].splitlines()
            assert client.returncode == 0 and lines[-1] == expected, lines
        events = finish()
        last = [event for event in events if event["event"] == "stats"][-1]
        assert server.returncode == 0 and last["mode"] == mode
        assert last["result"] == "win" and last["winner"] == 1
        assert last["frag_limit"] == limit and 0 < last["remaining_seconds"] < 60
        players = last["players"]
        assert len(players) == size and players[0]["frags"] == players[1]["deaths"] == limit
        assert [p["team"] for p in players] == ([1, 2] * (size // 2) if mode == "tdm" else [0] * size)
        print(mode, size, "players agreed at", limit, "frags", flush=True)


def bot_duel(options):
    with session(options, "BH00", 2, "--mode", "dm", "--bots", "1", "--frag-limit", "1") as (server, port):
        peer = subprocess.run([options.bot_peer, options.game, str(port)], timeout=45, check=True,
                              stdout=subprocess.PIPE, text=True)
        events = [json.loads(line) for line in server.communicate(timeout=10)[0].splitlines()]
        last = [e for e in events if e.get("event") == "stats"][-1]
        assert server.returncode == 0 and last["winner"] == 2 and last["result"] == "win"
        assert last["players"][1]["bot"] and last["players"][1]["frags"] == 1
        print(peer.stdout.strip(), flush=True)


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
                for command, flag, expected in [("freeze 1", "frozen", True), ("unfreeze 1", "frozen", False),
                                                ("lock", "locked", True), ("unlock", "locked", False),
                                                ("skill 3", "skill", 3)]:
                    server.stdin.write(command + "\nstatus\n")
                    server.stdin.flush()
                    for _ in range(12):
                        event = json.loads(server.stdout.readline())
                        if event.get("event") != "stats" or not event["players"]:
                            continue
                        row = event["players"][0] if flag == "frozen" else event
                        if row.get(flag) == expected:
                            break
                    else:
                        raise AssertionError(command)
                output = server.communicate("kick 1\n", timeout=5)[0]
                assert "Removed P1" in output and server.returncode == 0
    print("Ban, unban, freeze, unfreeze, lobby lock, skill and removal passed", flush=True)


def full_lobby(options):
    with session(options, "BH00", 32, "--mode", "tdm") as (server, port), ExitStack() as stack:
        for i in range(32):
            peer = stack.enter_context(socket.create_connection(("127.0.0.1", port), timeout=5))
            hello = stack.enter_context(peer.makefile("rb")).read(320)
            assert struct.unpack_from("<II", hello, 12) == (32, i)
            while True:
                event = json.loads(server.stdout.readline())
                if len(event.get("players", [])) == i + 1:
                    break
        for command, expected in (("freeze 32", True), ("unfreeze 32", False)):
            server.stdin.write(command + "\nstatus\n")
            server.stdin.flush()
            for _ in range(10):
                event = json.loads(server.stdout.readline())
                if event.get("event") == "stats" and event["players"][-1]["frozen"] == expected:
                    assert not any(p["frozen"] for p in event["players"][:-1])
                    break
            else:
                raise AssertionError(command)
        output = server.communicate("kick 32\n", timeout=5)[0]
        assert server.returncode == 0 and "Removed P32" in output
    print("Full lobby, slot 32 suspension, release and removal passed", flush=True)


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
    parser.add_argument("--bot-peer", default="dist/bot-peer")
    parser.add_argument("--rate", type=int, choices=(32,40,64,125), default=40)
    parser.add_argument("--all-maps", action="store_true", help="Test the range and both campaigns")
    parser.add_argument("--all-arenas", action="store_true", help="Test every stock DM and TDM map")
    parser.add_argument("--large", action="store_true", help="Run the extended arena roster suite only")
    options = parser.parse_args()
    if options.large:
        full_lobby(options)
        for mode, code, small in (("dm", "DMM_01H", 5), ("tdm", "TDMM_01A", 6)):
            versus(options, mode, 32, 2)
            roster(options, code, 32, mode)
            roster(options, code, small, mode)
            roster(options, code, 32, mode, bots=31)
        raise SystemExit(0)
    bot_duel(options)
    roster(options, "BH00", 2, bots=1)
    roster(options, "TS01", 4, bots=2)
    roster(options, "DMM_01H", 4, "dm", bots=3)
    roster(options, "TDMM_01A", 4, "tdm", bots=2)
    for size in (2, 3, 4):
        versus(options, "dm", size, 2 if size == 2 else 1)
    versus(options, "tdm", 4, 2)
    if options.all_arenas:
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from rotation import MAPS
        for mode in ("dm", "tdm"):
            for code in MAPS[mode][1:]:
                roster(options, code, 4, mode)
    else:
        for mode, code in (("dm", "DMM_01H"), ("tdm", "TDMR_01A")):
            roster(options, code, 4, mode)
    controls(options)
    invalid(options)
    maps = ["BH00", "TS01"]
    if options.all_maps:
        maps = [f"BH{i:02}" for i in (0, 1, 2, 3, 4, 6, 8, 10, 11, 13, 14, 15, 16, 17, 18, 19, 20)]
        maps.extend(f"TS{i:02}" for i in range(1, 12))
    for mission in maps:
        for size in range(2, 5):
            roster(options, mission, size)
