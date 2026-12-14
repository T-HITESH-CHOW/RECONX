"""Tool registry: one place that maps adapter names to implementations."""

from __future__ import annotations

from pathlib import Path
from typing import ClassVar

import yaml

from reconx.core.errors import ConfigError
from reconx.core.runner import Runner, ToolInfo
from reconx.tools.base import ToolAdapter
from reconx.tools.compatibility import CompatibilityStatus, compatibility_for, evaluate
from reconx.tools.dnsx import DnsxAdapter
from reconx.tools.ffuf import FfufAdapter
from reconx.tools.gowitness import GowitnessAdapter
from reconx.tools.httpx import HttpxAdapter
from reconx.tools.katana import KatanaAdapter
from reconx.tools.nuclei import NucleiAdapter
from reconx.tools.specs import ALL_SPECS, ToolSpec
from reconx.tools.subfinder import SubfinderAdapter
from reconx.tools.waymore import WaymoreAdapter

ADAPTERS: dict[str, type[ToolAdapter]] = {
    adapter.name: adapter
    for adapter in (
        SubfinderAdapter,
        DnsxAdapter,
        HttpxAdapter,
        WaymoreAdapter,
        KatanaAdapter,
        GowitnessAdapter,
        FfufAdapter,
        NucleiAdapter,
    )
}

SPECS: dict[str, ToolSpec] = {spec.name: spec for spec in ALL_SPECS}

RECON_CHAIN: tuple[str, ...] = ("subfinder", "dnsx", "httpx", "waymore", "katana", "gowitness")
ASSESSMENT_TOOLS: tuple[str, ...] = ("ffuf", "nuclei")


class ToolSettings:
    """Operator overrides from config/tools.yaml."""

    def __init__(self, data: dict) -> None:
        self.enabled: bool = bool(data.get("enabled", True))
        self.binary: str | None = data.get("binary") or None
        self.timeout: int | None = data.get("timeout")
        self.options: dict = data.get("options") or {}


def load_tool_settings(path: Path | None) -> dict[str, ToolSettings]:
    if path is None or not Path(path).is_file():
        return {}
    try:
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        raise ConfigError(f"Cannot read tool config {path}: {exc}") from exc
    tools = raw.get("tools") if isinstance(raw, dict) else None
    if not isinstance(tools, dict):
        return {}
    settings: dict[str, ToolSettings] = {}
    for name, value in tools.items():
        if name in SPECS and isinstance(value, dict):
            settings[name] = ToolSettings(value)
    return settings


class ToolRegistry:
    def __init__(self, runner: Runner, settings: dict[str, ToolSettings] | None = None) -> None:
        self.runner = runner
        self.settings = settings or {}
        self._probes: dict[str, ToolInfo] = {}

    def spec(self, name: str) -> ToolSpec:
        try:
            return SPECS[name]
        except KeyError as exc:
            raise ConfigError(f"Unknown tool: {name}") from exc

    def adapter(self, name: str) -> ToolAdapter:
        try:
            cls = ADAPTERS[name]
        except KeyError as exc:
            raise ConfigError(f"No adapter for tool: {name}") from exc
        return cls(self.runner)

    def is_enabled(self, name: str) -> bool:
        setting = self.settings.get(name)
        if setting is None:
            # Active assessment tools are off unless config/tools.yaml enables them.
            return name not in ASSESSMENT_TOOLS
        return setting.enabled

    def binary_override(self, name: str) -> str | None:
        setting = self.settings.get(name)
        return setting.binary if setting else None

    def timeout_override(self, name: str) -> int | None:
        setting = self.settings.get(name)
        return setting.timeout if setting else None

    def spec_for(self, name: str) -> ToolSpec:
        spec = self.spec(name)
        override = self.binary_override(name)
        if override:
            return ToolSpec(
                name=spec.name,
                binaries=(override, *spec.binaries),
                version_args=spec.version_args,
                min_major=spec.min_major,
                requires_approval=spec.requires_approval,
                install_url=spec.install_url,
                install_hint=spec.install_hint,
                description=spec.description,
                version_optional=spec.version_optional,
            )
        return spec

    async def probe(self, name: str) -> ToolInfo:
        if name not in self._probes:
            info = await self.runner.probe(self.spec_for(name))
            compatibility = compatibility_for(name)
            if compatibility is not None:
                result = evaluate(
                    compatibility,
                    available=info.available,
                    version=info.version,
                    version_optional=self.spec_for(name).version_optional,
                )
                info.compatibility = str(result.status)
                info.latest_stable = compatibility.latest_stable
                info.minimum_supported = compatibility.minimum_supported
                info.latest_verified = compatibility.latest_verified
                info.upgrade_hint = result.upgrade
                if result.status == CompatibilityStatus.UNSUPPORTED and not info.error:
                    info.error = result.detail
            self._probes[name] = info
        return self._probes[name]

    async def probe_all(self) -> dict[str, ToolInfo]:
        for name in SPECS:
            await self.probe(name)
        return dict(self._probes)

    def names(self) -> tuple[str, ...]:
        return tuple(SPECS)

    def reset(self) -> None:
        self._probes.clear()
        self.runner._probe_cache.clear()  # noqa: SLF001


REGISTRY_CLASS: ClassVar = ToolRegistry
