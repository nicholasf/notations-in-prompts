"""Loading a dataset's cases.toml (eval/{id}/cases.toml): cases, variants (one per pattern) and their checks, validated."""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

EVAL = Path(__file__).resolve().parent
REPO = EVAL.parent
CASES: Path | None = None               # none until datasets.select sets CASES, SESSIONS and DATA
DATA: Path | None = None
CHECK_TYPES = ('contains', 'not_contains', 'regex', 'not_regex')
DECLARATIONS = ('off', 'patterns', 'described')   # what the session-start hook prints (DATASET_SKILL_DECLARATION)
INSTRUCTIONS = ('off', 'link', 'role')
RESULT_INSTRUCTIONS = ('off', 'role')     # the tool and MCP patterns: an instruction line on each result           # the <instruction> line (DATASET_SKILL_INSTRUCTION)
GROUPS = ('read', 'provenance', 'look-alike', 'error', 'scope', 'ignore', 'declaration', 'stale', 'recall')
PATTERNS = ('skill', 'tool', 'mcp', 'rag')   # how data reaches the model: see dataset/README.md
HARNESSES = ('pi', 'claude-code', 'hermes')


class CaseError(Exception):
    pass


def selected(name: str, value: Path | None) -> Path:
    """A path of the selected dataset: no dataset is the default, so none selected is an error."""
    if value is None:
        raise CaseError(f'no dataset selected for {name}: pass --dataset (or call datasets.select)')
    return value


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
    instruction: str   # one of INSTRUCTIONS (the skill); RESULT_INSTRUCTIONS (tool, MCP: on each result); 'off' for RAG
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
    sessions_only: bool = False         # asked only later in a session (eval/{id}/sessions.toml)
    data: Path | None = None            # the dataset's data directory (load sets it)

    @property
    def database_path(self) -> Path:
        return (self.data or selected('DATA', DATA)) / self.database


@dataclass(frozen=True)
class Casebook:
    cases: tuple[Case, ...]
    variants: tuple[Variant, ...]
    data: Path                          # the dataset's data directory, where its databases are

    def database(self, name: str) -> Path:
        """A database of this casebook's dataset, by file name."""
        return self.data / name

    def cells(self, sessions: bool = False):
        """Every (case, variant) pair, in file order; a case that lists variants gets only those.
        A sessions-only case is a cell only of sessions."""
        for case in self.cases:
            if case.sessions_only and not sessions:
                continue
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


def data_dir(cases: Path) -> Path:
    """The data directory a cases file reads: eval/{id}/cases.toml reads data/{id}/, so a dataset's
    cases never open another's databases (every dataset's are named the same). A cases file
    anywhere else (a test's) reads the selected dataset's."""
    cases = cases.resolve()
    if cases.parent.parent == EVAL:
        return REPO / 'data' / cases.parent.name
    return selected('DATA', DATA)


def load(path: Path | None = None) -> Casebook:
    path = path or selected('CASES', CASES)             # CASES at call time: datasets.select sets it
    data = data_dir(path)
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
        elif 'declaration' in v:
            raise CaseError(f'{where}: declaration belongs to the skill pattern')
        elif pattern in ('tool', 'mcp') and v.get('instruction', 'off') not in RESULT_INSTRUCTIONS:
            raise CaseError(f'{where}: instruction must be one of {", ".join(RESULT_INSTRUCTIONS)}')
        elif pattern == 'rag' and 'instruction' in v:
            raise CaseError(f'{where}: the rag pattern has no instruction line')
        contexts = tuple(v.get('contexts', ()))
        unknown = set(contexts) - set(HARNESSES)
        if unknown:
            raise CaseError(f'{where}: unknown contexts {sorted(unknown)}')
        variants.append(Variant(v['id'], v.get('description', ''), v.get('declaration', 'off'),
                                v.get('instruction', 'off'), pattern, contexts))

    cases = []
    for c in raw.get('case', []):
        where = f"case {c.get('id', '?')}"
        extra = set(c) - {'id', 'description', 'prompt', 'database', 'group', 'checks', 'variants', 'sessions_only'}
        if extra:
            raise CaseError(f'{where}: unknown keys {sorted(extra)}')
        if c.get('group') not in GROUPS:
            raise CaseError(f'{where}: group must be one of {", ".join(GROUPS)}')
        checks = tuple(parse_check(k, f'{where} check {i + 1}') for i, k in enumerate(c.get('checks', [])))
        if not checks:
            raise CaseError(f'{where}: no checks')
        cases.append(Case(c['id'], c.get('description', ''), c['prompt'], c.get('database', default_db),
                          c['group'], checks, tuple(c.get('variants', ())), bool(c.get('sessions_only', False)),
                          data))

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
    return Casebook(tuple(cases), tuple(variants), data)


# ── Sessions (eval/{id}/sessions.toml) ────────────────────────────────────────────

SESSIONS: Path | None = None
KINDS = ('typical', 'heavy')   # the two scripts of earlier turns


@dataclass(frozen=True)
class Turn:
    prompt: str
    reply: str


@dataclass(frozen=True)
class Insert:
    """An extra earlier turn for one case: its own question against older data (stale), or the
    block a later question refers back to (recall)."""
    case: str
    at: int                       # the turn it takes in the session
    turn: Turn
    earlier_database: str = ''    # stale: the database the session runs on until the last turn


@dataclass(frozen=True)
class Sessions:
    positions: tuple[int, ...]
    scripts: dict                 # kind -> tuple[Turn, ...]
    avoid: tuple[str, ...]
    inserts: tuple[Insert, ...]

    @property
    def turns(self) -> tuple[Turn, ...]:
        """Every scripted turn, of both kinds."""
        return tuple(t for kind in KINDS for t in self.scripts[kind])

    def earlier(self, case: Case, position: int, kind: str = 'typical') -> tuple[list[Turn], str]:
        """The turns before the case's prompt at this position, and the database they run on."""
        insert = next((i for i in self.inserts if i.case == case.id), None)
        turns = list(self.scripts[kind])
        if insert:
            turns.insert(insert.at - 1, insert.turn)
        return turns[:position - 1], (insert.earlier_database or case.database) if insert else case.database


def load_sessions(book: Casebook, path: Path | None = None) -> Sessions:
    path = path or selected('SESSIONS', SESSIONS)
    raw = tomllib.loads(path.read_text())
    extra = set(raw) - {'positions', 'avoid', 'insert', *KINDS}
    if extra:
        raise CaseError(f'{path.name}: unknown keys {sorted(extra)}')
    positions = tuple(raw.get('positions', ()))
    if not positions or any(not isinstance(p, int) or p < 2 for p in positions):
        raise CaseError(f'{path.name}: positions must be turn numbers above 1')
    scripts = {}
    for kind in KINDS:
        turns = []
        for i, t in enumerate(raw.get(kind, []), 1):
            if set(t) != {'prompt', 'reply'} or not t['prompt'] or not t['reply']:
                raise CaseError(f'{path.name}: {kind} turn {i} needs exactly a prompt and a reply')
            turns.append(Turn(t['prompt'], t['reply']))
        if max(positions) - 1 > len(turns):
            raise CaseError(f'{path.name}: position {max(positions)} needs {max(positions) - 1} earlier {kind} '
                            f'turns, there are {len(turns)}')
        if len({t.prompt for t in turns}) != len(turns):
            raise CaseError(f'{path.name}: {kind} turns must have different prompts')
        scripts[kind] = tuple(turns)
    inserts = []
    for s in raw.get('insert', []):
        if not {'case', 'at', 'prompt', 'reply'} <= set(s) <= {'case', 'at', 'prompt', 'reply', 'earlier_database'}:
            raise CaseError(f'{path.name}: an [[insert]] needs case, at, prompt and reply (and may have earlier_database)')
        if s['case'] not in {c.id for c in book.cases}:
            raise CaseError(f"{path.name}: insert case {s['case']} is not in cases.toml")
        if s.get('earlier_database') and not book.database(s['earlier_database']).is_file():
            raise CaseError(f"{path.name}: no database {s['earlier_database']}")
        if not 1 <= s['at'] < min(positions):
            raise CaseError(f"{path.name}: insert turn {s['at']} must come before every position")
        inserts.append(Insert(s['case'], s['at'], Turn(s['prompt'], s['reply']), s.get('earlier_database', '')))
    prompts = [t.prompt for kind in KINDS for t in scripts[kind]] + [c.prompt for c in book.cases]
    for kind in KINDS:
        for t in scripts[kind]:
            if any(t.prompt != p and t.prompt in p for p in prompts):
                raise CaseError(f'{path.name}: the prompt {t.prompt!r} is part of another prompt')
    return Sessions(positions, scripts, tuple(raw.get('avoid', ())), tuple(inserts))
