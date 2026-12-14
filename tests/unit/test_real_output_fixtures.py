"""Parsing regression tests built from real latest-stable tool output.

These are fixture tests. They do not execute the external tools; the live
captures were made on 2026-12-14 against a local HTTP lab (and example.com for
subfinder/dnsx).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from reconx.core.runner import RunOutcome
from reconx.scope.models import Scope
from reconx.tools.base import ToolContext
from reconx.tools.dnsx import DnsxAdapter
from reconx.tools.ffuf import FfufAdapter
from reconx.tools.gowitness import GowitnessAdapter
from reconx.tools.httpx import HttpxAdapter
from reconx.tools.katana import KatanaAdapter
from reconx.tools.nuclei import NucleiAdapter
from reconx.tools.subfinder import SubfinderAdapter

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "real_output"


def read(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def context(tmp_path: Path, target: str = "http://127.0.0.1:8765/") -> ToolContext:
    scope = Scope.from_rules(["127.0.0.1", "example.com", "www.example.com"])
    return ToolContext("scan", target, scope, tmp_path, options={"url": target})


def test_subfinder_uses_host_from_url_target(tmp_path):
    ctx = context(tmp_path, "http://example.com")
    argv = SubfinderAdapter(None).build_argv(ctx)
    assert argv[argv.index("-d") + 1] == "example.com"


def test_subfinder_2_17_output(tmp_path):
    result = SubfinderAdapter(None).parse(
        context(tmp_path, "example.com"), RunOutcome(argv=[], stdout=read("subfinder-2.17.0.jsonl"))
    )
    assert [asset.value for asset in result.assets] == ["wscreencc-vps.example.com"]
    assert result.assets[0].data["sources"] == "crtname"


def test_dnsx_1_3_1_output(tmp_path):
    result = DnsxAdapter(None).parse(
        context(tmp_path), RunOutcome(argv=[], stdout=read("dnsx-1.3.1.jsonl"))
    )
    assert result.metrics["addresses"] == 4
    assert any(asset.kind == "ip" and asset.value == "104.20.23.154" for asset in result.assets)


def test_httpx_1_13_1_output(tmp_path):
    result = HttpxAdapter(None).parse(
        context(tmp_path), RunOutcome(argv=[], stdout=read("httpx-1.13.1.jsonl"))
    )
    assert result.metrics == {"live": 1}
    assert result.endpoints[0].url == "http://127.0.0.1:8765/"
    assert result.endpoints[0].status_code == 200
    assert any(
        asset.kind == "technology" and asset.value == "Python:3.14.10" for asset in result.assets
    )


def test_katana_1_9_0_output(tmp_path):
    result = KatanaAdapter(None).parse(
        context(tmp_path), RunOutcome(argv=[], stdout=read("katana-1.9.0.jsonl"))
    )
    assert result.metrics == {"endpoints": 1}
    assert result.endpoints[0].url == "http://127.0.0.1:8765/"
    assert result.endpoints[0].method == "GET"


def test_gowitness_3_2_2_uses_file_name_field(tmp_path):
    ctx = context(tmp_path)
    ctx.inputs_dir.mkdir(parents=True, exist_ok=True)
    (ctx.inputs_dir / "gowitness.jsonl").write_text(read("gowitness-3.2.2.jsonl"), encoding="utf-8")
    result = GowitnessAdapter(None).parse(ctx, RunOutcome(argv=[], stdout=""))
    assert result.metrics == {"screenshots": 1}
    assert result.assets[0].data["screenshot"] == "http---127.0.0.1-8765-.jpeg"


def test_ffuf_2_3_0_output(tmp_path):
    ctx = context(tmp_path, "http://127.0.0.1:8765")
    ctx.inputs_dir.mkdir(parents=True, exist_ok=True)
    (ctx.inputs_dir / "ffuf.json").write_text(read("ffuf-2.3.0.json"), encoding="utf-8")
    result = FfufAdapter(None).parse(ctx, RunOutcome(argv=[], stdout=""))
    assert result.metrics == {"matches": 2}
    assert {endpoint.url for endpoint in result.endpoints} == {
        "http://127.0.0.1:8765/admin",
        "http://127.0.0.1:8765/login",
    }


def test_nuclei_3_11_1_output(tmp_path):
    result = NucleiAdapter(None).parse(
        context(tmp_path), RunOutcome(argv=[], stdout=read("nuclei-3.11.1.jsonl"))
    )
    assert result.metrics == {"findings": 1}
    finding = result.findings[0]
    assert finding.severity == "medium"
    assert finding.evidence["template_id"] == "reconx-local-marker"


def test_every_fixture_is_valid_json_or_jsonl():
    for path in FIXTURES.iterdir():
        text = path.read_text(encoding="utf-8")
        if path.suffix == ".json":
            json.loads(text)
            continue
        for line in text.splitlines():
            if line.strip():
                json.loads(line)


@pytest.mark.parametrize("name", ["httpx-1.13.1.jsonl", "katana-1.9.0.jsonl"])
def test_jsonl_fixtures_are_not_empty(name):
    assert read(name).strip()
