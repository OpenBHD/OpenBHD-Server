"""Classic desktop controls for the match supervisor."""
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from rotation import MAPS, MISSIONS, RATES, mod_names, playlist


class Operations:
    def __init__(self, app):
        self.app = app
        page = app.pages["Missions"]
        self.status = ttk.Label(page, anchor="w", relief="sunken", padding=5)
        self.status.pack(side="bottom", fill="x", pady=(7, 0))
        left = ttk.LabelFrame(page, text=" Mission rotation ", padding=9)
        left.pack(side="left", fill="both", expand=True)
        right = ttk.Frame(page)
        right.pack(side="left", fill="both", expand=True, padx=(10, 0))
        ttk.Label(left, text="Open the next lobby when the round ends.").pack(anchor="w")
        row = ttk.Frame(left)
        row.pack(fill="x", pady=6)
        self.code = ttk.Combobox(row, values=MISSIONS, state="readonly", width=12)
        self.code.set(app.args.mission)
        self.code.pack(side="left")
        ttk.Button(row, text="Add", command=self.add).pack(side="left", padx=5)
        self.live = []
        self.live_button(row, "Change now...", lambda: self.confirm("map " + self.code.get()), "right")
        self.list = tk.Listbox(left, height=6, bg="#f7f7ee", exportselection=False,
                               selectbackground="#3e5037", selectforeground="white")
        self.list.pack(fill="both", expand=True)
        self.list.insert("end", *playlist(app.args.rotation, getattr(app.args, "mode", "coop")))
        row = ttk.Frame(left)
        row.pack(fill="x", pady=6)
        for name, step in (("Move up", -1), ("Move down", 1), ("Remove", 0)):
            ttk.Button(row, text=name, command=lambda n=step: self.move(n)).pack(side="left", padx=1)
        row = ttk.Frame(left)
        row.pack(fill="x")
        self.live_button(row, "Apply rotation", self.apply)
        self.live_button(row, "Next mission...", lambda: self.confirm("next"), "right")
        ttk.Label(left, text="An empty list disables automatic rotation.").pack(anchor="w", pady=5)
        box = ttk.LabelFrame(right, text=" Mission pack and simulation ", padding=8)
        box.pack(fill="x")
        row = ttk.Frame(box)
        row.pack(fill="x")
        self.folder = tk.StringVar(value=str(app.args.mods or ""))
        ttk.Entry(row, state="readonly", textvariable=self.folder).pack(side="left", expand=True, fill="x")
        self.pick = ttk.Button(row, text="Folder...", command=self.choose)
        self.pick.pack(side="left")
        row = ttk.Frame(box)
        row.pack(fill="x", pady=6)
        self.pack = ttk.Combobox(row, state="readonly", values=["default"] + mod_names(app.args.mods))
        self.pack.set(app.args.mod)
        self.pack.pack(side="left", expand=True, fill="x")
        self.live_button(row, "Load pack...", lambda: self.confirm("mod " + self.pack.get()), "right")
        row = ttk.Frame(box)
        row.pack(fill="x")
        ttk.Label(row, text="Target tick rate for new servers").pack(side="left")
        self.rate = ttk.Combobox(row, width=9, state="readonly", values=["Default", *RATES])
        self.rate.set(app.args.rate or "Default")
        self.rate.pack(side="right")
        box = ttk.LabelFrame(right, text=" Administration ", padding=8)
        box.pack(fill="x", pady=8)
        row = ttk.Frame(box)
        row.pack(fill="x")
        self.live_button(row, "Restart mission...", lambda: self.confirm("restart"))
        self.live_button(row, "Stop server...", lambda: self.confirm("stop"), "right")
        box = ttk.LabelFrame(right, text=" One-time schedule ", padding=8)
        box.pack(fill="both", expand=True)
        row = ttk.Frame(box)
        row.pack(fill="x")
        self.action = ttk.Combobox(row, values=("restart", "next", "stop"), state="readonly", width=10)
        self.action.current(0)
        self.action.pack(side="left")
        ttk.Label(row, text="  in  ").pack(side="left")
        self.minutes = ttk.Spinbox(row, from_=1, to=1440, width=7)
        self.minutes.set(15)
        self.minutes.pack(side="left")
        ttk.Label(row, text="  minutes").pack(side="left")
        row = ttk.Frame(box)
        row.pack(fill="x", pady=7)
        self.live_button(row, "Schedule", self.schedule)
        self.live_button(row, "Cancel timer", lambda: self.perform("cancel"), "right")
        ttk.Label(box, text="Changing maps disconnects all clients. Players must rejoin.").pack(anchor="w")
        daily = ttk.LabelFrame(right, text=" Daily restart ", padding=8)
        daily.pack(fill="x", pady=(8, 0))
        self.enabled = tk.BooleanVar(value=getattr(app.args, "daily", "off") != "off")
        ttk.Checkbutton(daily, text="Local time", variable=self.enabled).pack(side="left")
        self.clock = ttk.Entry(daily, width=7)
        self.clock.insert(0, app.args.daily if self.enabled.get() else "04:00")
        self.clock.pack(side="left", padx=5)
        ttk.Label(daily, text="HH:MM").pack(side="left")
        self.live_button(daily, "Apply", lambda: self.perform("daily " + self.daily()), "right")
        columns = ("ended", "mode", "mission", "pack", "players", "seconds", "ticks", "rejected", "result", "winner")
        self.rows = ttk.Treeview(app.pages["Rounds"], columns=columns, show="headings")
        for key, label, width in zip(columns, ("End time (UTC)", "Mode", "Map", "Pack", "Players", "Seconds",
                                              "Ticks", "Rejected", "Outcome", "Winner"), (168, 65, 65, 115, 70, 85, 80, 78, 95, 65)):
            self.rows.heading(key, text=label)
            self.rows.column(key, width=width, anchor="center")
        scroll = ttk.Scrollbar(app.pages["Rounds"], command=self.rows.yview)
        scroll.pack(side="right", fill="y")
        self.rows.configure(yscrollcommand=scroll.set)
        self.rows.pack(fill="both", expand=True)
        self.shown = None
        self.mode = getattr(app.args, "mode", "coop")
        self.rotations = {}

    def select_mode(self, mode):
        if self.mode != mode:
            self.rotations[self.mode] = self.list.get(0, "end")
            self.list.delete(0, "end")
            self.list.insert("end", *self.rotations.get(mode, ()))
            self.mode = mode
        self.code.configure(values=MAPS[mode])
        self.code.set(self.app.fields["mission"].get())

    def live_button(self, row, text, command, side="left"):
        button = ttk.Button(row, text=text, command=command)
        self.live.append(button)
        button.pack(side=side)

    def choose(self):
        path = filedialog.askdirectory()
        if path:
            try:
                self.pack.configure(values=["default"] + mod_names(path))
                self.pack.current(0)
                self.folder.set(path)
            except OSError as exc:
                messagebox.showerror("Mission packs", str(exc))

    def daily(self):
        return self.clock.get().strip() if self.enabled.get() else "off"

    def prepare(self, args):
        args.daily = self.daily()
        args.mods = Path(self.folder.get()) if self.folder.get() else None
        args.mod = self.pack.get()
        args.rate = None if self.rate.get() == "Default" else int(self.rate.get())
        args.rotation = ",".join(self.list.get(0, "end"))

    def add(self):
        code = self.code.get()
        if code not in self.list.get(0, "end"):
            self.list.insert("end", code)
            self.list.see("end")

    def move(self, distance):
        selected = self.list.curselection()
        if selected:
            i = selected[0]
            new = i + distance
            if 0 <= new < self.list.size():
                code = self.list.get(i)
                self.list.delete(i)
                if distance:
                    self.list.insert(new, code)
                self.list.selection_set(new)
                self.list.see(new)

    def perform(self, cmd):
        if not self.app.run(cmd):
            messagebox.showerror("Administration", "Command failed. Check the console for details.")

    def confirm(self, cmd):
        if messagebox.askyesno("Confirm command", f"Run {cmd}? All connected players must rejoin."):
            self.perform(cmd)

    def schedule(self):
        try:
            minutes = int(self.minutes.get())
        except ValueError:
            messagebox.showerror("Schedule", "Enter a whole number of minutes.")
            return
        self.perform(f"schedule {minutes} {self.action.get()}")

    def apply(self):
        self.perform("rotation " + (",".join(self.list.get(0, "end")) or "off"))

    def update(self, stats, online):
        for button in self.live:
            button.configure(state="normal" if online else "disabled")
        self.pick.configure(state="disabled" if online else "normal")
        line = "Select a starting mission on the Console tab. Start the server to apply these settings."
        if online:
            line = f"Live   {stats['mission']}    Daily restart   {stats['daily']}    Pack   {stats['mod']}    Rotation   {stats['rotation'] or 'off'}"
            if "scheduled" in stats:
                line = f"Timer   {stats['scheduled']} in {stats['remaining']} seconds     " + line
        self.status.configure(text=line[:116])
        records = self.app.ctl.reports.rows
        if records is not self.shown:
            self.shown = records
            self.rows.delete(*self.rows.get_children())
            for record in reversed(records):
                self.rows.insert("", "end", values=[record.get(k, "") for k in self.rows["columns"]])
