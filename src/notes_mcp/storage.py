"""Local storage layer for Notes (Markdown) & Todos (JSON).

Security & Best Practices:
- Path-traversal protection: note_id is strictly validated and resolved inside notes_dir.
- Zero paid dependencies: uses standard library + Pydantic (already required by MCP SDK).
- Configurable directory via `NOTES_MCP_DATA_DIR` environment variable.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

DEFAULT_DATA_DIR = Path.cwd() / "data"
SAFE_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower().strip()).strip("-")
    if not slug:
        raise ValueError("Title/ID must contain at least one alphanumeric character.")
    return slug[:64]


def validate_note_id(note_id: str) -> str:
    cleaned = note_id.strip().lower()
    if not SAFE_ID_PATTERN.match(cleaned):
        raise ValueError(
            f"Invalid note_id '{note_id}'. Use 1-64 chars of [a-z0-9_-], starting with alphanumeric."
        )
    return cleaned


class NoteSummary(BaseModel):
    id: str
    title: str
    tags: list[str] = Field(default_factory=list)
    updated_at: str


class Note(NoteSummary):
    content: str


class TodoItem(BaseModel):
    id: int
    title: str
    done: bool = False
    priority: Literal["low", "medium", "high"] = "medium"
    created_at: str


class WorkspaceSummary(BaseModel):
    total_notes: int
    available_tags: list[str]
    todos_total: int
    todos_open: int
    todos_done: int
    high_priority_open: int


class NotesStorage:
    """File-based storage for Markdown notes and JSON todos."""

    def __init__(self, data_dir: str | Path | None = None) -> None:
        env_dir = os.environ.get("NOTES_MCP_DATA_DIR")
        base = Path(data_dir or env_dir or DEFAULT_DATA_DIR).expanduser().resolve()
        self.data_dir = base
        self.notes_dir = base / "notes"
        self.todos_file = base / "todos.json"

    # ------------------------------------------------------------------
    # Notes (Markdown files with lightweight frontmatter)
    # ------------------------------------------------------------------
    def _note_path(self, note_id: str) -> Path:
        safe_id = validate_note_id(note_id)
        candidate = (self.notes_dir / f"{safe_id}.md").resolve()
        if candidate.parent != self.notes_dir:
            raise ValueError("Path traversal detected.")
        return candidate

    @staticmethod
    def _serialize_note(note: Note) -> str:
        tags_str = ", ".join(note.tags)
        return (
            f"---\n"
            f"title: {note.title}\n"
            f"tags: {tags_str}\n"
            f"updated_at: {note.updated_at}\n"
            f"---\n\n"
            f"{note.content.rstrip()}\n"
        )

    @staticmethod
    def _parse_note(note_id: str, raw: str) -> Note:
        title = note_id
        tags: list[str] = []
        updated_at = ""
        content = raw

        if raw.startswith("---\n"):
            parts = raw.split("\n---\n", 1)
            if len(parts) == 2:
                header_block, body = parts
                content = body.lstrip("\n")
                for line in header_block.splitlines()[1:]:
                    if ":" not in line:
                        continue
                    key, val = line.split(":", 1)
                    key = key.strip().lower()
                    val = val.strip()
                    if key == "title" and val:
                        title = val
                    elif key == "tags" and val:
                        tags = [t.strip() for t in val.split(",") if t.strip()]
                    elif key == "updated_at":
                        updated_at = val

        return Note(
            id=note_id,
            title=title,
            tags=tags,
            updated_at=updated_at or utc_now_iso(),
            content=content.rstrip(),
        )

    def save_note(
        self,
        title: str,
        content: str,
        note_id: str | None = None,
        tags: list[str] | None = None,
    ) -> Note:
        clean_title = title.strip()
        if not clean_title:
            raise ValueError("Note title cannot be empty.")

        resolved_id = validate_note_id(note_id) if note_id else slugify(clean_title)
        clean_tags = [t.strip().lower() for t in (tags or []) if t.strip()]
        note = Note(
            id=resolved_id,
            title=clean_title,
            tags=clean_tags,
            updated_at=utc_now_iso(),
            content=content,
        )
        path = self._note_path(resolved_id)
        self.notes_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(self._serialize_note(note), encoding="utf-8")
        return note

    def list_notes(self, tag: str | None = None) -> list[NoteSummary]:
        if not self.notes_dir.exists():
            return []
        summaries: list[NoteSummary] = []
        filter_tag = tag.strip().lower() if tag else None

        for path in sorted(self.notes_dir.glob("*.md")):
            note = self._parse_note(path.stem, path.read_text(encoding="utf-8"))
            if filter_tag and filter_tag not in note.tags:
                continue
            summaries.append(
                NoteSummary(
                    id=note.id,
                    title=note.title,
                    tags=note.tags,
                    updated_at=note.updated_at,
                )
            )
        return summaries

    def read_note(self, note_id: str) -> Note:
        path = self._note_path(note_id)
        if not path.exists():
            raise FileNotFoundError(f"Note '{note_id}' not found.")
        return self._parse_note(path.stem, path.read_text(encoding="utf-8"))

    def search_notes(self, query: str, tag: str | None = None) -> list[NoteSummary]:
        needle = query.strip().lower()
        if not needle:
            raise ValueError("Search query cannot be empty.")
        if not self.notes_dir.exists():
            return []
        filter_tag = tag.strip().lower() if tag else None

        matches: list[NoteSummary] = []
        for path in sorted(self.notes_dir.glob("*.md")):
            note = self._parse_note(path.stem, path.read_text(encoding="utf-8"))
            if filter_tag and filter_tag not in note.tags:
                continue
            haystack = f"{note.title}\n{' '.join(note.tags)}\n{note.content}".lower()
            if needle in haystack:
                matches.append(
                    NoteSummary(
                        id=note.id,
                        title=note.title,
                        tags=note.tags,
                        updated_at=note.updated_at,
                    )
                )
        return matches

    def delete_note(self, note_id: str) -> bool:
        path = self._note_path(note_id)
        if not path.exists():
            return False
        path.unlink()
        return True

    # ------------------------------------------------------------------
    # Todos (JSON file)
    # ------------------------------------------------------------------
    def _load_todos(self) -> list[TodoItem]:
        if not self.todos_file.exists():
            return []
        raw = json.loads(self.todos_file.read_text(encoding="utf-8"))
        return [TodoItem.model_validate(item) for item in raw]

    def _save_todos(self, todos: list[TodoItem]) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        payload = [t.model_dump() for t in todos]
        self.todos_file.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    def add_todo(
        self,
        title: str,
        priority: Literal["low", "medium", "high"] = "medium",
    ) -> TodoItem:
        clean_title = title.strip()
        if not clean_title:
            raise ValueError("Todo title cannot be empty.")

        todos = self._load_todos()
        next_id = max((t.id for t in todos), default=0) + 1
        item = TodoItem(
            id=next_id,
            title=clean_title,
            done=False,
            priority=priority,
            created_at=utc_now_iso(),
        )
        todos.append(item)
        self._save_todos(todos)
        return item

    def list_todos(
        self,
        status: Literal["all", "open", "done"] = "all",
        priority: Literal["all", "low", "medium", "high"] = "all",
        query: str | None = None,
    ) -> list[TodoItem]:
        todos = self._load_todos()
        if status == "open":
            todos = [t for t in todos if not t.done]
        elif status == "done":
            todos = [t for t in todos if t.done]

        if priority != "all":
            todos = [t for t in todos if t.priority == priority]

        if query and query.strip():
            needle = query.strip().lower()
            todos = [t for t in todos if needle in t.title.lower()]

        return todos

    def get_summary(self) -> WorkspaceSummary:
        notes = self.list_notes()
        tags = sorted({tag for note in notes for tag in note.tags})
        todos = self._load_todos()
        open_todos = [t for t in todos if not t.done]
        done_todos = [t for t in todos if t.done]
        high_open = [t for t in open_todos if t.priority == "high"]
        return WorkspaceSummary(
            total_notes=len(notes),
            available_tags=tags,
            todos_total=len(todos),
            todos_open=len(open_todos),
            todos_done=len(done_todos),
            high_priority_open=len(high_open),
        )

    def toggle_todo(self, todo_id: int, done: bool | None = None) -> TodoItem:
        todos = self._load_todos()
        for idx, item in enumerate(todos):
            if item.id == todo_id:
                new_done = (not item.done) if done is None else done
                updated = item.model_copy(update={"done": new_done})
                todos[idx] = updated
                self._save_todos(todos)
                return updated
        raise FileNotFoundError(f"Todo #{todo_id} not found.")

    def delete_todo(self, todo_id: int) -> bool:
        todos = self._load_todos()
        remaining = [t for t in todos if t.id != todo_id]
        if len(remaining) == len(todos):
            return False
        self._save_todos(remaining)
        return True
