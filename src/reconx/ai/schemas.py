"""Validated AI output schemas.

The model never returns free-form commands. It returns these structures, and
code validates every field before anything is shown or executed.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ALLOWED_TOOLS = {
    "subfinder",
    "dnsx",
    "httpx",
    "waymore",
    "katana",
    "gowitness",
    "ffuf",
    "nuclei",
}
ALLOWED_OPTIONS = {"severity", "depth", "targets", "wordlist", "url"}
REFERENCE = re.compile(r"^(asset|endpoint|finding|execution|scan):[A-Za-z0-9_.-]+$")
CITATION = re.compile(r"\[[^\]\n]{1,160}\]")


class ProposedAction(BaseModel):
    """A structured, reviewable next step."""

    model_config = ConfigDict(extra="forbid")

    tool: str
    target: str
    reason: str = Field(default="", max_length=1000)
    evidence: list[str] = Field(min_length=1, max_length=12)
    expected_outcome: str = Field(min_length=1, max_length=600)
    risk: Literal["passive", "active", "intrusive"] = "passive"
    approval_required: bool = True
    options: dict[str, str | int | list[str]] = Field(default_factory=dict)

    @field_validator("tool")
    @classmethod
    def _known_tool(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if cleaned not in ALLOWED_TOOLS:
            raise ValueError(f"tool '{value}' is not in the allowlist")
        return cleaned

    @field_validator("evidence")
    @classmethod
    def _known_references(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in value:
            ref = str(item).strip().strip("[]")
            if not REFERENCE.fullmatch(ref):
                raise ValueError(f"invalid evidence reference: {item!r}")
            if ref not in cleaned:
                cleaned.append(ref)
        return cleaned

    @field_validator("options")
    @classmethod
    def _known_options(cls, value: dict) -> dict:
        unknown = set(value) - ALLOWED_OPTIONS
        if unknown:
            raise ValueError(f"unsupported options: {sorted(unknown)}")
        for key, item in value.items():
            if key == "targets":
                if not isinstance(item, list) or not all(isinstance(v, str) for v in item):
                    raise ValueError("options.targets must be a list of strings")
            elif key == "depth":
                if not isinstance(item, int) or not 1 <= item <= 5:
                    raise ValueError("options.depth must be an integer between 1 and 5")
            elif not isinstance(item, (str, int)):
                raise ValueError(f"options.{key} must be a string or integer")
        return value


class Analysis(BaseModel):
    """Structured analysis of collected evidence."""

    model_config = ConfigDict(extra="forbid")

    summary: str = Field(default="", max_length=4000)
    observations: list[str] = Field(default_factory=list, max_length=40)
    gaps: list[str] = Field(default_factory=list, max_length=40)
    tool_failures: list[str] = Field(default_factory=list, max_length=40)
    next_steps: list[str] = Field(default_factory=list, max_length=20)
    proposals: list[ProposedAction] = Field(default_factory=list, max_length=8)

    @field_validator("summary", "observations", "gaps", "tool_failures", "next_steps")
    @classmethod
    def _no_control_chars(cls, value):
        if isinstance(value, list):
            cleaned = []
            for item in value[:40]:
                text = str(item).replace("\x00", "")
                if len(text) > 600:
                    # Keep the citations at the end; grounding needs them.
                    citations = CITATION.findall(text)
                    tail = " ".join(citations[-3:])
                    text = text[: max(0, 600 - len(tail) - 1)].rstrip()
                    if tail:
                        text = f"{text} {tail}"
                cleaned.append(text)
            return cleaned
        return value.replace("\x00", "")
