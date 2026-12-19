"""Safe local actions used by the conversational router and desktop UI."""
from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
from urllib.parse import urlparse
import webbrowser


def _clean_name(value: object) -> str:
    name = str(value).strip()
    if not name or len(name) > 120:
        raise ValueError("Use a file or folder name between 1 and 120 characters.")
    candidate = Path(name)
    if candidate.is_absolute() or len(candidate.parts) != 1 or name in {".", ".."}:
        raise ValueError("Use a simple name; paths outside Jarvis files are not allowed.")
    if any(part in {"", ".", ".."} for part in candidate.parts) or "\x00" in name:
        raise ValueError("That name is not allowed.")
    return name


def _files_root(db) -> Path:
    root = (Path(db.home) / "files").resolve()
    root.mkdir(mode=0o700, exist_ok=True)
    return root


def _create_file(db, value: object) -> str:
    path = _files_root(db) / _clean_name(value)
    try:
        with path.open("x", encoding="utf-8"):
            pass
    except FileExistsError:
        raise ValueError("A file or folder with that name already exists.") from None
    db.event(f"Created file: {path.name}")
    return f"Created {path.name} in Jarvis files."


def _create_folder(db, value: object) -> str:
    path = _files_root(db) / _clean_name(value)
    try:
        path.mkdir(mode=0o700)
    except FileExistsError:
        raise ValueError("A file or folder with that name already exists.") from None
    db.event(f"Created folder: {path.name}")
    return f"Created folder {path.name}."


def _find(db, value: object) -> str:
    term = str(value).strip().casefold()
    if not term:
        raise ValueError("Tell me what to find.")
    root = _files_root(db)
    matches: list[str] = []
    for path in root.rglob("*"):
        if path.is_symlink():
            continue
        if term in path.name.casefold():
            matches.append(str(path.relative_to(root)))
        if len(matches) >= 100:
            break
    return "\n".join(matches) if matches else "No matching Jarvis files found."


def _open_calculator(db, confirm) -> str:
    choices = {
        "Windows": [["calc.exe"]],
        "Darwin": [["open", "-a", "Calculator"]],
        "Linux": [["gnome-calculator"], ["kcalc"], ["xcalc"]],
    }.get(platform.system(), [])
    command = next((item for item in choices if shutil.which(item[0]) or item[0] == "open"), None)
    if not command:
        raise RuntimeError("No supported calculator application was found.")
    if not confirm("Open the local calculator application?"):
        return "Cancelled."
    subprocess.Popen(command, start_new_session=os.name == "posix")
    db.event("Opened calculator")
    return "Opened calculator."


def _open_url(db, value: object, confirm) -> str:
    url = str(value).strip()
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("Use a complete http:// or https:// address.")
    if not confirm(f"Open {url} in your browser?"):
        return "Cancelled."
    if not webbrowser.open(url, new=2):
        raise RuntimeError("Could not open the browser.")
    db.event(f"Opened URL: {url}")
    return f"Opened {url}."


def execute(call, db, confirm):
    """Execute a limited local action after any required user confirmation."""
    if not isinstance(call, tuple) or len(call) != 2 or call[0] != "desktop_action" or not isinstance(call[1], dict):
        raise ValueError("Unsupported local action.")
    action = str(call[1].get("action", "")).strip().lower()
    value = call[1].get("value", "")
    if action == "file":
        return _create_file(db, value)
    if action == "folder":
        return _create_folder(db, value)
    if action == "find":
        return _find(db, value)
    if action == "task":
        title = str(value).strip()
        if not title:
            raise ValueError("Tell me what task to save.")
        db.run("INSERT INTO tasks(title) VALUES(?)", (title,))
        db.event(f"Added task: {title[:80]}")
        return f"Added task: {title}"
    if action == "note":
        note = str(value).strip()
        if not note:
            raise ValueError("Tell me what note to save.")
        db.run("INSERT INTO notes(body) VALUES(?)", (note,))
        db.event("Saved note")
        return "Saved note."
    if action == "calculator":
        return _open_calculator(db, confirm)
    if action == "url":
        return _open_url(db, value, confirm)
    raise ValueError("That local action is not supported.")
