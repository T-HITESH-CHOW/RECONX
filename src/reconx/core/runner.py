"""Safe subprocess execution.

This is the only place in RECONX that starts an external process.
Rules enforced here:
  * no shell, ever: argv lists only;
  * timeouts and process-group termination;
  * bounded output (bytes and lines);
  * raw artifacts with hashes written by the caller;
  * secrets redacted from the recorded command.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import signal
import time
from dataclasses import dataclass, field
from pathlib import Path

from reconx.utils.logging import get_logger
from reconx.utils.redact import redact_text

log = get_logger(__name__)

# Tool banners contain many numbers (Go compiler ranges, ports, build dates).
# Read the number next to a version label first, then a v-prefixed token. A
# bare number is the last resort, because it is the least trustworthy.
_PRERELEASE = r"(?:-[0-9A-Za-z][0-9A-Za-z.-]*)?"
_VERSION_LABEL_RE = re.compile(rf"(?i)version[^\n]{{0,40}}?(\d+\.\d+(?:\.\d+)?{_PRERELEASE})")
_VERSION_V_RE = re.compile(rf"(?i)\bv(\d+\.\d+(?:\.\d+)?{_PRERELEASE})")
_VERSION_ANY_RE = re.compile(rf"(\d+\.\d+(?:\.\d+)?{_PRERELEASE})")
_EXTRA_BIN_DIRS = ("~/go/bin", "~/.local/bin", "/usr/local/bin")


def parse_version(text: str) -> str | None:
    """Return the most trustworthy version string in a tool banner."""
    for pattern in (_VERSION_LABEL_RE, _VERSION_V_RE, _VERSION_ANY_RE):
        match = pattern.search(text)
        if match:
            return match.group(0).split()[-1].lstrip("vV")
    return None


@dataclass(frozen=True)
class ToolSpec:
    name: str
    binaries: tuple[str, ...]
    version_args: tuple[str, ...] = ("-version",)
    min_major: int | None = None
    requires_approval: bool = False
    install_url: str = ""
    install_hint: str = ""
    description: str = ""
    # Some tools (for example the Python waymore package) have no version flag.
    # Such a tool is still usable when its binary exists.
    version_optional: bool = False


@dataclass
class ToolInfo:
    name: str
    available: bool
    binary: str | None = None
    version: str | None = None
    major: int | None = None
    error: str | None = None
    requires_approval: bool = False
    compatibility: str | None = None
    latest_stable: str | None = None
    minimum_supported: str | None = None
    latest_verified: str | None = None
    upgrade_hint: str | None = None

    @property
    def compatible(self) -> bool:
        return self.available and self.error is None


@dataclass
class RunOutcome:
    argv: list[str]
    exit_code: int | None = None
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = False
    cancelled: bool = False
    truncated: bool = False
    output_bytes: int = 0
    output_lines: int = 0
    duration: float = 0.0
    error: str | None = None
    artifacts: dict[str, Path] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return (
            not self.timed_out
            and not self.cancelled
            and self.error is None
            and (self.exit_code == 0 or (self.exit_code is None and self.stdout))
        )


def _decode_lines(chunks: list[bytes]) -> str:
    return b"".join(chunks).decode("utf-8", errors="replace")


class Runner:
    """Async external-tool runner with hard safety limits."""

    def __init__(
        self,
        max_output_bytes: int = 32 * 1024 * 1024,
        max_output_lines: int = 200_000,
        default_timeout: int = 600,
    ) -> None:
        self.max_output_bytes = max_output_bytes
        self.max_output_lines = max_output_lines
        self.default_timeout = default_timeout
        self._probe_cache: dict[str, ToolInfo] = {}

    # ------------------------------------------------------------- discovery

    @staticmethod
    def _search_paths() -> list[str]:
        paths = os.environ.get("PATH", "").split(os.pathsep)
        paths.extend(os.path.expanduser(p) for p in _EXTRA_BIN_DIRS)
        return [p for p in paths if p]

    def resolve_binary(self, spec: ToolSpec | str) -> str | None:
        if isinstance(spec, str):
            return shutil.which(spec, path=os.pathsep.join(self._search_paths()))
        for name in spec.binaries:
            found = shutil.which(name, path=os.pathsep.join(self._search_paths()))
            if found:
                return found
        return None

    def binary_name(self, spec: ToolSpec) -> str:
        """The argv[0] name to use, so adapters follow the probed binary."""
        found = self.resolve_binary(spec)
        return Path(found).name if found else spec.binaries[0]

    async def probe(self, spec: ToolSpec, timeout: float = 15.0) -> ToolInfo:
        cached = self._probe_cache.get(spec.name)
        if cached is not None:
            return cached
        binary = self.resolve_binary(spec)
        if binary is None:
            info = ToolInfo(
                name=spec.name,
                available=False,
                requires_approval=spec.requires_approval,
                error="not installed",
            )
            self._probe_cache[spec.name] = info
            return info
        info = ToolInfo(
            name=spec.name,
            available=True,
            binary=binary,
            requires_approval=spec.requires_approval,
        )
        try:
            proc = await asyncio.create_subprocess_exec(
                binary,
                *spec.version_args,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                stdin=asyncio.subprocess.DEVNULL,
            )
            stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
            text = stdout.decode("utf-8", errors="replace")
            version = parse_version(text)
            if version:
                info.version = version
                info.major = int(version.split(".", 1)[0])
                if spec.min_major is not None and info.major < spec.min_major:
                    info.error = (
                        f"version {info.version} is older than the supported major "
                        f"version {spec.min_major}"
                    )
            elif spec.version_optional:
                info.version = None
                info.error = None
            else:
                info.error = "could not read a version string"
        except TimeoutError:
            if spec.version_optional:
                info.version = None
                info.error = None
            else:
                info.error = "version probe timed out"
        except OSError as exc:
            info.error = redact_text(str(exc))
        self._probe_cache[spec.name] = info
        return info

    # ------------------------------------------------------------- execution

    async def run(
        self,
        argv: list[str],
        *,
        timeout: int | None = None,
        stdin_text: str | None = None,
        artifact_prefix: Path | None = None,
        cancel_event: asyncio.Event | None = None,
        on_line: object | None = None,
    ) -> RunOutcome:
        if not argv:
            return RunOutcome(argv=[], error="empty command")

        binary = self.resolve_binary(argv[0])
        if binary is None:
            return RunOutcome(argv=argv, error=f"binary not found: {argv[0]}")
        full_argv = [binary, *argv[1:]]

        timeout = timeout or self.default_timeout
        outcome = RunOutcome(argv=full_argv)
        started = time.monotonic()

        if artifact_prefix is not None:
            artifact_prefix.parent.mkdir(parents=True, exist_ok=True)
            cmd_path = artifact_prefix.with_suffix(".cmd.json")
            cmd_path.write_text(
                json.dumps(
                    {
                        "argv": [redact_text(a) for a in full_argv],
                        "timeout": timeout,
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            outcome.artifacts["command"] = cmd_path

        creationflags = 0
        kwargs: dict = {}
        if os.name == "nt":
            creationflags = getattr(__import__("subprocess"), "CREATE_NEW_PROCESS_GROUP", 0)
        else:
            kwargs["start_new_session"] = True

        try:
            proc = await asyncio.create_subprocess_exec(
                *full_argv,
                stdin=asyncio.subprocess.PIPE
                if stdin_text is not None
                else asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                creationflags=creationflags,
                **kwargs,
            )
        except OSError as exc:
            outcome.error = redact_text(str(exc))
            outcome.duration = time.monotonic() - started
            return outcome

        stdout_chunks: list[bytes] = []
        stderr_chunks: list[bytes] = []
        counters = {"bytes": 0, "lines": 0, "truncated": False}

        def record(raw: bytes, sink: list[bytes]) -> None:
            if (
                counters["bytes"] > self.max_output_bytes
                or counters["lines"] >= self.max_output_lines
            ):
                counters["truncated"] = True
                return
            counters["lines"] += 1
            sink.append(raw)

        async def pump(
            stream: asyncio.StreamReader | None,
            sink: list[bytes],
            capture_lines: bool = False,
        ) -> None:
            if stream is None:
                return
            buffer = b""
            while True:
                chunk = await stream.read(65536)
                if not chunk:
                    break
                counters["bytes"] += len(chunk)
                buffer += chunk
                while b"\n" in buffer:
                    line, _, buffer = buffer.partition(b"\n")
                    record(line + b"\n", sink)
                    if capture_lines and callable(on_line):
                        try:
                            on_line(line.decode("utf-8", errors="replace"))
                        except Exception:  # noqa: BLE001 - progress is best-effort
                            pass
                if len(buffer) > 65536:
                    record(buffer, sink)
                    buffer = b""
            if buffer:
                record(buffer, sink)

        stdout_task = asyncio.create_task(pump(proc.stdout, stdout_chunks, capture_lines=True))
        stderr_task = asyncio.create_task(pump(proc.stderr, stderr_chunks))

        if stdin_text is not None and proc.stdin is not None:
            try:
                proc.stdin.write(stdin_text.encode("utf-8"))
                await proc.stdin.drain()
                proc.stdin.close()
            except (BrokenPipeError, ConnectionResetError):
                pass

        wait_task = asyncio.create_task(proc.wait())
        watcher: asyncio.Task | None = None
        if cancel_event is not None:

            async def watch() -> None:
                await cancel_event.wait()
                if proc.returncode is None:
                    outcome.cancelled = True
                    await self._terminate(proc)

            watcher = asyncio.create_task(watch())

        combined = asyncio.gather(stdout_task, stderr_task, wait_task)
        try:
            # Shield keeps the pipe readers alive so partial output survives a timeout.
            await asyncio.wait_for(asyncio.shield(combined), timeout)
        except TimeoutError:
            outcome.timed_out = True
            await self._terminate(proc)
            await asyncio.gather(stdout_task, stderr_task, return_exceptions=True)
        except asyncio.CancelledError:
            outcome.cancelled = True
            await self._terminate(proc)
            raise
        finally:
            if watcher is not None:
                watcher.cancel()
                try:
                    await watcher
                except (asyncio.CancelledError, Exception):  # noqa: BLE001
                    pass

        await asyncio.gather(stdout_task, stderr_task, return_exceptions=True)
        outcome.exit_code = proc.returncode
        outcome.stdout = _decode_lines(stdout_chunks)
        outcome.stderr = _decode_lines(stderr_chunks)
        outcome.output_bytes = counters["bytes"]
        outcome.output_lines = counters["lines"]
        outcome.truncated = bool(counters["truncated"])
        outcome.duration = time.monotonic() - started

        if outcome.timed_out:
            outcome.error = f"timed out after {timeout}s"
        elif outcome.cancelled:
            outcome.error = "cancelled by operator"
        elif outcome.exit_code not in (0, None):
            tail = redact_text(
                outcome.stderr.strip().splitlines()[-1] if outcome.stderr.strip() else ""
            )
            outcome.error = f"exit code {outcome.exit_code}" + (f": {tail}" if tail else "")

        if artifact_prefix is not None:
            out_path = artifact_prefix.with_suffix(".out")
            err_path = artifact_prefix.with_suffix(".err")
            try:
                out_path.write_text(outcome.stdout, encoding="utf-8")
                err_path.write_text(outcome.stderr, encoding="utf-8")
                outcome.artifacts["stdout"] = out_path
                outcome.artifacts["stderr"] = err_path
            except OSError as exc:
                log.warning("could not write tool artifacts: %s", exc)

        return outcome

    async def _terminate(self, proc: asyncio.subprocess.Process) -> None:
        if proc.returncode is not None:
            return
        try:
            if os.name != "nt":
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            else:
                proc.terminate()
        except (ProcessLookupError, PermissionError, OSError):
            pass
        try:
            await asyncio.wait_for(proc.wait(), timeout=5)
            return
        except TimeoutError:
            pass
        try:
            if os.name != "nt":
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            else:
                proc.kill()
        except (ProcessLookupError, PermissionError, OSError):
            pass
        try:
            await asyncio.wait_for(proc.wait(), timeout=5)
        except TimeoutError:
            log.warning("process %s did not exit after SIGKILL", proc.pid)
