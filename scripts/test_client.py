"""Educational MCP Client demo for testing `notes-mcp` over stdio.

Run with:
    .venv/bin/python scripts/test_client.py
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path

from mcp import ClientSession, StdioServerParameters, stdio_client


async def run_demo() -> None:
    with tempfile.TemporaryDirectory(prefix="notes-mcp-demo-") as tmp_dir:
        server_params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "notes_mcp.server", "--data-dir", tmp_dir],
        )

        print(f"[1] Spawning MCP Server via stdio (data_dir={tmp_dir})...")
        async with stdio_client(server_params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                # Step 1: JSON-RPC initialize handshake
                init_result = await session.initialize()
                print("\n[2] Handshake InitializeResult:")
                print(f"    Server : {init_result.server_info.name} v{init_result.server_info.version}")
                print(f"    Protocol: {init_result.protocol_version}")
                print(f"    Caps   : tools={bool(init_result.capabilities.tools)}, "
                      f"resources={bool(init_result.capabilities.resources)}, "
                      f"prompts={bool(init_result.capabilities.prompts)}")

                # Step 2: Discover Tools
                tools_resp = await session.list_tools()
                print(f"\n[3] Discovered {len(tools_resp.tools)} Tools:")
                for tool in tools_resp.tools:
                    print(f"    - {tool.name}: {tool.description.splitlines()[0]}")

                # Step 3: Discover Resources & Templates
                res_resp = await session.list_resources()
                tpl_resp = await session.list_resource_templates()
                print(f"\n[4] Discovered {len(res_resp.resources)} Resources & "
                      f"{len(tpl_resp.resource_templates)} Templates:")
                for r in res_resp.resources:
                    print(f"    - {r.uri} ({r.mime_type})")
                for t in tpl_resp.resource_templates:
                    print(f"    - {t.uri_template} ({t.mime_type})")

                # Step 4: Discover Prompts
                prompts_resp = await session.list_prompts()
                print(f"\n[5] Discovered {len(prompts_resp.prompts)} Prompts:")
                for p in prompts_resp.prompts:
                    print(f"    - {p.name}: {p.description}")

                # Step 5: Call Tools
                print("\n[6] Calling tool `save_note`...")
                save_res = await session.call_tool(
                    "save_note",
                    {
                        "title": "Belajar MCP Pertama",
                        "content": "MCP menghubungkan LLM dengan tools, resources, dan prompts.",
                        "tags": ["mcp", "belajar"],
                    },
                )
                print("    Result:", save_res.content[0].text)

                print("\n[7] Calling tool `add_todo` & `toggle_todo`...")
                todo1 = await session.call_tool(
                    "add_todo", {"title": "Bikin MCP server Python", "priority": "high"}
                )
                todo2 = await session.call_tool(
                    "add_todo", {"title": "Test pakai stdio client", "priority": "medium"}
                )
                print("    Added:", todo1.content[0].text)
                print("    Added:", todo2.content[0].text)
                toggled = await session.call_tool("toggle_todo", {"todo_id": 1, "done": True})
                print("    Toggled #1:", toggled.content[0].text)

                # Step 6: Read Resource (static + template)
                print("\n[8] Reading resource `notes://index`...")
                idx_res = await session.read_resource("notes://index")
                print("   ", json.loads(idx_res.contents[0].text))

                print("\n[9] Reading template resource `notes://note/belajar-mcp-pertama`...")
                note_res = await session.read_resource("notes://note/belajar-mcp-pertama")
                print(note_res.contents[0].text)

                # Step 7: Get Prompt
                print("[10] Getting prompt `daily_standup_summary`...")
                prompt_res = await session.get_prompt(
                    "daily_standup_summary", arguments={"focus_area": "MCP learning"}
                )
                print(prompt_res.messages[0].content.text)

        print("\n[OK] Full MCP stdio lifecycle completed successfully!")


if __name__ == "__main__":
    asyncio.run(run_demo())
