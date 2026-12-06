import pytest

import datasets
import run
import summarise
import synthetic

# No dataset is the default, so the tests choose theirs: the synthetic contexts and the checks they
# pass are written against the US fixture's cases. Tests of the Australian cases load them by path.
datasets.select('us')


@pytest.fixture
def contexts(tmp_path, monkeypatch):
    """Synthetic contexts for every cell and level, in place of the recorded ones."""
    root = tmp_path / 'contexts'
    for level in run.LEVELS:
        synthetic.write_all(root, level)
    monkeypatch.setattr(run, 'CONTEXTS', root)
    summarise.current_hash.cache_clear()
    summarise.block_is_error.cache_clear()
    yield root
    summarise.current_hash.cache_clear()
    summarise.block_is_error.cache_clear()
