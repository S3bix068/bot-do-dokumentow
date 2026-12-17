"""Okno czatu z botem. Uruchomienie: python app.py"""
import ctypes
import os
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from bot import config
from bot.documents import add_documents
from bot.rag import Index, answer, find_context

BG = "#0f172a"
PANEL = "#1e293b"
TEXT = "#e2e8f0"
MUTED = "#94a3b8"
ACCENT = "#6366f1"
ACCENT_HOVER = "#818cf8"
FONT = ("Segoe UI", 11)
SMALL = ("Segoe UI", 9)
PLACEHOLDER = "Zadaj pytanie o dokumenty..."


def flat_button(parent, text: str, command, bg: str, hover: str) -> tk.Button:
    button = tk.Button(
        parent, text=text, command=command, bg=bg, fg=TEXT, activebackground=hover,
        activeforeground="white", disabledforeground=MUTED, relief="flat", bd=0,
        font=("Segoe UI", 10), padx=14, pady=6, cursor="hand2",
    )
    button.bind("<Enter>", lambda e: button["state"] == "normal" and button.config(bg=hover))
    button.bind("<Leave>", lambda e: button.config(bg=bg))
    return button


class Chat(tk.Frame):
    """Przewijana lista dymków narysowanych na płótnie."""

    def __init__(self, parent) -> None:
        super().__init__(parent, bg=BG)
        self.messages: list[tuple[str, str, str]] = []  # (rodzaj, tekst, podpis)
        self.canvas = tk.Canvas(self, bg=BG, highlightthickness=0)
        scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.config(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda e: self.redraw())
        self.canvas.bind_all("<MouseWheel>", self.scroll)

    def scroll(self, event) -> None:
        if self.canvas.yview() != (0.0, 1.0):
            self.canvas.yview_scroll(-event.delta // 120, "units")

    def add(self, kind: str, text: str, caption: str = "") -> None:
        self.messages.append((kind, text, caption))
        self.redraw()

    def add_files(self) -> None:
        chosen = filedialog.askopenfilenames(
            parent=self.root,
            title="Wybierz dokumenty (możesz zaznaczyć kilka)",
            filetypes=[("Dokumenty", "*.txt *.md *.pdf")],
        )
        if not chosen:
            return
        paths = [Path(p) for p in chosen]
        existing = [
            p.name for p in paths
            if (config.DOCS_DIR / p.name).exists() and (config.DOCS_DIR / p.name).resolve() != p.resolve()
        ]
        if existing and not messagebox.askyesno(
            "Zastąpić pliki?", "Te pliki już są w bocie:\n" + "\n".join(existing) + "\n\nZastąpić je?"
        ):
            return
        added, skipped = add_documents(paths, config.DOCS_DIR)
        if skipped:
            self.chat.add("note", "Pominięto:\n" + "\n".join(skipped))
        if added:
            self.chat.add("note", "Dodano: " + ", ".join(added))
            self.load_index()

    def open_folder(self) -> None:
        config.DOCS_DIR.mkdir(exist_ok=True)
        os.startfile(config.DOCS_DIR)

    def clear(self) -> None:
        self.messages.clear()
        self.redraw()

    def redraw(self) -> None:
        canvas = self.canvas
        canvas.delete("all")
        width = max(canvas.winfo_width(), 300)
        y = 16
        for number, message in enumerate(self.messages):
            y = self.draw(number, message, width, y) + 12
        canvas.config(scrollregion=(0, 0, width, max(y, canvas.winfo_height())))
        canvas.yview_moveto(1.0)

    def draw(self, number: int, message: tuple[str, str, str], width: int, y: int) -> int:
        kind, text, caption = message
        canvas = self.canvas
        if kind == "note":
            item = canvas.create_text(
                width // 2, y, text=text, fill=MUTED, font=SMALL,
                width=width - 60, anchor="n", justify="center",
            )
            return canvas.bbox(item)[3]

        tag = f"message{number}"
        pad = 14
        item = canvas.create_text(
            0, y + pad, text=text, fill="white" if kind == "user" else TEXT,
            font=FONT, width=int(width * 0.7), anchor="nw", tags=tag,
        )
        left, top, right, bottom = canvas.bbox(item)
        x = width - (right - left) - pad - 16 if kind == "user" else 16 + pad
        canvas.move(item, x - left, 0)
        x1, y1, x2, y2 = x - pad, top - pad + 4, x + (right - left) + pad, bottom + pad - 4
        self.rounded(x1, y1, x2, y2, ACCENT if kind == "user" else PANEL, tag)
        canvas.tag_raise(item)
        # Prawy przycisk myszy kopiuje treść dymka.
        canvas.tag_bind(tag, "<Button-3>", lambda e, value=text: self.copy(value))
        if caption:
            label = canvas.create_text(x1 + 4, y2 + 4, text=caption, fill=MUTED, font=SMALL, anchor="nw")
            return canvas.bbox(label)[3]
        return y2

    def rounded(self, x1, y1, x2, y2, color: str, tag: str, r: int = 14) -> None:
        points = [
            x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
            x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
        ]
        self.canvas.create_polygon(points, smooth=True, fill=color, tags=tag)

    def copy(self, text: str) -> None:
        self.clipboard_clear()
        self.clipboard_append(text)


class App:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.index: Index | None = None
        self.history: list[dict] = []
        self.busy = False
        # Model działa w osobnym wątku, a wyniki wracają tą kolejką,
        # bo okno wolno zmieniać tylko z wątku głównego.
        self.results: queue.Queue = queue.Queue()

        scale = root.winfo_fpixels("1i") / 96
        root.title("Bot do dokumentów")
        root.geometry(f"{int(920 * scale)}x{int(640 * scale)}")
        root.minsize(int(720 * scale), int(440 * scale))
        root.config(bg=BG)

        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure(
            "Vertical.TScrollbar", background=PANEL, troughcolor=BG, bordercolor=BG,
            arrowcolor=MUTED, lightcolor=PANEL, darkcolor=PANEL,
        )

        style.map("Vertical.TScrollbar", background=[("disabled", BG)], arrowcolor=[("disabled", BG)])

        sidebar = tk.Frame(root, bg=PANEL, width=int(230 * scale), padx=14, pady=16)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)
        tk.Label(sidebar, text="📄 Bot do dokumentów", bg=PANEL, fg=TEXT,
                 font=("Segoe UI Semibold", 12)).pack(anchor="w")
        self.status = tk.Label(sidebar, bg=PANEL, fg=MUTED, font=SMALL, anchor="w", justify="left",
                               wraplength=int(200 * scale))
        self.status.pack(fill="x", pady=(2, 18))

        self.add_button = flat_button(sidebar, "+ Dodaj dokumenty", self.add_files, ACCENT, ACCENT_HOVER)
        self.add_button.pack(fill="x")

        # Dolne przyciski pakujemy przed listą, żeby długa lista ich nie wypchnęła.
        self.clear_button = flat_button(sidebar, "Wyczyść rozmowę", self.clear, BG, "#334155")
        self.clear_button.pack(side="bottom", fill="x")
        actions = tk.Frame(sidebar, bg=PANEL)
        actions.pack(side="bottom", fill="x", pady=8)
        actions.columnconfigure((0, 1), weight=1, uniform="half")
        self.folder_button = flat_button(actions, "Folder", self.open_folder, BG, "#334155")
        self.folder_button.grid(row=0, column=0, sticky="ew", padx=(0, 4))
        self.reload_button = flat_button(actions, "Odśwież", self.load_index, BG, "#334155")
        self.reload_button.grid(row=0, column=1, sticky="ew", padx=(4, 0))

        tk.Label(sidebar, text="WCZYTANE PLIKI", bg=PANEL, fg=MUTED,
                 font=("Segoe UI Semibold", 8)).pack(anchor="w", pady=(20, 6))
        self.files = tk.Listbox(
            sidebar, bg=PANEL, fg=TEXT, font=("Segoe UI", 10), relief="flat", bd=0,
            highlightthickness=0, activestyle="none", selectbackground=PANEL,
            selectforeground=TEXT,
        )
        self.files.pack(fill="both", expand=True)

        bottom = tk.Frame(root, bg=BG, padx=16, pady=14)
        bottom.pack(side="bottom", fill="x")
        self.send_button = flat_button(bottom, "Wyślij ➤", self.send, ACCENT, ACCENT_HOVER)
        self.send_button.pack(side="right", fill="y", padx=(10, 0))
        box = tk.Frame(bottom, bg=PANEL, padx=12, pady=9)
        box.pack(side="left", fill="x", expand=True)
        self.entry = tk.Entry(box, bg=PANEL, fg=TEXT, insertbackground=TEXT, relief="flat", font=FONT)
        self.entry.pack(fill="x")
        self.entry.bind("<Return>", lambda event: self.send())
        self.entry.bind("<FocusIn>", lambda event: self.hide_placeholder())
        self.entry.bind("<FocusOut>", lambda event: self.show_placeholder())
        self.entry.bind("<Key>", lambda event: self.hide_placeholder())
        self.placeholder = False
        self.show_placeholder()

        self.chat = Chat(root)
        self.chat.pack(fill="both", expand=True)

        self.load_index()
        self.poll()

    def show_placeholder(self) -> None:
        if not self.entry.get():
            self.placeholder = True
            self.entry.insert(0, PLACEHOLDER)
            self.entry.config(fg=MUTED)

    def hide_placeholder(self) -> None:
        if self.placeholder:
            self.placeholder = False
            self.entry.delete(0, "end")
            self.entry.config(fg=TEXT)

    def set_busy(self, busy: bool, status: str) -> None:
        self.busy = busy
        self.status.config(text=status)
        state = "disabled" if busy else "normal"
        buttons = (self.send_button, self.add_button, self.reload_button, self.clear_button)
        for button in buttons:
            button.config(state=state)

    def run_in_background(self, kind: str, task) -> None:
        def worker() -> None:
            try:
                self.results.put((kind, task()))
            except Exception as error:
                self.results.put(("error", error))

        threading.Thread(target=worker, daemon=True).start()

    def load_index(self) -> None:
        self.set_busy(True, "Indeksuję dokumenty...")
        self.run_in_background("index", Index)

    def add_files(self) -> None:
        chosen = filedialog.askopenfilenames(
            parent=self.root,
            title="Wybierz dokumenty (możesz zaznaczyć kilka)",
            filetypes=[("Dokumenty", "*.txt *.md *.pdf")],
        )
        if not chosen:
            return
        paths = [Path(p) for p in chosen]
        existing = [
            p.name for p in paths
            if (config.DOCS_DIR / p.name).exists() and (config.DOCS_DIR / p.name).resolve() != p.resolve()
        ]
        if existing and not messagebox.askyesno(
            "Zastąpić pliki?", "Te pliki już są w bocie:\n" + "\n".join(existing) + "\n\nZastąpić je?"
        ):
            return
        added, skipped = add_documents(paths, config.DOCS_DIR)
        if skipped:
            self.chat.add("note", "Pominięto:\n" + "\n".join(skipped))
        if added:
            self.chat.add("note", "Dodano: " + ", ".join(added))
            self.load_index()

    def open_folder(self) -> None:
        config.DOCS_DIR.mkdir(exist_ok=True)
        os.startfile(config.DOCS_DIR)

    def clear(self) -> None:
        self.history.clear()
        self.chat.clear()

    def send(self) -> None:
        question = "" if self.placeholder else self.entry.get().strip()
        if not question or self.busy or self.index is None:
            return
        self.entry.delete(0, "end")
        self.chat.add("user", question)
        previous = next((m["content"] for m in reversed(self.history) if m["role"] == "user"), None)
        index, history = self.index, list(self.history)

        def task():
            hits = find_context(index, question, previous)
            return question, "".join(answer(question, hits, history)), hits

        self.set_busy(True, "Bot pisze odpowiedź...")
        self.run_in_background("reply", task)

    def poll(self) -> None:
        while not self.results.empty():
            kind, value = self.results.get()
            if kind == "index":
                self.index = value
                names = sorted({c.source for c in value.chunks})
                self.set_busy(False, f"Model: {config.CHAT_MODEL}")
                self.files.delete(0, "end")
                self.files.insert("end", *names)
            elif kind == "reply":
                question, reply, hits = value
                sources = ", ".join(sorted({chunk.source for chunk, _ in hits}))
                if reply == config.REFUSAL:
                    sources = ""
                self.chat.add("bot", reply.strip(), f"Źródła: {sources}" if sources else "")
                self.history.append({"role": "user", "content": question})
                self.history.append({"role": "assistant", "content": reply})
                self.set_busy(False, f"Model: {config.CHAT_MODEL}")
            else:
                self.set_busy(False, "Błąd")
                self.chat.add(
                    "note",
                    f"Błąd: {value}\nSprawdź, czy Ollama działa i czy modele są pobrane, "
                    "a potem kliknij „Odśwież”.",
                )
        self.root.after(100, self.poll)


if __name__ == "__main__":
    if sys.platform == "win32":
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # ostry tekst przy skalowaniu ekranu
    root = tk.Tk()
    App(root)
    root.mainloop()
