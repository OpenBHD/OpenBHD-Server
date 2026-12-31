"""OpenBHD dedicated server console."""
import argparse
import json
from pathlib import Path
import queue
import signal
import sys
from rotation import MODES, RATES, daily_time, playlist
from control import Controller, listen, remote


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", type=Path)
    parser.add_argument("--state", type=Path, default=Path.home() / ".openbhd-server")
    parser.add_argument("--mode", choices=MODES, default="coop")
    parser.add_argument("--frag-limit", type=int, default=10, help="Frags to win, 1 to 100")
    parser.add_argument("--time-limit", type=int, default=15, help="Match minutes, 1 to 120")
    parser.add_argument("--mission", "--arena", help="Mission code or multiplayer map stem")
    parser.add_argument("--players", type=int, choices=range(2, 33), metavar="COUNT")
    parser.add_argument("--bots", type=int, default=0, choices=range(32), metavar="COUNT", help="Reserve trailing slots for bots")
    parser.add_argument("--skill", type=int, default=2, choices=(1, 2, 3), help="Bot skill level")
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=17480)
    parser.add_argument("--revive", action="store_true")
    parser.add_argument("--rotation", default="", help="Ordered comma-separated mission codes")
    parser.add_argument("--mods", type=Path, help="Directory of trusted local mission packs")
    parser.add_argument("--mod", default="default", help="Mission pack name")
    parser.add_argument("--daily", default="off", type=daily_time, help="Daily restart at local HH:MM")
    parser.add_argument("--rate", type=int, choices=RATES)
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--rcon-key", type=Path)
    parser.add_argument("--rcon-port", type=int, default=17481)
    parser.add_argument("--command")
    args = parser.parse_args()
    if args.command:
        if not args.rcon_key:
            parser.error("--command requires --rcon-key")
        reply = remote(args.rcon_key, args.rcon_port, args.command)
        print(json.dumps(reply, indent=2))
        return int("error" in reply)
    if args.players is None:
        args.players = 4 if args.mode == "tdm" else 2
    if not args.mission:
        args.mission = "BH01" if args.mode == "coop" else "BH00"
    if args.rotation:
        args.mission = playlist(args.rotation, args.mode)[0]
    ctl = Controller(args.state)
    listener = listen(ctl, args.rcon_key, args.rcon_port) if args.rcon_key else None
    try:
        if args.headless:
            signal.signal(signal.SIGTERM, signal.default_int_handler)
            ctl.start(args)
            while ctl.active() or not ctl.events.empty():
                ctl.poll()
                try:
                    print(json.dumps(ctl.events.get(timeout=.25)), flush=True)
                except queue.Empty:
                    pass
            return ctl.exit_code
        from console import Console
        Console(ctl, args).mainloop()
    except KeyboardInterrupt:
        return 0
    finally:
        if listener:
            listener.shutdown()
            listener.server_close()
        ctl.close()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError) as exc:
        sys.exit(str(exc))
