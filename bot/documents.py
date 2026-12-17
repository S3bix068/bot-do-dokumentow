"""Wczytywanie dokumentów i dzielenie ich na fragmenty."""
import shutil
from dataclasses import dataclass
from pathlib import Path

SUPPORTED = {".txt", ".md", ".pdf"}


@dataclass
class Chunk:
    source: str
    text: str


def read_file(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        from pypdf import PdfReader

        return "\n\n".join(page.extract_text() or "" for page in PdfReader(path).pages)
    return path.read_text(encoding="utf-8-sig")


def split_text(text: str, size: int) -> list[str]:
    """Łączy kolejne akapity w fragmenty nie dłuższe niż `size` znaków."""
    chunks: list[str] = []
    current = ""
    for paragraph in text.split("\n\n"):
        paragraph = paragraph.strip()
        # Zbyt długi akapit tniemy na granicy słowa.
        while len(paragraph) > size:
            cut = paragraph.rfind(" ", 0, size)
            cut = cut if cut > 0 else size
            if current:
                chunks.append(current)
                current = ""
            chunks.append(paragraph[:cut].strip())
            paragraph = paragraph[cut:].strip()
        if not paragraph:
            continue
        if current and len(current) + len(paragraph) + 2 > size:
            chunks.append(current)
            current = ""
        current = f"{current}\n\n{paragraph}" if current else paragraph
    if current:
        chunks.append(current)
    return chunks


def add_documents(paths: list[Path], folder: Path) -> tuple[list[str], list[str]]:
    """Kopiuje pliki do folderu dokumentów. Zwraca (dodane, pominięte z powodem)."""
    added: list[str] = []
    skipped: list[str] = []
    folder.mkdir(exist_ok=True)
    for path in paths:
        if path.suffix.lower() not in SUPPORTED:
            skipped.append(f"{path.name}: nieobsługiwany format")
            continue
        try:
            text = read_file(path)
        except Exception:
            skipped.append(f"{path.name}: nie da się odczytać (tekst musi być w UTF-8)")
            continue
        if not text.strip():
            skipped.append(f"{path.name}: brak tekstu (np. skan bez OCR)")
            continue
        target = folder / path.name
        if target.resolve() != path.resolve():
            shutil.copy2(path, target)
        added.append(path.name)
    return added, skipped


def load_chunks(folder: Path, size: int) -> list[Chunk]:
    return [
        Chunk(path.name, piece)
        for path in sorted(folder.iterdir())
        if path.suffix.lower() in SUPPORTED
        for piece in split_text(read_file(path), size)
    ]
