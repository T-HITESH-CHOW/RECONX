"""Report generation: all formats, evidence links and coverage notes."""

from __future__ import annotations

import json

from reconx.database import repositories as repo
from reconx.reporting.generator import generate_report
from reconx.scope.models import Scope


def _seed(settings):
    scope = Scope.from_rules(["example.com"], allow_private=True)
    scan = repo.create_scan(
        settings.database_url,
        target="example.com",
        target_type="domain",
        scope=scope.to_dict(),
        authorization_note="ticket-1",
    )
    repo.upsert_asset(
        settings.database_url,
        scan.id,
        kind="subdomain",
        value="www.example.com",
        source="subfinder",
    )
    repo.upsert_finding(
        settings.database_url,
        scan.id,
        source="nuclei",
        title="Example issue (demo)",
        target="https://www.example.com/",
        severity="high",
        evidence={"template_id": "demo"},
    )
    return scan


def test_generate_report_writes_and_registers_all_formats(settings):
    scan = _seed(settings)
    outputs = generate_report(settings, scan.id, "all")
    assert set(outputs) == {"markdown", "html", "json"}
    for path in outputs.values():
        assert path.is_file()

    payload = json.loads(outputs["json"].read_text(encoding="utf-8"))
    assert payload["scan"]["id"] == scan.id
    assert payload["findings"][0]["severity"] == "high"
    assert payload["coverage_note"]

    markdown = outputs["markdown"].read_text(encoding="utf-8")
    assert "Coverage and limitations" in markdown
    assert "not confirmed" in markdown

    artifacts = [
        artifact
        for artifact in repo.list_artifacts(settings.database_url, scan.id)
        if artifact.kind == "report"
    ]
    assert len(artifacts) == 3
    assert {artifact.mime for artifact in artifacts} == {
        "text/markdown",
        "text/html",
        "application/json",
    }


def test_generate_report_single_format(settings):
    scan = _seed(settings)
    outputs = generate_report(settings, scan.id, "json")
    assert list(outputs) == ["json"]
    assert outputs["json"].suffix == ".json"
