"""Mission allowlist, operator-approved mod folders and local round reports."""
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import tempfile


MISSIONS = tuple(f"BH{i:02}" for i in (0, 1, 2, 3, 4, 6, 8, 10, 11, 13, 14, 15, 16, 17, 18, 19, 20))
MISSIONS += tuple(f"TS{i:02}" for i in range(1, 12))
MODES = {"coop": "Cooperative", "dm": "Deathmatch", "tdm": "Team deathmatch"}
# Retail multiplayer BMS stems from localres.pff and EXP1.PFF.
# BH00 is the extra range arena. Reject cross-mode maps before stopping a lobby.
MAPS = {
    "coop": MISSIONS,
    "dm": ("BH00", "DMK_01A", "DMM_01A", "DMM_01E", "DMM_01G", "DMM_01H", "DMM_01K",
           "DMM_02A", "DMM_03A", "DMP_01A", "DMR_01A", "DMR_02A", "DMR_03A", "DMR_04A", "DMR_05"),
    "tdm": ("BH00", "TDMK_01A", "TDMK_01B", "TDMM_01A", "TDMM_01B", "TDMM_01E", "TDMM_01F",
            "TDMM_01G", "TDMM_01H", "TDMM_01K", "TDMM_01L", "TDMM_02A", "TDMM_02B", "TDMM_03A",
            "TDMM_03B", "TDMP_01A", "TDMP_01B", "TDMR_01A", "TDMR_01B", "TDMR_02A", "TDMR_02B",
            "TDMR_03A", "TDMR_03B", "TDMR_04A", "TDMR_04B", "TDMR_05A", "TDMR_05B"),
}
RATES = (32, 40, 64, 125)
NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,47}")


def daily_time(value):
    if value != "off" and not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value):
        raise ValueError("Enter a local time in HH:MM format or off")
    return value


def mission(code, mode="coop"):
    code = code.upper()
    if code not in MAPS.get(mode, ()):
        raise ValueError("Unknown mission code")
    return code


def playlist(text, mode="coop"):
    if not text:
        return ()
    codes = tuple(mission(s.strip(), mode) for s in text.split(","))
    if len(codes) > len(MAPS[mode]) or len(set(codes)) != len(codes):
        raise ValueError("Choose each mission once per rotation")
    return codes


def mod_names(root):
    if not root or not Path(root).is_dir():
        return []
    return sorted(p.name for p in Path(root).iterdir() if NAME.fullmatch(p.name)
                  and p.name.lower() != "default" and p.is_dir() and not p.is_symlink())


def mod_map(root, name, code):
    """Allow an installed pack name only, never an arbitrary path from RCON."""
    if not name or name == "default":
        return None
    if not root or name not in mod_names(root):
        raise ValueError("Select an installed mission pack")
    base = Path(root).resolve(strict=True)
    pack = base / name
    if pack.resolve() != pack:
        raise ValueError("Linked pack folders are unsupported")
    path = pack / ("cc" + mission(code).lower() + ".bms")
    if not path.is_file():
        raise ValueError(f"{name} does not contain {path.name}")
    # Reject links anywhere under the pack, including WAC, models and audio.
    todo = [pack]
    seen = 0
    while todo:
        for entry in todo.pop().iterdir():
            seen += 1
            if seen > 4096:
                raise ValueError("Too many files in mission pack")
            if entry.is_symlink() or entry.resolve() != entry:
                raise ValueError("Linked mission files are unsupported")
            if entry.is_dir():
                todo.append(entry)
            elif not entry.is_file() or entry.stat().st_size > 128 * 1024 * 1024:
                raise ValueError("Invalid mission pack entry")
    return path


def save_text(path, text):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf8", dir=path.parent,
                                     delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(text)
            f.close()
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


class Reports:
    def __init__(self, directory):
        self.path = directory / "rounds.json"
        self.rows = []
        if self.path.is_file() and self.path.stat().st_size <= 262144:
            try:
                data = json.loads(self.path.read_text(encoding="utf8"))
                if isinstance(data, list):
                    self.rows = [r for r in data[-100:] if isinstance(r, dict)]
            except ValueError:
                pass

    def record(self, args, stats, reason):
        if not stats.get("tick"):
            return
        row = dict(ended=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
                   mode=getattr(args, "mode", "coop"), mission=args.mission, pack=args.mod, players=len(stats["players"]),
                   seconds=round(stats["seconds"], 1), ticks=stats["tick"],
                   bots=stats.get("bots", 0), skill=stats.get("skill", 2),
                   violations={str(p["id"]): p["violations"] for p in stats["players"] if p.get("violations")},
                   rejected=stats.get("rejected", 0), result=reason)
        if row["mode"] != "coop":
            row.update(winner=stats.get("winner", 0), frag_limit=args.frag_limit,
                       time_limit=args.time_limit, scores=[
                           {key: player[key] for key in ("id", "team", "frags", "deaths")}
                           for player in stats["players"]])
        self.rows = self.rows[-99:] + [row]
        save_text(self.path, json.dumps(self.rows, indent=2) + "\n")
