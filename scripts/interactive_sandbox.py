"""Interactive CLI Sandbox for testing `notes-mcp` locally without Node.js.

Spawns `notes-mcp` in an isolated temporary sandbox (or custom `--data-dir`)
and lets you interactively call Tools, read Resources, and render Prompts.

Run with:
    .venv/bin/python scripts/interactive_sandbox.py
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import tempfile
from contextlib import nullcontext
from pathlib import Path

from mcp import ClientSession, StdioServerParameters, stdio_client


def _prompt_json_args(schema: dict) -> dict:
    props = schema.get("properties", {})
    required = set(schema.get("required", []))
    if not props:
        return {}

    print("\n  Parameters (press Enter to skip optional fields):")
    args: dict = {}
    for name, info in props.items():
        ptype = info.get("type", "any")
        req_tag = "required" if name in required else f"optional, default={info.get('default')!r}"
        raw = input(f"    {name} ({ptype}, {req_tag}): ").strip()
        if not raw:
            if name in required:
                raise ValueError(f"Parameter '{name}' is required.")
            continue
        if ptype == "integer":
            args[name] = int(raw)
        elif ptype == "boolean":
            args[name] = raw.lower() in {"1", "true", "yes", "y"}
        elif ptype == "array" or raw.startswith("[") or raw.startswith("{"):
            args[name] = json.loads(raw)
        else:
            args[name] = raw
    return args


async def run_sandbox(data_dir: str | None) -> None:
    dir_ctx = (
        nullcontext(data_dir)
        if data_dir
        else tempfile.TemporaryDirectory(prefix="notes-mcp-sandbox-")
    )
    with dir_ctx as resolved_dir:
        Path(resolved_dir).mkdir(parents=True, exist_ok=True)
        server_params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "notes_mcp.server", "--data-dir", str(resolved_dir)],
        )

        print(f"=== notes-mcp Interactive Sandbox (data_dir={resolved_dir}) ===")
        async with stdio_client(server_params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                init = await session.initialize()
                print(f"Connected: {init.server_info.name} v{init.server_info.version}")

                tools = (await session.list_tools()).tools
                resources = (await session.list_resources()).resources
                templates = (await session.list_resource_templates()).resource_templates
                prompts = (await session.list_prompts()).prompts

                while True:
                    print("\nMenu: [1] Call Tool  [2] Read Resource  [3] Get Prompt  [q] Quit")
                    choice = input("> ").strip().lower()
                    if choice in {"q", "quit", "exit"}:
                        break
                    try:
                        if choice == "1":
                            for idx, t in enumerate(tools, 1):
                                first_line = (t.description or "").splitlines()[0]
                                print(f"  {idx}. {t.name} — {first_line}")
                            sel = int(input("Pick tool #: ").strip()) - 1
                            tool = tools[sel]
                            args = _prompt_json_args(tool.inputSchema)
                            res = await session.call_tool(tool.name, args)
                            print("\n--- Tool Result ---")
                            for block in res.content:
                                print(getattr(block, "text", block))
                        elif choice == "2":
                            all_uris = [str(r.uri) for r in resources] + [
                                t.uri_template for t in templates
                            ]
                            for idx, uri in enumerate(all_uris, 1):
                                print(f"  {idx}. {uri}")
                            raw = input("Pick # or type full URI (e.g. notes://note/my-id): ").strip()
                            uri = all_uris[int(raw) - 1] if raw.isdigit() else raw
                            res = await session.read_resource(uri)
                            print("\n--- Resource Content ---")
                            for item in res.contents:
                                print(getattr(item, "text", item))
                        elif choice == "3":
                            for idx, p in enumerate(prompts, 1):
                                print(f"  {idx}. {p.name} — {p.description}")
                            sel = int(input("Pick prompt #: ").strip()) - 1
                            prompt = prompts[sel]
                            args: dict[str, str] = {}
                            for arg in prompt.arguments or []:
                                val = input(f"    {arg.name} (required={arg.required}): ").strip()
                                if val:
                                    args[arg.name] = val
                            res = await session.get_prompt(prompt.name, arguments=args)
                            print("\n--- Prompt Messages ---")
                            for msg in res.messages:
                                print(f"[{msg.role}]\n{msg.content.text}")
                    except (ValueError, IndexError, KeyError, json.JSONDecodeError) as exc:
                        print(f"[Input Error] {exc}")
                    except Exception as exc:
                        print(f"[MCP Error] {exc}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Interactive sandbox for notes-mcp")
    parser.add_argument(
        "--data-dir",
        default=None,
        help="Optional persistent data folder (defaults to isolated temp dir).",
    )
    args = parser.parse_args()
    asyncio.run(run_sandbox(args.data_dir))


if __name__ == "__main__":
    main()
