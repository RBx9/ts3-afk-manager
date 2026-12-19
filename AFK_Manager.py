"""RBx9 AFK Manager for Windows."""
import csv
import json
import queue
import sys
import threading
import time
import tkinter as tk
import urllib.request
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

import manager
import settings

CURRENT_VERSION = "2.0"
REPO = "https://github.com/RBx9/ts3-afk-manager"
BG, CARD, FIELD, LINE = "#0c1019", "#151c29", "#202b3d", "#2c394e"
TEXT, MUTED, GREEN, BLUE, RED = "#f2f6ff", "#a3b2ca", "#58e5b2", "#83baff", "#ff9295"


def box(parent, color=CARD, **kw):
    return tk.Frame(parent, bg=color, **kw)


def label(parent, text="", size=10, color=TEXT, bold=False, **kw):
    return tk.Label(parent, text=text, bg=parent["bg"], fg=color,
                    font=("Segoe UI", size, "bold" if bold else "normal"), **kw)


def button(parent, text, command, accent=False):
    return tk.Button(parent, text=text, command=command, bg=GREEN if accent else FIELD,
                     fg=BG if accent else TEXT, activebackground=BLUE, activeforeground=BG,
                     disabledforeground=MUTED, relief="flat", highlightthickness=0, bd=0, cursor="hand2",
                     padx=14, pady=8, font=("Segoe UI", 10, "bold"))


def clock(seconds):
    return f"{seconds//3600:02d}:{seconds//60%60:02d}:{seconds%60:02d}"


class App:
    def __init__(self, root, test=False):
        self.root = root
        root.title("RBx9   /   TeamSpeak AFK Manager   •   2.0")
        root.geometry("1060x700")
        root.minsize(940, 620)
        root.configure(bg=BG)
        root.option_add("*Font", "{Segoe UI} 10")
        self.events = queue.Queue()
        self.stop = None
        self.tray = None
        self.channels, self.groups = {}, {}
        self.rows, self.history = [], []
        self.moves = 0
        self.data = settings.read() if not test else {"active": "Demo", "profiles": {"Demo": {}}}
        if not test and not settings.CONFIG.exists():
            for folder in dict.fromkeys([Path(sys.argv[0]).resolve().parent, Path.cwd()]):
                old = folder / "bot_settings.json"
                if old.is_file() and messagebox.askyesno("Import 1.9", f"Import trusted settings from\n{old}?\n\nCheck the server before connecting. Preview will be on."):
                    self.data = settings.legacy(old)
                    settings.write(self.data)
                    if messagebox.askyesno("Password protected", "Remove the plaintext password from the old settings file?"):
                        raw = json.loads(old.read_text(encoding="utf-8-sig"))
                        raw.pop("pass", None)
                        settings.write(raw, old)
                    break
        self.v = {k: (tk.BooleanVar() if isinstance(v, bool) else tk.StringVar())
                  for k, v in settings.DEFAULT.items()}
        self.style()
        left = box(root, CARD, width=206)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        brand = box(left)
        brand.pack(fill="x", padx=18, pady=(24, 28))
        wave = tk.Canvas(brand, bg=CARD, width=38, height=40, highlightthickness=0)
        wave.pack(side="left")
        for i, h in enumerate([6, 14, 9, 18, 7]):
            wave.create_line(i*7+3, 20-h, i*7+3, 20+h, fill=GREEN, width=4, capstyle="round")
        label(brand, "RBx9", 19, bold=True).pack(side="left", padx=8)
        label(left, "AFK MANAGER    /    2.0", 9, MUTED, True).pack(anchor="w", padx=18)
        self.pages, self.nav = {}, {}
        body = box(root, BG)
        body.pack(fill="both", expand=True, padx=26, pady=22)
        header = box(body, BG)
        header.pack(fill="x", pady=(0, 18))
        self.title = label(header, "Overview", 21, bold=True)
        self.title.pack(side="left")
        self.connect = button(header, "Connect", self.toggle, True)
        self.connect.pack(side="right")
        self.status = label(header, "●  Offline", 10, MUTED, True)
        self.status.pack(side="right", padx=18)
        for name, build in [("Overview", self.overview), ("AFK rules", self.rules_page),
                            ("Connection", self.connection), ("Activity", self.activity)]:
            b = button(left, name, lambda n=name: self.show(n))
            b.configure(anchor="w")
            b.pack(fill="x", padx=12, pady=(24 if not self.nav else 3, 3))
            self.nav[name] = b
            page = self.pages[name] = box(body, BG)
            build(page)
        label(left, "SERVER PROFILE", 9, MUTED, True).pack(anchor="w", padx=18, pady=(28, 8))
        self.profile = ttk.Combobox(left, state="readonly", width=16)
        self.profile.pack(fill="x", padx=16)
        self.profile.bind("<<ComboboxSelected>>", self.switch)
        self.new = button(left, "+  New profile", self.add)
        self.new.pack(fill="x", padx=16, pady=8)
        button(left, "Check for updates", self.check).pack(side="bottom", fill="x", padx=14, pady=14)
        button(left, "Hide to tray", self.hide).pack(side="bottom", fill="x", padx=14)
        self.load()
        self.show("Overview" if self.v["host"].get() else "Connection")
        self.log("Ready • Preview prevents all moves and pokes.")
        root.protocol("WM_DELETE_WINDOW", self.quit)
        root.after(100, self.poll)
        if not test and self.v["auto_connect"].get():
            root.after(350, self.toggle)

    def style(self):
        s = ttk.Style()
        s.theme_use("clam")
        s.configure("Treeview", background=CARD, fieldbackground=CARD, foreground=TEXT,
                    rowheight=35, borderwidth=0, font=("Segoe UI", 10))
        s.map("Treeview", background=[("selected", LINE)])
        s.configure("Treeview.Heading", background=FIELD, foreground=MUTED, relief="flat",
                    padding=7, font=("Segoe UI", 9, "bold"))
        s.map("Treeview.Heading", background=[("active", LINE)])
        s.configure("TCombobox", fieldbackground=FIELD, background=FIELD,
                    foreground=TEXT, arrowcolor=GREEN, bordercolor=LINE, padding=6)
        s.map("TCombobox", fieldbackground=[("readonly", FIELD)], foreground=[("readonly", TEXT)])
        s.configure("Vertical.TScrollbar", background=LINE, troughcolor=CARD, arrowcolor=MUTED)

    def show(self, name):
        for key, page in self.pages.items():
            page.pack_forget()
            self.nav[key].configure(bg=LINE if key == name else CARD, fg=GREEN if key == name else MUTED)
        self.title.config(text=name)
        self.pages[name].pack(fill="both", expand=True)

    def overview(self, p):
        stats = box(p, BG)
        stats.pack(fill="x")
        self.metrics = []
        for i, title in enumerate(["CLIENTS", "IN AFK", "EXEMPT", "MOVES + RETURNS"]):
            stats.columnconfigure(i, weight=1, uniform="metric")
            card = box(stats, padx=14, pady=12)
            card.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 6, 0))
            label(card, title, 9, MUTED, True).pack(anchor="w")
            m = label(card, "0", 21, GREEN if i == 3 else TEXT, True)
            m.pack(anchor="w")
            self.metrics.append(m)
        bar = box(p, BG)
        bar.pack(fill="x", pady=(20, 12))
        label(bar, "Live clients", 13, bold=True).pack(side="left")
        self.search = tk.StringVar()
        self.search.trace_add("write", lambda *_: self.render())
        tk.Entry(bar, textvariable=self.search, bg=FIELD, fg=TEXT, relief="flat",
                 insertbackground=TEXT).pack(side="right", ipady=5)
        label(bar, "Filter", color=MUTED).pack(side="right", padx=10)
        self.last = label(p, "Connect to load clients.", color=MUTED, anchor="w")
        self.last.pack(side="bottom", fill="x", pady=(10, 0))
        table = box(p)
        table.pack(fill="both", expand=True)
        columns = ("Nickname", "Channel", "Idle time", "Status")
        self.table = ttk.Treeview(table, columns=columns, show="headings")
        for key, width in zip(columns, (175, 185, 105, 125)):
            self.table.heading(key, text=key, anchor="w")
            self.table.column(key, width=width, anchor="w")
        self.table.tag_configure("AFK", foreground=BLUE)
        self.table.tag_configure("Rejected", foreground=RED)
        self.table.tag_configure("Exempt", foreground=MUTED)
        scroll = ttk.Scrollbar(table, command=self.table.yview)
        self.table.config(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.table.pack(fill="both", expand=True)

    def form(self, p, heading):
        f = box(p, padx=20, pady=14)
        f.pack(fill="x")
        for col in (0, 1):
            f.columnconfigure(col, weight=1, uniform="input")
        label(f, heading, 11, BLUE, True).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))
        return f

    def entry(self, f, pos, title, key):
        row, col = divmod(pos, 2)
        cell = box(f)
        cell.grid(row=row+1, column=col, sticky="ew", padx=(0, 12), pady=5)
        label(cell, title, 9, MUTED, True).pack(anchor="w", pady=(0, 4))
        e = tk.Entry(cell, textvariable=self.v[key], bg=FIELD, fg=TEXT, insertbackground=TEXT,
                     relief="flat", show="●" if key == "password" else "", highlightthickness=1,
                     highlightbackground=LINE, highlightcolor=GREEN)
        e.pack(fill="x", ipady=6)
        return e

    def checkboxes(self, p, items):
        for k, title in items:
            tk.Checkbutton(p, text=title, variable=self.v[k], bg=BG, fg=TEXT, selectcolor=FIELD,
                           activebackground=BG, highlightthickness=0, activeforeground=GREEN, anchor="w").pack(fill="x", pady=3)

    def rules_page(self, p):
        f = self.form(p, "Idle policy   /   All durations in seconds")
        for i, (title, key) in enumerate([("AFK channel ID", "cid"), ("Move after", "time"),
                ("Warn before move  ·  0 disables", "warning"), ("Exempt server group IDs", "exempt"),
                ("Excluded channel IDs", "ignored")]):
            self.entry(f, i, title, key)
        self.catalog = button(f, "Browse channels & groups", self.browse)
        self.catalog.grid(row=3, column=1, sticky="sew", padx=(0, 12), pady=5)
        self.checkboxes(p, [("preview", "Preview only   •   Never move or poke anyone"),
                            ("poke", "Poke after a successful AFK move"),
                            ("restore", "Return active clients moved by this session")])
        button(p, "Save & apply rules", self.save, True).pack(anchor="w", pady=10)

    def connection(self, p):
        f = self.form(p, "ServerQuery   /   Use a trusted network or encrypted tunnel")
        self.inputs = [self.entry(f, i, title, key) for i, (title, key) in enumerate([
            ("Server host", "host"), ("Query port", "port"), ("Username", "user"),
            ("Password   •   Protected by Windows", "password"), ("Virtual server ID", "sid")])]
        self.checkboxes(p, [("auto_connect", "Connect when the app opens"),
                            ("win_startup", "Launch when I sign in to Windows")])
        bar = box(p, BG)
        bar.pack(fill="x", pady=14)
        button(bar, "Save profile", self.save, True).pack(side="left")
        self.remove = button(bar, "Delete profile", self.delete)
        self.remove.pack(side="right")
        label(p, "New profiles start in preview. Review AFK rules before going live.", 10, MUTED).pack(anchor="w")

    def activity(self, p):
        button(p, "Export CSV", self.export).pack(anchor="e", pady=(0, 12))
        self.output = tk.Text(p, bg=CARD, fg=TEXT, state="disabled", relief="flat", wrap="word",
                              padx=14, pady=12, spacing3=6, font=("Consolas", 10))
        self.output.pack(fill="both", expand=True)

    def log(self, msg):
        stamp = time.strftime("%H:%M:%S")
        self.history.append((stamp, msg))
        self.output.config(state="normal")
        self.output.insert("end", f"{stamp}   {msg}\n")
        if len(self.history) > 1000:
            self.history.pop(0)
            self.output.delete("1.0", "2.0")
        self.output.see("end")
        self.output.config(state="disabled")
        self.last.configure(text=msg[:80])

    def export(self):
        path = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV", "*.csv")])
        if path:
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(["Time", "Activity"])
                writer.writerows((t, "'" + m if m.lstrip().startswith(("=", "-", "+", "@")) else m)
                                 for t, m in self.history)

    def browse(self):
        if not self.channels:
            return messagebox.showinfo("Catalog", "Connect in preview first to load channel and group names.")
        win = tk.Toplevel(self.root, bg=BG)
        win.title("Server directory")
        win.transient(self.root)
        win.grab_set()
        for catalog, title, options in [(self.channels, "Channels", [("Set AFK", "cid"), ("Exclude", "ignored")]),
                                        (self.groups, "Server groups", [("Exempt", "exempt")])]:
            col = box(win, padx=12, pady=12)
            col.pack(side="left", fill="both", expand=True, padx=4)
            label(col, title, 12, bold=True).pack(anchor="w")
            names = tk.Listbox(col, bg=FIELD, fg=TEXT, width=36, height=16, relief="flat", exportselection=False)
            names.pack(fill="both", expand=True, pady=10)
            for i, name in catalog.items():
                names.insert("end", f"{i}   {name}")

            def pick(k, widget=names, keys=list(catalog)):
                if widget.curselection():
                    val = str(keys[widget.curselection()[0]])
                    old = self.v[k].get().strip()
                    if k == "cid" or not old:
                        self.v[k].set(val)
                    elif val not in old.replace(" ", "").split(","):
                        self.v[k].set(old + ", " + val)
                    win.destroy()

            for caption, key in options:
                button(col, caption, lambda k=key, fn=pick: fn(k)).pack(side="left", padx=3)

    def load(self):
        name = self.data["active"]
        self.profile["values"] = list(self.data["profiles"])
        self.profile.set(name)
        cfg = settings.DEFAULT | self.data["profiles"][name]
        try:
            cfg["password"] = settings.reveal(cfg.get("secret"))
        except Exception:
            cfg["password"] = ""
            cfg["auto_connect"] = False
            messagebox.showwarning("Windows protection", "Enter the password again on this Windows account.")
        for k, v in self.v.items():
            v.set(cfg[k])
        self.active_rules = manager.Rules.read(settings.DEFAULT)
        self.channels, self.groups, self.rows, self.moves = {}, {}, [], 0
        self.render()

    def switch(self, *_):
        self.data["active"] = self.profile.get()
        self.load()
        self.show("Connection")

    def add(self):
        name = (simpledialog.askstring("New profile", "Profile name") or "").strip()
        if not name:
            return
        if name in self.data["profiles"]:
            return messagebox.showerror("Profile", "That name is already in use.")
        self.data["profiles"][name] = {}
        self.profile.set(name)
        self.switch()

    def delete(self):
        if len(self.data["profiles"]) == 1:
            return messagebox.showinfo("Profiles", "Keep at least one profile.")
        if messagebox.askyesno("Delete", f"Remove {self.profile.get()} and its saved password?"):
            del self.data["profiles"][self.profile.get()]
            self.profile.set(next(iter(self.data["profiles"])))
            self.switch()
            settings.write(self.data)
            settings.startup(self.v["win_startup"].get())

    def save(self, connecting=False):
        try:
            cfg = {k: v.get() for k, v in self.v.items()}
            cfg["host"] = cfg["host"].strip()
            if not 1 <= int(cfg["port"]) <= 65535 or int(cfg["sid"]) < 1:
                raise ValueError("Check the query port and virtual server ID.")
            if (connecting or cfg["auto_connect"]) and not all(cfg[k] for k in ("host", "user", "password")):
                raise ValueError("Enter a host, username and password in Connection.")
            rules = manager.Rules.read(cfg)
            if not rules.preview and self.stop and self.channels and rules.target not in self.channels:
                raise ValueError("Choose an existing AFK channel.")
            if not rules.preview and self.active_rules.preview and not connecting:
                if not messagebox.askyesno("Enable live actions", f"Allow moves to channel {rules.target} after {rules.limit} seconds?"):
                    return
            stored = cfg.copy()
            stored["secret"] = settings.protect(stored.pop("password"))
            self.data["profiles"][self.profile.get()] = stored
            settings.write(self.data)
            settings.startup(cfg["win_startup"])
            self.active_rules = rules
            self.log("Saved • " + ("Preview" if rules.preview else "Live rules") + f" • Channel {rules.target} / {rules.limit}s")
            if not connecting:
                messagebox.showinfo("Saved", "Profile and rules saved.")
            return cfg
        except Exception as e:
            messagebox.showerror("Check settings", str(e))

    def toggle(self):
        if self.stop:
            self.stop.set()
            self.connect.configure(text="Stopping…", state="disabled")
            return
        cfg = self.save(True)
        if cfg:
            self.stop = threading.Event()
            for item in [self.profile, self.new, self.remove, *self.inputs]:
                item.config(state="disabled")
            self.connect.configure(text="Disconnect", bg=RED)
            self.show("Overview")
            threading.Thread(target=manager.run, daemon=True,
                             args=(cfg, lambda: self.active_rules, self.emit, self.stop)).start()

    def render(self):
        pos = self.table.yview()
        self.table.delete(*self.table.get_children())
        for name, cid, idle, state in sorted(self.rows, key=lambda r: -r[2]):
            channel = self.channels.get(cid, str(cid))
            if self.search.get().casefold() in (name+" "+channel).casefold():
                self.table.insert("", "end", values=(name, channel, clock(idle), state), tags=(state,))
        if pos:
            self.table.yview_moveto(pos[0])
        for m, n in zip(self.metrics, (len(self.rows), sum(r[1] == self.active_rules.target for r in self.rows),
                                      sum(r[3] == "Exempt" for r in self.rows), self.moves)):
            m.config(text=str(n))

    def emit(self, kind, value=None):
        self.events.put((kind, value))

    def poll(self):
        for _ in range(150):
            try:
                kind, value = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "status":
                if value == "Offline":
                    self.stop = None
                    self.connect.configure(text="Connect", bg=GREEN, state="normal")
                    for item in [self.new, self.remove, *self.inputs]:
                        item.config(state="normal")
                    self.profile.config(state="readonly")
                    self.rows = []
                    self.render()
                self.status.config(text="●  " + value, fg=GREEN if value == "Online" else BLUE)
            elif kind == "catalog":
                self.channels, self.groups = value
                self.log(f"Loaded {len(self.channels)} channels and {len(self.groups)} groups.")
            elif kind == "rows":
                self.rows = value
                self.render()
            elif kind in ("log", "move"):
                self.moves += int(kind == "move")
                self.log(value)
            elif kind == "restore":
                self.root.deiconify()
                self.root.lift()
                if self.tray:
                    self.tray.stop()
                    self.tray = None
            elif kind == "hidden":
                self.root.withdraw()
            elif kind == "quit":
                return self.quit()
            elif kind == "update":
                if value == CURRENT_VERSION:
                    messagebox.showinfo("Updates", "You're up to date.")
                elif messagebox.askyesno("Updates", f"Latest release: {value}. Open GitHub to review and download?"):
                    webbrowser.open(REPO + "/releases/latest")
            elif kind == "error":
                messagebox.showerror("AFK Manager", value)
        self.root.after(100, self.poll)

    def hide(self):
        if self.tray:
            return
        import pystray
        from PIL import Image, ImageDraw
        icon = Image.new("RGB", (64, 64), BG)
        draw = ImageDraw.Draw(icon)
        for i, h in enumerate([9, 21, 14, 26, 10]):
            x = 8+12*i
            draw.line((x, 32-h, x, 32+h), fill=GREEN, width=7)
        menu = pystray.Menu(pystray.MenuItem("Open", lambda: self.emit("restore"), default=True),
                            pystray.MenuItem("Quit", lambda: self.emit("quit")))
        self.tray = pystray.Icon("RBx9", icon, "RBx9 AFK Manager", menu)

        def ready(tray):
            tray.visible = True
            self.emit("hidden")
        threading.Thread(target=self.tray.run, args=(ready,), daemon=True).start()

    def check(self):
        def worker():
            try:
                url = "https://api.github.com/repos/RBx9/ts3-afk-manager/releases/latest"
                with urllib.request.urlopen(url, timeout=10) as reply:
                    self.emit("update", json.load(reply)["tag_name"].lstrip("v"))
            except Exception:
                self.emit("error", "Could not check GitHub Releases. Try again later.")
        threading.Thread(target=worker, daemon=True).start()

    def quit(self):
        if self.stop:
            self.stop.set()
        if self.tray:
            self.tray.stop()
        self.root.destroy()


if __name__ == "__main__":
    testing = "--self-test" in sys.argv
    window = tk.Tk()
    try:
        app = App(window, testing)
        if testing:
            for page in app.pages:
                app.show(page)
                window.update()
            if sys.platform == "win32":
                import pystray
                assert settings.reveal(settings.protect("test")) == "test"
            app.quit()
        else:
            window.mainloop()
    except Exception as exc:
        if not testing:
            messagebox.showerror("Unable to open AFK Manager", str(exc))
        raise
