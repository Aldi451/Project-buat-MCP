"""Local LLM <-> MCP Client Bridge (100% Free, OpenAI-Compatible Endpoint).

Inspired by Dea Afrizal's local AI + MCP integration workflow:
Connects `notes-mcp` (over stdio) to a free local LLM server such as:
- llama.cpp (`llama-server -m qwen2.5-3b-instruct.gguf --port 8080`)
- Ollama (`ollama serve` -> http://localhost:11434/v1)

Uses only Python stdlib (`urllib.request`) + official `mcp` SDK.

Example:
    LOCAL_LLM_URL=http://localhost:11434/v1/chat/completions \\
    LOCAL_LLM_MODEL=qwen2.5:3b \\
    .venv/bin/python scripts/local_llm_client.py "Catat ide belajar MCP dan buat todo prioritas high"
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import urllib.error
import urllib.request
from typing import Any

from mcp import ClientSession, StdioServerParameters, stdio_client


def call_local_llm(
    endpoint: str,
    model: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]],
) -> dict[str, Any]:
    payload = {
        "model": model,
        "messages": messages,
        "tools": tools,
        "tool_choice": "auto",
        "temperature": 0.2,
    }
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


async def run_agent(prompt_text: str, data_dir: str) -> None:
    endpoint = os.environ.get("LOCAL_LLM_URL", "http://localhost:8080/v1/chat/completions")
    model = os.environ.get("LOCAL_LLM_MODEL", "local-model")

    server_params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "notes_mcp.server", "--data-dir", data_dir],
    )

    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            mcp_tools = (await session.list_tools()).tools

            openai_tools = [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description or "",
                        "parameters": t.inputSchema,
                    },
                }
                for t in mcp_tools
            ]

            messages: list[dict[str, Any]] = [
                {
                    "role": "system",
                    "content": (
                        "You are a helpful assistant connected to local notes & todos via MCP tools. "
                        "Always use tools instead of guessing data."
                    ),
                },
                {"role": "user", "content": prompt_text},
            ]

            for _ in range(5):
                try:
                    response = call_local_llm(endpoint, model, messages, openai_tools)
                except urllib.error.URLError as exc:
                    print(
                        f"Could not reach local LLM at {endpoint}: {exc}\n"
                        "Start llama.cpp (`llama-server`) or Ollama (`ollama serve`) first."
                    )
                    return

                choice = response["choices"][0]["message"]
                tool_calls = choice.get("tool_calls") or []
                if not tool_calls:
                    print(choice.get("content", ""))
                    return

                messages.append(choice)
                for tc in tool_calls:
                    fn_name = tc["function"]["name"]
                    fn_args = json.loads(tc["function"].get("arguments") or "{}")
                    print(f"[MCP Tool Call] {fn_name}({fn_args})")
                    result = await session.call_tool(fn_name, fn_args)
                    result_text = "\n".join(getattr(b, "text", str(b)) for b in result.content)
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc["id"],
                            "content": result_text,
                        }
                    )


def main() -> None:
    question = " ".join(sys.argv[1:]).strip() or "Tampilkan ringkasan workspace saat ini."
    with tempfile.TemporaryDirectory(prefix="notes-mcp-llm-") as tmp_dir:
        asyncio.run(run_agent(question, data_dir=tmp_dir))


if __name__ == "__main__":
    main()
