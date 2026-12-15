from __future__ import annotations

import pytest

from reconx.core.errors import ScopeError
from reconx.scope.models import Scope, ScopeRules, extract_host, is_private_ip


def test_extract_host_forms():
    assert extract_host("https://api.example.com:8443/path?x=1") == "api.example.com"
    assert extract_host("example.com:80") == "example.com"
    assert extract_host("EXAMPLE.com.") == "example.com"
    assert extract_host("10.0.0.5") == "10.0.0.5"
    assert extract_host("") == ""
    assert extract_host("http://[127.0.0.1]/") == ""


def test_deny_by_default():
    with pytest.raises(ScopeError):
        Scope.from_rules([])


def test_include_allows_apex_and_subdomains():
    scope = Scope.from_rules(["example.com"], allow_private=False)
    assert scope.allows_host("example.com")
    assert scope.allows_host("deep.api.example.com")
    assert not scope.allows_host("example.com.evil.test")
    assert not scope.allows_host("notexample.com")


def test_exclusions_always_win():
    scope = Scope.from_rules(["example.com", "*.example.com"], ["admin.example.com"])
    assert scope.allows_host("www.example.com")
    assert not scope.allows_host("admin.example.com")
    assert not scope.allows_host("deep.admin.example.com")


def test_wildcard_does_not_match_apex():
    scope = Scope.from_rules(["*.example.com"])
    assert scope.allows_host("www.example.com")
    assert not scope.allows_host("example.com")


def test_glob_label():
    scope = Scope.from_rules(["api-*.example.com"])
    assert scope.allows_host("api-staging.example.com")
    assert not scope.allows_host("www.example.com")


def test_cidr_and_ip_rules():
    scope = Scope.from_rules(["10.10.0.0/24"], allow_private=True)
    assert scope.allows_host("10.10.0.7")
    assert not scope.allows_host("10.10.1.7")
    assert is_private_ip(__import__("ipaddress").ip_address("10.10.0.7"))


def test_private_targets_need_explicit_permission():
    scope = Scope.from_rules(["example.com"], allow_private=False)
    with pytest.raises(ScopeError):
        scope.check_target("127.0.0.1")
    lab = Scope.from_rules(["127.0.0.1"], allow_private=True)
    assert lab.check_target("127.0.0.1") == "127.0.0.1"


def test_private_builtin_scope_detection():
    scope = Scope.from_rules(["192.168.56.0/24"])
    assert scope.rules.allow_private is True


def test_filter_hosts_reports_drops():
    scope = Scope.from_rules(["example.com"])
    allowed, dropped = scope.filter_hosts(["a.example.com", "evil.test", "example.com"])
    assert allowed == ["a.example.com", "example.com"]
    assert dropped == ["evil.test"]


def test_unsupported_scheme_rejected():
    scope = Scope.from_rules(["example.com"])
    with pytest.raises(ScopeError):
        scope.check_target("file:///etc/passwd")
    with pytest.raises(ScopeError):
        scope.check_target("http://[127.0.0.1]/")


def test_check_target_can_skip_dns_check(monkeypatch):
    scope = Scope.from_rules(["example.com"])

    def fail(host):
        raise AssertionError("DNS check should be skipped")

    monkeypatch.setattr(scope, "check_resolved", fail)
    assert scope.check_target("example.com", dns_check=False) == "example.com"


def test_scope_roundtrip():
    rules = ScopeRules(includes=("example.com",), excludes=("x.example.com",), allow_private=False)
    restored = Scope.from_dict(rules.to_dict())
    assert restored.to_dict() == rules.to_dict()
