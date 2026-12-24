#!/usr/bin/env python3
"""The same twelve checks as tests/test_client.py, against a running Linkding instance.

Needs LINKDING_URL and LINKDING_TOKEN for an instance that already has at least one
bookmark matching "asyncio". No stub is started here.

Run: LINKDING_URL=http://127.0.0.1:9090 LINKDING_TOKEN=... python3 tests/test_live.py
"""

import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parent.parent
PASS, FAIL = [], []


def check(name, ok, detail=""):
    (PASS if ok else FAIL).append(name)
    print(("PASS  " if ok else "FAIL  ") + name + (("  — " + detail) if detail and not ok else ""))


def text(result):
    return result.content[0].text if result.content else ""


async def main():
    env = dict(os.environ)
    env["LINKDING_ALLOW_WRITES"] = "1"
    params = StdioServerParameters(command=sys.executable,
                                   args=[str(ROOT / "linkding_mcp.py")], env=env)
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            init = await session.initialize()
            print("server:", init.serverInfo.name, "| instance:", os.environ["LINKDING_URL"])
            tools = await session.list_tools()
            names = sorted(t.name for t in tools.tools)
            check("six tools exposed", len(names) == 6, str(names))
            check("no delete tool", not any("delete" in n for n in names), str(names))

            r = await session.call_tool("search_bookmarks", {"query": "asyncio"})
            data = json.loads(text(r))
            check("search finds the asyncio bookmark",
                  data["count"] >= 1 and any("asyncio" in b["url"] for b in data["results"]), text(r))

            r = await session.call_tool("list_tags", {})
            tags = json.loads(text(r))["tags"]
            check("tags listed with counts", isinstance(tags, list), text(r))

            url = "https://example.com/mcp-live-test"
            proposal = await session.call_tool("create_bookmark", {
                "url": url, "title": "MCP live test", "tags": "ai live-test"})
            p = json.loads(text(proposal))
            check("create returns an approval preview, not a write",
                  p.get("status") == "approval_required" and p.get("confirm"), text(proposal))
            check("preview carries the payload", p["preview"]["url"] == url, text(proposal))

            bad = await session.call_tool("create_bookmark", {
                "url": url, "title": "MCP live test", "tags": "ai live-test",
                "dry_run": False, "confirm": "9999999999.deadbeefdeadbeef"})
            check("wrong token is refused", "error" in json.loads(text(bad)), text(bad))

            made = await session.call_tool("create_bookmark", {
                "url": url, "title": "MCP live test", "tags": "ai live-test",
                "dry_run": False, "confirm": p["confirm"]})
            m = json.loads(text(made))
            check("correct token writes the bookmark", m.get("status") == "created", text(made))
            new_id = m.get("bookmark", {}).get("id")

            r = await session.call_tool("search_bookmarks", {"query": "mcp-live-test"})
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
    if not os.environ.get("LINKDING_URL") or not os.environ.get("LINKDING_TOKEN"):
        sys.exit("set LINKDING_URL and LINKDING_TOKEN")
    asyncio.run(main())
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
