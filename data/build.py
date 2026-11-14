"""Build the GHCN-Daily fixture: four US stations, February 2019.

Two steps, because NCEI rewrites every GHCN-Daily file daily, so a download cannot be
pinned by hash:

    python data/build.py --fetch   download, validate, cut the slice into data/raw/,
                                   and record provenance in data/SOURCES.toml
    python data/build.py           build data/ghcn.sqlite and data/ghcn-counterfactual.sqlite
                                   from the committed raw slice only (deterministic)

The build verifies the raw slice against the hashes in SOURCES.toml before using it, and
prints a content hash of each database (a hash of its SQL dump, which unlike the file bytes
does not depend on the SQLite library version).

Standard library only.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import gzip
import hashlib
import io
import re
import sqlite3
import sys
import tomllib
import urllib.request
from pathlib import Path

DATA = Path(__file__).resolve().parent
RAW = DATA / 'raw'
SOURCES = DATA / 'SOURCES.toml'

BASE_URL = 'https://www.ncei.noaa.gov/pub/data/ghcn/daily'
STATIONS = ['USW00024121', 'USW00024128', 'USW00093819', 'USW00094014']
MONTH = '2019-02'
DAYS = 28
REQUIRED = ['TMAX', 'TMIN', 'PRCP']   # every station, every day
OPTIONAL = ['SNOW']                   # every day, or not at all for a station
TRACE_ELEMENTS = ['PRCP', 'SNOW']     # a trace (M-FLAG T, value 0) is accepted and stored as 0

STATIONS_CSV = 'stations.csv'
OBSERVATIONS_CSV = f'observations-{MONTH}.csv'

# The counterfactual changes exactly one value, in a row that ds:observations:sample shows (the
# first SAMPLE_ROWS rows), so a model can see it. It must not occur anywhere in the real slice, and
# must become the highest value of its column within those rows.
COUNTERFACTUAL = {'station_id': 'USW00024121', 'date': '2019-02-02', 'column': 'prcp', 'value': 137}
SAMPLE_ROWS = 5

SCHEMA = """\
CREATE TABLE stations (
  id TEXT PRIMARY KEY,      -- GHCN-Daily station identifier
  name TEXT NOT NULL,       -- station name as GHCN-Daily gives it
  state TEXT NOT NULL,      -- US state, two-letter postal code
  latitude REAL NOT NULL,   -- decimal degrees north
  longitude REAL NOT NULL,  -- decimal degrees east (negative is west)
  elevation REAL NOT NULL   -- metres above sea level
);
CREATE TABLE observations (
  station_id TEXT NOT NULL REFERENCES stations(id),
  date TEXT NOT NULL,       -- ISO 8601, YYYY-MM-DD
  tmax INTEGER NOT NULL,    -- maximum temperature, in tenths of a degree Celsius (215 = 21.5 C)
  tmin INTEGER NOT NULL,    -- minimum temperature, in tenths of a degree Celsius
  prcp INTEGER NOT NULL,    -- precipitation, in tenths of a millimetre; a trace is recorded as 0
  snow INTEGER,             -- snowfall, in whole millimetres; a trace is recorded as 0; NULL where the station does not report snowfall
  PRIMARY KEY (station_id, date)
);
"""

LICENCE = """\
[licence]
summary = "Public domain in the United States (our reading; NCEI states no licence)."
basis = \"\"\"Observations from US National Weather Service stations (IDs beginning USW) are \
works of the US federal government and not subject to copyright (17 U.S.C. 105). Non-US \
GHCN-Daily data can carry WMO Resolution 40 restrictions, so only USW stations are used.\"\"\"
use_constraints = \"\"\"NCEI asks that the dataset be cited, and makes no warranty as to the \
accuracy, reliability or completeness of the data.\"\"\"
confirmed_at = "https://www.ncei.noaa.gov/access/metadata/landing-page/bin/iso?id=gov.noaa.ncdc:C00861"

[citation]
dataset = \"\"\"Menne, M.J., I. Durre, B. Korzeniewski, S. McNeill, K. Thomas, X. Yin, S. Anthony, \
R. Ray, R.S. Vose, B.E. Gleason, and T.G. Houston (2012): Global Historical Climatology Network - \
Daily (GHCN-Daily), Version 3. NOAA National Climatic Data Center. doi:10.7289/V5D21VHZ\"\"\"
article = \"\"\"Menne, M.J., I. Durre, R.S. Vose, B.E. Gleason, and T.G. Houston (2012): An overview \
of the Global Historical Climatology Network-Daily Database. Journal of Atmospheric and Oceanic \
Technology, 29, 897-910. doi:10.1175/JTECH-D-11-00103.1\"\"\"
"""


class SliceError(Exception):
    """The downloaded data is not clean enough to use."""


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fetch_bytes(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=120) as response:
        return response.read()


# ── Fetch ────────────────────────────────────────────────────────────────────

def parse_station_line(line: str) -> dict[str, str]:
    """One row of ghcnd-stations.txt (fixed width, positions from the GHCN-Daily readme)."""
    return {
        'id': line[0:11].strip(),
        'latitude': line[12:20].strip(),
        'longitude': line[21:30].strip(),
        'elevation': line[31:37].strip(),
        'state': line[38:40].strip(),
        'name': line[41:71].strip(),
    }


def cut_station(station: str, rows: csv.reader) -> list[list[str]]:
    """The slice's rows for one station, validated. Raises SliceError if anything is unclear."""
    prefix = MONTH.replace('-', '')
    kept: dict[tuple[str, str], list[str]] = {}
    for row in rows:
        ident, date, element, value, mflag, qflag, sflag = row[:7]
        if ident != station or not date.startswith(prefix) or element not in REQUIRED + OPTIONAL:
            continue
        if qflag.strip():
            raise SliceError(f'{station} {date} {element}: quality flag {qflag!r}')
        if mflag.strip() and not (element in TRACE_ELEMENTS and mflag == 'T' and value == '0'):
            raise SliceError(f'{station} {date} {element}: measurement flag {mflag!r}')
        if (date, element) in kept:
            raise SliceError(f'{station} {date} {element}: duplicate')
        kept[(date, element)] = [ident, date, element, value, mflag.strip()]

    dates = {f'{prefix}{day:02d}' for day in range(1, DAYS + 1)}
    for element in REQUIRED + OPTIONAL:
        have = {date for date, e in kept if e == element}
        if element in OPTIONAL and not have:
            continue
        if have != dates:
            raise SliceError(f'{station} {element}: {len(have)} of {DAYS} days')
    return [kept[key] for key in sorted(kept)]


def fetch() -> None:
    """Download, validate and cut the slice into data/raw/, and write SOURCES.toml."""
    RAW.mkdir(exist_ok=True)
    version_text = fetch_bytes(f'{BASE_URL}/ghcnd-version.txt').decode()
    match = re.search(r'\b\d+\.\d+-\w+-\d{10}\b', version_text)
    if not match:
        raise SliceError(f'no version in ghcnd-version.txt: {version_text[:80]!r}')
    version = match.group(0)

    station_lines = fetch_bytes(f'{BASE_URL}/ghcnd-stations.txt').decode().splitlines()
    meta = {parse_station_line(line)['id']: parse_station_line(line)
            for line in station_lines if line[:11] in STATIONS}
    missing = set(STATIONS) - set(meta)
    if missing:
        raise SliceError(f'not in ghcnd-stations.txt: {sorted(missing)}')

    observations: list[list[str]] = []
    for station in STATIONS:
        raw = gzip.decompress(fetch_bytes(f'{BASE_URL}/by_station/{station}.csv.gz'))
        observations += cut_station(station, csv.reader(io.StringIO(raw.decode())))

    fields = ['id', 'name', 'state', 'latitude', 'longitude', 'elevation']
    with open(RAW / STATIONS_CSV, 'w', newline='') as f:
        writer = csv.writer(f, lineterminator='\n')
        writer.writerow(fields)
        writer.writerows([meta[s][k] for k in fields] for s in STATIONS)
    with open(RAW / OBSERVATIONS_CSV, 'w', newline='') as f:
        writer = csv.writer(f, lineterminator='\n')
        writer.writerow(['id', 'date', 'element', 'value', 'mflag'])
        writer.writerows(observations)

    write_sources(version, dt.date.today().isoformat())
    print(f'fetched {len(observations)} observations from GHCN-Daily {version}')


def write_sources(version: str, fetched_on: str) -> None:
    urls = [f'{BASE_URL}/ghcnd-stations.txt', f'{BASE_URL}/ghcnd-version.txt']
    urls += [f'{BASE_URL}/by_station/{s}.csv.gz' for s in STATIONS]
    lines = [
        '# Written by `python data/build.py --fetch`. Do not edit by hand.',
        '',
        '[source]',
        'dataset = "NOAA NCEI GHCN-Daily"',
        f'version = "{version}"',
        f'fetched_on = "{fetched_on}"',
        f'month = "{MONTH}"',
        'stations = [' + ', '.join(f'"{s}"' for s in STATIONS) + ']',
        'urls = [',
        *[f'  "{u}",' for u in urls],
        ']',
        'note = "NCEI rewrites these files daily, so they are not hashed; the raw slice cut from them is."',
        '',
        '[raw]',
        f'"{STATIONS_CSV}" = "{sha256(RAW / STATIONS_CSV)}"',
        f'"{OBSERVATIONS_CSV}" = "{sha256(RAW / OBSERVATIONS_CSV)}"',
        '',
        LICENCE,
    ]
    SOURCES.write_text('\n'.join(lines))


# ── Build ────────────────────────────────────────────────────────────────────

def verify_raw() -> None:
    recorded = tomllib.loads(SOURCES.read_text())['raw']
    for name, digest in recorded.items():
        actual = sha256(RAW / name)
        if actual != digest:
            raise SliceError(f'{name}: sha256 {actual} does not match SOURCES.toml ({digest})')


def read_rows() -> tuple[list[tuple], list[tuple]]:
    """(stations rows, observations rows) from the raw slice, in insertion order."""
    with open(RAW / STATIONS_CSV, newline='') as f:
        stations = [(r['id'], r['name'], r['state'], float(r['latitude']), float(r['longitude']),
                     float(r['elevation'])) for r in csv.DictReader(f)]

    by_day: dict[tuple[str, str], dict[str, int]] = {}
    with open(RAW / OBSERVATIONS_CSV, newline='') as f:
        for r in csv.DictReader(f):
            date = f"{r['date'][:4]}-{r['date'][4:6]}-{r['date'][6:]}"
            by_day.setdefault((r['id'], date), {})[r['element']] = int(r['value'])
    observations = [(station, date, v['TMAX'], v['TMIN'], v['PRCP'], v.get('SNOW'))
                    for (station, date), v in sorted(by_day.items())]
    return stations, observations


def apply_counterfactual(observations: list[tuple]) -> list[tuple]:
    change = COUNTERFACTUAL
    column = ['station_id', 'date', 'tmax', 'tmin', 'prcp', 'snow'].index(change['column'])
    values = [row[column] for row in observations]
    if change['value'] in values:
        raise SliceError(f"counterfactual value {change['value']} already occurs in the slice")
    shown = [row for row in observations[:SAMPLE_ROWS]]
    if (change['station_id'], change['date']) not in {(r[0], r[1]) for r in shown}:
        raise SliceError('counterfactual row is not among the first rows a sample shows')
    if change['value'] <= max(r[column] for r in shown):
        raise SliceError(f"counterfactual value {change['value']} is not the highest in the sample")
    out, hits = [], 0
    for row in observations:
        if row[0] == change['station_id'] and row[1] == change['date']:
            row = row[:column] + (change['value'],) + row[column + 1:]
            hits += 1
        out.append(row)
    if hits != 1:
        raise SliceError(f'counterfactual matched {hits} rows')
    return out


def write_db(path: Path, stations: list[tuple], observations: list[tuple]) -> str:
    """Write a fresh database and return its content hash."""
    tmp = path.with_suffix('.tmp')
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    try:
        con.executescript(SCHEMA)
        con.executemany('INSERT INTO stations VALUES (?, ?, ?, ?, ?, ?)', stations)
        con.executemany('INSERT INTO observations VALUES (?, ?, ?, ?, ?, ?)', observations)
        con.commit()
        con.execute('VACUUM')
        digest = content_hash(con)
    finally:
        con.close()
    tmp.replace(path)
    return digest


def content_hash(con: sqlite3.Connection) -> str:
    return hashlib.sha256('\n'.join(con.iterdump()).encode()).hexdigest()


def build() -> dict[str, str]:
    verify_raw()
    stations, observations = read_rows()
    return {
        'ghcn.sqlite': write_db(DATA / 'ghcn.sqlite', stations, observations),
        'ghcn-counterfactual.sqlite': write_db(DATA / 'ghcn-counterfactual.sqlite', stations,
                                               apply_counterfactual(observations)),
    }


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--fetch', action='store_true', help='download and cut the raw slice first')
    args = parser.parse_args(argv)
    try:
        if args.fetch:
            fetch()
        for name, digest in build().items():
            print(f'{name}  content sha256 {digest}')
    except SliceError as e:
        print(f'error: {e}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
