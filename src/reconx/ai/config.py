"""AI settings, OpenRouter client, schemas and the LangGraph workflow."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from reconx.ai.credentials import load_secret

ENV_FILE = Path(".env")

# Free OpenRouter model. Keep this model (or another `:free` one) so a scan never
# spends money without an explicit operator choice.
DEFAULT_MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"


@dataclass
class AISettings:
    enabled: bool = False
    api_key: str = field(default="", repr=False)
    model: str = DEFAULT_MODEL
    model_mode: str = "manual"
    setup_completed: bool = False
    api_key_ref: str = ""
    timeout: float = 60.0
    max_tokens: int = 4096
    max_attempts: int = 2
    base_url: str = "https://openrouter.ai/api/v1"

    @property
    def configured(self) -> bool:
        return bool(self.api_key and self.model)

    @property
    def ready(self) -> bool:
        return self.enabled and self.configured

    def public_dict(self) -> dict:
        return {
            "enabled": self.enabled,
            "configured": self.configured,
            "model": self.model,
            "model_mode": self.model_mode,
            "setup_completed": self.setup_completed,
            "api_key": "set" if self.api_key else "",
            "credential_source": (
                "keyring" if self.api_key_ref else ("env" if self.api_key else "")
            ),
            "base_url": self.base_url,
            "timeout": self.timeout,
            "max_tokens": self.max_tokens,
            "max_attempts": self.max_attempts,
        }


def read_env_file(path: Path) -> dict[str, str]:
    return _read_env_file(path)


def _read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def load_ai_settings(env_path: Path | None = None) -> AISettings:
    file_values = _read_env_file(env_path or ENV_FILE)

    def get(key: str, default: str = "") -> str:
        return os.environ.get(key) or file_values.get(key, default)

    try:
        timeout = float(get("AI_TIMEOUT", "60") or 60)
    except ValueError:
        timeout = 60.0
    try:
        max_tokens = int(get("AI_MAX_TOKENS", "4096") or 4096)
    except ValueError:
        max_tokens = 4096
    try:
        max_attempts = max(1, min(int(get("AI_MAX_ATTEMPTS", "2") or 2), 4))
    except ValueError:
        max_attempts = 2

    enabled = get("AI_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}
    api_key = get("OPENROUTER_API_KEY", "")
    api_key_ref = get("OPENROUTER_API_KEY_REF", "")
    if not api_key and api_key_ref:
        api_key = load_secret(api_key_ref) or ""
    mode = get("AI_MODEL_MODE", "manual").strip().lower()
    if mode not in {"auto", "manual", "router"}:
        mode = "manual"
    return AISettings(
        enabled=enabled,
        api_key=api_key,
        model=get("OPENROUTER_MODEL", "") or DEFAULT_MODEL,
        model_mode=mode,
        setup_completed=get("AI_SETUP_COMPLETED", "false").strip().lower()
        in {"1", "true", "yes", "on"},
        api_key_ref=api_key_ref,
        timeout=timeout,
        max_tokens=max_tokens,
        max_attempts=max_attempts,
        base_url=get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/"),
    )


def update_env_file(updates: dict[str, str], path: Path | None = None) -> Path:
    """Update keys in .env, preserving other lines and comments."""
    env_path = path or ENV_FILE
    env_path.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    if env_path.is_file():
        lines = env_path.read_text(encoding="utf-8").splitlines()
    remaining = dict(updates)
    output: list[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key in remaining:
                output.append(f"{key}={remaining.pop(key)}")
                continue
        output.append(line)
    for key, value in remaining.items():
        output.append(f"{key}={value}")
    env_path.write_text("\n".join(output).rstrip() + "\n", encoding="utf-8")
    try:
        env_path.chmod(0o600)
    except OSError:
        pass
    return env_path


def ai_dependencies_available() -> tuple[bool, str]:
    try:
        import langgraph  # noqa: F401
        import openai  # noqa: F401
    except ModuleNotFoundError as exc:
        return (
            False,
            f"missing package: {exc.name}. Install with: pip install -r requirements-ai.txt",
        )
    return True, "ok"


def json_dumps(data: object) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, default=str)
