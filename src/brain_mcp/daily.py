"""Daily notes: daily summary composed from the vault."""

import re
from datetime import date as date_type

from brain_mcp.graph import extract_tasks
from brain_mcp.vault import NoteNotFoundError, Vault, VaultError

_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
_DAILY_DIR = "daily"


def daily_note_path(date_str: str) -> str:
    """Relative path of the daily note for a date (YYYY-MM-DD)."""
    return f"{_DAILY_DIR}/{date_str}.md"


def daily_summary(vault: Vault, date_str: str) -> str:
    """Compose a daily summary: daily note + tasks for the day.

    Args: date_str in YYYY-MM-DD format.
    """
    if not _DATE_RE.fullmatch(date_str):
        raise VaultError(f"invalid date (expected YYYY-MM-DD): {date_str}")
    try:
        date_type.fromisoformat(date_str)
    except ValueError as exc:
        raise VaultError(f"invalid date (expected YYYY-MM-DD): {date_str}") from exc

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

    lines += ["", "## Tasks for the day"]
    if tasks:
        for done, text in tasks:
            lines.append(f"- [{'x' if done else ' '}] {text}")
    else:
        lines.append("no tasks recorded")

    return "\n".join(lines).strip() + "\n"
