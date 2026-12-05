"""The eval's datasets: one fixture per country, each with its own cases, sessions, contexts and results.

    us   the US fixture (data/ghcn*.sqlite): eval/cases.toml, eval/sessions.toml, eval/contexts/,
         results/, and SUMMARY-us.md from eval/overview-us.md. The default, and where everything
         was first run.
    au   the Australian fixture (data/ghcn-au*.sqlite): the same files under eval/au/, results-au/,
         and SUMMARY-au.md from eval/au/overview.md.

SUMMARY.md, from eval/overview.md, covers both (eval/summarise.py).

Every script that reads or writes these takes `--dataset` (default us) and calls `select`, which
points casebook at the dataset's cases and sessions.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path

EVAL = Path(__file__).resolve().parent
REPO = EVAL.parent


@dataclass(frozen=True)
class EvalDataset:
    id: str
    name: str
    cases: Path
    sessions: Path
    contexts: Path
    results: Path
    summary: Path
    overview: Path

    def rel(self, path: Path) -> str:
        return str(path.relative_to(REPO))


DATASETS = {
    'us': EvalDataset('us', 'US', EVAL / 'cases.toml', EVAL / 'sessions.toml', EVAL / 'contexts',
                      REPO / 'results', REPO / 'SUMMARY-us.md', EVAL / 'overview-us.md'),
    'au': EvalDataset('au', 'Australian', EVAL / 'au' / 'cases.toml', EVAL / 'au' / 'sessions.toml',
                      EVAL / 'au' / 'contexts', REPO / 'results-au', REPO / 'SUMMARY-au.md',
                      EVAL / 'au' / 'overview.md'),
}
DEFAULT = DATASETS['us']


def add_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument('--dataset', choices=sorted(DATASETS), default=DEFAULT.id,
                        help='which fixture and its cases, contexts and results (default us)')


def select(name: str) -> EvalDataset:
    """The dataset, with casebook pointed at its cases and sessions."""
    import casebook
    ds = DATASETS[name]
    casebook.CASES, casebook.SESSIONS = ds.cases, ds.sessions
    return ds
