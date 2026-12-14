"""notes_mcp.server — Open-source Local Notes & Task Manager MCP Server.

Demonstrates the 3 core MCP primitives using the official Python MCP SDK:
1. Tools     -> Model-controlled actions (create/read/search/delete notes & todos)
2. Resources -> Application/client-readable data URIs (notes://index, notes://note/{note_id}, notes://todos)
3. Prompts   -> Reusable prompt templates (daily_standup_summary, organize_notes)

IMPORTANT MCP Rule:
When running over `stdio` transport, stdout is strictly reserved for JSON-RPC 2.0
frames. All diagnostic logs MUST go to `sys.stderr`.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Literal

from mcp.server import MCPServer
from mcp.types import ToolAnnotations

from notes_mcp.storage import Note, NotesStorage, NoteSummary, TodoItem, WorkspaceSummary

# Always log to stderr so stdio JSON-RPC messages are never corrupted.
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    stream=sys.stderr,
)
logger = logging.getLogger("notes-mcp")


def create_server(data_dir: str | Path | None = None) -> MCPServer:
    """Create and configure the Notes & Task Manager MCPServer instance."""
    storage = NotesStorage(data_dir=data_dir)

    mcp = MCPServer(
        name="notes-mcp",
        title="Local Notes & Task Manager",
        description="Free, open-source MCP server for local Markdown notes and JSON todos.",
        version="0.1.0",
        instructions=(
            "Use the notes and todos tools to manage the user's local workspace notes "
            "and task list. Prefer read-only resources or list tools before deleting items."
        ),
    )

    # ==================================================================
    # 1. TOOLS — Notes
    # ==================================================================
    @mcp.tool(
        annotations=ToolAnnotations(
            title="Create or Update Note",
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    async def save_note(
        title: str,
        content: str,
        note_id: str | None = None,
        tags: list[str] | None = None,
    ) -> Note:
        """Create a new Markdown note or overwrite an existing note by note_id.

        Args:
            title: Human-readable note title.
            content: Markdown body of the note.
            note_id: Optional slug ID (e.g. 'meeting-notes'). Auto-generated from title if omitted.
            tags: Optional list of category tags (e.g. ['work', 'mcp']).
        """
        logger.info("Saving note '%s'", title)
        return storage.save_note(title=title, content=content, note_id=note_id, tags=tags)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="List Notes",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def list_notes(tag: str | None = None) -> list[NoteSummary]:
        """List all saved notes (metadata only: id, title, tags, updated_at).

        Use this when the user asks what notes exist or wants to browse by tag.
        Do NOT use this to read note body text (use `read_note` instead) or
        keyword search (use `search_notes` instead).
        """
        return storage.list_notes(tag=tag)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Read Note",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def read_note(note_id: str) -> Note:
        """Read the full Markdown body and metadata of ONE note by its exact note_id.

        Use this after `list_notes` or `search_notes` when you need the complete text.
        """
        return storage.read_note(note_id=note_id)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Search Notes",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def search_notes(query: str, tag: str | None = None) -> list[NoteSummary]:
        """Deterministic case-insensitive search across note titles, tags, and content.

        Use this when the user searches for a keyword or topic inside notes,
        optionally narrowed down by a specific tag.
        """
        return storage.search_notes(query=query, tag=tag)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Delete Note",
            read_only_hint=False,
            destructive_hint=True,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def delete_note(note_id: str) -> dict[str, str | bool]:
        """Permanently delete a note by its note_id."""
        deleted = storage.delete_note(note_id=note_id)
        return {"note_id": note_id, "deleted": deleted}

    # ==================================================================
    # 1b. TOOLS — Todos
    # ==================================================================
    @mcp.tool(
        annotations=ToolAnnotations(
            title="Add Todo",
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=False,
            open_world_hint=False,
        )
    )
    def add_todo(
        title: str,
        priority: Literal["low", "medium", "high"] = "medium",
    ) -> TodoItem:
        """Add a new task to the local todo list."""
        return storage.add_todo(title=title, priority=priority)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="List Todos",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def list_todos(
        status: Literal["all", "open", "done"] = "all",
        priority: Literal["all", "low", "medium", "high"] = "all",
        query: str | None = None,
    ) -> list[TodoItem]:
        """Deterministic filter for local todos by status, priority, and title keyword.

        Use this to answer exact questions like 'what high-priority open tasks exist?'
        without guessing.
        """
        return storage.list_todos(status=status, priority=priority, query=query)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Workspace Summary",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def get_summary() -> WorkspaceSummary:
        """Get an exact count snapshot of notes, tags, open/done todos, and high-priority tasks."""
        return storage.get_summary()

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Toggle Todo",
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=False,
            open_world_hint=False,
        )
    )
    def toggle_todo(todo_id: int, done: bool | None = None) -> TodoItem:
        """Mark a todo as done/undone. If `done` is omitted, flips its current state."""
        return storage.toggle_todo(todo_id=todo_id, done=done)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Delete Todo",
            read_only_hint=False,
            destructive_hint=True,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def delete_todo(todo_id: int) -> dict[str, int | bool]:
        """Delete a todo item by its numeric ID."""
        deleted = storage.delete_todo(todo_id=todo_id)
        return {"todo_id": todo_id, "deleted": deleted}

    # ==================================================================
    # 2. RESOURCES — Read-only context exposed via URIs
    # ==================================================================
    @mcp.resource(
        "notes://index",
        name="notes_index",
        title="All Notes Index",
        description="JSON index of all saved local Markdown notes.",
        mime_type="application/json",
    )
    def get_notes_index() -> str:
        notes = [n.model_dump() for n in storage.list_notes()]
        return json.dumps(notes, indent=2, ensure_ascii=False)

    @mcp.resource(
        "notes://note/{note_id}",
        name="note_detail",
        title="Single Note Markdown",
        description="Read a single note's Markdown content by note_id.",
        mime_type="text/markdown",
    )
    def get_note_resource(note_id: str) -> str:
        note = storage.read_note(note_id)
        tags = ", ".join(note.tags) if note.tags else "-"
        return f"# {note.title}\n\nTags: {tags}\nUpdated: {note.updated_at}\n\n{note.content}\n"

    @mcp.resource(
        "notes://todos",
        name="todos_list",
        title="Todo List JSON",
        description="JSON snapshot of all local todos.",
        mime_type="application/json",
    )
    def get_todos_resource() -> str:
        todos = [t.model_dump() for t in storage.list_todos()]
        return json.dumps(todos, indent=2, ensure_ascii=False)

    # ==================================================================
    # 3. PROMPTS — Reusable prompt templates for MCP clients
    # ==================================================================
    @mcp.prompt(
        name="daily_standup_summary",
        title="Daily Standup Summary",
        description="Generate a concise daily standup update from current todos and recent notes.",
    )
    def daily_standup_summary(focus_area: str = "general") -> list[dict[str, str]]:
        open_todos = storage.list_todos(status="open")
        done_todos = storage.list_todos(status="done")
        notes = storage.list_notes()

        open_lines = "\n".join(f"- [{t.priority}] #{t.id}: {t.title}" for t in open_todos) or "- (none)"
        done_lines = "\n".join(f"- #{t.id}: {t.title}" for t in done_todos) or "- (none)"
        note_lines = "\n".join(f"- {n.id}: {n.title}" for n in notes[:10]) or "- (none)"

        return [
            {
                "role": "user",
                "content": (
                    f"Create a concise daily standup summary (focus area: {focus_area}).\n\n"
                    f"Completed tasks:\n{done_lines}\n\n"
                    f"Open tasks:\n{open_lines}\n\n"
                    f"Recent notes:\n{note_lines}\n\n"
                    "Format into: 1) Done, 2) Next/Today, 3) Potential Blockers."
                ),
            }
        ]

    @mcp.prompt(
        name="organize_notes",
        title="Organize & Tag Notes",
        description="Suggest better tags and action items based on a specific note.",
    )
    def organize_notes(note_id: str) -> list[dict[str, str]]:
        note = storage.read_note(note_id)
        return [
            {
                "role": "user",
                "content": (
                    f"Review the following note (id: {note.id}, current tags: {note.tags}) "
                    "and suggest:\n"
                    "1. Cleaner tags\n"
                    "2. Actionable todo items to extract using `add_todo`\n"
                    "3. A 2-sentence summary\n\n"
                    f"Title: {note.title}\n\n{note.content}"
                ),
            }
        ]

    return mcp


# Module-level server instance so `mcp dev src/notes_mcp/server.py` works out of the box.
mcp = create_server()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the notes-mcp server.")
    parser.add_argument(
        "--transport",
        choices=["stdio", "streamable-http"],
        default="stdio",
        help="MCP transport protocol (default: stdio)",
    )
    parser.add_argument(
        "--data-dir",
        default=None,
        help="Directory for storing notes & todos (default: ./data or NOTES_MCP_DATA_DIR)",
    )
    args = parser.parse_args()

    logger.info("Starting notes-mcp server (transport=%s)", args.transport)
    server = create_server(data_dir=args.data_dir)
    server.run(transport=args.transport)


if __name__ == "__main__":
    main()
