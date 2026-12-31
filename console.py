"""Desktop administrator console. All Tk activity stays on the UI thread."""
from collections import deque
from datetime import datetime
import queue
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from control import HELP
from rotation import MISSIONS
from rotation_ui import Operations

FACE = "#d6d4c9"
INK = "#1f251e"
GREEN = "#3e5037"
DARK = "#131b17"
LIGHT = "#c0dba8"


class Console(tk.Tk):
    def __init__(self, ctl, args):
        super().__init__()
        self.ctl, self.args = ctl, args
        self.title("OpenBHD Dedicated Server")
        self.geometry("1080x658")
        self.minsize(960, 540)
        self.configure(bg=FACE)
        self.option_add("*Font", "TkDefaultFont")
        style = ttk.Style()
        style.theme_use("classic")
        style.configure(".", background=FACE, foreground=INK)
        style.configure("TNotebook.Tab", padding=(12, 4))
        style.configure("Treeview", rowheight=23, background="#f7f7ee", fieldbackground="#f7f7ee")
        style.map("Treeview", background=[("selected", GREEN)], foreground=[("selected", "white")])
        tk.Label(self, text="  OpenBHD    Dedicated Server", font=("Arial", 12, "bold"),
                 fg="white", bg=GREEN, anchor="w", pady=5).pack(fill="x")
        self.status = tk.Label(self, bg=FACE, bd=1, relief="sunken", anchor="w", padx=6)
        self.status.pack(side="bottom", fill="x", padx=4, pady=4)
        self.tabs = ttk.Notebook(self)
        self.tabs.pack(fill="both", expand=True, padx=6, pady=(7, 0))
        self.pages = {}
        for name in ("Console", "Missions", "Performance", "Statistics", "Rounds", "Bans"):
            page = ttk.Frame(self.tabs, padding=7)
            self.pages[name] = page
            self.tabs.add(page, text=name)
        root = self.pages["Console"]
        self.left = ttk.LabelFrame(root, text=" Administration ", padding=7)
        self.left.pack(side="left", fill="y")
        right = ttk.LabelFrame(root, text=" Players ", padding=7)
        right.pack(side="right", fill="y")
        mid = ttk.LabelFrame(root, text=" Server log ", padding=7)
        mid.pack(fill="both", expand=True, padx=7)
        self.fields = {}
        self.game = tk.StringVar(value=str(args.game or ""))
        ttk.Button(self.left, text="Game folder...", command=self.browse).pack(fill="x")
        ttk.Entry(self.left, textvariable=self.game, width=20).pack(fill="x", pady=(3, 6))
        for key, name, options in (
            ("mission", "Mission", MISSIONS),
            ("players", "Players", [2, 3, 4]), ("bind", "Bind address", None), ("port", "TCP port", None)):
            ttk.Label(self.left, text=name).pack(anchor="w")
            var = self.fields[key] = tk.StringVar(value=str(getattr(args, key)))
            widget = (ttk.Combobox(self.left, values=options, state="readonly", textvariable=var, width=16)
                      if options else ttk.Entry(self.left, textvariable=var, width=16))
            widget.pack(fill="x", pady=(1, 5))
        self.revive = tk.BooleanVar(value=args.revive)
        ttk.Checkbutton(self.left, text="Allow revives", variable=self.revive).pack(anchor="w", pady=4)
        ttk.Separator(self.left).pack(fill="x", pady=6)
        self.start_button = ttk.Button(self.left, text="Start server", command=self.start)
        self.start_button.pack(fill="x", pady=2)
        self.stop_button = ttk.Button(self.left, text="Stop server", command=lambda: self.confirm("stop"))
        self.stop_button.pack(fill="x", pady=2)
        ttk.Label(self.left, text="RCON enabled" if args.rcon_key else "RCON disabled").pack(anchor="w", pady=5)
        self.roster = ttk.Treeview(right, columns=("ID", "Address", "HP", "Ammo"), show="headings",
                                   selectmode="browse", height=8)
        for key, width in zip(self.roster["columns"], (32, 126, 38, 54)):
            self.roster.heading(key, text=key)
            self.roster.column(key, width=width, anchor="center")
        self.roster.pack(fill="both", expand=True)
        ttk.Button(right, text="Kick player...", command=lambda: self.action("kick")).pack(fill="x", pady=4)
        ttk.Button(right, text="Ban address...", command=lambda: self.action("ban")).pack(fill="x")
        row = ttk.Frame(mid)
        row.pack(side="bottom", fill="x", pady=(6, 0))
        self.entry = ttk.Entry(row, font="TkFixedFont")
        self.entry.pack(side="left", fill="x", expand=True)
        self.entry.bind("<Return>", self.submit)
        self.history = deque(maxlen=100)
        self.cursor = 0
        for key, step in (("Up", -1), ("Down", 1)):
            self.entry.bind("<" + key + ">", lambda e, n=step: self.recall(n))
        ttk.Button(row, text="Send", width=7, command=self.submit).pack(side="right", padx=(5, 0))
        self.log = tk.Text(mid, bg=DARK, fg=LIGHT, font="TkFixedFont", width=38, height=10,
                           wrap="word", padx=6, pady=6, state="disabled", relief="sunken")
        scroll = ttk.Scrollbar(mid, command=self.log.yview)
        scroll.pack(side="right", fill="y")
        self.log.configure(yscrollcommand=scroll.set)
        self.log.pack(fill="both", expand=True)
        self.samples = deque(maxlen=120)
        self.chart = tk.Canvas(self.pages["Performance"], bg=DARK, highlightthickness=0)
        self.chart.pack(fill="both", expand=True)
        self.chart.bind("<Configure>", lambda e: self.draw())
        self.metrics = ttk.Treeview(self.pages["Statistics"], columns=("Measurement", "Value"), show="headings")
        for col in self.metrics["columns"]:
            self.metrics.heading(col, text=col)
        self.metrics.pack(fill="both", expand=True)
        bans = self.pages["Bans"]
        ttk.Label(bans, text="Blocked IPv4 addresses   (saved between sessions)").pack(anchor="w")
        self.blocked = tk.Listbox(bans, bg="#f7f7ee", exportselection=False)
        self.blocked.pack(fill="both", expand=True, pady=6)
        self.address = ttk.Entry(bans)
        self.address.pack(side="left")
        ttk.Button(bans, text="Ban address", command=lambda: self.run("ban " + self.address.get())).pack(side="left")
        ttk.Button(bans, text="Remove selected", command=self.unban).pack(side="right")
        self.ops = Operations(self)
        self.write("OpenBHD server console ready.")
        self.write("Choose a game folder, then start the server.")
        self.write(HELP)
        self.bind("<F6>", lambda e: self.entry.focus_set())
        self.update_state()
        self.poll()

    def browse(self):
        path = filedialog.askdirectory()
        if path:
            self.game.set(path)

    def start(self):
        try:
            for name, var in self.fields.items():
                setattr(self.args, name, var.get())
            self.args.game = self.game.get()
            self.args.revive = self.revive.get()
            self.ops.prepare(self.args)
            self.ctl.start(self.args)
            self.samples.clear()

        except (ValueError, OSError) as exc:
            self.write(str(exc))

    def confirm(self, cmd):
        if messagebox.askyesno("Confirm command", f"Run {cmd}?\nThis may end the session."):
            self.run(cmd)

    def action(self, op):
        selected = self.roster.selection()
        if selected:
            values = self.roster.item(selected[0], "values")
            self.confirm(op + " " + values[0 if op == "kick" else 1])

    def unban(self):
        selected = self.blocked.curselection()
        if selected:
            self.run("unban " + self.blocked.get(selected[0]))

    def write(self, text):
        self.log.configure(state="normal")
        self.log.insert("end", datetime.now().strftime("%H:%M:%S  ") + text + "\n")
        if int(self.log.index("end").split(".")[0]) > 1500:
            self.log.delete("1.0", "101.0")
        self.log.see("end")
        self.log.configure(state="disabled")

    def submit(self, event=None):
        cmd = self.entry.get().strip()
        if cmd:
            self.entry.delete(0, "end")
            self.history.append(cmd)
            self.cursor = len(self.history)
            self.write("> " + cmd)
            self.run(cmd)

    def recall(self, step):
        self.cursor = min(len(self.history), max(0, self.cursor + step))
        self.entry.delete(0, "end")
        if self.cursor < len(self.history):
            self.entry.insert(0, self.history[self.cursor])
        return "break"

    def run(self, cmd):
        try:
            result = self.ctl.command(cmd)
            if isinstance(result, dict):
                self.write(self.status.cget("text").strip())
            elif isinstance(result, list):
                if not result:
                    self.write("No entries")
                for row in result:
                    if isinstance(row, dict) and "ended" in row:
                        self.write(f"{row['ended']}  {row['mission']}  {row['seconds']} s  {row['result']}")
                    elif isinstance(row, dict):
                        self.write(f"P{row['id']}  {row['ip']:<15} HP {row['health']:>3}  Ammo {row['ammo']:>3}")
                    else:
                        self.write(row)
            else:
                self.write(result)
        except (OSError, ValueError) as exc:
            self.write(str(exc))
            return False
        return True

    def draw(self):
        c = self.chart
        c.delete("all")
        w, h = c.winfo_width() - 24, c.winfo_height() - 38
        if w < 100 or h < 60:
            return
        scale = max(40, self.ctl.stats.get("rate", 0), max(self.samples, default=0))
        c.create_text(12, 14, text="Simulation ticks per second     Last 120 reports", fill=LIGHT, anchor="w")
        for i in range(5):
            y = h - (h - 40) * i / 4
            c.create_line(48, y, w, y, fill=GREEN)
            c.create_text(26, y, text=f"{scale*i/4:.0f}", fill=LIGHT)
        points = [(w - i * (w - 48) / 119, h - v / scale * (h - 40)) for i, v in enumerate(reversed(self.samples))]
        if len(points) > 1:
            c.create_line(*points, fill=LIGHT, width=2)

    def update_state(self):
        stats = self.ctl.snapshot()
        online = self.ctl.active()
        self.ops.update(stats, online)
        self.start_button.configure(state="disabled" if online else "normal")
        self.stop_button.configure(state="normal" if online else "disabled")
        players = stats["players"]
        self.status.configure(text=f"{stats['state'].title()}     {stats.get('mission', '')}     {len(players)} players     "
                                   f"{stats.get('tps', 0):.1f} ticks per second     "
                                   f"{stats.get('rejected', 0)} rejected inputs or connections")
        ids = set(self.roster.get_children())
        for p in players:
            key = str(p["id"])
            values = (key, p["ip"], p["health"], p["ammo"])
            if key in ids:
                self.roster.item(key, values=values)
                ids.remove(key)
            else:
                self.roster.insert("", "end", iid=key, values=values)
        self.roster.delete(*ids)
        if tuple(sorted(self.ctl.bans)) != self.blocked.get(0, "end"):
            self.blocked.delete(0, "end")
            for ip in sorted(self.ctl.bans):
                self.blocked.insert("end", ip)
        for k, title in (("state", "Session"), ("mission", "Mission"), ("mod", "Mission pack"),
                         ("rate", "Target ticks per second"), ("result", "Mission outcome"), ("tick", "Simulation tick"), ("seconds", "Simulation seconds"),
                         ("tps", "Ticks per second"), ("rejected", "Rejected inputs or connections")):
            val = stats.get(k, "-")
            values = (title, round(val, 2) if isinstance(val, float) else val)
            if self.metrics.exists(k):
                self.metrics.item(k, values=values)
            else:
                self.metrics.insert("", "end", iid=k, values=values)

    def poll(self):
        self.ctl.poll()
        for _ in range(64):
            try:
                item = self.ctl.events.get_nowait()
            except queue.Empty:
                break
            if isinstance(item, dict):
                self.samples.append(item["tps"])
                self.draw()
            else:
                self.write(item)
        self.update_state()
        self.after(200, self.poll)
