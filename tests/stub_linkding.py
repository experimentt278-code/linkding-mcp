#!/usr/bin/env python3
"""A minimal stand-in for the Linkding REST API, used to test the MCP server.

Implements the endpoints linkding_mcp.py calls, with token auth and in-memory data.
It is not Linkding: it is a test double so the protocol and the approval flow can be
exercised without a full instance. Point LINKDING_URL at a real instance for the real thing.

Run: python3 tests/stub_linkding.py [port]
"""

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

TOKEN = "testtoken"
BOOKMARKS = [
    {"id": 1, "url": "https://docs.python.org/3/library/asyncio.html", "title": "asyncio",
     "description": "Concurrency notes", "tag_names": ["python", "reading"],
     "is_archived": False, "date_added": "2026-12-01T10:00:00Z"},
    {"id": 2, "url": "https://modelcontextprotocol.io/", "title": "MCP",
     "description": "Protocol spec", "tag_names": ["ai", "reading"],
     "is_archived": False, "date_added": "2026-12-02T10:00:00Z"},
]
NEXT_ID = [3]


class Handler(BaseHTTPRequestHandler):
    def _auth(self):
        if self.headers.get("Authorization") != f"Token {TOKEN}":
            self._send(401, {"detail": "Invalid token"})
            return False
        return True

    def _send(self, code, body):
        payload = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass

    def do_GET(self):
        if not self._auth():
            return
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path == "/api/bookmarks/":
            qs = (q.get("q", [""])[0] or "").lower()
            archived = q.get("archived", ["no"])[0] == "yes"
            rows = [b for b in BOOKMARKS if b["is_archived"] == archived]
            if qs:
                def hit(b):
                    hay = " ".join([b["url"], b["title"], b["description"],
                                    " ".join(b["tag_names"])]).lower()
                    return all(word.strip("#") in hay for word in qs.split())
                rows = [b for b in rows if hit(b)]
            limit = int(q.get("limit", ["10"])[0])
            return self._send(200, {"count": len(rows), "results": rows[:limit]})
        if u.path.startswith("/api/bookmarks/"):
            bid = int(u.path.strip("/").split("/")[-1])
            for b in BOOKMARKS:
                if b["id"] == bid:
                    return self._send(200, b)
            return self._send(404, {"detail": "Not found."})
        if u.path == "/api/tags/":
            counts = {}
            for b in BOOKMARKS:
                for t in b["tag_names"]:
                    counts[t] = counts.get(t, 0) + 1
            rows = [{"name": k, "num_bookmarks": v} for k, v in sorted(counts.items())]
            return self._send(200, {"count": len(rows), "results": rows})
        return self._send(404, {"detail": "Not found."})

    def do_POST(self):
        if not self._auth():
            return
        if urlparse(self.path).path != "/api/bookmarks/":
            return self._send(404, {"detail": "Not found."})
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length) or b"{}")
        b = {"id": NEXT_ID[0], "url": body.get("url", ""), "title": body.get("title", ""),
             "description": body.get("description", ""),
             "tag_names": body.get("tag_names", []), "is_archived": False,
             "date_added": "2026-12-23T09:00:00Z"}
        NEXT_ID[0] += 1
        BOOKMARKS.append(b)
        return self._send(201, b)

    def do_PATCH(self):
        if not self._auth():
            return
        path = urlparse(self.path).path
        if not path.startswith("/api/bookmarks/"):
            return self._send(404, {"detail": "Not found."})
        bid = int(path.strip("/").split("/")[-1])
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length) or b"{}")
        for b in BOOKMARKS:
            if b["id"] == bid:
                for k in ("title", "description", "is_archived", "tag_names"):
                    if k in body:
                        b[k] = body[k]
                return self._send(200, b)
        return self._send(404, {"detail": "Not found."})


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 9090
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
