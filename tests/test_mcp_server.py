"""Automated unit & end-to-end MCP protocol tests for notes-mcp."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters, stdio_client

from notes_mcp.storage import NotesStorage, validate_note_id


# ----------------------------------------------------------------------
# 1. Storage & Security Unit Tests
# ----------------------------------------------------------------------
def test_validate_note_id_rejects_traversal() -> None:
    assert validate_note_id("Meeting-Notes_01") == "meeting-notes_01"
    for bad in ["../etc/passwd", "/abs/path", "has space", "", "..", ".hidden"]:
        with pytest.raises(ValueError):
            validate_note_id(bad)


def test_notes_crud_and_search(tmp_path: Path) -> None:
    store = NotesStorage(data_dir=tmp_path)

    created = store.save_note(
        title="Arsitektur MCP",
        content="JSON-RPC 2.0 over stdio or Streamable HTTP.",
        tags=["MCP", "Protocol"],
    )
    assert created.id == "arsitektur-mcp"
    assert created.tags == ["mcp", "protocol"]

    fetched = store.read_note("arsitektur-mcp")
    assert fetched.title == "Arsitektur MCP"
    assert "JSON-RPC 2.0" in fetched.content

    assert len(store.list_notes(tag="mcp")) == 1
    assert len(store.list_notes(tag="nonexistent")) == 0
    assert len(store.search_notes("streamable")) == 1
    assert len(store.search_notes("streamable", tag="mcp")) == 1
    assert len(store.search_notes("streamable", tag="other")) == 0

    assert store.delete_note("arsitektur-mcp") is True
    assert store.delete_note("arsitektur-mcp") is False
    with pytest.raises(FileNotFoundError):
        store.read_note("arsitektur-mcp")


def test_todos_crud_and_deterministic_filters(tmp_path: Path) -> None:
    store = NotesStorage(data_dir=tmp_path)

    t1 = store.add_todo("Install MCP SDK", priority="high")
    t2 = store.add_todo("Write MCP tests", priority="medium")
    assert t1.id == 1
    assert t2.id == 2

    store.toggle_todo(1, done=True)
    assert [t.id for t in store.list_todos(status="done")] == [1]
    assert [t.id for t in store.list_todos(status="open")] == [2]
    assert [t.id for t in store.list_todos(priority="high")] == [1]
    assert [t.id for t in store.list_todos(status="open", priority="medium", query="tests")] == [2]

    summary = store.get_summary()
    assert summary.todos_total == 2
    assert summary.todos_done == 1
    assert summary.todos_open == 1
    assert summary.high_priority_open == 0

    assert store.delete_todo(2) is True
    assert len(store.list_todos()) == 1


def test_module_level_mcp_instance_has_no_cwd_side_effect(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    from notes_mcp.server import create_server

    srv = create_server()
    assert srv.name == "notes-mcp"
    assert not (tmp_path / "data").exists()


# ----------------------------------------------------------------------
# 2. End-to-End MCP Protocol Tests (Real stdio Client <-> Server)
# ----------------------------------------------------------------------
@pytest.mark.anyio
async def test_mcp_stdio_end_to_end(tmp_path: Path) -> None:
    server_params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "notes_mcp.server", "--data-dir", str(tmp_path)],
    )

    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            init = await session.initialize()
            assert init.server_info.name == "notes-mcp"

            tools = (await session.list_tools()).tools
            tool_names = {t.name for t in tools}
            assert {
                "save_note",
                "list_notes",
                "read_note",
                "search_notes",
                "delete_note",
                "add_todo",
                "list_todos",
                "toggle_todo",
                "delete_todo",
                "get_summary",
            }.issubset(tool_names)

            # Call save_note & verify via resource template
            save_res = await session.call_tool(
                "save_note",
                {
                    "title": "Demo Note",
                    "content": "Hello from pytest MCP client!",
                    "tags": ["test"],
                },
            )
            assert not save_res.is_error
            saved_payload = json.loads(save_res.content[0].text)
            assert saved_payload["id"] == "demo-note"

            # Static resource
            index_res = await session.read_resource("notes://index")
            index_items = json.loads(index_res.contents[0].text)
            assert len(index_items) == 1
            assert index_items[0]["id"] == "demo-note"

            # Template resource
            note_res = await session.read_resource("notes://note/demo-note")
            assert "Hello from pytest MCP client!" in note_res.contents[0].text

            # Todo tools + Summary + Prompt
            await session.call_tool("add_todo", {"title": "Ship v0.1.0", "priority": "high"})
            summary_res = await session.call_tool("get_summary", {})
            summary_payload = json.loads(summary_res.content[0].text)
            assert summary_payload["total_notes"] == 1
            assert summary_payload["high_priority_open"] == 1

            prompt = await session.get_prompt(
                "daily_standup_summary", arguments={"focus_area": "release"}
            )
            prompt_text = prompt.messages[0].content.text
            assert "Ship v0.1.0" in prompt_text
            assert "demo-note" in prompt_text
