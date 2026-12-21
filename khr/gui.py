"""Point-and-click interface (Tkinter, ships with Python).

Pick where the highlights come from at the top:

- Kindle (USB): found by itself once plugged in and unlocked.
- Kindle app, Windows: the Kindle app for Windows, after the Kindle syncs over
  Wi-Fi. No cable and nothing to copy (see kindle_app.py).
- Folder: files copied off the device by hand, on any system.

Tick books (or double-click one) to export.
"""
from __future__ import annotations

import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import webbrowser
from dataclasses import dataclass
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import __version__, annotations, device, html_page, i18n, kindle_app, pipeline
from .book import read_title, title_from_filename
from .i18n import t

CHECK, EMPTY = "☑", "☐"
POLL_MS = 3000
RESULT_STATUS = {"ok": "st_ok", "drm": "st_drm", "missing": "st_missing",
                 "error": "st_error", "empty": "st_empty"}

# Monochrome, hairline borders.
BG, FG, MUTED, FAINT = "#ffffff", "#1f1f1f", "#6b6b6b", "#a3a3a3"
LINE, SOFT, PICKED = "#e5e5e5", "#f5f5f5", "#eef1f5"


def open_path(path: Path):
    if sys.platform == "win32":
        os.startfile(str(path))                       # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


@dataclass
class Row:
    key: str
    title: str
    asin: str | None = None
    dev: device.DeviceBook | None = None     # Kindle (USB)
    kfx: Path | None = None                  # Kindle app and Folder
    status: str = ""                         # i18n key, or "" when nothing to say
    checking: bool = False                   # still identifying this book
    checked: bool = False

    def counts(self, books) -> tuple[int, int]:
        b = books.get(self.asin) if self.asin else None
        return (len(b.highlights), len(b.notes)) if b else (0, 0)

    def exportable(self, books) -> bool:
        return bool(self.asin and sum(self.counts(books)) and (self.dev or self.kfx))


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        settings = i18n.load_settings()
        default_out = Path.home() / "Documents" / "Kindle Highlights"
        self.out = tk.StringVar(value=settings.get("out") or str(default_out))
        self.search = tk.StringVar()
        self.lang = tk.StringVar(value=i18n.LANGUAGES[i18n.get()])
        self.sources = ["files"]
        if sys.platform == "win32":
            self.sources.insert(0, "app")
        if device.supported():
            self.sources.insert(0, "usb")
        saved = settings.get("source")
        if saved in self.sources and saved != "files":
            first = saved
        elif "app" in self.sources and kindle_app.folder():
            first = "app"
        else:
            first = self.sources[0]
        self.source = tk.StringVar(value=first)
        self.active = first               # the source the list shows
        self.mode = "files"               # device | app | files, for exporting
        self.last_files: tuple[Path, Path] | None = None
        self.books: dict[str, annotations.BookAnnotations] = {}
        self.rows: list[Row] = []
        self.iids: dict[str, Row] = {}
        self.shown: list[int] = []        # id() of the rows in the list, in order
        self.cache: device.Cache | None = None
        self.logq: queue.Queue = queue.Queue()
        self.busy = False
        self.status_msg = ("waiting", {})
        self.details = False
        self.read_failed = False          # don't auto-retry a read that failed
        self.help_win: tk.Toplevel | None = None

        # Sizes below are in 96-dpi pixels; scale them for high-dpi screens.
        self.k = max(1.0, root.winfo_fpixels("1i") / 96)
        root.geometry(f"{self.px(860)}x{self.px(640)}")
        root.minsize(self.px(560), self.px(440))
        self._style()
        self._build()
        self._enter(first, startup=True)
        self._texts()
        self.root.after(100, self._drain_log)
        if device.supported():
            self.root.after(300, self._poll)

    # ---------------------------------------------------------------- layout
    def _style(self):
        st = ttk.Style()
        st.theme_use("clam")
        base = "Segoe UI" if sys.platform == "win32" else "TkDefaultFont"
        self.font = base
        self.root.configure(bg=BG)
        st.configure(".", background=BG, foreground=FG, font=(base, 10), bordercolor=LINE,
                     lightcolor=BG, darkcolor=BG, troughcolor=SOFT, focuscolor=BG,
                     selectbackground=PICKED, selectforeground=FG)
        st.configure("Title.TLabel", font=(base, 15, "bold"))
        st.configure("Status.TLabel", font=(base, 10))
        st.configure("Hint.TLabel", foreground=MUTED, font=(base, 9))
        st.configure("Link.TLabel", foreground=MUTED, font=(base, 9))
        st.configure("TButton", padding=(12, 5), background=BG, bordercolor="#d6d6d6",
                     lightcolor=BG, darkcolor=BG, relief="solid", borderwidth=1)
        st.map("TButton", background=[("pressed", LINE), ("active", SOFT)],
               foreground=[("disabled", FAINT)], bordercolor=[("disabled", LINE)])
        st.configure("Primary.TButton", font=(base, 10, "bold"), padding=(16, 6),
                     background=FG, foreground=BG, bordercolor=FG, lightcolor=FG, darkcolor=FG)
        st.map("Primary.TButton",
               background=[("disabled", LINE), ("pressed", "#000000"), ("active", "#3a3a3a")],
               foreground=[("disabled", FAINT)],
               bordercolor=[("disabled", LINE)], lightcolor=[("disabled", LINE)],
               darkcolor=[("disabled", LINE)])
        st.configure("Seg.Toolbutton", padding=(14, 5), background=BG, foreground=MUTED,
                     bordercolor=LINE, lightcolor=BG, darkcolor=BG, relief="flat", borderwidth=1)
        st.map("Seg.Toolbutton",
               background=[("selected", SOFT), ("active", SOFT)],
               foreground=[("disabled", FAINT), ("selected", FG)],
               bordercolor=[("selected", "#cfcfcf")],
               font=[("selected", (base, 10, "bold"))])
        st.configure("TEntry", fieldbackground=BG, bordercolor=LINE, lightcolor=LINE,
                     darkcolor=LINE, padding=6, insertcolor=FG)
        st.map("TEntry", bordercolor=[("focus", "#9a9a9a")], lightcolor=[("focus", "#9a9a9a")])
        st.configure("TCombobox", fieldbackground=BG, background=BG, bordercolor=LINE,
                     lightcolor=BG, darkcolor=BG, arrowcolor=MUTED, padding=4)
        st.map("TCombobox", fieldbackground=[("readonly", BG)], background=[("active", SOFT)])
        st.configure("Treeview", background=BG, fieldbackground=BG, borderwidth=0,
                     rowheight=self.px(30), font=(base, 10))
        st.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        st.configure("Treeview.Heading", background=BG, foreground=MUTED, relief="flat",
                     borderwidth=0, font=(base, 9), padding=(6, 6))
        st.map("Treeview.Heading", background=[("active", SOFT)])
        st.layout("Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
            ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
        st.configure("Vertical.TScrollbar", background=LINE, troughcolor=BG, bordercolor=BG,
                     lightcolor=LINE, darkcolor=LINE, gripcount=0, arrowsize=self.px(8))
        st.map("Vertical.TScrollbar", background=[("active", "#cfcfcf")])
        st.configure("Thin.Horizontal.TProgressbar", thickness=3, background=FG,
                     troughcolor=SOFT, bordercolor=BG, lightcolor=FG, darkcolor=FG)

    def _build(self):
        r = self.root
        pad = 18
        head = ttk.Frame(r)
        head.pack(fill="x", padx=pad, pady=(16, 8))
        self.w_title = ttk.Label(head, style="Title.TLabel")
        self.w_title.pack(side="left")
        lang_box = ttk.Combobox(head, textvariable=self.lang, state="readonly", width=10,
                                values=list(i18n.LANGUAGES.values()))
        lang_box.pack(side="right")
        lang_box.bind("<<ComboboxSelected>>", self._change_lang)
        self.w_help = self._link(head, self._show_help)
        self.w_help.pack(side="right", padx=(0, 14))

        src = ttk.Frame(r)
        src.pack(fill="x", padx=pad, pady=(4, 0))
        self.w_src = {}
        for name in self.sources:
            b = ttk.Radiobutton(src, style="Seg.Toolbutton", variable=self.source, value=name,
                                command=lambda n=name: self._enter(n))
            b.pack(side="left", padx=(0, 4))
            self.w_src[name] = b
        self.w_refresh = ttk.Button(src, command=self._reload)
        self.w_refresh.pack(side="right")

        self.w_status = ttk.Label(r, style="Status.TLabel", justify="left")
        self.w_status.pack(fill="x", padx=pad, pady=(12, 8))
        self.w_progress = ttk.Progressbar(r, mode="determinate", style="Thin.Horizontal.TProgressbar")

        self.w_search = ttk.Entry(r, textvariable=self.search)
        self.w_search.pack(fill="x", padx=pad, pady=(0, 8))
        self.search.trace_add("write", lambda *_: self._render())
        self._placeholder(self.w_search)

        # The bottom area is packed before the list so a short window
        # shrinks the list, never the buttons.
        bottom = ttk.Frame(r)
        bottom.pack(side="bottom", fill="x")
        actions = ttk.Frame(bottom)
        actions.pack(fill="x", padx=pad, pady=(10, 4))
        self.w_all = ttk.Button(actions, command=lambda: self._set_all(True))
        self.w_all.pack(side="left")
        self.w_none = ttk.Button(actions, command=lambda: self._set_all(False))
        self.w_none.pack(side="left", padx=6)
        self.w_export = ttk.Button(actions, style="Primary.TButton", command=self._export)
        self.w_export.pack(side="right")
        self.w_hint = ttk.Label(bottom, style="Hint.TLabel", justify="left")
        self.w_hint.pack(fill="x", padx=pad)

        foot = ttk.Frame(bottom)
        foot.pack(fill="x", padx=pad, pady=(12, 4))
        self.w_save = ttk.Label(foot)
        self.w_save.pack(side="left")
        ttk.Entry(foot, textvariable=self.out).pack(side="left", fill="x", expand=True, padx=8)
        self.w_change = ttk.Button(foot, command=self._pick_out)
        self.w_change.pack(side="left")
        self.w_open = ttk.Button(foot, command=self._open_out)
        self.w_open.pack(side="left", padx=(6, 0))

        links = ttk.Frame(bottom)
        links.pack(fill="x", padx=pad, pady=(4, 12))
        self.w_details = self._link(links, self._toggle_details)
        self.w_details.pack(side="right")
        self.log = tk.Text(bottom, height=8, wrap="word", state="disabled", font=("Consolas", 9),
                           bg=SOFT, fg=FG, relief="flat", padx=10, pady=8, highlightthickness=0)

        box = tk.Frame(r, bg=BG, highlightbackground=LINE, highlightthickness=1, bd=0)
        box.pack(fill="both", expand=True, padx=pad)
        self.tree = ttk.Treeview(box, columns=("sel", "title", "hl", "status"),
                                 show="headings", selectmode="none")
        for col, width, anchor, stretch in (("sel", 40, "center", False), ("title", 420, "w", True),
                                            ("hl", 96, "center", False),
                                            ("status", 180, "center", False)):
            self.tree.column(col, width=self.px(width), minwidth=self.px(40),
                             anchor=anchor, stretch=stretch)
        self.tree.heading("sel", text=EMPTY, command=self._toggle_all)
        self.tree.tag_configure("off", foreground=FAINT)
        self.tree.tag_configure("on", background=PICKED)
        self.tree.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        sb.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.bind("<Button-1>", self._click)
        self.tree.bind("<Double-1>", self._double)

        r.bind("<Configure>", self._on_resize)
        r.bind("<Control-f>", lambda e: self.w_search.focus_set())
        self.w_search.bind("<Escape>", lambda e: self.search.set(""))

    def _link(self, parent, command) -> ttk.Label:
        w = ttk.Label(parent, style="Link.TLabel", cursor="hand2")
        w.bind("<Button-1>", lambda e: command())
        w.bind("<Enter>", lambda e: w.configure(foreground=FG))
        w.bind("<Leave>", lambda e: w.configure(foreground=MUTED))
        return w

    def _on_resize(self, event):
        if event.widget is self.root:
            width = event.width - self.px(36)
            self.w_status.configure(wraplength=max(width, 200))
            self.w_hint.configure(wraplength=max(width, 200))

    def _placeholder(self, entry: ttk.Entry):
        """Grey hint text inside the search box while it's empty."""
        self.w_search_hint = tk.Label(entry, fg=FAINT, bg=BG, cursor="xterm",
                                      font=(self.font, 10))
        self.w_search_hint.place(x=8, rely=0.5, anchor="w")
        self.w_search_hint.bind("<Button-1>", lambda e: entry.focus_set())

        def update(*_):
            if self.search.get():
                self.w_search_hint.place_forget()
            else:
                self.w_search_hint.place(x=8, rely=0.5, anchor="w")
        self.search.trace_add("write", update)

    def _texts(self):
        """(Re)apply every visible string in the current language."""
        self.root.title(f"{t('app_title')} {__version__}")
        self.w_title.configure(text=t("app_title"))
        self.w_help.configure(text=t("help"))
        for name, w in self.w_src.items():
            w.configure(text=t("src_" + name))
        self.w_refresh.configure(text=t("refresh"))
        self.w_search_hint.configure(text=t("search"))
        for col, key in (("title", "col_title"), ("hl", "col_hl"), ("status", "col_status")):
            self.tree.heading(col, text=t(key))
        self.w_all.configure(text=t("select_all"))
        self.w_none.configure(text=t("select_none"))
        self.w_hint.configure(text=t("hint"))
        self.w_save.configure(text=t("save_to"))
        self.w_change.configure(text=t("change"))
        self.w_open.configure(text=t("open_folder"))
        self.w_details.configure(text=t("details_hide" if self.details else "details_show"))
        key, fmt = self.status_msg
        self.w_status.configure(text=t(key, **fmt))
        if self.help_win is not None:
            self._fill_help()
        self._render(force=True)

    def _change_lang(self, _event=None):
        code = next(c for c, name in i18n.LANGUAGES.items() if name == self.lang.get())
        i18n.set_language(code)
        self._texts()

    def _toggle_details(self):
        self.details = not self.details
        if self.details:
            self.log.pack(fill="both", padx=18, pady=(0, 12))
        else:
            self.log.pack_forget()
        self.w_details.configure(text=t("details_hide" if self.details else "details_show"))

    # ---------------------------------------------------------------- help
    def _show_help(self):
        if self.help_win is not None:
            self.help_win.lift()
            return
        win = tk.Toplevel(self.root, bg=BG)
        win.geometry(f"{self.px(560)}x{self.px(580)}")
        win.minsize(self.px(380), self.px(300))
        win.transient(self.root)
        text = tk.Text(win, wrap="word", relief="flat", bg=BG, fg=FG, padx=self.px(22),
                       pady=self.px(18), highlightthickness=0, font=(self.font, 10),
                       spacing2=2, cursor="arrow")
        sb = ttk.Scrollbar(win, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        text.pack(fill="both", expand=True)
        text.tag_configure("h", font=(self.font, 11, "bold"), spacing1=self.px(14),
                           spacing3=self.px(4))
        text.tag_configure("first", spacing1=0)
        text.tag_configure("p", foreground="#3a3a3a")

        def close(_event=None):
            self.help_win = None
            win.destroy()
        win.protocol("WM_DELETE_WINDOW", close)
        win.bind("<Escape>", close)
        self.help_win, self.help_text = win, text
        self._fill_help()

    def _fill_help(self):
        text = self.help_text
        self.help_win.title(t("help"))
        text.configure(state="normal")
        text.delete("1.0", "end")
        for i, (heading, body) in enumerate(i18n.help_sections()):
            text.insert("end", heading + "\n", ("h", "first") if i == 0 else ("h",))
            text.insert("end", body + "\n", ("p",))
        text.configure(state="disabled")

    # ---------------------------------------------------------------- helpers
    def px(self, n: int) -> int:
        return int(n * self.k)

    def say(self, msg: str):
        self.logq.put(msg)

    def _drain_log(self):
        while not self.logq.empty():
            msg = self.logq.get_nowait()
            self.log.configure(state="normal")
            self.log.insert("end", msg + "\n")
            self.log.see("end")
            self.log.configure(state="disabled")
        self.root.after(100, self._drain_log)

    def ui(self, fn, *args):
        self.root.after(0, fn, *args)

    def set_status(self, key: str, **fmt):
        self.status_msg = (key, fmt)
        self.ui(lambda: self.w_status.configure(text=t(key, **fmt)))

    def progress(self, done: int | None, total: int | None = None):
        """done=None hides the bar; total=0 makes it spin."""
        def apply():
            if done is None:
                self.w_progress.stop()
                self.w_progress.pack_forget()
                return
            if not self.w_progress.winfo_ismapped():
                self.w_progress.pack(fill="x", padx=18, pady=(0, 8), before=self.w_search)
            if total:
                self.w_progress.stop()
                self.w_progress.configure(mode="determinate", maximum=total, value=done)
            else:
                self.w_progress.configure(mode="indeterminate")
                self.w_progress.start(12)
        self.ui(apply)

    def set_busy(self, busy: bool):
        self.busy = busy

        def apply():
            for w in (self.w_refresh, self.w_change, *self.w_src.values()):
                w.state(["disabled"] if busy else ["!disabled"])
            self.root.configure(cursor="watch" if busy else "")
            self._update_export()
        self.ui(apply)

    def run_bg(self, fn, *args):
        if self.busy:
            return
        self.set_busy(True)

        def wrapper():
            try:
                fn(*args)
            except Exception as exc:                  # surface, don't crash the UI
                self.say(f"✗ {exc}")
                key = "not_found" if isinstance(exc, device.DeviceError) else "error_msg"
                self.set_status(key, err=str(exc))
            finally:
                self.progress(None)
                self.set_busy(False)
        threading.Thread(target=wrapper, daemon=True).start()

    def out_dir(self) -> Path:
        return Path(self.out.get()).expanduser()

    def _pick_out(self):
        d = filedialog.askdirectory(initialdir=self.out.get())
        if d:
            self.out.set(d)
            i18n.save_settings(out=d)

    def _open_out(self):
        d = self.out_dir()
        d.mkdir(parents=True, exist_ok=True)
        open_path(d)

    # ---------------------------------------------------------------- sources
    def _enter(self, name: str, startup: bool = False):
        """Switch the list to another source."""
        if self.busy:
            self.source.set(self.active)
            return
        if name == "files":
            if startup:                              # don't open a dialog unasked
                self.status_msg = ("no_device_support" if not device.supported()
                                   else "files_waiting", {})
                return
            if not self._open_files():
                self.source.set(self.active)
            return
        self.active = name
        self.rows, self.books = [], {}
        self._render()
        i18n.save_settings(source=name)
        if name == "usb":
            self.mode = "device"
            self.read_failed = False
            self.status_msg = ("waiting", {})
            self.set_status("waiting")
        else:
            self.mode = "app"
            folder = kindle_app.folder()
            if folder is None:
                self.status_msg = ("app_missing", {})
                self.set_status("app_missing")
            else:
                self.run_bg(self._read_app_bg, folder)

    def _reload(self):
        if self.active == "usb":
            self._refresh()
        elif self.active == "app":
            self._enter("app")
        elif self.last_files:
            self.run_bg(self._open_files_bg, *self.last_files)
        else:
            self._open_files()

    # ---------------------------------------------------------------- table
    def _sorted_rows(self) -> list[Row]:
        def key(row):
            has = row.exportable(self.books) or row.checking
            return (0 if has else 1, row.title.lower())
        return sorted(self.rows, key=key)

    def _cells(self, row: Row):
        hl, notes = row.counts(self.books)
        if row.checking:
            count, status = "…", t("st_checking")
        else:
            count = (f"{hl}" + (f" + {notes} ✎" if notes else "")) if hl or notes else "—"
            status = t(row.status) if row.status else ("" if hl or notes else t("st_none"))
        ok = row.exportable(self.books)
        mark = (CHECK if row.checked else EMPTY) if ok else ""
        tags = ("off",) if not ok and not row.checking else (("on",) if row.checked else ())
        return (mark, row.title, count, status), tags

    def _render(self, force: bool = False):
        """Refresh the list. Rows are updated in place unless the order changed."""
        if not hasattr(self, "tree"):
            return
        q = self.search.get().strip().lower()
        rows = [r for r in self._sorted_rows() if not q or q in r.title.lower()]
        ids = [id(r) for r in rows]
        if force or ids != self.shown:
            self.tree.delete(*self.tree.get_children())
            self.iids.clear()
            for row in rows:
                values, tags = self._cells(row)
                self.iids[self.tree.insert("", "end", values=values, tags=tags)] = row
            self.shown = ids
        else:
            for iid, row in self.iids.items():
                values, tags = self._cells(row)
                self.tree.item(iid, values=values, tags=tags)
        self._update_export()

    def _update_export(self):
        n = sum(1 for r in self.rows if r.checked and r.exportable(self.books))
        self.w_export.configure(text=t("export_none") if not n else
                                t("export_1") if n == 1 else t("export_n", n=n))
        self.w_export.state(["!disabled"] if n and not self.busy else ["disabled"])
        for w in (self.w_all, self.w_none):
            w.state(["!disabled"] if self.rows else ["disabled"])

    def _visible(self) -> list[Row]:
        return [self.iids[i] for i in self.tree.get_children()]

    def _click(self, event):
        if self.tree.identify_region(event.x, event.y) != "cell":
            return
        row = self.iids.get(self.tree.identify_row(event.y))
        if row and row.exportable(self.books):
            row.checked = not row.checked
            self._render()

    def _double(self, event):
        row = self.iids.get(self.tree.identify_row(event.y))
        if row and row.exportable(self.books) and not self.busy:
            self.run_bg(self._export_bg, [row])

    def _set_all(self, on: bool):
        for row in self._visible():
            if row.exportable(self.books):
                row.checked = on
        self._render()

    def _toggle_all(self):
        rows = [r for r in self._visible() if r.exportable(self.books)]
        self._set_all(any(not r.checked for r in rows))

    # ---------------------------------------------------------------- Kindle (USB)
    def _poll(self):
        """Look for the Kindle every few seconds until it shows up."""
        if self.active == "usb" and not self.rows and not self.busy and not self.read_failed:
            def check():
                if device.connected() and self.active == "usb" and not self.busy and not self.rows:
                    self.ui(self._refresh)
            threading.Thread(target=check, daemon=True).start()
        self.root.after(POLL_MS, self._poll)

    def _refresh(self):
        if self.active != "usb":
            return
        self.mode = "device"
        self.run_bg(self._read_device_bg)

    def _read_device_bg(self):
        work = self.out_dir() / ".kindle"
        self.read_failed = True
        self.set_status("reading_db")
        self.progress(0, 0)
        self.say("→ " + t("reading_db"))
        self.books = annotations.load(device.pull_database(work))
        annotated = {a for a, b in self.books.items() if b.highlights or b.notes}

        self.set_status("listing")
        self.say("→ " + t("listing"))
        on_device = device.list_books()
        rows = {}
        for d in on_device:
            named = next((a for a in device.asins_in_name(d.path) if a in annotated), None)
            rows[d.path] = Row(d.path, d.display_title, asin=named, dev=d, checking=not named)
        self.rows = list(rows.values())
        self.ui(self._render)

        def step(done, total):
            self.set_status("identifying", i=done, n=total)
            self.progress(done, total)
            self.ui(self._render)

        self.cache = device.identify(on_device, annotated, work, progress=step, log=self.say)
        for d in on_device:
            row = rows[d.path]
            row.asin, row.checking = d.asin, False
            row.title = d.display_title
        found = {d.asin for d in on_device if d.asin}
        gone = annotated - found
        if gone:                      # highlighted once, since removed from the Kindle
            self.say(f"  {t('st_not_on_kindle')}: {len(gone)} ({', '.join(sorted(gone))})")
        self.read_failed = False
        with_hl = sum(1 for r in self.rows if r.exportable(self.books))
        self.set_status("ready", n=len(on_device), h=with_hl)
        self.say("✓ " + t("ready", n=len(on_device), h=with_hl))
        self.ui(self._render)

    # ---------------------------------------------------------------- Kindle app
    def _read_app_bg(self, folder: Path):
        self.set_status("app_reading")
        self.progress(0, 0)
        self.say("→ " + t("app_reading") + f" ({folder})")
        db = kindle_app.find_database(folder)
        if db is None:
            self.set_status("app_no_db")
            self.say("✗ " + t("app_no_db"))
            return
        work = self.out_dir() / ".kindle-app"
        self.books = annotations.load(kindle_app.snapshot_database(db, work))
        annotated = {a for a, b in self.books.items() if b.highlights or b.notes}
        local = kindle_app.find_books(folder, annotated)
        rows = {}
        for asin in annotated:
            f = local.get(asin)
            rows[asin] = Row(asin, title_from_filename(f.name)[0] if f else asin, asin=asin,
                             checking=bool(f), status="" if f else "st_not_downloaded")
        self.rows = list(rows.values())
        self.ui(self._render)

        # Copy each downloaded book as .kfx and read its real title.
        for i, (asin, f) in enumerate(sorted(local.items())):
            self.set_status("titles", i=i + 1, n=len(local))
            self.progress(i, len(local))
            row = rows[asin]
            try:
                row.kfx = kindle_app.prepare(f, work / "books")
                row.title = read_title(row.kfx, fallback=row.title)
            except OSError as exc:
                self.say(f"  ✗ {f.name}: {exc}")
                row.status = "st_error"
            row.checking = False
            self.ui(self._render)
        self.set_status("app_ready", h=len(annotated), n=len(local))
        self.say("✓ " + t("app_ready", h=len(annotated), n=len(local)))

    # ---------------------------------------------------------------- Folder
    def _open_files(self) -> bool:
        if self.busy:
            return False
        folder = filedialog.askdirectory(title=t("pick_folder"))
        if not folder:
            return False
        folder = Path(folder)
        dbs = sorted((p for p in folder.rglob("ksdk_annotation*")
                      if re.fullmatch(r"ksdk_annotation_v\d+(\.db)?", p.name)),
                     key=lambda p: p.stat().st_mtime, reverse=True)
        db = dbs[0] if dbs else None
        if db is None:
            if not messagebox.askyesno(t("app_title"), t("no_db_in_folder")):
                return False
            picked = filedialog.askopenfilename(
                title=t("pick_db"), initialdir=str(folder),
                filetypes=[("ksdk_annotation_v1.db", "ksdk_annotation*"), ("*", "*")])
            if not picked:
                return False
            db = Path(picked)
        self.active = "files"
        self.source.set("files")
        self.mode = "files"
        self.last_files = (db, folder)
        self.run_bg(self._open_files_bg, db, folder)
        return True

    def _open_files_bg(self, db: Path, folder: Path):
        self.set_status("listing")
        self.progress(0, 0)
        self.books = annotations.load(db)
        annotated = {a for a, b in self.books.items() if b.highlights or b.notes}
        local = pipeline.find_local_books([folder], annotated)
        self.rows = []
        for asin in annotated:
            kfx = local.get(asin)
            title = title_from_filename(kfx.name)[0] if kfx else asin
            self.rows.append(Row(asin, title, asin=asin, kfx=kfx,
                                 status="" if kfx else "st_missing"))
        self.set_status("ready_files", h=len(local))
        self.say("✓ " + t("ready_files", h=len(local)))
        self.ui(self._render)

    # ---------------------------------------------------------------- export
    def _export(self):
        chosen = [r for r in self._sorted_rows() if r.checked and r.exportable(self.books)]
        if not chosen:
            messagebox.showinfo(t("app_title"), t("nothing_selected"))
            return
        self.run_bg(self._export_bg, chosen)

    def _export_bg(self, chosen: list[Row]):
        out = self.out_dir()
        out.mkdir(parents=True, exist_ok=True)
        i18n.save_settings(out=str(out))
        lang = i18n.get()
        clip = out / "My Clippings.txt"
        if self.mode == "device" and not clip.exists():
            src = device.pull_clippings(out / ".kindle")
            if src:
                shutil.copyfile(src, clip)
                self.say("→ " + t("log_from_clippings"))

        done, taken, last = 0, set(), None
        for i, row in enumerate(chosen):
            self.set_status("exporting", title=row.title)
            self.progress(i, len(chosen))
            self.say(f"\n{row.title}")
            row.status = "st_working"
            self.ui(self._render)
            if row.dev is not None:
                try:
                    kfx = device.pull_book(row.dev, self.cache, log=self.say)
                except device.DeviceError as exc:
                    self.say(f"  ✗ {exc}")
                    kfx = None
            else:
                kfx = row.kfx
            if not kfx:
                row.status = "st_missing"
                self.ui(self._render)
                continue
            res = pipeline.export_book(self.books[row.asin], kfx, out, clip,
                                       pipeline.FORMATS, taken, lang)
            if res.title:
                row.title = res.title
                if row.dev is not None and self.cache:
                    self.cache.set_title(row.dev, res.title)
            row.status = RESULT_STATUS.get(res.status, "st_error")
            row.checked = row.checked and res.status != "ok"
            if res.status == "ok":
                done += 1
                last = res.files[0] if res.files else None
                self.say("  " + t("log_ok", q=res.quotes, c=res.added_to_clippings))
                if res.unresolved:
                    self.say("  " + t("log_skipped", n=res.unresolved))
            elif res.status == "drm":
                self.say("  " + t("log_drm"))
            elif res.message:
                self.say(f"  {res.message}")
            self.ui(self._render)

        index = html_page.write_index(out, lang)
        self.set_status("done", ok=done, n=len(chosen))
        self.say("\n" + t("log_summary", ok=done, n=len(chosen), out=out))
        page = index if done > 1 else last
        if page:
            webbrowser.open(page.resolve().as_uri())


def main() -> int:
    if sys.platform == "win32":
        try:                                  # crisp text on scaled displays
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    root = tk.Tk()
    App(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
