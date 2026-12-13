from __future__ import annotations

import json
from pathlib import Path

import pytest

from reconx.core.runner import Runner, RunOutcome
from reconx.scope.models import Scope
from reconx.tools.base import ToolContext
from reconx.tools.dnsx import DnsxAdapter
from reconx.tools.ffuf import FfufAdapter
from reconx.tools.gowitness import GowitnessAdapter
from reconx.tools.httpx import HttpxAdapter
from reconx.tools.katana import KatanaAdapter
from reconx.tools.nuclei import NucleiAdapter
from reconx.tools.registry import ADAPTERS, ToolRegistry
from reconx.tools.subfinder import SubfinderAdapter
from reconx.tools.waymore import WaymoreAdapter


@pytest.fixture
def scope():
    return Scope.from_rules(["example.com"], allow_private=False)


@pytest.fixture
def ctx(tmp_path: Path, scope):
    return ToolContext(
        scan_id="scan_test",
        target="example.com",
        scope=scope,
        work_dir=tmp_path / "work",
        timeout=10,
        options={
            "targets": ["www.example.com"],
            "wordlist": "/tmp/words.txt",
            "url": "https://www.example.com",
        },
    )


def registry():
    return ToolRegistry(Runner(), {})


def test_all_documented_tools_have_adapters():
    assert set(ADAPTERS) == {
        "subfinder",
        "dnsx",
        "httpx",
        "waymore",
        "katana",
        "gowitness",
        "ffuf",
        "nuclei",
    }


def test_subfinder_parse_filters_scope(ctx):
    stdout = "\n".join(
        [
            json.dumps({"host": "www.example.com", "source": "crtsh"}),
            json.dumps({"host": "OUT.example.com.", "source": "fake"}),
            json.dumps({"host": "evil.test"}),
            "stderr noise",
        ]
    )
    result = SubfinderAdapter(Runner()).parse(ctx, RunOutcome(argv=[], stdout=stdout))
    values = {asset.value for asset in result.assets}
    assert values == {"www.example.com", "out.example.com"}
    assert result.metrics["hosts"] == 2
    assert any("out-of-scope" in warning for warning in result.warnings)


def test_subfinder_argv_is_safe(ctx):
    argv = SubfinderAdapter(Runner()).build_argv(ctx)
    assert argv[0] == "subfinder"
    assert "-json" in argv and ctx.target in argv
    assert not any(ch in part for part in argv for ch in (";", "|", "$("))


def test_dnsx_argv_uses_target_list_not_wordlist(ctx):
    argv = DnsxAdapter(Runner()).build_argv(ctx)
    assert argv[0] == "dnsx"
    assert "-l" in argv and "-w" not in argv
    input_path = Path(argv[argv.index("-l") + 1])
    assert input_path.is_file()
    assert "www.example.com" in input_path.read_text(encoding="utf-8")


def test_dnsx_argv_falls_back_to_domain(tmp_path: Path, scope):
    empty = ToolContext("s", "example.com", scope, tmp_path, options={})
    argv = DnsxAdapter(Runner()).build_argv(empty)
    assert argv[1:3] == ["-d", "example.com"]


def test_gowitness_enables_the_jsonl_writer(ctx):
    argv = GowitnessAdapter(Runner()).build_argv(ctx)
    assert "scan" in argv and "file" in argv
    assert "--write-jsonl" in argv
    assert "--write-jsonl-file" in argv
    assert "--no-log-color" in argv


def test_httpx_spec_accepts_the_kali_toolkit_name():
    from reconx.tools.specs import HTTPX

    assert "httpx-toolkit" in HTTPX.binaries


def test_dnsx_parse_builds_ip_relations(ctx):
    stdout = json.dumps(
        {"host": "www.example.com", "a": ["93.184.216.34"], "cname": ["edge.example.com"]}
    )
    result = DnsxAdapter(Runner()).parse(ctx, RunOutcome(argv=[], stdout=stdout))
    kinds = {asset.kind for asset in result.assets}
    assert "ip" in kinds
    assert ("www.example.com", "93.184.216.34", "resolves_to") in result.relations


def test_httpx_parse_services_technologies_endpoints(ctx):
    stdout = "\n".join(
        [
            json.dumps(
                {
                    "url": "https://www.example.com/",
                    "host": "www.example.com",
                    "scheme": "https",
                    "port": "443",
                    "status_code": 200,
                    "content_type": "text/html",
                    "tech": ["nginx"],
                }
            ),
            json.dumps({"url": "https://evil.test/", "host": "evil.test", "status_code": 200}),
        ]
    )
    result = HttpxAdapter(Runner()).parse(ctx, RunOutcome(argv=[], stdout=stdout))
    assert len(result.endpoints) == 1
    assert result.endpoints[0].status_code == 200
    assert any(asset.kind == "technology" for asset in result.assets)
    assert result.metrics["live"] == 1


def test_waymore_reads_file(ctx):
    path = ctx.inputs_dir / "waymore-urls.txt"
    path.write_text(
        "https://www.example.com/old\nhttps://evil.test/x\nhttps://www.example.com/new\n",
        encoding="utf-8",
    )
    result = WaymoreAdapter(Runner()).parse(ctx, RunOutcome(argv=[], stdout=""))
    urls = [endpoint.url for endpoint in result.endpoints]
    assert urls == ["https://www.example.com/old", "https://www.example.com/new"]


def test_katana_parse(ctx):
    stdout = json.dumps(
        {
            "request": {"method": "get", "endpoint": "https://www.example.com/login"},
            "response": {"status_code": 200},
        }
    )
    result = KatanaAdapter(Runner()).parse(ctx, RunOutcome(argv=[], stdout=stdout))
    assert result.endpoints[0].method == "GET"
    assert result.endpoints[0].status_code == 200


def test_gowitness_parse_reads_jsonl(ctx):
    path = ctx.inputs_dir / "gowitness.jsonl"
    path.write_text(
        json.dumps({"url": "https://www.example.com/", "filename": "1.png"}) + "\n",
        encoding="utf-8",
    )
    adapter = GowitnessAdapter(Runner())
    result = adapter.parse(ctx, RunOutcome(argv=[], stdout=""))
    assert result.metrics["screenshots"] == 1
    assert result.assets[0].data["screenshot"] == "1.png"


def test_ffuf_reads_json(ctx, tmp_path: Path):
    adapter = FfufAdapter(Runner())
    out = adapter.output_path(ctx)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps({"results": [{"input": {"FUZZ": "admin"}, "status": 200, "length": 5}]}),
        encoding="utf-8",
    )
    result = adapter.parse(ctx, RunOutcome(argv=[], stdout=""))
    assert result.endpoints[0].url == "https://www.example.com/admin"
    assert result.endpoints[0].status_code == 200


def test_ffuf_requires_wordlist(tmp_path: Path, scope):
    ctx = ToolContext("s", "example.com", scope, tmp_path, options={})
    with pytest.raises(ValueError, match="wordlist"):
        FfufAdapter(Runner()).build_argv(ctx)


def test_nuclei_findings_are_observed_not_confirmed(ctx):
    stdout = json.dumps(
        {
            "template-id": "cve-2020-1234",
            "info": {"name": "Example issue", "severity": "high"},
            "matched-at": "https://www.example.com/",
        }
    )
    result = NucleiAdapter(Runner()).parse(ctx, RunOutcome(argv=[], stdout=stdout))
    assert result.findings[0].severity == "high"
    assert result.findings[0].evidence["template_id"] == "cve-2020-1234"


def test_parsers_tolerate_garbage(ctx):
    for adapter in (SubfinderAdapter(Runner()), DnsxAdapter(Runner()), HttpxAdapter(Runner())):
        result = adapter.parse(ctx, RunOutcome(argv=[], stdout="{not json}\n\x00garbage"))
        assert result.assets == []


def test_requires_approval_flags():
    assert FfufAdapter.requires_approval is True
    assert NucleiAdapter.requires_approval is True
    assert SubfinderAdapter.requires_approval is False
