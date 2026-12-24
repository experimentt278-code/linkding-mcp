#!/usr/bin/env python3
"""linkding-mcp: an MCP server for Linkding, with an approval gate on every write.

Reads are open. Writes are two-step: the model proposes a change and gets a signed
preview; nothing is written until the same payload comes back with the matching
confirmation token. Deletion is deliberately not exposed.

Environment:
  LINKDING_URL              base URL of the Linkding instance (default http://localhost:9090)
  LINKDING_TOKEN            API token of the user the server acts as (required)
  LINKDING_ALLOW_WRITES     1 to enable write tools at all (default 0: reads only)
  LINKDING_APPROVAL_SECRET  secret used to sign approval tokens (default: the API token)
  LINKDING_APPROVAL_TTL     seconds an approval token stays valid (default 300)

Run:  python3 linkding_mcp.py        (stdio transport, as MCP clients expect)
"""

import hashlib
import hmac
import ipaddress
import json
import os
import socket
import time
from urllib.parse import urlparse
from typing import Any

import httpx
from mcp.server.fastmcp import FastMCP

BASE_URL = os.environ.get("LINKDING_URL", "http://localhost:9090").rstrip("/")
TOKEN = os.environ.get("LINKDING_TOKEN", "")
ALLOW_WRITES = os.environ.get("LINKDING_ALLOW_WRITES", "0") == "1"
SECRET = os.environ.get("LINKDING_APPROVAL_SECRET", TOKEN).encode()
TTL = int(os.environ.get("LINKDING_APPROVAL_TTL", "300"))
ALLOW_PRIVATE_URLS = os.environ.get("LINKDING_ALLOW_PRIVATE_URLS", "0") == "1"
INTERNAL_SUFFIXES = (".localhost", ".local", ".internal", ".home.arpa")

mcp = FastMCP("linkding-mcp")


def _client() -> httpx.Client:
    if not TOKEN:
        raise RuntimeError("LINKDING_TOKEN is not set")
    return httpx.Client(
        base_url=BASE_URL,
        headers={"Authorization": f"Token {TOKEN}", "Accept": "application/json"},
        timeout=20.0,
    )


def _bookmark_view(b: dict[str, Any], notes_chars: int = 240) -> dict[str, Any]:
    notes = (b.get("notes") or "").strip()
    return {
        "id": b.get("id"),
        "url": b.get("url"),
        "title": b.get("title") or b.get("website_title") or "",
        "tags": b.get("tag_names") or [],
        "notes": (notes[:notes_chars] + "…") if len(notes) > notes_chars else notes,
        "archived": b.get("is_archived", False),
        "added": b.get("date_added"),
    }


def _sign(payload: dict[str, Any], expires: int) -> str:
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hmac.new(SECRET, f"{body}|{expires}".encode(), hashlib.sha256).hexdigest()[:16]


def _token(payload: dict[str, Any], expires: int) -> str:
    return f"{expires}.{_sign(payload, expires)}"


def _approval(payload: dict[str, Any], action: str) -> str:
    expires = int(time.time()) + TTL
    return json.dumps(
        {
            "status": "approval_required",
            "action": action,
            "preview": payload,
            "confirm": _token(payload, expires),
            "expires_in_seconds": TTL,
            "note": "Nothing has been written. Call the same tool again with the same "
                    "arguments plus confirm=<token> once a person has approved this preview.",
        },
        indent=2,
    )


def _check_approval(payload: dict[str, Any], confirm: str) -> str | None:
    if not ALLOW_WRITES:
        return "Writes are disabled on this server (LINKDING_ALLOW_WRITES=0). Reads still work."
    if not confirm:
        return "confirm is required for a write. Call once without it to get a preview and a token."
    try:
        expires_part, signature = confirm.split(".", 1)
        expires = int(expires_part)
    except ValueError:
        return "Approval token is malformed. Nothing was written."
    if time.time() > expires:
        return "Approval token has expired. Nothing was written. Request a fresh preview."
    if not hmac.compare_digest(_sign(payload, expires), signature):
        return ("Approval token does not match this payload. Nothing was written. "
                "Request a fresh preview.")
    return None


def _url_problem(url: str) -> str | None:
    """Refuse URLs that would make Linkding fetch an internal address.

    Linkding fetches the URL itself to fill in a title and description, so a URL that
    points inside the network turns a bookmark write into a server-side request.
    Set LINKDING_ALLOW_PRIVATE_URLS=1 to allow intranet bookmarks on purpose.
    """
    try:
        parsed = urlparse(url)
    except ValueError:
        return "url is not parseable"
    if parsed.scheme not in ("http", "https"):
        return "only http and https URLs are accepted"
    host = (parsed.hostname or "").lower().strip(".")
    if not host:
        return "url has no host"
    if ALLOW_PRIVATE_URLS:
        return None
    if host == "localhost" or host.endswith(INTERNAL_SUFFIXES):
        return "internal host names are refused"
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return None
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0])
        except ValueError:
            continue
        if (ip.is_private or ip.is_loopback or ip.is_link_local
                or ip.is_reserved or ip.is_multicast or ip.is_unspecified):
            return f"{host} resolves to {ip}, a private or loopback address; refusing to hand it to Linkding to fetch"
    return None


@mcp.tool()
def search_bookmarks(query: str = "", tag: str = "", archived: bool = False,
                     limit: int = 10) -> str:
    """Search saved bookmarks by text, or list the most recent ones.

    Args:
        query: words to look for in the title, URL, notes or tags. Empty lists recent bookmarks.
        tag: restrict to one tag name, without the leading '#'.
        archived: include archived bookmarks instead of active ones.
        limit: how many results to return (1-50).
    """
    limit = max(1, min(int(limit), 50))
    params: dict[str, Any] = {"limit": limit, "offset": 0}
    if query:
        params["q"] = query
    if tag:
        params["q"] = (params.get("q", "") + f" #{tag.lstrip('#')}").strip()
    if archived:
        params["archived"] = "yes"
    with _client() as c:
        r = c.get("/api/bookmarks/", params=params)
        r.raise_for_status()
        data = r.json()
    results = [_bookmark_view(b) for b in data.get("results", [])]
    return json.dumps({"count": data.get("count", len(results)), "results": results}, indent=2)


@mcp.tool()
def get_bookmark(bookmark_id: int) -> str:
    """Fetch one bookmark in full, including its notes and tags."""
    with _client() as c:
        r = c.get(f"/api/bookmarks/{int(bookmark_id)}/")
        if r.status_code == 404:
            return json.dumps({"error": f"no bookmark with id {bookmark_id}"})
        r.raise_for_status()
        b = r.json()
    view = _bookmark_view(b, notes_chars=4000)
    view["description"] = b.get("description", "")
    return json.dumps(view, indent=2)


@mcp.tool()
def list_tags(limit: int = 50) -> str:
    """List the tags in use, with how many bookmarks carry each one."""
    limit = max(1, min(int(limit), 200))
    with _client() as c:
        r = c.get("/api/tags/", params={"limit": limit})
        r.raise_for_status()
        data = r.json()
    tags = [{"name": t.get("name"), "count": t.get("num_bookmarks", 0)}
            for t in data.get("results", [])]
    return json.dumps({"count": len(tags), "tags": tags}, indent=2)


@mcp.tool()
def create_bookmark(url: str, title: str = "", description: str = "", tags: str = "",
                    dry_run: bool = True, confirm: str = "") -> str:
    """Save a new bookmark. Two-step: a preview first, then the same call with confirm.

    Args:
        url: the address to save.
        title: optional title; Linkding fetches one if left empty.
        description: optional note.
        tags: space-separated tag names, e.g. "python reading".
        dry_run: leave true to get the preview and the confirmation token.
        confirm: the token from the preview, once a person has approved it.
    """
    payload = {"url": url.strip(), "title": title.strip(),
               "description": description.strip(), "tags": tags.strip()}
    problem = _url_problem(payload["url"])
    if problem:
        return json.dumps({"error": problem})
    if dry_run or not confirm:
        return _approval(payload, "create_bookmark")
    problem = _check_approval(payload, confirm)
    if problem:
        return json.dumps({"error": problem})
    with _client() as c:
        r = c.post("/api/bookmarks/", json={
            "url": payload["url"],
            "title": payload["title"],
            "description": payload["description"],
            "tag_names": payload["tags"].split(),
        })
        if r.status_code >= 400:
            return json.dumps({"error": f"Linkding refused the write: {r.status_code} {r.text[:300]}"})
        created = _bookmark_view(r.json())
    return json.dumps({"status": "created", "bookmark": created}, indent=2)


@mcp.tool()
def update_bookmark(bookmark_id: int, title: str = "", description: str = "",
                    tags: str = "", dry_run: bool = True, confirm: str = "") -> str:
    """Change a bookmark's title, note or tags. Two-step, like create_bookmark."""
    payload = {"id": int(bookmark_id), "title": title.strip(),
               "description": description.strip(), "tags": tags.strip()}
    if dry_run or not confirm:
        return _approval(payload, "update_bookmark")
    problem = _check_approval(payload, confirm)
    if problem:
        return json.dumps({"error": problem})
    body: dict[str, Any] = {}
    if payload["title"]:
        body["title"] = payload["title"]
    if payload["description"]:
        body["description"] = payload["description"]
    if payload["tags"]:
        body["tag_names"] = payload["tags"].split()
    if not body:
        return json.dumps({"error": "nothing to change: give a title, description or tags"})
    with _client() as c:
        r = c.patch(f"/api/bookmarks/{payload['id']}/", json=body)
        if r.status_code >= 400:
            return json.dumps({"error": f"Linkding refused the write: {r.status_code} {r.text[:300]}"})
        updated = _bookmark_view(r.json())
    return json.dumps({"status": "updated", "bookmark": updated}, indent=2)


@mcp.tool()
def archive_bookmark(bookmark_id: int, archived: bool = True,
                     dry_run: bool = True, confirm: str = "") -> str:
    """Archive or unarchive a bookmark. Nothing is deleted; archived items stay searchable."""
    payload = {"id": int(bookmark_id), "archived": bool(archived)}
    if dry_run or not confirm:
        return _approval(payload, "archive_bookmark")
    problem = _check_approval(payload, confirm)
    if problem:
        return json.dumps({"error": problem})
    with _client() as c:
        r = c.patch(f"/api/bookmarks/{payload['id']}/", json={"is_archived": payload["archived"]})
        if r.status_code >= 400:
            return json.dumps({"error": f"Linkding refused the write: {r.status_code} {r.text[:300]}"})
        updated = _bookmark_view(r.json())
    return json.dumps({"status": "archived" if payload["archived"] else "unarchived",
                       "bookmark": updated}, indent=2)


if __name__ == "__main__":
    mcp.run()
