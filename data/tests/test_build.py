"""Tests for data/build.py. None of them touch the network."""

import csv
import importlib.util
import io
import sqlite3
import sys
from pathlib import Path

import pytest

DATA = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('build', DATA / 'build.py')
build = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = build   # dataclasses look the module up while it loads
spec.loader.exec_module(build)

STATION = 'USW00000001'


def rows(*extra, days=28, elements=('TMAX', 'TMIN', 'PRCP')):
    """A clean month for one station, plus any extra raw rows."""
    lines = [f'{STATION},201902{d:02d},{e},10,,,W,' for d in range(1, days + 1) for e in elements]
    lines += list(extra)
    return csv.reader(io.StringIO('\n'.join(lines)))


# ── Validating the slice ─────────────────────────────────────────────────────

def test_clean_month_is_kept():
    assert len(build.cut_station(STATION, rows())) == 28 * 3


def test_other_months_stations_and_elements_are_ignored():
    kept = build.cut_station(STATION, rows(f'{STATION},20190301,TMAX,10,,,W,',
                                           f'USW00000002,20190201,TMAX,10,,,W,',
                                           f'{STATION},20190201,AWND,10,,,W,'))
    assert len(kept) == 28 * 3


def test_quality_flag_is_rejected():
    reader = rows(days=27)
    extra = csv.reader(io.StringIO(
        '\n'.join(f'{STATION},20190228,{e},10,,{"I" if e == "TMAX" else ""},W,' for e in ('TMAX', 'TMIN', 'PRCP'))))
    with pytest.raises(build.SliceError, match='quality flag'):
        build.cut_station(STATION, list(reader) + list(extra))


def test_missing_day_is_rejected():
    with pytest.raises(build.SliceError, match='27 of 28'):
        build.cut_station(STATION, rows(days=27))


def test_trace_is_accepted_for_precipitation_and_snow():
    lines = [f'{STATION},201902{d:02d},{e},0,T,,W,' for d in range(1, 29) for e in ('PRCP', 'SNOW')]
    lines += [f'{STATION},201902{d:02d},{e},10,,,W,' for d in range(1, 29) for e in ('TMAX', 'TMIN')]
    kept = build.cut_station(STATION, csv.reader(io.StringIO('\n'.join(lines))))
    assert {r[4] for r in kept if r[2] in ('PRCP', 'SNOW')} == {'T'}


def test_other_measurement_flags_are_rejected():
    reader = list(rows(days=27)) + [[STATION, '20190228', e, '10', 'B' if e == 'TMAX' else '', '', 'W', '']
                                     for e in ('TMAX', 'TMIN', 'PRCP')]
    with pytest.raises(build.SliceError, match='measurement flag'):
        build.cut_station(STATION, reader)


def test_optional_element_may_be_absent_but_not_partial():
    build.cut_station(STATION, rows())
    with pytest.raises(build.SliceError, match='SNOW: 1 of 28'):
        build.cut_station(STATION, rows(f'{STATION},20190201,SNOW,0,,,W,'))


def test_duplicate_is_rejected():
    with pytest.raises(build.SliceError, match='duplicate'):
        build.cut_station(STATION, rows(f'{STATION},20190201,TMAX,10,,,W,'))


# ── Building the fixtures ────────────────────────────────────────────────────

DATASETS = pytest.mark.parametrize('ds', list(build.DATASETS.values()), ids=list(build.DATASETS))


@DATASETS
def test_committed_raw_slice_matches_sources(ds):
    build.verify_raw(ds)


@DATASETS
def test_build_is_deterministic_and_matches_committed_databases(ds, tmp_path):
    stations, observations = build.read_rows(ds)
    first = build.write_db(tmp_path / 'a.sqlite', stations, observations, ds.schema)
    second = build.write_db(tmp_path / 'b.sqlite', stations, observations, ds.schema)
    assert first == second
    with sqlite3.connect(ds.dir / ds.database) as con:
        assert build.content_hash(con) == first


@pytest.mark.parametrize('ds', build.DATASETS.values(), ids=list(build.DATASETS))
def test_every_dataset_has_the_same_files_in_its_own_directory(ds):
    assert ds.dir == DATA / ds.id
    assert (ds.raw, ds.sources) == (ds.dir / 'raw', ds.dir / 'SOURCES.toml')
    assert (ds.database, ds.counterfactual_database) == ('ghcn.sqlite', 'ghcn-counterfactual.sqlite')
    names = {p.name for p in ds.dir.iterdir() if p.name != '__pycache__'}
    assert names == {'raw', 'SOURCES.toml', 'ghcn.sqlite', 'ghcn-counterfactual.sqlite',
                     'ghcn.rag-index.json', 'ghcn-counterfactual.rag-index.json'}
    assert {p.name for p in ds.raw.iterdir()} == {'stations.csv', ds.observations_csv}


@DATASETS
def test_counterfactual_changes_exactly_one_value(ds):
    with sqlite3.connect(ds.dir / ds.database) as a, sqlite3.connect(ds.dir / ds.counterfactual_database) as b:
        real = a.execute('SELECT * FROM observations ORDER BY station_id, date').fetchall()
        changed = b.execute('SELECT * FROM observations ORDER BY station_id, date').fetchall()
        assert a.execute('SELECT * FROM stations').fetchall() == b.execute('SELECT * FROM stations').fetchall()
    diffs = [(x, y) for x, y in zip(real, changed) if x != y]
    assert len(diffs) == 1
    (before, after), = diffs
    change = ds.counterfactual
    column = ['station_id', 'date', 'tmax', 'tmin', 'prcp', 'snow'].index(change['column'])
    assert (after[0], after[1], after[column]) == (change['station_id'], change['date'], change['value'])
    assert change['value'] not in [r[column] for r in real]


@DATASETS
def test_counterfactual_is_visible_in_the_sample(ds):
    with sqlite3.connect(ds.dir / ds.counterfactual_database) as con:
        shown = con.execute('SELECT station_id, date, prcp FROM observations ORDER BY rowid LIMIT 5').fetchall()
    change = ds.counterfactual
    assert (change['station_id'], change['date'], change['value']) in shown
    assert max(r[2] for r in shown) == change['value']


@DATASETS
def test_schema_states_units_in_comments(ds):
    with sqlite3.connect(ds.dir / ds.database) as con:
        sql = con.execute("SELECT sql FROM sqlite_master WHERE name = 'observations'").fetchone()[0]
    assert 'tenths of a degree Celsius' in sql
    assert 'tenths of a millimetre' in sql


@pytest.mark.parametrize('ds, null_snow', [(build.DATASETS['us'], 28), (build.DATASETS['au'], 112)], ids=['us', 'au'])
def test_shape_of_the_fixture(ds, null_snow):
    with sqlite3.connect(ds.dir / ds.database) as con:
        assert con.execute('SELECT COUNT(*) FROM stations').fetchone() == (4,)
        assert con.execute('SELECT COUNT(*) FROM observations').fetchone() == (112,)
        assert con.execute("SELECT COUNT(*) FROM observations WHERE snow IS NULL").fetchone() == (null_snow,)
        assert con.execute('PRAGMA foreign_key_check').fetchall() == []


def test_the_fixtures_share_a_schema_apart_from_the_state_comment():
    with sqlite3.connect(DATA / 'us' / 'ghcn.sqlite') as us, sqlite3.connect(DATA / 'au' / 'ghcn.sqlite') as au:
        for table in ('stations', 'observations'):
            assert us.execute(f'PRAGMA table_info({table})').fetchall() == au.execute(f'PRAGMA table_info({table})').fetchall()


def test_data_holds_only_the_shared_files_and_one_directory_per_dataset():
    """Every fixture file lives in data/{id}/; nothing is left at the top level (an old path
    opened by sqlite3.connect would quietly come back as an empty database)."""
    names = {p.name for p in DATA.iterdir() if p.name not in ('__pycache__', '.pytest_cache')}
    assert names == {'build.py', 'README.md', 'tests', *build.DATASETS}
