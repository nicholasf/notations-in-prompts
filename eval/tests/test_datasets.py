"""No dataset is the default: every script that reads or writes one dataset needs --dataset."""

import subprocess
import sys
from pathlib import Path

import pytest

import casebook
import datasets

REPO = Path(__file__).resolve().parents[2]

# Each script, with every other argument it requires, so only --dataset is missing.
SCRIPTS = {
    'run': ['eval/run.py', '--model', 'x', '--dry-run'],
    'rescore': ['eval/rescore.py', '--check'],
    'record': ['eval/harness/record.py', '--harness', 'pi', '--prompt', 'x'],
    'heavy_script': ['eval/harness/heavy_script.py'],
    'build': ['data/build.py'],
}


def run(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *args], cwd=REPO, capture_output=True, text=True, timeout=60)


@pytest.mark.parametrize('script', SCRIPTS)
def test_a_script_without_dataset_is_an_error(script):
    out = run(SCRIPTS[script])
    assert out.returncode == 2, out.stderr
    assert 'the following arguments are required: --dataset' in out.stderr


@pytest.mark.parametrize('script', SCRIPTS)
def test_a_script_refuses_an_unknown_dataset(script):
    out = run(SCRIPTS[script] + ['--dataset', 'xx'])
    assert out.returncode == 2, out.stderr
    assert "--dataset: invalid choice: 'xx'" in out.stderr


@pytest.mark.parametrize('name', datasets.DATASETS)
def test_every_dataset_is_accepted(name):
    assert run(['eval/rescore.py', '--check', '--dataset', name]).returncode == 0


def test_the_help_says_no_dataset_is_the_default():
    out = run(['eval/run.py', '--help'])
    assert 'required: no dataset is the default' in ' '.join(out.stdout.split())


def test_nothing_is_selected_until_a_script_selects_a_dataset():
    out = run(['-c', 'import sys; sys.path.insert(0, "eval"); import casebook, run, summarise, rescore; '
                     'print(casebook.CASES, casebook.SESSIONS, casebook.DATA, run.CONTEXTS, run.RESULTS)'])
    assert out.returncode == 0, out.stderr
    assert out.stdout.split() == ['None'] * 5


def test_loading_cases_with_no_dataset_selected_is_an_error(monkeypatch):
    for name in ('CASES', 'SESSIONS', 'DATA'):
        monkeypatch.setattr(casebook, name, None)
    with pytest.raises(casebook.CaseError, match='no dataset selected'):
        casebook.load()
    with pytest.raises(casebook.CaseError, match='no dataset selected'):
        casebook.load_sessions(casebook.load(datasets.DATASETS['au'].cases))


def test_a_cases_file_given_by_path_needs_no_selection(monkeypatch):
    for name in ('CASES', 'SESSIONS', 'DATA'):
        monkeypatch.setattr(casebook, name, None)
    for ds in datasets.DATASETS.values():
        book = casebook.load(ds.cases)
        assert book.data == ds.data
        assert {c.database_path.parent for c in book.cases} == {ds.data}
