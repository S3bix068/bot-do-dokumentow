# Bot do dokumentów

Okienkowa aplikacja (Tkinter): czat z lokalnym modelem AI (Ollama), który odpowiada wyłącznie na pytania o dokumenty z folderu `docs/`.

## Jak działa

1. Dokumenty (`.txt`, `.md`, `.pdf`) są dzielone na fragmenty i zamieniane na wektory (model `bge-m3`).
2. Dla każdego pytania bot szuka najbardziej podobnych fragmentów.
3. Jeśli żaden nie jest wystarczająco podobny, odmawia bez pytania modelu.
4. W przeciwnym razie model `qwen2.5:14b` odpowiada na podstawie znalezionych fragmentów.

Po pierwszej instalacji wystarczy dwuklik w `uruchom.bat`.

## Wymagania

- Python 3.10 lub nowszy
- [Ollama](https://ollama.com)
- Karta graficzna z około 12 GB pamięci dla `qwen2.5:14b` (na słabszym sprzęcie użyj mniejszego modelu)

## Uruchomienie (Windows, PowerShell)

```powershell
ollama pull qwen2.5:14b
ollama pull bge-m3
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python app.py
```

Inny model: `$env:BOT_CHAT_MODEL = "qwen2.5:7b"` przed uruchomieniem.

## Własne dokumenty

Kliknij „+ Dodaj dokumenty” i zaznacz jeden lub więcej plików (`.txt`, `.md`, `.pdf`). Zostaną skopiowane do `docs/`. Aby usunąć dokument, kliknij „Folder”, skasuj plik i kliknij „Odśwież”. Uwaga: pliki z `docs/` trafią do repozytorium, więc nie dodawaj tam prywatnych danych. Dołączony regulamin jest zmyślonym przykładem.

## Przykładowe pytania

- „Ile książek mogę wypożyczyć?” (odpowiedź z regulaminu)
- „Jak ugotować ryż?” (powinna być odmowa)

## Strojenie

Próg `MIN_SCORE` w `bot/config.py` decyduje, kiedy bot odmawia. Jeśli odrzuca dobre pytania, obniż go. Jeśli przepuszcza pytania nie na temat, podnieś.

## Znane ograniczenia

`qwen2.5` potrafi odpowiedzieć po chińsku, gdy nie znajduje odpowiedzi. Kod wykrywa takie znaki i zamienia odpowiedź na odmowę, dlatego odpowiedź pojawia się w całości, a nie po słowie.
