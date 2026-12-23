#!/usr/bin/env python3
"""A readable run of the MCP server, for the recording.

Connects to linkding_mcp.py as a real MCP client, against the stub Linkding API,
and prints each step with the server's actual responses. Every value printed below
comes from a response; nothing is staged.

Run: python3 tests/demo_session.py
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
PORT = 9098


def out(line=""):
    print(line, flush=True)
    time.sleep(0.35)


async def main():
    env = dict(os.environ)
    env.update({"LINKDING_URL": f"http://127.0.0.1:{PORT}", "LINKDING_TOKEN": "testtoken",
                "LINKDING_ALLOW_WRITES": "1"})
    params = StdioServerParameters(command=sys.executable,
                                   args=[str(ROOT / "linkding_mcp.py")], env=env)
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            init = await session.initialize()
            out("[1] initialize")
            out(f"    server: {init.serverInfo.name}  -  protocol {init.protocolVersion}")
            out("")

            tools = await session.list_tools()
            out("[2] tools/list")
            kinds = {"search_bookmarks": "read", "get_bookmark": "read", "list_tags": "read",
                     "create_bookmark": "write - approval required",
                     "update_bookmark": "write - approval required",
                     "archive_bookmark": "write - approval required"}
            for t in sorted(tools.tools, key=lambda x: x.name):
                out(f"    {t.name:<18} {kinds.get(t.name, '')}")
            out("    (no delete tool)")
            out("")

            r = await session.call_tool("search_bookmarks", {"query": "asyncio"})
            d = json.loads(r.content[0].text)
            out('[3] search_bookmarks q="asyncio"')
            out(f"    {d['count']} result - id={d['results'][0]['id']} - {d['results'][0]['url']}")
            out("")

            p = json.loads((await session.call_tool("create_bookmark", {
                "url": "https://example.com/mcp-notes", "title": "MCP notes",
                "tags": "ai notes"})).content[0].text)
            out("[4] create_bookmark url=https://example.com/mcp-notes   (dry run)")
            out(f"    status: {p['status']}")
            out(f"    preview: {json.dumps(p['preview'])}")
            out(f"    confirm: {p['confirm']}  (expires in {p['expires_in_seconds']}s)")
            out("")

            bad = json.loads((await session.call_tool("create_bookmark", {
                "url": "https://example.com/mcp-notes", "title": "MCP notes", "tags": "ai notes",
                "dry_run": False, "confirm": f"{int(time.time()) + 300}.deadbeefdeadbeef"})).content[0].text)
            out("[5] same call with a wrong token")
            out(f"    {bad['error'][:96]}")
            out("")

            made = json.loads((await session.call_tool("create_bookmark", {
                "url": "https://example.com/mcp-notes", "title": "MCP notes", "tags": "ai notes",
                "dry_run": False, "confirm": p["confirm"]})).content[0].text)
            out("[6] person approves: same call with the token")
            out(f"    status: {made['status']} - id={made['bookmark']['id']}")
            out("")

            found = json.loads((await session.call_tool("search_bookmarks",
                                                        {"query": "mcp notes"})).content[0].text)
            out('[7] search_bookmarks q="mcp notes"')
            out(f"    {found['count']} result - id={found['results'][0]['id']} - {found['results'][0]['title']}")
            out("")

            a = json.loads((await session.call_tool("archive_bookmark",
                                                    {"bookmark_id": made["bookmark"]["id"]})).content[0].text)
            done = json.loads((await session.call_tool("archive_bookmark", {
                "bookmark_id": made["bookmark"]["id"], "dry_run": False,
                "confirm": a["confirm"]})).content[0].text)
            out("[8] archive_bookmark id=%s   (preview, then confirm)" % made["bookmark"]["id"])
            out(f"    status: {done['status']} - archived={done['bookmark']['archived']}")
            out("")
            out("protocol session complete")


if __name__ == "__main__":
    stub = subprocess.Popen([sys.executable, str(HERE / "stub_linkding.py"), str(PORT)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1.0)
    try:
        asyncio.run(main())
    finally:
        stub.terminate()
