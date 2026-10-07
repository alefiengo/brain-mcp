"""Daily notes: resumen del día compuesto desde el vault."""

import re
from datetime import date as date_type

from brain_mcp.graph import extract_tasks
from brain_mcp.vault import NoteNotFoundError, Vault, VaultError

_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
_DAILY_DIR = "daily"


def daily_note_path(date_str: str) -> str:
    """Ruta relativa de la daily note de una fecha (YYYY-MM-DD)."""
    return f"{_DAILY_DIR}/{date_str}.md"


def daily_summary(vault: Vault, date_str: str) -> str:
    """Compone el resumen de un día: daily note + tareas del día.

    Args: date_str en formato YYYY-MM-DD.
    """
    if not _DATE_RE.fullmatch(date_str):
        raise VaultError(f"fecha inválida (se espera YYYY-MM-DD): {date_str}")
    try:
        date_type.fromisoformat(date_str)
    except ValueError as exc:
        raise VaultError(f"fecha inválida (se espera YYYY-MM-DD): {date_str}") from exc

    lines = [f"# Daily {date_str}"]
    try:
        note = vault.read_note(daily_note_path(date_str))
    except NoteNotFoundError:
        note = None

    if note is not None:
        lines += ["", note.content.rstrip()]
        tasks = extract_tasks(note.content)
    else:
        tasks = []

    lines += ["", "## Tareas del día"]
    if tasks:
        for done, text in tasks:
            lines.append(f"- [{'x' if done else ' '}] {text}")
    else:
        lines.append("sin tareas registradas")

    return "\n".join(lines).strip() + "\n"
