"""Vault graph: backlinks and tag aggregation.

Derived from vault content: computed on demand without storing state.
"""

import os
import re
from collections import Counter
from pathlib import PurePosixPath

from brain_mcp.vault import Vault

_WIKILINK_RE = re.compile(r"\[\[([^\]#|]+)(?:[#|][^\]]*)?\]\]")
_MD_LINK_RE = re.compile(r"\[[^\]]*\]\(([^)#]+\.md)\)")
_TASK_RE = re.compile(r"^\s*-\s+\[( |x|X)\]\s+(.*)$", re.MULTILINE)


def _link_targets(content: str, source: str) -> list[str]:
    """Normalize a note's link targets to plausible relative paths."""
    targets = []
    parent = PurePosixPath(source).parent
    for raw in _WIKILINK_RE.findall(content):
        targets.append(raw.strip())
    for raw in _MD_LINK_RE.findall(content):
        targets.append(os.path.normpath(PurePosixPath(parent / raw.strip())))
    return targets


def find_backlinks(vault: Vault, target_path: str) -> list[str]:
    """Notes linking to `target_path`, including the line containing the link."""
    notes = set(vault.list_notes())
    target_resolved = _canonical(vault, target_path, notes=notes)
    if target_resolved is None:
        return []
    backlinks = []
    for rel in sorted(notes):
        if rel == target_resolved:
            continue
        note = vault.read_note(rel)
        for line in note.content.splitlines():
            for target in _link_targets(line, rel):
                resolved = _canonical(vault, target, source=rel, notes=notes)
                if resolved == target_resolved:
                    backlinks.append(f"{rel} — {line.strip()}")
    return sorted(backlinks)


def _canonical(
    vault: Vault, path: str, *, source: str | None = None, notes: set[str] | None = None
) -> str | None:
    """Resolve a link to an existing vault note (or None)."""
    path = path.strip().removesuffix(".md")
    notes = set(vault.list_notes()) if notes is None else notes
    exact = f"{path}.md"
    if exact in notes:
        return exact
    if "/" in path:
        return None
    if source is not None:
        local = str(PurePosixPath(source).parent / exact)
        if local in notes:
            return local
    matches = [rel for rel in notes if PurePosixPath(rel).stem == path]
    return matches[0] if len(matches) == 1 else None


def collect_tags(vault: Vault) -> list[tuple[str, int]]:
    """Aggregate frontmatter tags from all notes, sorted by frequency."""
    counter: Counter[str] = Counter()
    for rel in vault.list_notes():
        counter.update(vault.read_note(rel).tags)
    return sorted(counter.items(), key=lambda item: (-item[1], item[0]))


def extract_tasks(content: str) -> list[tuple[bool, str]]:
    """Extract `- [ ]` / `- [x]` tasks from content: (done, text)."""
    return [
        (status.strip().lower() == "x", text.strip()) for status, text in _TASK_RE.findall(content)
    ]
