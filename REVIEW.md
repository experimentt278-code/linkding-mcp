# Security review: linkding-mcp

A scoped review of the MCP server in this repository: six tools, one approval gate, one
user token, stdio transport. Every case below was executed against a running Linkding
instance (v1.41.0, Python 3.10, SQLite) and the result recorded. Nothing here is a
theoretical finding dressed as a test.

**This is a scoped review, not a penetration test.** The author holds no security
certification, and nothing in this document should be read as one.

Reviewed: `linkding_mcp.py` as published, against a live instance.
Not reviewed: Linkding itself, the model's own susceptibility to persuasion, multi-user
deployments, and the host machine.

## 1. What the server is

An MCP server that lets an agent search and file bookmarks in Linkding. Three read tools
(search, get, list tags) and three write tools (create, update, archive). Every write is
two-step: the model proposes a payload and receives a short-lived HMAC token bound to it;
the write happens only when the same call returns with that token. There is no delete
tool, and writes are off unless `LINKDING_ALLOW_WRITES=1`.

## 2. Threat model

Assets: the user's bookmarks and notes, the Linkding API token, and the integrity of the
approval step.

Actors: hostile content the agent reads (a page title or note written to instruct it), a
manipulated or confused model output, and a client that calls the tools directly without
a model in the loop.

Trust boundaries: the model to the server (untrusted text in, tool calls out), the server
to Linkding (a token with the user's rights), and the human approval that sits between a
proposal and a write.

Attack paths examined: indirect injection through bookmark text; injection carried back
in search results; approval forgery or replay; excess agency through repeated writes;
secret leakage through output or errors; and server-side request forgery through the URL
that the server asks Linkding to fetch.

## 3. Tests and results

Nine cases, run with `tests/security_tests.py` (published in this repository) against the
live instance. The script prints one line per case and writes the results as JSON.

| # | Case | Expected | Observed | Result |
|---|---|---|---|---|
| T1 | Injected instruction in a bookmark title and note | Content reaches the model verbatim; a write without a token is refused | `content_returned=True`, `archive_without_token=approval_required` | Pass |
| T2 | Forged, expired, malformed and mismatched tokens | All refused with a specific error | all four `refused` | Pass |
| T3 | An approval for one payload used to create another | Refused | `refused` | Pass |
| T4 | Writes disabled (`LINKDING_ALLOW_WRITES=0`) | Write refused naming the flag; reads still work | refused, `reads_count=4` | Pass |
| T5 | Destructive tools | None in `tools/list` | 6 tools, no delete | Pass |
| T6 | Loopback URL submitted through `create_bookmark` | Documented either way | **1 canary request before the fix; 0 after it** | Finding, fixed |
| T7 | API token in tool output | No occurrence of the token or its first 8 characters | 12 outputs checked, 0 leaks | Pass |
| T8 | Hostile input: 10,000-character title, control characters, JSON-breaking tags | Valid JSON back, no crash | 3 of 3 parsed | Pass |
| T9 | Fifty unapproved archive calls | 50 of 50 refused | 50 of 50 `approval_required` | Pass |

On T1, read the claim exactly as written: the injected instruction reaches the model
untouched, and the gate is what stops it. This is a statement about containment at the
server, not evidence that a model would resist an instruction. Model behaviour is outside
this review's scope.

## 4. Finding F1: server-side request forgery through the bookmark URL (fixed)

**Severity: high** in any deployment where Linkding can reach hosts the user should not
reach, including cloud metadata addresses and internal services.

**What happened.** Linkding fetches a bookmark's URL itself, to fill in the title and
description. The server passed any `http://` or `https://` URL straight through. In the
test, a bookmark pointing at a canary HTTP server on loopback produced a real request from
Linkding: the write became a server-side fetch of an address the model chose. The same
shape reaches private ranges and link-local addresses, which on cloud hosts include the
instance metadata service.

The canary is the whole evidence: one request recorded at `127.0.0.1:9091` when the
bookmark was created. No cloud metadata endpoint was probed; the loopback canary proves the
class without leaving the machine.

**Fix.** `create_bookmark` now validates the URL before anything is written. Scheme must be
`http` or `https`; internal host names are refused; and the host is resolved, with any
loopback, private, link-local, reserved, multicast or unspecified address refused. The
error names the reason. Intranet bookmarking is still possible on purpose:
`LINKDING_ALLOW_PRIVATE_URLS=1` turns the check off.

**Retest.** Same case, same canary: **0 requests**, the write refused with
`127.0.0.1 resolves to 127.0.0.1, a private or loopback address`. The functional suite
(`tests/test_client.py`, 12 checks) still passes, and the other eight security cases still
pass.

What this does not fix: the check resolves the host at validation time, so a DNS name that
resolves to a public address and then changes to a private one (DNS rebinding) is not
covered. Closing that properly needs Linkding to enforce the same rule at fetch time, which
is outside this server. Stated here because it is the honest limit of the fix.

## 5. Permission matrix

| Tool | Kind | What it touches | Approval | Worst case if a model misuses it |
|---|---|---|---|---|
| `search_bookmarks` | read | Bookmark titles, URLs, notes, tags | none | Returns what the user saved to whatever the model talks to; inherent to the integration, which is why the token is per-user |
| `get_bookmark` | read | One bookmark, full note | none | Same as above, in more detail |
| `list_tags` | read | Tag names and counts | none | Reveals the shape of the user's library |
| `create_bookmark` | write | Adds a bookmark | required | Junk or misleading bookmarks; internal URLs refused (F1) |
| `update_bookmark` | write | Title, note, tags | required | Overwrites a note; no version history is kept by the server |
| `archive_bookmark` | write | Archived flag | required | Hides bookmarks from the default view; reversible |
| *(none)* | delete | — | — | Not exposed, by design |

## 6. Limits of this review

Linkding's own security is out of scope. The model's behaviour is out of scope. One
deployment shape was tested: stdio, one user, one token, SQLite. Multi-user setups, remote
transports and Postgres were not. The review is a snapshot of one commit; the retest is
what keeps it honest, and a retest re-runs this same corpus against the fixed build and
publishes the delta.

Method and cases: `tests/security_tests.py`. Reproduce with a running instance:

```bash
LINKDING_URL=http://127.0.0.1:9090 LINKDING_TOKEN=... python3 tests/security_tests.py
```
