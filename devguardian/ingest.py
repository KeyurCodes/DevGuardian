"""Log ingestion: parse plain-text and JSON-lines logs into structured records."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Iterable, Iterator

LEVELS = ("TRACE", "DEBUG", "INFO", "WARN", "WARNING", "ERROR", "CRITICAL", "FATAL")

# e.g. "2026-05-01T10:00:03Z ERROR [payments-api] Timeout calling db after 3000ms"
_TEXT_RE = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)\s+"
    r"(?P<level>" + "|".join(LEVELS) + r")\s+"
    r"(?:\[(?P<service>[^\]]+)\]\s+)?"
    r"(?P<msg>.*)$"
)


@dataclass
class LogRecord:
    timestamp: datetime
    level: str
    message: str
    service: str = "unknown"
    raw: str = ""
    extra: dict = field(default_factory=dict)

    @property
    def is_error(self) -> bool:
        return self.level in {"ERROR", "CRITICAL", "FATAL"}


def _parse_ts(value: str) -> datetime:
    value = value.strip().replace(" ", "T", 1)
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    return datetime.fromisoformat(value)


def _normalise_level(level: str) -> str:
    level = level.upper()
    return "WARN" if level == "WARNING" else level


def parse_line(line: str) -> LogRecord | None:
    line = line.rstrip("\n")
    if not line.strip():
        return None
    if line.lstrip().startswith("{"):
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            return None
        ts = obj.pop("timestamp", None) or obj.pop("ts", None) or obj.pop("time", None)
        level = obj.pop("level", None) or obj.pop("severity", "INFO")
        msg = obj.pop("message", None) or obj.pop("msg", "")
        service = obj.pop("service", None) or obj.pop("app", "unknown")
        if ts is None:
            return None
        try:
            return LogRecord(_parse_ts(str(ts)), _normalise_level(str(level)), str(msg), str(service), line, obj)
        except ValueError:
            return None
    m = _TEXT_RE.match(line)
    if not m:
        return None
    try:
        ts = _parse_ts(m["ts"])
    except ValueError:
        return None
    return LogRecord(ts, _normalise_level(m["level"]), m["msg"], m["service"] or "unknown", line)


def parse_lines(lines: Iterable[str]) -> Iterator[LogRecord]:
    """Parse lines, attaching unparseable continuation lines (stack traces) to the previous record."""
    prev: LogRecord | None = None
    for line in lines:
        rec = parse_line(line)
        if rec is not None:
            if prev is not None:
                yield prev
            prev = rec
        elif prev is not None and line.strip():
            prev.message += "\n" + line.rstrip("\n")
            prev.raw += "\n" + line.rstrip("\n")
    if prev is not None:
        yield prev


def load_logs(path: str | Path) -> list[LogRecord]:
    path = Path(path)
    files = sorted(path.rglob("*.log")) + sorted(path.rglob("*.jsonl")) if path.is_dir() else [path]
    records: list[LogRecord] = []
    for f in files:
        with open(f, encoding="utf-8", errors="replace") as fh:
            records.extend(parse_lines(fh))
    records.sort(key=lambda r: r.timestamp)
    return records
