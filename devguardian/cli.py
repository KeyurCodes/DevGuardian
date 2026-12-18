"""Command-line entry point.

    devguardian analyze samples/payments-incident.log --runbooks runbooks/
    devguardian analyze logs/ --runbooks runbooks/ --slack --github
    devguardian eval evals/incidents.jsonl --runbooks runbooks/
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import timedelta

from . import anomaly
from .ingest import load_logs
from .llm import OfflineLLM, OpenAICompatibleLLM
from .rag import RunbookIndex
from .rca import analyze


def _llm(offline: bool):
    if offline:
        return OfflineLLM()
    llm = OpenAICompatibleLLM.from_env()
    if llm is None:
        print("[devguardian] No LLM configured (DEVGUARDIAN_LLM_BASE_URL / _MODEL); using offline mode.", file=sys.stderr)
        return OfflineLLM()
    return llm


def cmd_analyze(args: argparse.Namespace) -> int:
    records = load_logs(args.logs)
    print(f"[devguardian] Parsed {len(records)} log records", file=sys.stderr)
    found = anomaly.detect(records, window=timedelta(seconds=args.window))
    if not found:
        print("No anomalies detected.")
        return 0
    print(f"[devguardian] {len(found)} anomalies; top: {found[0].summary}", file=sys.stderr)
    index = RunbookIndex.from_dir(args.runbooks)
    llm = _llm(args.offline)
    report, responses = analyze(found, index, llm, k=args.k)
    tokens = sum(r.usage.prompt_tokens + r.usage.completion_tokens for r in responses)
    latency = sum(r.usage.latency_ms for r in responses)
    print(f"[devguardian] LLM calls={len(responses)} tokens={tokens} latency={latency:.0f}ms", file=sys.stderr)

    if args.json:
        print(report.model_dump_json(indent=2))
    else:
        print(report.to_markdown())

    issue_url = None
    if args.github:
        repo, token = os.getenv("GITHUB_REPO"), os.getenv("GITHUB_TOKEN")
        if not (repo and token):
            print("[devguardian] --github needs GITHUB_REPO and GITHUB_TOKEN", file=sys.stderr)
        else:
            from .integrations import github

            issue_url = github.report_incident(repo, token, report)
            print(f"[devguardian] GitHub issue: {issue_url}", file=sys.stderr)
    if args.slack:
        hook = os.getenv("SLACK_WEBHOOK_URL")
        if not hook:
            print("[devguardian] --slack needs SLACK_WEBHOOK_URL", file=sys.stderr)
        else:
            from .integrations import slack

            slack.post(hook, report, issue_url)
            print("[devguardian] Posted to Slack", file=sys.stderr)
    return 0


def cmd_eval(args: argparse.Namespace) -> int:
    from .evals import run_eval

    summary = run_eval(args.dataset, RunbookIndex.from_dir(args.runbooks), _llm(args.offline), judge=args.judge)
    print(json.dumps(summary, indent=2))
    return 0 if summary["pass_rate"] >= args.min_pass_rate else 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="devguardian", description="AI-powered SRE assistant")
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("analyze", help="Detect anomalies in logs and draft a root-cause analysis")
    a.add_argument("logs", help="Log file or directory (*.log, *.jsonl)")
    a.add_argument("--runbooks", default="runbooks")
    a.add_argument("--window", type=int, default=60, help="Spike-detection window in seconds")
    a.add_argument("-k", type=int, default=3, help="Runbook sections to retrieve")
    a.add_argument("--json", action="store_true", help="Print the report as JSON")
    a.add_argument("--slack", action="store_true", help="Post the summary to Slack")
    a.add_argument("--github", action="store_true", help="Open or update a GitHub issue")
    a.add_argument("--offline", action="store_true", help="Skip the LLM; use the deterministic offline mode")
    a.set_defaults(func=cmd_analyze)

    e = sub.add_parser("eval", help="Score RCA quality on a labelled incident set")
    e.add_argument("dataset")
    e.add_argument("--runbooks", default="runbooks")
    e.add_argument("--judge", action="store_true", help="Also grade answers with the LLM as judge")
    e.add_argument("--offline", action="store_true")
    e.add_argument("--min-pass-rate", type=float, default=0.0, help="Exit 1 if pass rate is below this (CI gate)")
    e.set_defaults(func=cmd_eval)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
