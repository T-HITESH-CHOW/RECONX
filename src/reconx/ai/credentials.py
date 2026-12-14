"""Credential storage for the OpenRouter API key.

Prefer the OS keyring when a usable backend is installed. The fallback is the
existing `.env` file, written with mode 0600. Secret values are never included
in errors or return values other than the resolved key.
"""

from __future__ import annotations

import importlib.util

KEYRING_SERVICE = "reconx-openrouter"
KEYRING_USERNAME = "default"
KEYRING_PREFIX = "keyring:"


def keyring_available() -> bool:
    if importlib.util.find_spec("keyring") is None:
        return False
    try:
        import keyring

        backend = keyring.get_keyring()
    except Exception:  # noqa: BLE001 - optional dependency/backend
        return False
    module = type(backend).__module__.lower()
    name = type(backend).__name__.lower()
    # keyring's fail backend is present when no real store exists. Do not use it.
    return "fail" not in module and "fail" not in name


def store_secret(secret: str) -> tuple[str, str]:
    """Return (reference, plaintext). One of them is empty.

    The caller must write the plaintext to a 0600 file only when no reference
    can be created. A failed keyring operation never falls back silently to a
    world-readable location.
    """
    if not secret:
        return "", ""
    if not keyring_available():
        return "", secret
    try:
        import keyring

        keyring.set_password(KEYRING_SERVICE, KEYRING_USERNAME, secret)
        stored = keyring.get_password(KEYRING_SERVICE, KEYRING_USERNAME)
    except Exception:  # noqa: BLE001 - optional backend
        return "", secret
    if stored != secret:
        return "", secret
    return f"{KEYRING_PREFIX}{KEYRING_USERNAME}", ""


def load_secret(reference: str) -> str | None:
    if not reference.startswith(KEYRING_PREFIX):
        return None
    if not keyring_available():
        return None
    try:
        import keyring

        username = reference.removeprefix(KEYRING_PREFIX) or KEYRING_USERNAME
        return keyring.get_password(KEYRING_SERVICE, username) or None
    except Exception:  # noqa: BLE001 - optional backend
        return None
