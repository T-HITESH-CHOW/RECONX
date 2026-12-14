#!/usr/bin/env python3
"""Fake external tool used by the test suite.

Copy this file into a temporary bin directory under the name of a real tool.
It never touches the network. Behaviour switches:

    FAKE_FAIL=1     exit 3 with an error on stderr
    FAKE_HANG=1     sleep, to test timeouts
    FAKE_TRUNCATE=1 print a very large line, to test output limits
    FAKE_NESTED=1   spawn a child process, to test process-group termination
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

NAME = Path(sys.argv[0]).name
ARGS = sys.argv[1:]


def emit(payload: dict) -> None:
    print(json.dumps(payload), flush=True)


def flag(*names: str) -> str | None:
    for index, arg in enumerate(ARGS):
        if arg in names and index + 1 < len(ARGS):
            return ARGS[index + 1]
    return None


def main() -> int:
    if os.environ.get("FAKE_HANG"):
        if os.environ.get("FAKE_NESTED"):
            subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
        print("partial output", flush=True)
        time.sleep(120)
        return 0

    version_request = any(arg in {"-version", "--version", "-V"} for arg in ARGS) or (
        ARGS and ARGS[0] == "version"
    )
    if version_request:
        print(f"{NAME} v9.0.0")
        return 0

    if os.environ.get("FAKE_FAIL"):
        print(f"{NAME}: simulated failure", file=sys.stderr)
        return 3

    if os.environ.get("FAKE_FAIL_STDOUT"):
        print(f"{NAME}: failure printed on stdout")
        return 1

    if os.environ.get("FAKE_TRUNCATE"):
        print("x" * 200_000, flush=True)
        return 0

    target = "example.com"
    domain_flag = flag("-d")
    if domain_flag and "." in domain_flag:
        target = domain_flag

    if NAME.startswith("subfinder"):
        emit({"host": f"www.{target}", "source": "fake"})
        emit({"host": f"api.{target}", "source": "fake"})
        emit({"host": "out-of-scope.test", "source": "fake"})
        print("noise that is not json", flush=True)
        return 0

    if NAME.startswith("dnsx"):
        emit(
            {
                "host": f"www.{target}",
                "a": ["93.184.216.34"],
                "cname": [f"edge.{target}"],
                "status_code": "NOERROR",
            }
        )
        emit({"host": f"api.{target}", "a": ["93.184.216.35"]})
        return 0

    if NAME.startswith("httpx"):
        emit(
            {
                "url": f"https://www.{target}/",
                "host": f"www.{target}",
                "input": f"www.{target}",
                "scheme": "https",
                "port": "443",
                "status_code": 200,
                "title": "Fake site",
                "content_type": "text/html",
                "webserver": "nginx",
                "tech": ["nginx", "React"],
                "method": "GET",
            }
        )
        emit(
            {
                "url": f"https://api.{target}/v1",
                "host": f"api.{target}",
                "scheme": "https",
                "port": "443",
                "status_code": 401,
                "content_type": "application/json",
                "tech": ["FastAPI"],
            }
        )
        return 0

    if NAME.startswith("waymore"):
        out = flag("-oU")
        if out:
            Path(out).parent.mkdir(parents=True, exist_ok=True)
            Path(out).write_text(
                "\n".join(
                    [
                        f"https://www.{target}/old",
                        f"https://api.{target}/v0/users?id=1",
                        "https://out-of-scope.test/x",
                        "not-a-url",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
        return 0

    if NAME.startswith("katana"):
        emit(
            {
                "timestamp": "2026-01-01T00:00:00Z",
                "request": {"method": "GET", "endpoint": f"https://www.{target}/login"},
                "response": {"status_code": 200},
                "source": "html",
            }
        )
        emit(
            {
                "request": {"method": "POST", "endpoint": f"https://www.{target}/api/login"},
                "response": {"status_code": 405},
            }
        )
        return 0

    if NAME.startswith("gowitness"):
        out = flag("--write-jsonl-file")
        if out:
            Path(out).parent.mkdir(parents=True, exist_ok=True)
            Path(out).write_text(
                json.dumps(
                    {
                        "url": f"https://www.{target}/",
                        "filename": "shot-1.png",
                        "title": "Fake site",
                        "response_code": 200,
                    }
                )
                + "\n",
                encoding="utf-8",
            )
        return 0

    if NAME.startswith("ffuf"):
        out = flag("-o")
        payload = {
            "results": [
                {"input": {"FUZZ": "admin"}, "status": 200, "length": 1234, "words": 10},
                {"input": {"FUZZ": "backup"}, "status": 403, "length": 42, "words": 2},
            ]
        }
        if out:
            Path(out).parent.mkdir(parents=True, exist_ok=True)
            Path(out).write_text(json.dumps(payload), encoding="utf-8")
        return 0

    if NAME.startswith("nuclei"):
        emit(
            {
                "template-id": "fake-misconfig",
                "info": {"name": "Fake misconfiguration", "severity": "medium"},
                "matched-at": f"https://www.{target}/",
                "type": "http",
            }
        )
        return 0

    print(f"{NAME}: no fake behaviour", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
