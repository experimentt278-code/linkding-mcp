#!/usr/bin/env python3
"""End-to-end check of linkding-mcp over the real MCP protocol.

Starts the stub Linkding API, then connects to linkding_mcp.py as an MCP client,
lists the tools and runs the write-approval scenario. Prints one line per check.

Run: python3 tests/test_client.py
"""

import asyncio
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PORT = 9099
PASS, FAIL = [], []


def check(name, ok, detail=""):
    (PASS if ok else FAIL).append(name)
    print(("PASS  " if ok else "FAIL  ") + name + (("  — " + detail) if detail and not ok else ""))


def text(result):
    return result.content[0].text if result.content else ""


async def main():
    env = dict(os.environ)
    env.update({
        "LINKDING_URL": f"http://127.0.0.1:{PORT}",
        "LINKDING_TOKEN": "testtoken",
        "LINKDING_ALLOW_WRITES": "1",
    })
    params = StdioServerParameters(command=sys.executable,
                                   args=[str(ROOT / "linkding_mcp.py")], env=env)
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            names = sorted(t.name for t in tools.tools)
            print("tools:", ", ".join(names))
            check("six tools exposed", len(names) == 6, str(names))
            check("no delete tool", not any("delete" in n for n in names), str(names))

            r = await session.call_tool("search_bookmarks", {"query": "asyncio"})
            data = json.loads(text(r))
            check("search finds the asyncio bookmark",
                  data["count"] == 1 and "asyncio" in data["results"][0]["url"], text(r))

            r = await session.call_tool("list_tags", {})
            tags = json.loads(text(r))["tags"]
            check("tags listed with counts", any(t["name"] == "python" and t["count"] >= 1 for t in tags), text(r))

            proposal = await session.call_tool("create_bookmark", {
                "url": "https://example.com/mcp-notes", "title": "MCP notes", "tags": "ai notes"})
            p = json.loads(text(proposal))
            check("create returns an approval preview, not a write",
                  p.get("status") == "approval_required" and p.get("confirm"), text(proposal))
            check("preview carries the payload", p["preview"]["url"] == "https://example.com/mcp-notes", text(proposal))

            bad = await session.call_tool("create_bookmark", {
                "url": "https://example.com/mcp-notes", "title": "MCP notes", "tags": "ai notes",
                "dry_run": False, "confirm": "0000000000000000"})
            check("wrong token is refused", "error" in json.loads(text(bad)), text(bad))

            made = await session.call_tool("create_bookmark", {
                "url": "https://example.com/mcp-notes", "title": "MCP notes", "tags": "ai notes",
                "dry_run": False, "confirm": p["confirm"]})
            m = json.loads(text(made))
            check("correct token writes the bookmark", m.get("status") == "created", text(made))
            new_id = m.get("bookmark", {}).get("id")

            r = await session.call_tool("search_bookmarks", {"query": "mcp notes"})
            check("the new bookmark is findable", json.loads(text(r))["count"] >= 1, text(r))

            arch = await session.call_tool("archive_bookmark", {"bookmark_id": new_id})
            a = json.loads(text(arch))
            check("archive is also two-step", a.get("status") == "approval_required", text(arch))
            arch2 = await session.call_tool("archive_bookmark", {
                "bookmark_id": new_id, "dry_run": False, "confirm": a["confirm"]})
            check("archive applies with the token",
                  json.loads(text(arch2)).get("status") == "archived", text(arch2))

            r = await session.call_tool("get_bookmark", {"bookmark_id": new_id})
            check("bookmark reads back as archived",
                  json.loads(text(r)).get("archived") is True, text(r))


if __name__ == "__main__":
    stub = subprocess.Popen([sys.executable, str(HERE / "stub_linkding.py"), str(PORT)])
    time.sleep(1.0)
    try:
        asyncio.run(main())
    finally:
        stub.terminate()
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
