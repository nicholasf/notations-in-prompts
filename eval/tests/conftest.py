import pytest

import run
import summarise
import synthetic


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
