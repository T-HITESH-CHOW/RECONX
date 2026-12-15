"""Scan orchestration: run adapters, persist state, gate active tools.

Design notes
------------
* Every step writes to the database first, then publishes an event.
* Pause and cancel are driven by the scan status in the database, so a second
  process (CLI or TUI) can control a running scan.
* A running tool is never paused mid-process; cancel terminates the process
  group. Pause takes effect at the next stage boundary.
* Active tools (ffuf, nuclei) and AI proposals need an approved approval row.
"""

from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import json
from dataclasses import dataclass
from pathlib import Path

from reconx.ai.config import (
    AISettings,
    ai_dependencies_available,
    load_ai_settings,
    update_env_file,
)
from reconx.ai.workflow import AIWorkflow
from reconx.config.paths import project_root
from reconx.config.settings import Settings
from reconx.core.enums import (
    ApprovalKind,
    ApprovalStatus,
    AttemptStatus,
    EventType,
    ExecutionStatus,
    ScanStatus,
)
from reconx.core.errors import ConfigError, ScopeError
from reconx.core.events import Emitter, EventBus
from reconx.core.runner import Runner
from reconx.database import repositories as repo
from reconx.processing.persist import persist_result
from reconx.scope.models import Scope, extract_host
from reconx.tools.base import ParseResult, ToolContext
from reconx.tools.registry import ADAPTERS, RECON_CHAIN, ToolRegistry, load_tool_settings
from reconx.utils.logging import get_logger
from reconx.utils.redact import redact_text

log = get_logger(__name__)


class ScanCancelled(Exception):
    """Raised when the operator cancels a scan."""


@dataclass
class ToolRunReport:
    adapter: str
    status: str
    attempts: int = 1
    error: str | None = None
    metrics: dict | None = None


class Orchestrator:
    def __init__(
        self,
        settings: Settings,
        scan_id: str,
        *,
        bus: EventBus | None = None,
        registry: ToolRegistry | None = None,
        ai_settings: AISettings | None = None,
    ) -> None:
        self.settings = settings
        self.scan_id = scan_id
        self.database_url = settings.database_url
        self.workspace = settings.workspace.ensure()
        self.emitter = Emitter(self.database_url, scan_id, bus)
        self.bus = self.emitter.bus
        self.runner = Runner(
            max_output_bytes=settings.execution.max_output_bytes,
            max_output_lines=settings.execution.max_output_lines,
            default_timeout=settings.execution.default_timeout,
        )
        tool_config = project_root() / "config" / "tools.yaml"
        self.registry = registry or ToolRegistry(self.runner, load_tool_settings(tool_config))
        self.ai_settings = ai_settings if ai_settings is not None else load_ai_settings()
        self.cancel_event = asyncio.Event()
        self.scan_dir = self.workspace.artifacts_dir / scan_id
        self.scan_dir.mkdir(parents=True, exist_ok=True)
        self._watcher: asyncio.Task | None = None
        self._binary_names: dict[str, str] = {}

    # ------------------------------------------------------------------- public

    async def run(self) -> str:
        scan = repo.get_scan(self.database_url, self.scan_id)
        if scan is None:
            raise ValueError(f"Scan not found: {self.scan_id}")
        if scan.status == ScanStatus.CANCELLED:
            return ScanStatus.CANCELLED

        scope = Scope.from_dict(json.loads(scan.scope_json or "{}"))
        self._prepare_workflow_graph()
        if scan.status != ScanStatus.PAUSED:
            repo.set_scan_status(self.database_url, self.scan_id, ScanStatus.RUNNING, started=True)
        self.emitter.emit(EventType.SCAN_STARTED, target=scan.target)
        self._watcher = asyncio.create_task(self._watch_control())

        try:
            await self._run_chain(scan, scope)
            await self._run_ai(scan, scope)
            executed = await self._run_approved_proposals(scope)
            if executed:
                # Let the model see the results of the approved operations. Only
                # one follow-up pass, so a model cannot start a loop.
                await self._run_ai(scan, scope, followup=True)
        except ScanCancelled:
            repo.set_scan_status(
                self.database_url, self.scan_id, ScanStatus.CANCELLED, finished=True
            )
            self.emitter.emit(EventType.SCAN_CANCELLED)
            return ScanStatus.CANCELLED
        except Exception as exc:  # noqa: BLE001 - recorded, not hidden
            log.exception("scan failed")
            message = redact_text(str(exc))
            repo.set_scan_status(self.database_url, self.scan_id, ScanStatus.FAILED, finished=True)
            self.emitter.emit(EventType.SCAN_FAILED, error=message)
            return ScanStatus.FAILED
        finally:
            if self._watcher is not None:
                self._watcher.cancel()
                self._watcher = None

        pending = repo.list_approvals(self.database_url, self.scan_id, ApprovalStatus.PENDING)
        final = ScanStatus.AWAITING_APPROVAL if pending else ScanStatus.COMPLETED
        repo.set_scan_status(self.database_url, self.scan_id, final, finished=not pending)
        if final == ScanStatus.COMPLETED:
            self.emitter.emit(EventType.SCAN_COMPLETED)
        return final

    # -------------------------------------------------------------- workflow map

    def _node_id(self, name: str) -> str:
        return f"{name}@{self.scan_id}"

    def _prepare_workflow_graph(self) -> None:
        """Create missing nodes without resetting the state of existing ones."""
        existing = {
            node.id: node.status
            for node in repo.list_workflow_nodes(self.database_url, self.scan_id)
        }
        previous: str | None = None
        for name in RECON_CHAIN:
            node_id = self._node_id(name)
            repo.upsert_workflow_node(
                self.database_url,
                self.scan_id,
                node_id,
                label=name,
                kind="tool",
                status=existing.get(node_id, "pending"),
                depends_on=[previous] if previous else [],
            )
            if previous:
                repo.add_workflow_edge(self.database_url, self.scan_id, previous, node_id)
            previous = node_id
        ai_node = self._node_id("ai")
        repo.upsert_workflow_node(
            self.database_url,
            self.scan_id,
            ai_node,
            label="ai analysis",
            kind="ai",
            status=existing.get(ai_node, "pending"),
            depends_on=[previous] if previous else [],
        )
        if previous:
            repo.add_workflow_edge(self.database_url, self.scan_id, previous, ai_node)

    # ------------------------------------------------------------------- control

    async def _watch_control(self) -> None:
        interval = max(self.settings.execution.poll_interval, 0.2)
        while not self.cancel_event.is_set():
            status = repo.get_scan_status(self.database_url, self.scan_id)
            if status == ScanStatus.CANCELLED:
                self.cancel_event.set()
                return
            await asyncio.sleep(interval)

    async def _wait_until_runnable(self) -> None:
        """Block while the scan is paused; stop when it is cancelled."""
        interval = max(self.settings.execution.poll_interval, 0.2)
        announced = False
        while True:
            status = repo.get_scan_status(self.database_url, self.scan_id)
            if status == ScanStatus.CANCELLED:
                self.cancel_event.set()
                raise ScanCancelled("scan cancelled by operator")
            if status == ScanStatus.PAUSED:
                if not announced:
                    self.emitter.emit(EventType.SCAN_PAUSED)
                    announced = True
                await asyncio.sleep(interval)
                continue
            if announced:
                self.emitter.emit(EventType.SCAN_RESUMED)
            return

    # --------------------------------------------------------------------- chain

    @staticmethod
    def _is_ip_target(target: str) -> bool:
        try:
            ipaddress.ip_address(extract_host(target).strip("[]"))
        except ValueError:
            return False
        return True

    async def _run_chain(self, scan, scope: Scope) -> None:
        for name in RECON_CHAIN:
            await self._wait_until_runnable()
            if self.cancel_event.is_set():
                raise ScanCancelled(name)
            node_id = self._node_id(name)
            node = self._node_status(node_id)
            if node in {"completed", "failed", "skipped", "cancelled"}:
                continue
            if not self.registry.is_enabled(name):
                self._skip_node(node_id, name, "disabled in config/tools.yaml")
                continue
            if name == "subfinder" and self._is_ip_target(scan.target):
                self._skip_node(
                    node_id, name, "target is an IP address; no subdomains to enumerate"
                )
                self.emitter.emit(
                    EventType.TOOL_SKIPPED,
                    adapter=name,
                    reason="target is an IP address; no subdomains to enumerate",
                )
                continue
            await self._run_recon_tool(name, scan, scope, node_id)

        await self._run_assessment_tools(scan, scope)

    async def _run_recon_tool(self, name: str, scan, scope: Scope, node_id: str) -> None:
        adapter = self.registry.adapter(name)
        info = await self.registry.probe(name)
        if info.binary:
            self._binary_names[name] = Path(info.binary).name
        if not info.available:
            self._skip_node(node_id, name, "tool not installed")
            self.emitter.emit(
                EventType.TOOL_SKIPPED,
                adapter=name,
                reason="tool not installed",
                install_hint=self.registry.spec_for(name).install_hint,
            )
            return
        self._warn_compatibility(name, info)
        if info.error:
            self._skip_node(node_id, name, info.error)
            self.emitter.emit(EventType.TOOL_SKIPPED, adapter=name, reason=info.error)
            return

        ctx = self._context(scan, scope, name)
        try:
            adapter.validate(ctx)
        except ConfigError as exc:
            # A missing dependency is not a tool failure. Skip the stage and
            # tell the operator what to install.
            self._skip_node(node_id, name, redact_text(str(exc)))
            self.emitter.emit(
                EventType.TOOL_SKIPPED,
                adapter=name,
                reason=redact_text(str(exc)),
                install_hint=self.registry.spec_for(name).install_hint,
            )
            return
        except Exception as exc:  # noqa: BLE001
            self._fail_node(node_id, name, redact_text(str(exc)))
            self.emitter.emit(EventType.TOOL_FAILED, adapter=name, error=redact_text(str(exc)))
            return
        await self._execute(adapter, ctx, node_id)

    def _warn_compatibility(self, name: str, info) -> None:
        """Make an untested or outdated version visible without blocking it."""
        if info.compatibility not in {
            "outdated",
            "compatible_with_warning",
            "version_detection_failed",
        }:
            return
        version = f"v{info.version}" if info.version else "unknown version"
        latest = f"; latest stable v{info.latest_stable}" if info.latest_stable else ""
        action = f". {info.upgrade_hint}" if info.upgrade_hint else ""
        self.emitter.emit(
            EventType.TOOL_WARNING,
            adapter=name,
            warning=f"{version}{latest}: {info.compatibility.replace('_', ' ')}{action}",
        )

    async def _run_assessment_tools(self, scan, scope: Scope) -> None:
        for name in ("ffuf", "nuclei"):
            if not self.registry.is_enabled(name):
                self._skip_node(self._node_id(name), name, "disabled in config/tools.yaml")
                continue
            adapter = self.registry.adapter(name)
            if name == "ffuf" and not self._ffuf_wordlist():
                self._skip_node(self._node_id(name), name, "no wordlist configured")
                self.emitter.emit(
                    EventType.TOOL_SKIPPED, adapter=name, reason="no wordlist configured"
                )
                continue
            node_id = self._node_id(name)
            if self._node_status(node_id) in {"completed", "cancelled"}:
                continue
            info = await self.registry.probe(name)
            if info.binary:
                self._binary_names[name] = Path(info.binary).name
            if not info.available:
                self._skip_node(node_id, name, "tool not installed")
                continue
            self._warn_compatibility(name, info)
            if info.error:
                self._skip_node(node_id, name, info.error)
                self.emitter.emit(EventType.TOOL_SKIPPED, adapter=name, reason=info.error)
                continue
            approval = self._tool_approval(name)
            if approval is None:
                repo.upsert_workflow_node(
                    self.database_url,
                    self.scan_id,
                    node_id,
                    label=name,
                    kind="approval",
                    status="awaiting_approval",
                )
                repo.create_approval(
                    self.database_url,
                    self.scan_id,
                    kind=ApprovalKind.INTENSE_TOOL,
                    title=f"Run {name} (active assessment)",
                    proposal={
                        "tool": name,
                        "target": scan.target,
                        "risk": "intrusive" if name == "nuclei" else "active",
                        "reason": "Assessment tools need explicit operator approval",
                    },
                )
                self.emitter.emit(
                    EventType.APPROVAL_REQUIRED,
                    adapter=name,
                    reason="active assessment tool",
                )
                continue
            if approval.status == ApprovalStatus.REJECTED:
                self._skip_node(node_id, name, "rejected by operator")
                continue
            if approval.status in {ApprovalStatus.APPROVED, ApprovalStatus.MODIFIED}:
                if self._proposal_executed(approval):
                    continue
                ctx = self._context(scan, scope, name)
                await self._execute(adapter, ctx, node_id, approval_id=approval.id)

    # ---------------------------------------------------------------- execution

    def _input_target(self, scan) -> str | None:
        """The URL the operator typed, if it had a scheme. It keeps the port."""
        try:
            options = json.loads(scan.options_json or "{}")
        except json.JSONDecodeError:
            return None
        value = options.get("input_target")
        return str(value) if value else None

    def _context(self, scan, scope: Scope, name: str) -> ToolContext:
        targets = self._targets_for(name, scan.target, scope, self._input_target(scan))
        options: dict = {"targets": targets}
        if name == "ffuf":
            options["wordlist"] = self._ffuf_wordlist()
            options["url"] = targets[0] if targets else scan.target
        if name == "nuclei":
            options["severity"] = str(
                self._tool_option("nuclei", "severity", "low,medium,high,critical")
            )
        if name in {"katana", "gowitness"}:
            options["depth"] = int(self._tool_option("katana", "depth", 2) or 2)
            options["screenshot_dir"] = str(self.workspace.screenshots_dir / self.scan_id)
        timeout = self.registry.timeout_override(name) or self.settings.execution.default_timeout
        return ToolContext(
            scan_id=self.scan_id,
            target=scan.target,
            scope=scope,
            work_dir=self.scan_dir / name,
            timeout=timeout,
            options=options,
            binary=self._binary_names.get(name),
        )

    def _targets_for(
        self, name: str, target: str, scope: Scope, input_target: str | None = None
    ) -> list[str]:
        subdomains = [
            asset.value for asset in repo.list_assets(self.database_url, self.scan_id, "subdomain")
        ]
        services: list[str] = []
        for asset in repo.list_assets(self.database_url, self.scan_id, "service"):
            try:
                data = json.loads(asset.data_json or "{}")
            except json.JSONDecodeError:
                data = {}
            url = data.get("url") or (asset.value if asset.value.startswith("http") else "")
            if url:
                services.append(str(url))
        # Keep the operator's scheme and port. Without this a URL such as
        # http://127.0.0.1:9100 becomes https://127.0.0.1 on port 443.
        default_url = input_target or (target if "://" in target else f"https://{target}")
        host = target.split("://", 1)[-1].split("/", 1)[0].split(":", 1)[0]
        candidates: list[str]
        if name == "dnsx":
            candidates = subdomains or [host]
        elif name == "httpx":
            # An explicit URL keeps its scheme and port; a bare hostname is
            # probed on both HTTP and HTTPS by httpx.
            candidates = subdomains or [input_target or (target if "://" in target else host)]
        elif name == "waymore":
            candidates = [default_url]
        elif name in {"katana", "gowitness"}:
            candidates = services or [default_url]
        elif name == "ffuf":
            candidates = [services[0] if services else default_url]
        elif name == "nuclei":
            candidates = (services + subdomains) or [default_url]
        else:
            candidates = [default_url]
        filtered = [value for value in dict.fromkeys(candidates) if scope.allows(value)]
        if name in {"katana", "gowitness", "ffuf"}:
            return filtered[:50]
        if name == "nuclei":
            return filtered[:200]
        return filtered[:500]

    async def _execute(
        self,
        adapter,
        ctx: ToolContext,
        node_id: str,
        *,
        approval_id: str | None = None,
    ) -> ToolRunReport:
        name = adapter.name
        try:
            argv = adapter.build_argv(ctx)
        except Exception as exc:  # noqa: BLE001
            message = redact_text(str(exc))
            self._fail_node(node_id, name, message)
            self.emitter.emit(EventType.TOOL_FAILED, adapter=name, error=message)
            return ToolRunReport(adapter=name, status="failed", error=message)

        execution = repo.create_execution(
            self.database_url, self.scan_id, name, ctx.target, adapter.stage, argv
        )
        repo.upsert_workflow_node(
            self.database_url,
            self.scan_id,
            node_id,
            label=name,
            kind="approval" if adapter.requires_approval else "tool",
            status="running",
            execution_id=execution.id,
        )
        repo.update_execution(
            self.database_url,
            execution.id,
            status=ExecutionStatus.RUNNING,
            started=True,
            command=argv,
        )
        attempt_no = repo.next_attempt_no(self.database_url, execution.id)
        attempt = repo.create_attempt(self.database_url, execution.id, attempt_no, ctx.timeout)
        self.emitter.emit(
            EventType.TOOL_STARTED,
            execution_id=execution.id,
            attempt_id=attempt.id,
            adapter=name,
            target=ctx.target,
            argv=[redact_text(part) for part in argv],
            attempt=attempt_no,
        )
        if attempt_no > 1:
            self.emitter.emit(
                EventType.RETRY_STARTED,
                execution_id=execution.id,
                attempt_id=attempt.id,
                adapter=name,
                attempt=attempt_no,
            )

        progress_count = {"n": 0}

        def on_line(line: str) -> None:
            progress_count["n"] += 1
            if progress_count["n"] % 50 == 0:
                self.emitter.emit(
                    EventType.TOOL_PROGRESS,
                    execution_id=execution.id,
                    attempt_id=attempt.id,
                    adapter=name,
                    lines=progress_count["n"],
                    sample=redact_text(line[:200]),
                )

        artifact_prefix = self.scan_dir / execution.id / f"attempt-{attempt_no}"
        outcome = await self.runner.run(
            argv,
            timeout=ctx.timeout,
            artifact_prefix=artifact_prefix,
            cancel_event=self.cancel_event,
            on_line=on_line,
        )

        if outcome.timed_out:
            attempt_status = AttemptStatus.TIMED_OUT
            execution_status = ExecutionStatus.TIMED_OUT
            node_status = "failed"
        elif outcome.cancelled:
            attempt_status = AttemptStatus.CANCELLED
            execution_status = ExecutionStatus.CANCELLED
            node_status = "cancelled"
        elif outcome.ok:
            attempt_status = AttemptStatus.COMPLETED
            execution_status = ExecutionStatus.COMPLETED
            node_status = "completed"
        else:
            attempt_status = AttemptStatus.FAILED
            execution_status = ExecutionStatus.FAILED
            node_status = "failed"

        files = outcome.artifacts
        repo.finish_attempt(
            self.database_url,
            attempt.id,
            status=attempt_status,
            exit_code=outcome.exit_code,
            stdout_path=str(files["stdout"]) if "stdout" in files else None,
            stderr_path=str(files["stderr"]) if "stderr" in files else None,
            command_path=str(files["command"]) if "command" in files else None,
            output_bytes=outcome.output_bytes,
            output_lines=outcome.output_lines,
            truncated=outcome.truncated,
            error=outcome.error,
        )
        for kind, path in files.items():
            self._register_artifact(execution.id, kind, path)

        # Parse unconditionally: some tools (waymore, gowitness) write files and
        # print nothing to stdout. Partial output after a failure is still kept.
        parsed = ParseResult()
        try:
            parsed = adapter.parse(ctx, outcome)
        except Exception as exc:  # noqa: BLE001 - parsing bugs must not hide partial data
            log.exception("adapter %s failed to parse output", name)
            parsed.warnings.append(f"parse error: {redact_text(str(exc))}")

        counters = persist_result(
            self.database_url,
            self.scan_id,
            parsed,
            adapter=name,
            emitter=self.emitter,
            scope=ctx.scope,
        )
        metrics = {
            **parsed.metrics,
            **counters,
            "duration_s": round(outcome.duration, 2),
            "exit_code": outcome.exit_code,
            "output_lines": outcome.output_lines,
            "truncated": outcome.truncated,
        }
        repo.update_execution(
            self.database_url,
            execution.id,
            status=execution_status,
            error=outcome.error,
            metrics=metrics,
            finished=True,
        )
        repo.set_workflow_status(self.database_url, node_id, node_status)

        for warning in parsed.warnings[:20]:
            self.emitter.emit(
                EventType.TOOL_WARNING,
                execution_id=execution.id,
                attempt_id=attempt.id,
                adapter=name,
                warning=redact_text(warning),
            )

        if execution_status in {ExecutionStatus.COMPLETED, ExecutionStatus.FAILED}:
            event_type = (
                EventType.TOOL_COMPLETED
                if execution_status == ExecutionStatus.COMPLETED
                else EventType.TOOL_FAILED
            )
            self.emitter.emit(
                event_type,
                execution_id=execution.id,
                attempt_id=attempt.id,
                adapter=name,
                metrics=metrics,
                error=outcome.error,
            )
        elif execution_status == ExecutionStatus.TIMED_OUT:
            self.emitter.emit(
                EventType.TOOL_TIMED_OUT,
                execution_id=execution.id,
                attempt_id=attempt.id,
                adapter=name,
                timeout_s=ctx.timeout,
            )
        elif execution_status == ExecutionStatus.CANCELLED:
            self.emitter.emit(EventType.SCAN_CANCELLED, execution_id=execution.id, adapter=name)

        if node_status == "failed":
            repo.create_approval(
                self.database_url,
                self.scan_id,
                kind=ApprovalKind.RETRY,
                title=f"Retry {name} after failure",
                proposal={
                    "tool": name,
                    "execution_id": execution.id,
                    "target": ctx.target,
                    "error": outcome.error or "",
                },
            )
            self.emitter.emit(
                EventType.APPROVAL_REQUIRED,
                execution_id=execution.id,
                adapter=name,
                reason="retry needs approval",
            )

        if approval_id is not None and node_status in {"completed", "failed"}:
            self._mark_proposal_executed(approval_id, execution.id)

        return ToolRunReport(
            adapter=name,
            status=str(execution_status),
            attempts=attempt_no,
            error=outcome.error,
            metrics=metrics,
        )

    def _register_artifact(self, execution_id: str, kind: str, path: Path) -> None:
        try:
            data = path.read_bytes()
        except OSError:
            return
        repo.add_artifact(
            self.database_url,
            self.scan_id,
            execution_id=execution_id,
            kind=kind,
            path=str(path),
            sha256=hashlib.sha256(data).hexdigest(),
            size=len(data),
            mime="application/json" if path.suffix == ".json" else "text/plain",
        )
        self.emitter.emit(
            EventType.EVIDENCE_WRITTEN,
            execution_id=execution_id,
            kind=kind,
            path=str(path),
            bytes=len(data),
        )

    # ------------------------------------------------------------------------ ai

    async def _run_ai(self, scan, scope: Scope, *, followup: bool = False) -> None:
        node_id = self._node_id("ai:followup" if followup else "ai")
        label = "ai follow-up" if followup else "ai analysis"
        if self._node_status(node_id) in {"completed", "skipped", "failed"}:
            return
        if not self.ai_settings.enabled:
            self._skip_node(node_id, label, "AI is disabled")
            return
        available, reason = ai_dependencies_available()
        if not available:
            self._skip_node(node_id, label, reason)
            self.emitter.emit(EventType.TOOL_WARNING, adapter="ai", warning=reason)
            return
        if not self.ai_settings.configured:
            self._skip_node(node_id, label, "AI is enabled but not configured")
            self.emitter.emit(
                EventType.TOOL_WARNING,
                adapter="ai",
                warning="AI_ENABLED is true but OPENROUTER_API_KEY or OPENROUTER_MODEL is missing",
            )
            return

        from reconx.ai.provider import AIError, ensure_free_selection

        try:
            ensure_free_selection(self.ai_settings)
        except AIError as exc:
            if self.ai_settings.model_mode == "auto":
                self._fallback_ai_model(str(exc))
            try:
                ensure_free_selection(self.ai_settings)
            except AIError as final_exc:
                self._fail_node(node_id, label, redact_text(str(final_exc)))
                self.emitter.emit(
                    EventType.TOOL_WARNING, adapter="ai", warning=redact_text(str(final_exc))
                )
                return

        repo.upsert_workflow_node(
            self.database_url,
            self.scan_id,
            node_id,
            label=label,
            kind="ai",
            status="running",
            depends_on=[self._node_id("ai")] if followup else None,
        )
        if followup:
            repo.add_workflow_edge(self.database_url, self.scan_id, self._node_id("ai"), node_id)
        self.emitter.emit(
            EventType.AI_ANALYSIS_STARTED, model=self.ai_settings.model, followup=followup
        )
        try:
            workflow = AIWorkflow(self.ai_settings, self.database_url)
            analysis, usage, error = workflow.run(self.scan_id)
        except Exception as exc:  # noqa: BLE001
            analysis, usage, error = None, {}, redact_text(str(exc))

        if error and self.ai_settings.model_mode == "auto":
            fallback = self._fallback_ai_model(error or "")
            if fallback is not None:
                workflow = AIWorkflow(self.ai_settings, self.database_url)
                analysis, usage, error = workflow.run(self.scan_id)

        if error or analysis is None:
            repo.set_workflow_status(self.database_url, node_id, "failed")
            error_path = self.scan_dir / "ai-error.json"
            try:
                error_path.write_text(
                    json.dumps(
                        {
                            "model": self.ai_settings.model,
                            "error": error or "no analysis",
                            "max_attempts": self.ai_settings.max_attempts,
                        },
                        indent=2,
                    ),
                    encoding="utf-8",
                )
                self._register_artifact("ai", "ai_error", error_path)
            except OSError:
                log.warning("could not write the AI error artifact")
            self.emitter.emit(
                EventType.AI_ANALYSIS_COMPLETED, ok=False, error=error or "no analysis"
            )
            self.emitter.emit(EventType.TOOL_WARNING, adapter="ai", warning=error or "no analysis")
            return

        evidence = getattr(workflow, "evidence", {}) or {}
        grounding_warnings = list(getattr(workflow, "warnings", []) or [])
        for warning in grounding_warnings:
            self.emitter.emit(EventType.TOOL_WARNING, adapter="ai", warning=redact_text(warning))
        evidence_ref = {
            "scan_id": self.scan_id,
            "asset_total": evidence.get("asset_total"),
            "endpoint_total": evidence.get("endpoint_total"),
            "counts": (evidence.get("scan") or {}).get("counts"),
            "sha256": hashlib.sha256(
                json.dumps(evidence, sort_keys=True, default=str).encode("utf-8")
            ).hexdigest(),
        }
        analysis_path = self.scan_dir / (
            "ai-analysis-followup.json" if followup else "ai-analysis.json"
        )
        analysis_path.write_text(
            json.dumps(
                {
                    "analysis": analysis.model_dump(),
                    "usage": usage,
                    "model": self.ai_settings.model,
                    "followup": followup,
                    "evidence": evidence_ref,
                    "grounding": grounding_warnings,
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        self._register_artifact("ai", "ai_analysis", analysis_path)
        repo.set_workflow_status(self.database_url, node_id, "completed")
        self.emitter.emit(
            EventType.AI_ANALYSIS_COMPLETED,
            ok=True,
            model=self.ai_settings.model,
            usage=usage,
            summary=analysis.summary,
            gaps=analysis.gaps,
            tool_failures=analysis.tool_failures,
            followup=followup,
            evidence=evidence_ref,
        )

        for proposal in analysis.proposals:
            if not scope.allows(proposal.target):
                self.emitter.emit(
                    EventType.TOOL_WARNING,
                    adapter="ai",
                    warning=f"dropped out-of-scope proposal for {proposal.target}",
                )
                continue
            proposal_data = {
                **proposal.model_dump(),
                "approval_required": True,
                "executed": False,
            }
            approval = repo.create_approval(
                self.database_url,
                self.scan_id,
                kind=ApprovalKind.AI_PROPOSAL,
                title=f"AI: {proposal.tool} {proposal.target}",
                proposal=proposal_data,
            )
            self.emitter.emit(
                EventType.AI_PROPOSAL_CREATED,
                approval_id=approval.id,
                tool=proposal.tool,
                target=proposal.target,
                risk=proposal.risk,
            )
            self.emitter.emit(
                EventType.APPROVAL_REQUIRED, approval_id=approval.id, tool=proposal.tool
            )

    def _fallback_ai_model(self, error: str):
        """Switch automatic mode to another validated free model after failure."""
        from reconx.ai.provider import select_working_free_model

        lowered = error.lower()
        if any(
            marker in lowered
            for marker in ("api key", "unauthorized", "network", "timeout", "context")
        ):
            return None
        old_model = self.ai_settings.model
        try:
            selected = select_working_free_model(
                self.ai_settings,
                failed_model=old_model,
            )
        except Exception as exc:  # noqa: BLE001 - fallback is best effort
            log.warning("AI free-model fallback failed: %s", redact_text(str(exc)))
            return None
        if selected is None:
            return None
        new_settings, validation = selected
        self.ai_settings = new_settings
        try:
            update_env_file(
                {
                    "OPENROUTER_MODEL": new_settings.model,
                    "AI_MODEL_MODE": "auto",
                }
            )
        except OSError as exc:
            log.warning("could not save the fallback model: %s", redact_text(str(exc)))
        self.emitter.emit(
            EventType.TOOL_WARNING,
            adapter="ai",
            warning=(
                f"AI model {old_model} failed. Switched to validated free model "
                f"{new_settings.model} after rechecking zero pricing. "
                f"Validation: {validation.get('latency_ms', '?')} ms."
            ),
        )
        return new_settings

    async def _run_approved_proposals(self, scope: Scope) -> int:
        executed = 0
        for approval in repo.list_approvals(self.database_url, self.scan_id):
            if approval.kind != ApprovalKind.AI_PROPOSAL:
                continue
            if approval.status not in {ApprovalStatus.APPROVED, ApprovalStatus.MODIFIED}:
                continue
            if self._proposal_executed(approval):
                continue
            try:
                proposal = json.loads(approval.proposal_json or "{}")
            except json.JSONDecodeError:
                continue
            tool = str(proposal.get("tool") or "")
            target = str(proposal.get("target") or "")
            if tool not in ADAPTERS or not target:
                continue
            if not scope.allows(target):
                self.emitter.emit(
                    EventType.TOOL_WARNING,
                    adapter="ai",
                    warning=f"approved proposal is out of scope: {target}",
                )
                continue
            await self._wait_until_runnable()
            adapter = self.registry.adapter(tool)
            info = await self.registry.probe(tool)
            if info.binary:
                self._binary_names[tool] = Path(info.binary).name
            self._warn_compatibility(tool, info)
            if not info.available or info.error:
                self.emitter.emit(
                    EventType.TOOL_SKIPPED,
                    adapter=tool,
                    reason=info.error or "tool not installed",
                )
                continue
            node_id = self._node_id(f"ai:{tool}")
            repo.upsert_workflow_node(
                self.database_url,
                self.scan_id,
                node_id,
                label=f"ai:{tool}",
                kind="approval",
                status="pending",
                depends_on=[self._node_id("ai")],
            )
            repo.add_workflow_edge(self.database_url, self.scan_id, self._node_id("ai"), node_id)
            ctx = self._context_for_proposal(approval, proposal, scope)
            try:
                adapter.validate(ctx)
            except (ConfigError, ScopeError) as exc:
                repo.set_workflow_status(self.database_url, node_id, "skipped")
                self.emitter.emit(
                    EventType.TOOL_SKIPPED,
                    adapter=tool,
                    reason=redact_text(str(exc)),
                )
                continue
            except Exception as exc:  # noqa: BLE001
                repo.set_workflow_status(self.database_url, node_id, "failed")
                self.emitter.emit(EventType.TOOL_FAILED, adapter=tool, error=redact_text(str(exc)))
                continue
            await self._execute(adapter, ctx, node_id, approval_id=approval.id)
            executed += 1
        return executed

    def _clean_proposal_options(self, proposal: dict, target: str, scope: Scope) -> dict:
        """Accept only safe options; never let the model widen the scope.

        wordlist and url are not accepted from the model. The operator config and
        the approved target decide those, so a model cannot point a tool at
        another host or file.
        """
        raw = proposal.get("options") or {}
        clean: dict = {}
        severity = raw.get("severity")
        if isinstance(severity, str) and severity.strip():
            clean["severity"] = severity.strip()[:80]
        depth = raw.get("depth")
        if isinstance(depth, int) and not isinstance(depth, bool) and 1 <= depth <= 5:
            clean["depth"] = depth
        extra = raw.get("targets")
        if isinstance(extra, list):
            allowed = [item for item in extra if isinstance(item, str) and scope.allows(item)]
            if allowed:
                clean["targets"] = list(dict.fromkeys([target, *allowed]))
        return clean

    def _context_for_proposal(self, approval, proposal: dict, scope: Scope) -> ToolContext:
        tool = str(proposal["tool"])
        target = str(proposal["target"])
        scan = repo.get_scan(self.database_url, self.scan_id)
        options = {"targets": [target]}
        options.update(self._clean_proposal_options(proposal, target, scope))
        if tool == "ffuf":
            options["url"] = target
            options["wordlist"] = self._ffuf_wordlist()
        return ToolContext(
            scan_id=self.scan_id,
            target=scan.target if scan else target,
            scope=scope,
            work_dir=self.scan_dir / f"ai-{tool}-{approval.id[-6:]}",
            timeout=self.registry.timeout_override(tool) or self.settings.execution.default_timeout,
            options=options,
            binary=self._binary_names.get(tool),
        )

    # ---------------------------------------------------------------- approvals

    def _tool_approval(self, tool: str):
        for approval in repo.list_approvals(self.database_url, self.scan_id):
            if approval.kind != ApprovalKind.INTENSE_TOOL:
                continue
            try:
                proposal = json.loads(approval.proposal_json or "{}")
            except json.JSONDecodeError:
                continue
            if proposal.get("tool") == tool:
                return approval
        return None

    @staticmethod
    def _proposal_executed(approval) -> bool:
        try:
            proposal = json.loads(approval.proposal_json or "{}")
        except json.JSONDecodeError:
            return False
        return bool(proposal.get("executed"))

    def _mark_proposal_executed(self, approval_id: str, execution_id: str) -> None:
        approval = repo.get_approval(self.database_url, approval_id)
        if approval is None:
            return
        try:
            proposal = json.loads(approval.proposal_json or "{}")
        except json.JSONDecodeError:
            proposal = {}
        proposal["executed"] = True
        proposal["execution_id"] = execution_id
        repo.update_approval_proposal(self.database_url, approval_id, proposal)

    # ------------------------------------------------------------------ helpers

    def _node_status(self, node_id: str) -> str | None:
        for node in repo.list_workflow_nodes(self.database_url, self.scan_id):
            if node.id == node_id:
                return node.status
        return None

    def _skip_node(self, node_id: str, name: str, reason: str) -> None:
        repo.upsert_workflow_node(
            self.database_url,
            self.scan_id,
            node_id,
            label=name,
            kind="tool",
            status="skipped",
        )
        repo.set_workflow_status(self.database_url, node_id, "skipped")

    def _fail_node(self, node_id: str, name: str, message: str) -> None:
        repo.upsert_workflow_node(
            self.database_url, self.scan_id, node_id, label=name, kind="tool", status="failed"
        )

    def _tool_option(self, name: str, key: str, default: object = None) -> object:
        setting = self.registry.settings.get(name)
        if setting is None:
            return default
        value = setting.options.get(key)
        return default if value is None else value

    def _ffuf_wordlist(self) -> str | None:
        path = self._tool_option("ffuf", "wordlist")
        if path and Path(str(path)).is_file():
            return str(path)
        return None


async def run_scan(settings: Settings, scan_id: str, bus: EventBus | None = None) -> str:
    return await Orchestrator(settings, scan_id, bus=bus).run()


def retry_execution(settings: Settings, scan_id: str, execution_id: str) -> ToolRunReport:
    """Run one execution again. Needs an approved retry approval."""
    import asyncio

    async def _run() -> ToolRunReport:
        orchestrator = Orchestrator(settings, scan_id)
        scan = repo.get_scan(settings.database_url, scan_id)
        if scan is None:
            raise ValueError(f"Scan not found: {scan_id}")
        execution = repo.get_execution(settings.database_url, execution_id)
        if execution is None:
            raise ValueError(f"Execution not found: {execution_id}")
        approved = None
        for approval in repo.list_approvals(settings.database_url, scan_id):
            if approval.kind != ApprovalKind.RETRY:
                continue
            try:
                proposal = json.loads(approval.proposal_json or "{}")
            except json.JSONDecodeError:
                continue
            if proposal.get("execution_id") == execution_id and approval.status in {
                ApprovalStatus.APPROVED,
                ApprovalStatus.MODIFIED,
            }:
                approved = approval
                break
        if approved is None:
            raise PermissionError(
                "This retry is not approved. Approve the pending retry proposal first: "
                f"reconx approvals list {scan_id}"
            )
        scope = Scope.from_dict(json.loads(scan.scope_json or "{}"))
        adapter = orchestrator.registry.adapter(execution.adapter)
        info = await orchestrator.registry.probe(execution.adapter)
        if info.binary:
            orchestrator._binary_names[execution.adapter] = Path(info.binary).name  # noqa: SLF001
        ctx = orchestrator._context(scan, scope, execution.adapter)  # noqa: SLF001
        node_id = orchestrator._node_id(execution.adapter)  # noqa: SLF001
        report = await orchestrator._execute(adapter, ctx, node_id)  # noqa: SLF001
        orchestrator._mark_proposal_executed(approved.id, execution_id)  # noqa: SLF001
        return report

    return asyncio.run(_run())


def request_retry(settings: Settings, scan_id: str, execution_id: str) -> str:
    approval = repo.create_approval(
        settings.database_url,
        scan_id,
        kind=ApprovalKind.RETRY,
        title=f"Retry execution {execution_id}",
        proposal={"execution_id": execution_id},
    )
    return approval.id
