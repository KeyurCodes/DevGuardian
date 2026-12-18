"""Root-cause analysis: combine anomalies + retrieved runbooks into a validated LLM report."""

from __future__ import annotations

import json
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from .anomaly import Anomaly
from .llm import LLM, LLMResponse
from .rag import RunbookIndex

SYSTEM_PROMPT = """You are DevGuardian, a senior site reliability engineer.
Given anomalies detected in application logs and excerpts from the team's runbooks,
write a concise root-cause analysis.

Rules:
- Base every claim on the evidence provided. If the evidence is insufficient, say so and lower confidence.
- Prefer remediation steps from the runbooks and cite them by id in runbook_refs.
- Respond with a single JSON object matching this schema, and nothing else:
{schema}
"""


class RCAReport(BaseModel):
    title: str = Field(max_length=200)
    severity: Literal["low", "medium", "high", "critical"]
    affected_services: list[str]
    probable_root_cause: str
    evidence: list[str] = Field(default_factory=list, description="Log lines that support the root cause")
    recommended_actions: list[str]
    runbook_refs: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)

    def to_markdown(self) -> str:
        lines = [
            f"## {self.title}",
            f"**Severity:** {self.severity}  |  **Confidence:** {self.confidence:.0%}  |  "
            f"**Services:** {', '.join(self.affected_services)}",
            "",
            "### Probable root cause",
            self.probable_root_cause,
            "",
            "### Recommended actions",
            *[f"{i}. {a}" for i, a in enumerate(self.recommended_actions, 1)],
        ]
        if self.evidence:
            lines += ["", "### Evidence", "```", *self.evidence, "```"]
        if self.runbook_refs:
            lines += ["", "### Runbooks", *[f"- `{r}`" for r in self.runbook_refs]]
        return "\n".join(lines)


def _extract_json(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1].rsplit("```", 1)[0]
    start, end = text.find("{"), text.rfind("}")
    return text[start : end + 1] if start != -1 and end != -1 else text


def build_query(anomalies: list[Anomaly]) -> str:
    parts = []
    for a in anomalies[:3]:
        parts.append(a.summary)
        parts.extend(s.message.splitlines()[0] for s in a.samples[:3])
    return " ".join(parts)


def analyze(
    anomalies: list[Anomaly], index: RunbookIndex, llm: LLM, k: int = 3, max_retries: int = 2
) -> tuple[RCAReport, list[LLMResponse]]:
    """Retrieve runbooks for the anomalies and ask the LLM for a schema-validated RCA.

    If the model returns invalid JSON or breaks the schema, the validation error is fed
    back and the model is asked to correct itself (up to `max_retries` times).
    """
    hits = index.search_documents(build_query(anomalies), k=k) if anomalies else []
    evidence = {
        "anomalies": [a.to_dict() for a in anomalies[:5]],
        "runbooks": [{"id": c.source, "title": c.title, "text": c.text[:3000]} for c, _ in hits],
    }
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT.format(schema=json.dumps(RCAReport.model_json_schema()))},
        {"role": "user", "content": "Analyse this incident.\nEVIDENCE_JSON:" + json.dumps(evidence)},
    ]
    responses: list[LLMResponse] = []
    for attempt in range(max_retries + 1):
        resp = llm.chat(messages, json_mode=True)
        responses.append(resp)
        try:
            return RCAReport.model_validate_json(_extract_json(resp.text)), responses
        except ValidationError as e:
            if attempt == max_retries:
                raise
            messages += [
                {"role": "assistant", "content": resp.text},
                {"role": "user", "content": f"That response failed validation:\n{e}\nReturn corrected JSON only."},
            ]
    raise RuntimeError("unreachable")
