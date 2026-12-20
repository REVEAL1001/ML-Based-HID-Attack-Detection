"""Phase 41 monitoring-scope policy. Pure Python; unit-testable outside Windows.

This is a privacy scope filter, NOT a password field detector, verified process
identity control, or proof that excluded inputs never reached the Windows process.
"""
from __future__ import annotations
from dataclasses import dataclass
import json, re
from pathlib import Path

EXE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,95}\.exe$", re.I)
MODES = ('allow_only', 'exclude_listed')
DEFAULT_EXCLUSIONS = ('keepass.exe', 'keepassxc.exe', '1password.exe', 'bitwarden.exe')

@dataclass(frozen=True)
class ScopePolicy:
    mode: str
    apps: frozenset[str]

    def includes(self, scope: tuple[str,int] | None) -> bool:
        # Unknown foreground ALWAYS discarded; avoid collecting unknown secure contexts.
        if (not isinstance(scope, tuple) or len(scope) != 2 or not isinstance(scope[0], str)
                or not isinstance(scope[1], int) or scope[1] <= 0 or self.mode not in MODES):
            return False
        name = scope[0].casefold()
        if not EXE_RE.fullmatch(name):
            return False
        return (name in self.apps) if self.mode == 'allow_only' else (name not in self.apps)

def from_data(data: dict) -> ScopePolicy:
    if not isinstance(data, dict):
        raise ValueError('Policy must be a JSON object')
    mode = data.get('mode')
    if mode not in MODES:
        raise ValueError('Mode must be allow_only or exclude_listed')
    key = 'allowed_apps' if mode == 'allow_only' else 'excluded_apps'
    names = data.get(key)
    if not isinstance(names, list) or not 1 <= len(names) <= 100:
        raise ValueError(f'{key} must contain 1..100 executable names')
    if any(not isinstance(x,str) or not EXE_RE.fullmatch(x) for x in names):
        raise ValueError('Use only .exe basenames; paths, wildcards and process IDs are not accepted')
    normalized = [x.casefold() for x in names]
    if len(normalized) != len(set(normalized)):
        raise ValueError('Duplicate executable name')
    if mode == 'exclude_listed' and data.get('broad_scope_acknowledged') is not True:
        raise ValueError('Broad monitoring scope requires explicit privacy acknowledgment')
    return ScopePolicy(mode, frozenset(normalized))

def default_data() -> dict:
    return {'mode':'allow_only', 'allowed_apps':['notepad.exe'],
            'excluded_apps':list(DEFAULT_EXCLUSIONS), 'broad_scope_acknowledged':False}

def load_policy(path: Path) -> ScopePolicy:
    # Legacy Phase38 config migration, but preserve old restrictive behaviour.
    if not path.exists():
        return from_data(default_data())
    data = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(data, dict):
        raise ValueError("Policy must be a JSON object")
    if 'mode' not in data and 'allowed_apps' in data:
        data = dict(data, mode='allow_only')
    return from_data(data)
