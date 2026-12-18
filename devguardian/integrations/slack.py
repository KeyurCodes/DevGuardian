"""Post incident summaries to Slack via an incoming webhook."""

from __future__ import annotations

import json
import urllib.request

from ..rca import RCAReport

_EMOJI = {"low": ":large_blue_circle:", "medium": ":large_yellow_circle:", "high": ":red_circle:", "critical": ":rotating_light:"}


def build_payload(report: RCAReport, issue_url: str | None = None) -> dict:
    actions = "\n".join(f"{i}. {a}" for i, a in enumerate(report.recommended_actions[:5], 1))
    blocks = [
        {"type": "header", "text": {"type": "plain_text", "text": f"{report.title}"[:150]}},
        {
            "type": "section",
            "fields": [
                {"type": "mrkdwn", "text": f"*Severity*\n{_EMOJI[report.severity]} {report.severity}"},
                {"type": "mrkdwn", "text": f"*Confidence*\n{report.confidence:.0%}"},
                {"type": "mrkdwn", "text": f"*Services*\n{', '.join(report.affected_services)}"},
            ],
        },
        {"type": "section", "text": {"type": "mrkdwn", "text": f"*Probable root cause*\n{report.probable_root_cause}"}},
        {"type": "section", "text": {"type": "mrkdwn", "text": f"*Recommended actions*\n{actions}"}},
    ]
    if issue_url:
        blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": f"Tracked in <{issue_url}|GitHub>"}]})
    return {"text": report.title, "blocks": blocks}


def post(webhook_url: str, report: RCAReport, issue_url: str | None = None) -> None:
    req = urllib.request.Request(
        webhook_url, data=json.dumps(build_payload(report, issue_url)).encode(), headers={"Content-Type": "application/json"}
    )
    urllib.request.urlopen(req, timeout=15).read()
