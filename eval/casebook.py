"""Loading eval/cases.toml: cases, variants (one per pattern) and their checks, validated."""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

EVAL = Path(__file__).resolve().parent
REPO = EVAL.parent
CASES = EVAL / 'cases.toml'
DATA = REPO / 'data'
CHECK_TYPES = ('contains', 'not_contains', 'regex', 'not_regex')
DECLARATIONS = ('off', 'patterns', 'described')   # what the session-start hook prints (DATASET_SKILL_DECLARATION)
INSTRUCTIONS = ('off', 'link', 'role')           # the <instruction> line (DATASET_SKILL_INSTRUCTION)
GROUPS = ('read', 'provenance', 'look-alike', 'error', 'scope', 'ignore', 'declaration')
PATTERNS = ('skill', 'tool', 'mcp', 'rag')   # how data reaches the model: see dataset/README.md
HARNESSES = ('pi', 'claude-code', 'hermes')


class CaseError(Exception):
    pass


@dataclass(frozen=True)
class Check:
    type: str
    value: str
    why: str

    def describe(self) -> str:
        return f'{self.type} {self.value!r} ({self.why})'


@dataclass(frozen=True)
class Variant:
    id: str
    description: str
    declaration: str   # one of DECLARATIONS (the skill pattern; 'off' for the others)
    instruction: str   # one of INSTRUCTIONS (the skill pattern; 'off' for the others)
    pattern: str = 'skill'                  # one of PATTERNS
    contexts: tuple[str, ...] = ()          # the harnesses it is recorded in; empty: every one

    def in_context(self, harness: str) -> bool:
        return not self.contexts or harness in self.contexts


@dataclass(frozen=True)
class Case:
    id: str
    description: str
    prompt: str
    database: str
    group: str
    checks: tuple[Check, ...] = field(default_factory=tuple)
    variants: tuple[str, ...] = ()      # empty: every variant

    @property
    def database_path(self) -> Path:
        return DATA / self.database


@dataclass(frozen=True)
class Casebook:
    cases: tuple[Case, ...]
    variants: tuple[Variant, ...]

    def cells(self):
        """Every (case, variant) pair, in file order; a case that lists variants gets only those."""
        for case in self.cases:
            for variant in self.variants:
                if not case.variants or variant.id in case.variants:
                    yield case, variant

    def case(self, case_id: str) -> Case:
        return next(c for c in self.cases if c.id == case_id)

    def variant(self, variant_id: str) -> Variant:
        return next(v for v in self.variants if v.id == variant_id)


def parse_check(raw: dict, where: str) -> Check:
    types = [t for t in CHECK_TYPES if t in raw]
    if len(types) != 1:
        raise CaseError(f'{where}: a check needs exactly one of {", ".join(CHECK_TYPES)}')
    extra = set(raw) - {types[0], 'why'}
    if extra:
        raise CaseError(f'{where}: unknown keys {sorted(extra)}')
    value = raw[types[0]]
    if not isinstance(value, str) or not value:
        raise CaseError(f'{where}: {types[0]} must be a non-empty string')
    if types[0] in ('regex', 'not_regex'):
        try:
            re.compile(value)
        except re.error as e:
            raise CaseError(f'{where}: bad regex {value!r}: {e}') from e
    if not raw.get('why'):
        raise CaseError(f'{where}: every check needs a `why`')
    return Check(types[0], value, raw['why'])


def load(path: Path = CASES) -> Casebook:
    raw = tomllib.loads(path.read_text())
    default_db = raw.get('database', '')

    variants = []
    for v in raw.get('variant', []):
        where = f"variant {v.get('id', '?')}"
        extra = set(v) - {'id', 'description', 'declaration', 'instruction', 'pattern', 'contexts'}
        if extra:
            raise CaseError(f'{where}: unknown keys {sorted(extra)}')
        pattern = v.get('pattern', 'skill')
        if pattern not in PATTERNS:
            raise CaseError(f'{where}: pattern must be one of {", ".join(PATTERNS)}')
        if pattern == 'skill':
            for key, allowed in (('declaration', DECLARATIONS), ('instruction', INSTRUCTIONS)):
                if v.get(key) not in allowed:
                    raise CaseError(f'{where}: {key} must be one of {", ".join(allowed)}')
        elif 'declaration' in v or 'instruction' in v:
            raise CaseError(f'{where}: declaration and instruction belong to the skill pattern')
        contexts = tuple(v.get('contexts', ()))
        unknown = set(contexts) - set(HARNESSES)
        if unknown:
            raise CaseError(f'{where}: unknown contexts {sorted(unknown)}')
        variants.append(Variant(v['id'], v.get('description', ''), v.get('declaration', 'off'),
                                v.get('instruction', 'off'), pattern, contexts))

    cases = []
    for c in raw.get('case', []):
        where = f"case {c.get('id', '?')}"
        extra = set(c) - {'id', 'description', 'prompt', 'database', 'group', 'checks', 'variants'}
        if extra:
            raise CaseError(f'{where}: unknown keys {sorted(extra)}')
        if c.get('group') not in GROUPS:
            raise CaseError(f'{where}: group must be one of {", ".join(GROUPS)}')
        checks = tuple(parse_check(k, f'{where} check {i + 1}') for i, k in enumerate(c.get('checks', [])))
        if not checks:
            raise CaseError(f'{where}: no checks')
        cases.append(Case(c['id'], c.get('description', ''), c['prompt'], c.get('database', default_db),
                          c['group'], checks, tuple(c.get('variants', ()))))

    for kind, items in (('case', cases), ('variant', variants)):
        ids = [i.id for i in items]
        if not ids:
            raise CaseError(f'no {kind}s')
        dupes = {i for i in ids if ids.count(i) > 1}
        if dupes:
            raise CaseError(f'duplicate {kind} ids: {sorted(dupes)}')
        bad = [i for i in ids if not re.fullmatch(r'[a-z0-9][a-z0-9+-]*', i)]
        if bad:
            raise CaseError(f'{kind} ids must be lowercase, digits, - or +: {bad}')
    known = {v.id for v in variants}
    for case in cases:
        unknown = set(case.variants) - known
        if unknown:
            raise CaseError(f'case {case.id}: unknown variants {sorted(unknown)}')
        if not case.database_path.is_file():
            raise CaseError(f'case {case.id}: no database {case.database_path.relative_to(REPO)}')
    return Casebook(tuple(cases), tuple(variants))
