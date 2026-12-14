"""LangGraph-based AI workflow.

Graph: gather_evidence -> analyze -> validate -> END

The workflow is stateful and returns validated proposals. It never executes a
tool: execution is the orchestrator's job, after operator approval.
"""

from __future__ import annotations

from typing import Any, TypedDict

from reconx.ai.config import AISettings
from reconx.ai.context import (
    SYSTEM_PROMPT,
    build_user_prompt,
    collect_evidence,
    ground_analysis,
)
from reconx.ai.provider import AIError, OpenRouterClient
from reconx.ai.schemas import Analysis
from reconx.utils.logging import get_logger

log = get_logger(__name__)


class AIState(TypedDict, total=False):
    scan_id: str
    evidence: dict
    system_prompt: str
    user_prompt: str
    raw: dict
    analysis: dict
    usage: dict
    error: str


class AIWorkflow:
    """Wraps a compiled LangGraph StateGraph."""

    def __init__(self, settings: AISettings, database_url: str) -> None:
        self.settings = settings
        self.database_url = database_url
        self.client = OpenRouterClient(settings)
        # The exact evidence packet that was sent, kept for the audit artifact.
        self.evidence: dict = {}
        # Statements and proposals dropped because their references were absent.
        self.warnings: list[str] = []
        self._graph = self._build_graph()

    def _build_graph(self) -> Any:
        try:
            from langgraph.graph import END, StateGraph
        except ModuleNotFoundError as exc:  # pragma: no cover - dependency guard
            raise AIError(
                "LangGraph is not installed. Run: pip install -r requirements-ai.txt"
            ) from exc

        def gather_evidence(state: AIState) -> AIState:
            evidence = collect_evidence(self.database_url, state["scan_id"])
            self.evidence = evidence
            return {"evidence": evidence, "user_prompt": build_user_prompt(evidence)}

        def analyze(state: AIState) -> AIState:
            try:
                analysis, usage = self.client.analyze(
                    state.get("system_prompt") or SYSTEM_PROMPT,
                    state["user_prompt"],
                )
            except AIError as exc:
                return {"error": str(exc)}
            return {"analysis": analysis.model_dump(), "usage": usage}

        def validate(state: AIState) -> AIState:
            if state.get("error"):
                return state
            try:
                analysis = Analysis.model_validate(state.get("analysis") or {})
            except Exception as exc:  # noqa: BLE001
                return {"error": f"invalid analysis: {exc}"}
            grounded, warnings = ground_analysis(analysis, self.evidence)
            self.warnings = warnings
            return {"analysis": grounded.model_dump()}

        graph = StateGraph(AIState)
        graph.add_node("gather_evidence", gather_evidence)
        graph.add_node("analyze", analyze)
        graph.add_node("validate", validate)
        graph.set_entry_point("gather_evidence")
        graph.add_edge("gather_evidence", "analyze")
        graph.add_edge("analyze", "validate")
        graph.add_edge("validate", END)
        return graph.compile()

    def run(self, scan_id: str) -> tuple[Analysis | None, dict, str | None]:
        """Return (analysis, usage, error). Grounded output only."""
        self.warnings = []
        try:
            final: AIState = self._graph.invoke(
                {"scan_id": scan_id, "system_prompt": SYSTEM_PROMPT}
            )
        except AIError as exc:
            return None, {}, str(exc)
        except Exception as exc:  # noqa: BLE001
            log.exception("AI workflow failed")
            return None, {}, f"AI workflow failed: {exc}"
        if final.get("error"):
            return None, final.get("usage", {}), final["error"]
        try:
            analysis = Analysis.model_validate(final.get("analysis") or {})
        except Exception as exc:  # noqa: BLE001
            return None, final.get("usage", {}), f"invalid analysis: {exc}"
        return analysis, final.get("usage", {}), None
