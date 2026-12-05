#!/usr/bin/env python3
"""
scan_personal.py — fail if recordings contain personal details of the machine they came from.

Run on every recording before it is committed (the repository is public):

    python3 eval/harness/scan_personal.py eval/*/contexts/**/*.json

It looks for:
  - the current user's home directory and username
  - this machine's hostname (short and fully qualified)
  - email addresses, except a short allow-list of addresses harnesses put in their own prompts
  - things shaped like API keys or tokens
  - any extra terms listed in eval/harness/scan.local.toml (gitignored), under `forbid = [...]`:
    names of your other machines, your real name, anything else that must not be published

Exit status 1 and one line per finding if anything is found; 0 and nothing otherwise.
"""

from __future__ import annotations

import getpass
import os
import re
import socket
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

LOCAL_TERMS = Path(__file__).resolve().parent / 'scan.local.toml'

ALLOWED_EMAILS = {
    'noreply@anthropic.com',   # Claude Code's commit attribution instructions
}
EMAIL = re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}')
SECRETS = [
    ('Anthropic API key', re.compile(r'sk-ant-[A-Za-z0-9_-]{10,}')),
    ('OpenAI-style API key', re.compile(r'\bsk-[A-Za-z0-9]{20,}')),
    ('GitHub token', re.compile(r'\b(?:ghp|gho|ghu|ghs|ghr|github_pat)_[A-Za-z0-9_]{20,}')),
    ('AWS access key', re.compile(r'\bAKIA[0-9A-Z]{16}\b')),
    ('private key', re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----')),
]


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    kind: str
    text: str

    def __str__(self) -> str:
        return f'{self.path}:{self.line}: {self.kind}: {self.text}'


def word(term: str) -> re.Pattern[str]:
    """A term as a whole word, case-insensitive (so `cove` does not match `alcove`)."""
    return re.compile(r'(?<![A-Za-z0-9])' + re.escape(term) + r'(?![A-Za-z0-9])', re.I)


def local_terms(path: Path = LOCAL_TERMS) -> list[str]:
    try:
        return [str(t) for t in tomllib.loads(path.read_text()).get('forbid', []) if str(t).strip()]
    except FileNotFoundError:
        return []


def machine_terms() -> list[tuple[str, re.Pattern[str]]]:
    """(kind, pattern) for details of the machine and user running the scan."""
    terms: list[tuple[str, re.Pattern[str]]] = []
    home = os.path.expanduser('~')
    if home and home != '/':
        terms.append(('home directory', re.compile(re.escape(home))))
    try:
        user = getpass.getuser()
    except Exception:  # noqa: BLE001 - no user name available
        user = ''
    if len(user) >= 3 and user not in ('root', 'user', 'runner'):
        terms.append(('username', word(user)))
    for host in {socket.gethostname(), socket.getfqdn()}:
        short = host.split('.')[0]
        for h in {host, short}:
            if len(h) >= 3 and h not in ('localhost', 'localhost.localdomain'):
                terms.append(('hostname', word(h)))
    return terms


def scan_text(text: str, path: str, terms: list[tuple[str, re.Pattern[str]]]) -> list[Finding]:
    findings = []
    for number, line in enumerate(text.splitlines(), 1):
        for kind, pattern in terms:
            for m in pattern.finditer(line):
                findings.append(Finding(path, number, kind, m.group(0)))
        for m in EMAIL.finditer(line):
            if m.group(0).lower() not in ALLOWED_EMAILS:
                findings.append(Finding(path, number, 'email address', m.group(0)))
        for kind, pattern in SECRETS:
            for m in pattern.finditer(line):
                findings.append(Finding(path, number, kind, m.group(0)[:12] + '...'))
    return findings


def scan_paths(paths: list[str], extra: list[str] | None = None) -> list[Finding]:
    terms = machine_terms() + [('forbidden term', word(t)) for t in (local_terms() if extra is None else extra)]
    findings = []
    for p in paths:
        findings += scan_text(Path(p).read_text(errors='replace'), p, terms)
    return findings


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    findings = scan_paths(argv)
    for f in findings:
        print(f)
    return 1 if findings else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
