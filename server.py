"""OpenBHD dedicated server console."""
import argparse
import json
from pathlib import Path
import queue
import signal
import sys
from control import Controller, listen, remote


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", type=Path)
    parser.add_argument("--state", type=Path, default=Path.home() / ".openbhd-server")
    parser.add_argument("--mission", default="BH01")
    parser.add_argument("--players", type=int, choices=[2, 3, 4], default=2)
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=17480)
    parser.add_argument("--revive", action="store_true")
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
    ctl = Controller(args.state)
    listener = listen(ctl, args.rcon_key, args.rcon_port) if args.rcon_key else None
    try:
        if args.headless:
            signal.signal(signal.SIGTERM, signal.default_int_handler)
            p = ctl.start(args)
            while ctl.process or not ctl.events.empty():
                try:
                    print(json.dumps(ctl.events.get(timeout=.25)), flush=True)
                except queue.Empty:
                    pass
            return p.returncode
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
