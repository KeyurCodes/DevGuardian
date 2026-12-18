"""Link findings to GitHub: open an issue, or comment on an existing open one with the same title."""

from __future__ import annotations

import json
import urllib.parse
import urllib.request

from ..rca import RCAReport

API = "https://api.github.com"


def _request(method: str, url: str, token: str, body: dict | None = None) -> dict | list:
    req = urllib.request.Request(
        url,
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.load(resp)


def report_incident(repo: str, token: str, report: RCAReport, labels: tuple[str, ...] = ("incident", "devguardian")) -> str:
    """Return the URL of the issue that now holds this report."""
    title = f"[DevGuardian] {report.title}"[:250]
    q = urllib.parse.quote(f'repo:{repo} is:issue is:open in:title "{report.title[:80]}"')
    existing = _request("GET", f"{API}/search/issues?q={q}", token)
    items = existing.get("items", []) if isinstance(existing, dict) else []
    if items:
        issue = items[0]
        _request("POST", f"{issue['url']}/comments", token, {"body": "Recurrence detected.\n\n" + report.to_markdown()})
        return issue["html_url"]
    issue = _request("POST", f"{API}/repos/{repo}/issues", token, {"title": title, "body": report.to_markdown(), "labels": list(labels)})
    return issue["html_url"]  # type: ignore[index]
