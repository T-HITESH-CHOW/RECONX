"""Export discovered in-scope URLs for manual testing tools."""

from __future__ import annotations

import json
from pathlib import Path

from reconx.config.settings import Settings
from reconx.database import repositories as repo
from reconx.integrations.burp.client import BurpClient


def collect_urls(settings: Settings, scan_id: str) -> list[str]:
    scan = repo.get_scan(settings.database_url, scan_id)
    urls: list[str] = []
    for endpoint in repo.list_endpoints(settings.database_url, scan_id, limit=5000):
        urls.append(endpoint.url)
    for asset in repo.list_assets(settings.database_url, scan_id, "service"):
        if asset.value.startswith("http"):
            urls.append(asset.value)
    if scan is not None and not urls:
        base = scan.target if "://" in scan.target else f"https://{scan.target}"
        urls.append(base)
    return list(dict.fromkeys(urls))


def export_urls(settings: Settings, scan_id: str, target: str = "both") -> list[Path]:
    if target not in {"burp", "caido", "both"}:
        raise ValueError("target must be burp, caido or both")
    scan = repo.get_scan(settings.database_url, scan_id)
    if scan is None:
        raise ValueError(f"Scan not found: {scan_id}")
    urls = collect_urls(settings, scan_id)
    out_dir = settings.workspace.ensure().root / "exports"
    out_dir.mkdir(parents=True, exist_ok=True)
    outputs: list[Path] = []
    if target in {"burp", "both"}:
        path = out_dir / f"{scan_id}-burp-urls.txt"
        path.write_text("\n".join(urls) + "\n", encoding="utf-8")
        outputs.append(path)
        scope = json.loads(scan.scope_json or "{}")
        scope_path = out_dir / f"{scan_id}-burp-scope.json"
        scope_path.write_text(
            json.dumps(
                BurpClient().scope_config(scope.get("includes", []), scope.get("excludes", [])),
                indent=2,
            ),
            encoding="utf-8",
        )
        outputs.append(scope_path)
    if target in {"caido", "both"}:
        path = out_dir / f"{scan_id}-caido-urls.txt"
        path.write_text("\n".join(urls) + "\n", encoding="utf-8")
        outputs.append(path)
        sitemap = out_dir / f"{scan_id}-caido-sitemap.json"
        sitemap.write_text(
            json.dumps({"scan_id": scan_id, "target": scan.target, "urls": urls}, indent=2),
            encoding="utf-8",
        )
        outputs.append(sitemap)
    return outputs
