# Security policy

## Authorized use only

RECONX is a security testing tool. You must have written permission before you use it
against any system. You are responsible for staying inside the scope you were given.
RECONX records the authorization reference you provide and enforces the scope you
configure, but it cannot verify your legal authority.

Do not use RECONX for unauthorized access, denial of service, credential attacks, or
evasion.

## Reporting a vulnerability

Open a private security advisory on the GitHub repository, or contact the maintainer
directly. Do not open a public issue for a vulnerability.

Please include:

- RECONX version and commit
- operating system and Python version
- exact steps to reproduce
- impact
- whether secrets, scope enforcement, or approval gates are affected

You will get an acknowledgement, a fix plan, and credit in the changelog unless you ask
otherwise.

## Scope of this policy

In scope:

- the RECONX source code and its dependencies as used here
- scope enforcement bypasses
- command construction and injection
- secret leakage in logs, artifacts, reports or the TUI
- approval-gate bypasses (ffuf, nuclei, AI proposals, retries)

Out of scope:

- vulnerabilities in third-party tools RECONX invokes (report them upstream)
- issues that require an already-compromised host
- the fact that RECONX sends traffic to the target you configured

## Security design summary

- no shell execution; argv lists only; `shell=True` is absent and tested
- scope checked before every run and on every parsed asset
- private and reserved destinations refused by default
- timeouts, output caps, process-group termination
- secrets only in `.env` (mode 600), redacted from logs, never in SQLite
- active tools and every AI proposal need an operator approval row
- append-only events, attempts and approvals
- CI runs `tools/ci_security.py`, which fails on committed secret patterns, on a tracked
  `.env`, and on unsafe shell calls; it prints only path, line and rule name
- tests that guard the guard: fake credentials are generated at test time, never stored

Details: [docs/security-model.md](docs/security-model.md).
