"""The window. All the work happens in core.py and files.py."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import online
from .core import Options, clean, find_problems, standardize
from .files import FileProblem, choose_abbreviations, detect_delimiter, detect_encoding, list_sheets, \
    load_abbreviations, load_types, read_headers, save_abbreviations, write_outputs

BG, CARD, INK, MUTED, LINE, DARK = "#f5f5f5", "#ffffff", "#262626", "#666666", "#d4d4d4", "#404040"
DELIMITERS = {"Comma  ,": ",", "Semicolon  ;": ";", "Tab": "\t", "Pipe  |": "|"}


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Header Standardizer")
        self.geometry("980x700")
        self.minsize(940, 600)
        self.configure(bg=BG)
        self.path: Path | None = None
        self.headers: list[str] = []
        self.edited: dict[int, str] = {}      # names typed by hand, by row
        self.abbreviations: dict[str, str] = {}
        self.abbr_path: Path | None = None
        self.looking = False                  # an online lookup is running
        self.types: dict[str, str] | None = None
        self.editor: tk.Entry | None = None

        self.case = tk.StringVar(value="upper")
        self.camel = tk.BooleanVar(value=False)
        self.built_in = tk.BooleanVar(value=False)
        self.copy_data = tk.BooleanVar(value=True)
        self.adf = tk.BooleanVar(value=False)
        self.sql = tk.BooleanVar(value=False)
        self.schema = tk.StringVar(value="dbo")
        self.table = tk.StringVar()
        self.delimiter = tk.StringVar()
        self.sheet = tk.StringVar()
        self.file_text = tk.StringVar(value="No file chosen")
        self.abbr_text = tk.StringVar(value="No file of your own")
        self.types_text = tk.StringVar(value="")
        self.status = tk.StringVar(value="Click Choose file to begin.")
        self._style()
        self._build()

    def _style(self):
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure(".", background=BG, foreground=INK, font=("Segoe UI", 10), bordercolor=LINE, focuscolor=DARK)
        s.configure("Card.TFrame", background=CARD)
        for kind in ("TLabel", "TCheckbutton", "TRadiobutton"):
            s.configure(f"Card.{kind}", background=CARD)
            if kind != "TLabel":
                s.map(f"Card.{kind}", background=[("active", CARD)])
        s.configure("Muted.TLabel", background=CARD, foreground=MUTED)
        s.configure("Status.TLabel", foreground=MUTED)
        s.configure("TButton", background="#e5e5e5", padding=(12, 6))
        s.map("TButton", background=[("active", "#d4d4d4")])
        s.configure("Main.TButton", background=DARK, foreground="#ffffff", font=("Segoe UI", 10, "bold"))
        s.map("Main.TButton", background=[("disabled", "#d4d4d4"), ("active", "#262626")],
              foreground=[("disabled", "#737373")])
        s.configure("Treeview", rowheight=26, background=CARD, fieldbackground=CARD)
        s.configure("Treeview.Heading", background="#e5e5e5", font=("Segoe UI", 10, "bold"))
        s.map("Treeview", background=[("selected", "#d4d4d4")], foreground=[("selected", INK)])

    def _card(self, **pack):
        frame = ttk.Frame(self, style="Card.TFrame", padding=12)
        frame.pack(fill="x", padx=14, pady=(12, 0), **pack)
        return frame

    def _build(self):
        top = self._card()
        top.columnconfigure(1, weight=1)
        ttk.Button(top, text="Choose file...", command=self.choose_file).grid(row=0, column=0, sticky="ew")
        ttk.Label(top, textvariable=self.file_text, style="Card.TLabel").grid(row=0, column=1, sticky="w", padx=10)
        self.pick_label = ttk.Label(top, style="Card.TLabel")
        self.pick = ttk.Combobox(top, state="readonly", width=22)
        self.pick.bind("<<ComboboxSelected>>", lambda _e: self.reload())
        ttk.Button(top, text="My abbreviations...", command=self.choose_abbreviations).grid(row=1, column=0, sticky="ew", pady=(8, 0))
        ttk.Label(top, textvariable=self.abbr_text, style="Muted.TLabel").grid(row=1, column=1, sticky="w", padx=10, pady=(8, 0))
        self.suggest_button = ttk.Button(top, text="Suggest online...", command=self.suggest, state="disabled")
        self.suggest_button.grid(row=1, column=2, columnspan=2, sticky="e", padx=(10, 0), pady=(8, 0))
        opts = ttk.Frame(top, style="Card.TFrame")
        opts.grid(row=2, column=0, columnspan=4, sticky="w", pady=(10, 0))
        for text, value in (("UPPER_CASE", "upper"), ("lower_case", "lower")):
            ttk.Radiobutton(opts, text=text, value=value, variable=self.case, command=self.refresh,
                            style="Card.TRadiobutton").pack(side="left", padx=(0, 10))
        ttk.Checkbutton(opts, text="Built-in abbreviations", variable=self.built_in, command=self.refresh,
                        style="Card.TCheckbutton").pack(side="left", padx=(0, 10))
        ttk.Checkbutton(opts, text="Split customerName", variable=self.camel, command=self.refresh,
                        style="Card.TCheckbutton").pack(side="left")

        # The bottom cards are packed first so the table takes whatever space is left.
        bar = ttk.Frame(self)
        bar.pack(side="bottom", fill="x", padx=14, pady=12)
        ttk.Label(bar, textvariable=self.status, style="Status.TLabel").pack(side="left")
        self.save_button = ttk.Button(bar, text="Save results...", style="Main.TButton", command=self.save, state="disabled")
        self.save_button.pack(side="right")

        out = self._card(side="bottom")
        ttk.Checkbutton(out, text="Copy of the data with the new headers", variable=self.copy_data,
                        style="Card.TCheckbutton").grid(row=0, column=0, sticky="w", padx=(0, 24))
        ttk.Checkbutton(out, text="Azure Data Factory / Fabric mapping (JSON)", variable=self.adf,
                        style="Card.TCheckbutton").grid(row=0, column=1, columnspan=4, sticky="w")
        ttk.Checkbutton(out, text="SQL Server rename script", variable=self.sql, command=self._sql_state,
                        style="Card.TCheckbutton").grid(row=1, column=0, sticky="w", pady=(8, 0))
        self.sql_widgets = []
        sql = ttk.Frame(out, style="Card.TFrame")
        sql.grid(row=1, column=1, columnspan=4, sticky="w", pady=(8, 0))
        for label, var, width in (("Schema", self.schema, 12), ("Table", self.table, 20)):
            ttk.Label(sql, text=label, style="Card.TLabel").pack(side="left", padx=(0, 6))
            box = ttk.Entry(sql, textvariable=var, width=width)
            box.pack(side="left", padx=(0, 12))
            self.sql_widgets.append(box)
        types = ttk.Button(sql, text="Data types...", command=self.choose_types)
        types.pack(side="left", padx=(0, 8))
        self.sql_widgets.append(types)
        ttk.Label(sql, textvariable=self.types_text, style="Muted.TLabel").pack(side="left")
        self._sql_state()

        mid = ttk.Frame(self, style="Card.TFrame", padding=12)
        mid.pack(fill="both", expand=True, padx=14, pady=(12, 0))
        ttk.Label(mid, text="Double-click a new name to change it.", style="Muted.TLabel").pack(anchor="w", pady=(0, 6))
        self.tree = ttk.Treeview(mid, columns=("n", "old", "new"), show="headings", selectmode="browse")
        for column, text, width, stretch in (("n", "#", 46, False), ("old", "Original header", 380, True), ("new", "New name", 380, True)):
            self.tree.heading(column, text=text, anchor="w")
            self.tree.column(column, width=width, stretch=stretch, anchor="w")
        scroll = ttk.Scrollbar(mid, orient="vertical", command=self._scroll)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<Double-1>", self._start_edit)
        self.tree.bind("<F2>", self._start_edit)
        self.tree.bind("<Return>", self._start_edit)
        self.tree.bind("<MouseWheel>", lambda _e: self._end_edit(True))
        self.bind("<Configure>", lambda e: self._end_edit(True) if e.widget is self else None)

    def _sql_state(self):
        for widget in self.sql_widgets:
            widget.configure(state="normal" if self.sql.get() else "disabled")

    # --- choosing files -------------------------------------------------------

    def choose_file(self):
        name = filedialog.askopenfilename(title="Choose a data file", filetypes=[
            ("Data files", "*.csv *.tsv *.txt *.xlsx *.xlsm"), ("All files", "*.*")])
        if name:
            self.open_file(Path(name))

    def open_file(self, path: Path):
        try:
            read_headers(path)  # check the file before giving up the current one
            sheets = list_sheets(path)
            if sheets:
                label, values, current = "Sheet", sheets, sheets[0]
            else:
                found = detect_delimiter(path, detect_encoding(path))
                label, values = "Separator", list(DELIMITERS)
                current = next(k for k, v in DELIMITERS.items() if v == found)
        except (FileProblem, OSError) as exc:
            messagebox.showerror("Could not open the file", str(exc), parent=self)
            return
        self.path = path
        self.file_text.set(path.name)
        self.pick_label.configure(text=label)
        self.pick.configure(values=values)
        self.pick.set(current)
        self.pick_label.grid(row=0, column=2, sticky="e", padx=(10, 6))
        self.pick.grid(row=0, column=3, sticky="e")
        self.reload()

    def _source_options(self):
        if self.pick_label.cget("text") == "Sheet":
            return {"sheet": self.pick.get()}
        return {"delimiter": DELIMITERS[self.pick.get()]}

    def reload(self):
        self._end_edit(False)
        self.edited.clear()
        try:
            self.headers = read_headers(self.path, **self._source_options())
        except (FileProblem, OSError) as exc:
            self.headers = []
            messagebox.showerror("Could not read the headers", str(exc), parent=self)
        self.refresh()

    def choose_abbreviations(self):
        name = filedialog.askopenfilename(title="Choose an abbreviations file", filetypes=[("CSV files", "*.csv")])
        if not name:
            return
        try:
            self.abbreviations = load_abbreviations(Path(name))
        except (FileProblem, OSError) as exc:
            messagebox.showerror("Could not read the abbreviations", str(exc), parent=self)
            return
        self.abbr_path = Path(name)
        self.abbr_text.set(f"{Path(name).name} ({len(self.abbreviations)} words)")
        self.refresh()

    # --- online suggestions ---------------------------------------------------

    def suggest(self):
        """Ask, look the words up in the background, then show the choices."""
        self._end_edit(True)
        words = online.words_to_look_up(self.headers, choose_abbreviations(self.built_in.get(), self.abbreviations), self.camel.get())
        if not words:
            messagebox.showinfo("Nothing to look up", "Every longer word already has an abbreviation.", parent=self)
            return
        try:
            online.credentials()
        except FileProblem as exc:
            messagebox.showinfo("An account is needed", str(exc), parent=self)
            return
        more = f"\n\nOnly the first {online.DAILY_LIMIT} of {len(words)} are used, the daily limit of a free account." if len(words) > online.DAILY_LIMIT else ""
        words = words[:online.DAILY_LIMIT]
        if not messagebox.askyesno("Send these words?", f"These {len(words)} words from your headers will be sent to {online.SERVICE}:\n\n"
                                   f"{', '.join(words)}{more}\n\nSend them?", parent=self, default="no"):
            return
        self.looking = True
        self.suggest_button.configure(state="disabled")
        news: queue.Queue = queue.Queue()

        def work():
            try:
                news.put(("done", online.suggest(words, lambda i, word: news.put(("step", f"Looking up {i + 1} of {len(words)}: {word}")))))
            except Exception as exc:  # never leave the window waiting; the text could hold the token
                news.put(("done", ({}, f"The lookup failed ({type(exc).__name__}).")))

        threading.Thread(target=work, daemon=True).start()
        self._watch(news)

    def _watch(self, news):
        try:
            while True:
                kind, value = news.get_nowait()
                if kind == "step":
                    self.status.set(value)
                    continue
                self.looking = False
                self.refresh()
                found, problem = value
                if problem:
                    messagebox.showwarning("Stopped early", problem, parent=self)
                if found:
                    Picker(self, found)
                elif not problem:
                    messagebox.showinfo("No suggestions", "No abbreviations were found for these words.", parent=self)
                return
        except queue.Empty:
            self.after(100, lambda: self._watch(news))

    def use_picks(self, picked: dict[str, str]):
        self.abbreviations = {**self.abbreviations, **picked}
        path = self.abbr_path
        if path is None or not messagebox.askyesno("Save them too?", f"Also add these {len(picked)} to {path.name}?", parent=self):
            name = None if path else filedialog.asksaveasfilename(
                title="Save your abbreviations (Cancel: use them only this time)", defaultextension=".csv",
                initialfile="my_abbreviations.csv", filetypes=[("CSV files", "*.csv")], confirmoverwrite=False)
            path = Path(name) if name else None
        if path:
            try:
                save_abbreviations(path, picked)
                self.abbr_path = path
                self.abbreviations = {**load_abbreviations(path), **self.abbreviations}
            except (FileProblem, OSError) as exc:
                messagebox.showerror("Could not save the abbreviations", str(exc), parent=self)
        label = self.abbr_path.name if self.abbr_path else "Not saved in a file"
        self.abbr_text.set(f"{label} ({len(self.abbreviations)} words)")
        self.refresh()

    def choose_types(self):
        name = filedialog.askopenfilename(title="Choose a data types file", filetypes=[("CSV files", "*.csv")])
        if not name:
            return
        try:
            self.types = load_types(Path(name))
        except (FileProblem, OSError) as exc:
            messagebox.showerror("Could not read the data types", str(exc), parent=self)
            return
        self.types_text.set(f"{len(self.types)} columns")

    # --- the table ------------------------------------------------------------

    def names(self) -> list[str]:
        auto = standardize(self.headers, Options(case=self.case.get(), split_camel=self.camel.get(),
                                                 abbreviations=choose_abbreviations(self.built_in.get(), self.abbreviations)))
        return [self.edited.get(i, name) for i, name in enumerate(auto)]

    def refresh(self):
        self._end_edit(True, refresh=False)
        self.tree.delete(*self.tree.get_children())
        names = self.names()
        for i, (old, new) in enumerate(zip(self.headers, names)):
            self.tree.insert("", "end", iid=str(i), values=(i + 1, old.replace("\n", " "), new))
        if self.headers:
            changed = sum(o != n for o, n in zip(self.headers, names))
            by_hand = f", {len(self.edited)} edited by hand" if self.edited else ""
            self.status.set(f"{len(names)} columns, {changed} changed{by_hand}")
        self.save_button.configure(state="normal" if self.headers else "disabled")
        self.suggest_button.configure(state="normal" if self.headers and not self.looking else "disabled")

    def _scroll(self, *args):
        self._end_edit(True)
        self.tree.yview(*args)

    def _start_edit(self, event):
        row = self.tree.identify_row(event.y) if event.type == tk.EventType.ButtonPress else self.tree.focus()
        if not row:
            return None
        self._end_edit(True)
        self.tree.see(row)
        self.update_idletasks()
        box = self.tree.bbox(row, "new")
        if not box:
            return None
        x, y, w, h = box
        self.editor = tk.Entry(self.tree, font=("Segoe UI", 10), relief="solid", borderwidth=1)
        self.editor.row = int(row)
        self.editor.insert(0, self.names()[int(row)])
        self.editor.select_range(0, "end")
        self.editor.place(x=x, y=y, width=w, height=h)
        self.editor.focus_set()
        self.editor.bind("<Return>", lambda _e: self._end_edit(True))
        self.editor.bind("<Escape>", lambda _e: self._end_edit(False))
        self.editor.bind("<FocusOut>", lambda _e: self._end_edit(True))
        return "break"

    def _end_edit(self, keep, refresh=True):
        editor, self.editor = self.editor, None
        if editor is None:
            return
        row, text = editor.row, editor.get().strip()
        editor.destroy()
        if keep and text != self.names()[row]:
            if text:
                self.edited[row] = text
            else:
                self.edited.pop(row, None)  # emptied: go back to the automatic name
            if refresh:
                self.refresh()

    # --- saving ---------------------------------------------------------------

    def save(self):
        self._end_edit(True)
        names = self.names()
        problems = find_problems(names)
        if self.sql.get() and not (self.schema.get().strip() and self.table.get().strip()):
            problems.append("Enter the schema and table for the SQL script, or untick it.")
        if problems:
            messagebox.showwarning("Fix these first", "\n".join(problems), parent=self)
            return
        folder = filedialog.askdirectory(title="Choose a folder for the results", initialdir=str(self.path.parent))
        if not folder:
            return
        options = dict(copy_data=self.copy_data.get(), adf=self.adf.get(), schema=self.schema.get().strip(),
                       table=self.table.get().strip() if self.sql.get() else None, types=self.types,
                       **self._source_options())
        self.configure(cursor="watch")
        self.update_idletasks()
        try:
            try:
                written = write_outputs(self.path, self.headers, names, Path(folder), **options)
            except FileProblem as exc:
                if "already exist" not in str(exc) or not messagebox.askyesno(
                        "Replace files?", f"{exc}\n\nReplace them?", parent=self, default="no"):
                    if "already exist" not in str(exc):
                        raise
                    return
                written = write_outputs(self.path, self.headers, names, Path(folder), overwrite=True, **options)
        except (FileProblem, OSError) as exc:
            messagebox.showerror("Could not save", str(exc), parent=self)
            return
        finally:
            self.configure(cursor="")
        self.status.set(f"Saved {len(written)} files in {written[0].parent}")
        messagebox.showinfo("Saved", "Saved in " + str(written[0].parent) + ":\n\n" + "\n".join(p.name for p in written), parent=self)


class Picker(tk.Toplevel):
    """One line per word, with the suggestions in a list. Blank leaves the word as it is."""

    def __init__(self, app: App, found: dict[str, list[str]]):
        super().__init__(app, bg=CARD)
        self.app = app
        self.title("Pick abbreviations")
        self.geometry("460x480")
        self.transient(app)
        ttk.Label(self, text="Pick one or type your own. Blank words stay as they are.", style="Muted.TLabel").pack(anchor="w", padx=14, pady=(12, 6))
        bar = ttk.Frame(self, style="Card.TFrame")
        bar.pack(side="bottom", fill="x", padx=14, pady=12)
        ttk.Button(bar, text="Use these", style="Main.TButton", command=self.use).pack(side="right")
        ttk.Button(bar, text="Cancel", command=self.destroy).pack(side="right", padx=(0, 8))
        canvas = tk.Canvas(self, bg=CARD, highlightthickness=0)
        scroll = ttk.Scrollbar(self, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        canvas.pack(fill="both", expand=True, padx=(14, 0))
        rows = ttk.Frame(canvas, style="Card.TFrame")
        canvas.create_window(0, 0, window=rows, anchor="nw")
        rows.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        self.boxes = {}
        for i, (word, choices) in enumerate(found.items()):
            ttk.Label(rows, text=word, style="Card.TLabel", width=28).grid(row=i, column=0, sticky="w", pady=3)
            box = ttk.Combobox(rows, values=["", *choices], width=16)
            box.grid(row=i, column=1, pady=3)
            box.bind("<MouseWheel>", lambda _e: "break")  # scrolling must not change a choice
            self.boxes[word] = box
        self.grab_set()

    def use(self):
        picked = {word: clean(box.get()) for word, box in self.boxes.items() if clean(box.get())}
        self.destroy()
        if picked:
            self.app.use_picks(picked)


def run() -> int:
    App().mainloop()
    return 0
