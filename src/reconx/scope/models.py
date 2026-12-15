"""Authorization scope model and enforcement.

Rules:
  * inclusions allow, exclusions always win;
  * deny by default (an empty include list allows nothing);
  * private / loopback / reserved destinations are refused unless the scope
    itself contains private ranges (a deliberate lab target).
"""

from __future__ import annotations

import fnmatch
import ipaddress
import socket
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from reconx.core.errors import ScopeError

IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address
IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network

_EXTRA_RESERVED = (
    ipaddress.ip_network("100.64.0.0/10"),  # carrier-grade NAT
    ipaddress.ip_network("192.0.0.0/24"),
    ipaddress.ip_network("198.18.0.0/15"),  # benchmarking
    ipaddress.ip_network("192.0.2.0/24"),
    ipaddress.ip_network("198.51.100.0/24"),
    ipaddress.ip_network("203.0.113.0/24"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
)


def _parse_ip(value: str) -> IPAddress | None:
    try:
        return ipaddress.ip_address(value)
    except ValueError:
        return None


def _parse_network(value: str) -> IPNetwork | None:
    try:
        return ipaddress.ip_network(value, strict=False)
    except ValueError:
        return None


def extract_host(value: str) -> str:
    """Return a bare hostname or IP from a URL, host:port or bare host."""
    candidate = value.strip()
    if not candidate:
        return ""
    if "://" in candidate:
        try:
            candidate = urlsplit(candidate).hostname or ""
        except ValueError:
            return ""
    else:
        candidate = candidate.split("/", 1)[0]
        if candidate.count(":") == 1 and not candidate.startswith("["):
            host, _, port = candidate.partition(":")
            candidate = host if port.isdigit() else candidate
    candidate = candidate.strip("[]").rstrip(".").lower()
    return candidate


def is_private_ip(ip: IPAddress) -> bool:
    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        return True
    if ip.version == 4:
        return any(ip in network for network in _EXTRA_RESERVED if network.version == 4)
    return any(ip in network for network in _EXTRA_RESERVED if network.version == 6)


@dataclass(frozen=True)
class ScopeRules:
    includes: tuple[str, ...] = ()
    excludes: tuple[str, ...] = ()
    allow_private: bool = False

    def to_dict(self) -> dict:
        return {
            "includes": list(self.includes),
            "excludes": list(self.excludes),
            "allow_private": self.allow_private,
        }

    @classmethod
    def from_dict(cls, data: dict) -> ScopeRules:
        return cls(
            includes=tuple(data.get("includes", ())),
            excludes=tuple(data.get("excludes", ())),
            allow_private=bool(data.get("allow_private", False)),
        )


@dataclass
class Scope:
    rules: ScopeRules
    _include_networks: list[IPNetwork] = field(default_factory=list)
    _exclude_networks: list[IPNetwork] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._include_networks = [n for v in self.rules.includes if (n := _parse_network(v))]
        self._exclude_networks = [n for v in self.rules.excludes if (n := _parse_network(v))]

    @classmethod
    def from_rules(
        cls,
        includes: list[str] | tuple[str, ...],
        excludes: list[str] | tuple[str, ...] = (),
        allow_private: bool | None = None,
    ) -> Scope:
        cleaned_includes = tuple(dict.fromkeys(v.strip() for v in includes if v and v.strip()))
        cleaned_excludes = tuple(dict.fromkeys(v.strip() for v in excludes if v and v.strip()))
        if not cleaned_includes:
            raise ScopeError("Scope must contain at least one inclusion rule")
        if allow_private is None:
            allow_private = any(
                (net := _parse_network(value)) is not None and is_private_ip(net.network_address)
                for value in cleaned_includes
            )
        return cls(
            rules=ScopeRules(
                includes=cleaned_includes, excludes=cleaned_excludes, allow_private=allow_private
            )
        )

    @classmethod
    def from_dict(cls, data: dict) -> Scope:
        rules = ScopeRules.from_dict(data)
        return cls(rules=rules)

    def to_dict(self) -> dict:
        return self.rules.to_dict()

    # ---------------------------------------------------------------- matching

    def _match_rule(self, rule: str, host: str, ip: IPAddress | None) -> bool:
        rule_ip = _parse_ip(rule)
        if rule_ip is not None:
            return ip is not None and ip == rule_ip
        network = _parse_network(rule)
        if network is not None:
            return ip is not None and ip.version == network.version and ip in network
        rule_host = extract_host(rule)
        if not rule_host or not host:
            return False
        if "*" in rule_host:
            # "*.example.com" matches subdomains only, never the apex.
            return fnmatch.fnmatch(host, rule_host)
        return host == rule_host or host.endswith("." + rule_host)

    def _matches_excluded_network(self, ip: IPAddress) -> bool:
        return any(ip.version == n.version and ip in n for n in self._exclude_networks)

    def allows_host(self, host: str) -> bool:
        host = extract_host(host)
        if not host:
            return False
        ip = _parse_ip(host)
        if any(self._match_rule(rule, host, ip) for rule in self.rules.excludes):
            return False
        return any(self._match_rule(rule, host, ip) for rule in self.rules.includes)

    def allows(self, value: str) -> bool:
        return self.allows_host(extract_host(value))

    def target_type(self, value: str) -> str:
        host = extract_host(value)
        if _parse_ip(host) is not None:
            return "ip"
        if _parse_network(value.strip()) is not None and "/" in value:
            return "cidr"
        return "domain"

    def filter_hosts(self, hosts: list[str]) -> tuple[list[str], list[str]]:
        """Split text lines into (in_scope, dropped)."""
        allowed: list[str] = []
        dropped: list[str] = []
        for host in hosts:
            (allowed if self.allows_host(host) else dropped).append(host)
        return allowed, dropped

    # ------------------------------------------------------------- resolution

    def resolve(self, host: str) -> list[IPAddress]:
        try:
            infos = socket.getaddrinfo(host, None)
        except (socket.gaierror, UnicodeError, OSError):
            return []
        addresses: list[IPAddress] = []
        for info in infos:
            address = info[4][0]
            parsed = _parse_ip(address)
            if parsed is not None and parsed not in addresses:
                addresses.append(parsed)
        return addresses

    def check_resolved(self, host: str) -> list[str]:
        """Resolve ``host`` and refuse unsafe destinations. Returns IP strings."""
        host = extract_host(host)
        ip = _parse_ip(host)
        addresses = [ip] if ip is not None else self.resolve(host)
        if not addresses:
            raise ScopeError(f"Cannot resolve host: {host}")
        resolved: list[str] = []
        for address in addresses:
            if address is None:
                continue
            if self._matches_excluded_network(address):
                raise ScopeError(f"{host} resolves to an excluded network ({address})")
            if is_private_ip(address) and not self.rules.allow_private:
                raise ScopeError(f"{host} resolves to a private or reserved address ({address})")
            resolved.append(str(address))
        return resolved

    def check_target(self, value: str, *, dns_check: bool = True) -> str:
        """Validate an operator-supplied target. Returns the normalized host."""
        raw = value.strip()
        if not raw:
            raise ScopeError("Target is empty")
        if any(ch.isspace() for ch in raw):
            raise ScopeError("Target must not contain whitespace")
        if "://" in raw:
            try:
                scheme = urlsplit(raw).scheme.lower()
            except ValueError as exc:
                raise ScopeError(f"Invalid target URL: {raw}") from exc
            if scheme not in {"http", "https"}:
                raise ScopeError(f"Unsupported scheme: {scheme}")
        host = extract_host(raw)
        if not host:
            raise ScopeError(f"Cannot extract a host from: {value}")
        if _parse_ip(host) is not None:
            if not self.rules.allow_private and is_private_ip(_parse_ip(host)):
                raise ScopeError(f"Private address is not allowed: {raw}")
            return host
        if net := _parse_network(raw):
            if not self.rules.allow_private and is_private_ip(net.network_address):
                raise ScopeError(f"Private range is not allowed: {raw}")
            return str(net)
        if not self.allows_host(host):
            raise ScopeError(f"Target is out of scope: {host}")
        if dns_check:
            self.check_resolved(host)
        return host
