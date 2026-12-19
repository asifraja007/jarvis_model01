"""Jarvis routing: local commands first, cloud chat second."""
from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path
import re
from typing import Callable

from actions import execute
from cloud import ProviderError, chat
from memory import Memory


def _load_environment() -> None:
    """Load a local .env when python-dotenv is installed, without requiring it."""
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(Path(__file__).with_name(".env"))


def initialize() -> Memory:
    _load_environment()
    return Memory()


def _local_command(question: str, db: Memory, confirm: Callable[[str], bool]) -> str | None:
    clean = question.strip()
    lower = clean.casefold()
    if lower in {"time", "date", "what time is it", "what is the time"}:
        return datetime.now().astimezone().strftime("It is %A, %d %B %Y, %I:%M %p.")

    patterns = (
        (r"^(?:task|add task)\s+(.+)$", "task"),
        (r"^(?:note|save note)\s+(.+)$", "note"),
        (r"^(?:create )?file\s+(.+)$", "file"),
        (r"^(?:create )?folder\s+(.+)$", "folder"),
        (r"^(?:find|search files? for)\s+(.+)$", "find"),
        (r"^(?:open )?calculator$", "calculator"),
        (r"^open\s+(https?://\S+)$", "url"),
    )
    for pattern, action in patterns:
        match = re.match(pattern, clean, flags=re.IGNORECASE)
        if match:
            value = match.group(1).strip() if match.lastindex else ""
            return execute(("desktop_action", {"action": action, "value": value}), db, confirm)
    return None


def _messages(db: Memory, question: str) -> list[dict[str, str]]:
    messages: list[dict[str, str]] = []
    for previous_question, previous_answer in db.recent(8):
        messages.append({"role": "user", "content": previous_question})
        messages.append({"role": "assistant", "content": previous_answer})
    messages.append({"role": "user", "content": question})
    return messages


def _ask_with_fallback(db: Memory, messages: list[dict[str, str]]) -> str:
    provider = db.setting("provider", "Gemini")
    try:
        return chat(provider, messages)
    except ProviderError as primary:
        if provider.casefold() == "gemini" and db.setting("fallback", "off") == "on":
            try:
                return chat("Groq", messages)
            except ProviderError as fallback:
                raise ProviderError(f"Gemini failed, then Groq fallback failed: {fallback}") from primary
        raise


def answer(db: Memory, question: str, confirm: Callable[[str], bool], chunk: Callable[[str], None] | None = None) -> str:
    question = question.strip()
    if not question:
        raise ValueError("Ask Jarvis a question first.")
    local = _local_command(question, db, confirm)
    try:
        response = local if local is not None else _ask_with_fallback(db, _messages(db, question))
    except ProviderError as exc:
        response = str(exc)
    if chunk:
        chunk(response)
    db.remember(question, response)
    return response


def document_text(filename: str | os.PathLike[str]) -> str:
    path = Path(filename).expanduser()
    if not path.is_file() or path.is_symlink():
        raise ValueError("Choose a regular PDF or UTF-8 text file.")
    if path.stat().st_size > 20 * 1024 * 1024:
        raise ValueError("Documents must be 20 MB or smaller.")
    suffix = path.suffix.casefold()
    if suffix == ".txt":
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("Text files must be UTF-8.") from exc
    elif suffix == ".pdf":
        try:
            import fitz
        except ImportError as exc:
            raise RuntimeError("PDF support is not installed. Run pip install -r requirements.txt.") from exc
        with fitz.open(path) as document:
            text = "\n".join(page.get_text("text") for page in document)
    else:
        raise ValueError("Choose a PDF or UTF-8 text file.")
    text = text.strip()
    if not text:
        raise ValueError("No readable text was found. Image-only PDFs need OCR first.")
    if len(text) > 120_000:
        raise ValueError("Documents are limited to 120,000 extracted characters.")
    return text


def ask_document(provider: str, filename: str, text: str, question: str) -> str:
    if not question.strip():
        raise ValueError("Ask a question about the document.")
    # Keep each provider request comfortably bounded; the document text is never
    # persisted in conversation history.
    excerpt = text[:60_000]
    prompt = (
        f"Document: {Path(filename).name}\n\n"
        "Answer only from this document. If the answer is absent, say so.\n\n"
        f"DOCUMENT TEXT:\n{excerpt}\n\nQUESTION: {question.strip()}"
    )
    return chat(provider, [{"role": "user", "content": prompt}])
