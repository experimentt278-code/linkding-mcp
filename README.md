# linkding-mcp

An MCP server for [Linkding](https://github.com/sissbruecker/linkding), the self-hosted
bookmark manager: an agent can search and file bookmarks, and a person approves every
change before it lands.

Two decisions carry this repository.

**1. Every write is two calls, and the second one needs a signed approval.** The model
proposes a change and gets back the exact payload plus a short-lived token, an HMAC-SHA256
signature over that payload. Nothing is written until the same call comes back with that
token. The token is bound to the payload, so an approval for one bookmark cannot be replayed
for another, and it expires in 300 seconds, so a stale approval fails closed. Writes are off
unless `LINKDING_ALLOW_WRITES=1`.

**2. There is no delete tool.** Archiving is reversible, deletion is not, so the agent does
not get it. The six tools below are the whole surface.

**3. A URL is checked before Linkding fetches it.** Linkding fetches a bookmark's URL to
fill in its title, so a URL pointing inside the network would turn a write into a
server-side request. `create_bookmark` refuses loopback, private, link-local and internal
hosts; `LINKDING_ALLOW_PRIVATE_URLS=1` turns that off for intranet bookmarking. This came
out of the review below, as finding F1.

That is the part a technical buyer should evaluate: not that an agent can call an API, but
that someone decided what it may never do.

## What the agent can do

| Tool | Kind | What it does |
|---|---|---|
| `search_bookmarks` | read | Search by text or tag, or list recent bookmarks |
| `get_bookmark` | read | Fetch one bookmark with its full note |
| `list_tags` | read | List tags with how many bookmarks use each |
| `create_bookmark` | write, gated | Propose a new bookmark, then save it on approval |
| `update_bookmark` | write, gated | Propose a title, note or tag change |
| `archive_bookmark` | write, gated | Archive or restore; nothing is ever deleted |

## Recording

`demo.mp4` (16 seconds) is a real **MCP client session**: an MCP client connects to this
server over stdio and makes real tool calls. It is not a Claude session, and the README
will not pretend otherwise. A buyer gets the same behaviour by pasting the config below
into Claude Desktop or any other MCP client.

What the recording shows, in order: the tool list with the write tools marked; a search;
a create that returns `approval_required` with a token; the same call with a wrong token
refused; the same call with the right token creating the bookmark; the bookmark found by
search; and an archive through the same two steps.

The session runs against `tests/stub_linkding.py`, a stand-in for the Linkding REST API
that ships here so the protocol can be exercised without an instance.

## Tests

```bash
python3 tests/test_client.py    # 12 checks over the MCP protocol, against the stub
python3 test_live.py            # the same 12 checks against a real instance (needs env)
python3 demo_session.py         # the readable session in the recording
python3 render_video.py         # rebuilds demo.mp4 from the captured output
```

12 checks, all passing: tool list, no delete tool, search, tags, the preview, a refused
wrong token, a write with the right token, the new bookmark reading back, and the archive
round trip.

**Tested against a live instance.** The same twelve checks pass against Linkding
**v1.41.0** (Django 5.1.10) running on Python 3.10 with SQLite: a real API token, a real
create that Linkding itself fetched and titled, a real archive, read back through the API.
Command and result:

```bash
LINKDING_URL=http://127.0.0.1:9090 LINKDING_TOKEN=... python3 test_live.py
# 12 passed, 0 failed
```

Current Linkding is 1.47.0 and declares `requires-python >= 3.15`; that release was not
exercised here because this machine runs Python 3.10. The endpoints used are the documented
`/api/bookmarks/` and `/api/tags/` ones, but "works on 1.47" is not a claim this repository
makes until it is run there.

`tests/test_client.py` runs the same checks against `tests/stub_linkding.py`, a stand-in for
the REST API, so the suite can run anywhere without an instance.

## Security review

[REVIEW.md](REVIEW.md) is a scoped review of this server: the threat model, nine executed
test cases with their results, the one real finding (F1, server-side request forgery
through the bookmark URL), the fix, and the retest that shows the fix holds. It is a
scoped review, not a penetration test, and the author holds no security certification.

```bash
LINKDING_URL=http://127.0.0.1:9090 LINKDING_TOKEN=... python3 security_tests.py
```

## Setup

```bash
pip install "mcp<2" httpx
export LINKDING_URL="https://your-linkding.example"
export LINKDING_TOKEN="your-api-token"      # Settings -> Integrations -> API token
export LINKDING_ALLOW_WRITES=1              # omit for read-only
python3 linkding_mcp.py
```

Claude Desktop (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "linkding": {
      "command": "python3",
      "args": ["/absolute/path/linkding_mcp.py"],
      "env": {
        "LINKDING_URL": "https://your-linkding.example",
        "LINKDING_TOKEN": "your-api-token",
        "LINKDING_ALLOW_WRITES": "1"
      }
    }
  }
}
```

Any MCP client works the same way: the server speaks stdio and needs nothing else.

## Why this shape

An integration that hands an agent a token and a full API is a liability: one bad tool call
can rename a thousand records. The useful work is deciding which actions an agent may take,
which need a person, what each tool returns so the model uses it correctly, and what happens
when a call fails. That is the part clients pay for, and it is the part this repository
demonstrates.

## If you want this for your product

I build these: the tools, the permission model, the approval gate, and a session against
your real system. Email experimentt278@gmail.com or message @MoSobhy225830 on X.

MIT licensed. Not affiliated with Linkding.
