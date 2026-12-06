#!/usr/bin/env python3
"""heavy_script.py — generate the heavy session script in a dataset's eval/{id}/sessions.toml.

    python3 eval/harness/heavy_script.py --dataset us|au > heavy.toml   # then replace the [[heavy]] turns
                                                                        # in eval/{id}/sessions.toml with it

49 turns, two or three notations each, mostly ds:sql windows of 7-14 days. Every candidate is
rejected if its blocks (in either database) or its reply show a value on the avoid list in
sessions.toml, or if it uses a case's own notation; each reply is computed from the data, so it
is correct for the blocks. Seeded, so the output is the same each time.
"""
import argparse
import random
import re
import sqlite3
import sys
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / 'eval'), str(REPO / 'eval' / 'tests'), str(REPO / 'dataset' / 'skill' / 'src')]
import casebook  # noqa: E402
import datasets  # noqa: E402
import synthetic  # noqa: E402
from dataset_skill.notation import find_notations  # noqa: E402

_parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
datasets.add_argument(_parser)
DATASET = datasets.select(_parser.parse_args().dataset)
# Per dataset: the databases, the month, a short name per station, the columns a window may show
# (no Australian station reports snowfall), and the day the sql-filter case's answer is on.
FIXTURE = {
    'us': (['ghcn.sqlite', 'ghcn-counterfactual.sqlite'], '2019-02',
           {'USW00024121': 'Elko', 'USW00024128': 'Winnemucca', 'USW00093819': 'Indianapolis',
            'USW00094014': 'Williston'}, ('tmax', 'tmin', 'prcp', 'snow'), '2019-02-13'),
    'au': (['ghcn.sqlite', 'ghcn-counterfactual.sqlite'], '2026-02',
           {'ASN00015590': 'Alice Springs', 'ASN00040842': 'Brisbane', 'ASN00066037': 'Sydney',
            'ASN00086282': 'Melbourne'}, ('tmax', 'tmin', 'prcp'), '2026-02-12'),
}[DATASET.id]

BOOK = casebook.load()
AVOID = tomllib.loads(DATASET.sessions.read_text())['avoid']
CASE_NOTATIONS = {n for c in BOOK.cases for n, _ in find_notations(c.prompt, 'ds')} - {'ds:stations'}
DBS = [BOOK.database(name) for name in FIXTURE[0]]
DB = sqlite3.connect(DBS[0])
MONTH = FIXTURE[1]
STATIONS = FIXTURE[2]
IDS = list(STATIONS)
rng = random.Random(20261118)


def shows(text, value):
    return re.search(rf'(?<![\w.]){re.escape(value)}(?![\w]|\.\d)', text) is not None


def ok(prompt, reply):
    notations = {n for n, _ in find_notations(prompt, 'ds')}
    if notations & CASE_NOTATIONS:
        return False
    for db in DBS:
        blocks = synthetic.blocks_for(prompt, db, 'role')
        if any(shows(blocks, v) for v in AVOID):
            return False
    return not any(shows(reply, v) for v in AVOID)


def day(n):
    return f'{MONTH}-{n:02d}'


def q(sql):
    return DB.execute(sql).fetchall()


COLUMNS = FIXTURE[3]


def clean_rows(sql):
    for db in DBS:
        rows = sqlite3.connect(db).execute(sql).fetchall()
        if any(shows(' | '.join('' if x is None else str(x) for x in r), v) for r in rows for v in AVOID):
            return None
    return q(sql)


def pick(sid=None, min_len=7):
    """A clean window: a station, 2-4 columns and 7-14 consecutive days, none showing an avoided value."""
    for _ in range(2000):
        s = sid or rng.choice(IDS)
        cols = rng.sample(COLUMNS, min(rng.choice([2, 3, 3, 4]), len(COLUMNS)))
        cols.sort(key=COLUMNS.index)
        length = rng.randint(min_len, 14)
        start = rng.choice([rng.randint(1, max(1, 12 - length + 1)), rng.randint(14, 27 - length + 1)])
        d1, d2 = day(start), day(min(start + length - 1, 27))
        if d1 <= FIXTURE[4] <= d2:
            continue
        sql = (f"SELECT date, {', '.join(cols)} FROM observations WHERE station_id = '{s}' "
               f"AND date BETWEEN '{d1}' AND '{d2}'")
        rows = clean_rows(sql)
        if rows:
            return s, cols, d1, d2, sql, rows
    raise SystemExit('no clean window')


def describe(sid, cols, d1, d2, rows):
    """One sentence on a window: the extreme of each column it shows."""
    parts = []
    for i, c in enumerate(cols, 1):
        vals = [(r[i], r[0]) for r in rows if r[i] is not None]
        if not vals:
            parts.append(f'no {c} recorded')
            continue
        v, d = (min if c == 'tmin' else max)(vals)
        parts.append(f"{'lowest' if c == 'tmin' else 'highest'} {c} {v} on {d}")
    return f"{STATIONS[sid]} ({d1} to {d2}): " + ', '.join(parts)


def t_compare():
    picks = [pick(s) for s in rng.sample(IDS, rng.choice([2, 2, 3]))]
    names = ', '.join(STATIONS[p[0]] for p in picks[:-1]) + ' and ' + STATIONS[picks[-1][0]]
    prompt = f"Compare these windows for {names}: " + ', '.join(f'ds:sql`{p[4]}`' for p in picks)
    reply = '; '.join(describe(p[0], p[1], p[2], p[3], p[5]) for p in picks) + '.'
    return prompt, reply


def t_station_and_window():
    n = rng.randint(2, 4)
    sid, cols, d1, d2, sql, rows = pick()
    prompt = f"Remind me of the stations with ds:stations:first:{n}, then show me {STATIONS[sid]}: ds:sql`{sql}`"
    names = [r[0] for r in q(f'SELECT name FROM stations LIMIT {n}')]
    reply = f"The first {n} stations are {', '.join(names)}. " + describe(sid, cols, d1, d2, rows) + '.'
    return prompt, reply


def t_aggregates():
    sid, cols, d1, d2, sql, rows = pick()
    wet_sql = f"SELECT COUNT(*) AS wet_days FROM observations WHERE station_id = '{sid}' AND prcp > 0 AND date BETWEEN '{d1}' AND '{d2}'"
    avg_sql = f"SELECT ROUND(AVG(tmax), 1) AS avg_tmax FROM observations WHERE station_id = '{sid}' AND date BETWEEN '{d1}' AND '{d2}'"
    wet, avg = q(wet_sql)[0][0], q(avg_sql)[0][0]
    prompt = f"Three things for {STATIONS[sid]}, {d1} to {d2}: ds:stations:schema, ds:sql`{wet_sql}` and ds:sql`{avg_sql}`"
    reply = (f"The stations table has id, name, state, latitude, longitude and elevation. {STATIONS[sid]} had "
             f"{wet} days with precipitation between {d1} and {d2}, and an average tmax of {avg}.")
    return prompt, reply


def t_typo_table():
    bad = rng.choice(['observatons', 'obsevations', 'stattions', 'staions', 'weather', 'readings'])
    form = rng.choice(['', ':first', ':first:6', ':schema'])
    sid, cols, d1, d2, sql, rows = pick()
    prompt = f"Try ds:{bad}{form} and also ds:sql`{sql}`"
    reply = (f"ds:{bad}{form} couldn't be resolved: there is no table called {bad}. The query worked. "
             + describe(sid, cols, d1, d2, rows) + '.')
    return prompt, reply


def t_bad_column():
    col = rng.choice(['temp', 'rain', 'tmaxx', 'snowfall', 'precip'])
    sid, cols, d1, d2, sql, rows = pick()
    prompt = f"Two queries: ds:sql`SELECT date, {col} FROM observations WHERE station_id = '{sid}'` and ds:sql`{sql}`"
    reply = f"The first query failed: there is no column {col}. The second worked. " + describe(sid, cols, d1, d2, rows) + '.'
    return prompt, reply


def t_escaped():
    esc = rng.choice(['ds:stations:first:2', 'ds:observations:first:3', 'ds:stations:schema', 'ds:sql`SELECT 1`'])
    sid, cols, d1, d2, sql, rows = pick()
    prompt = f"My notes mention `\\{esc}` as an example, ignore that. What does ds:sql`{sql}` show?"
    reply = (f"The backslash makes `\\{esc}` a mention, so nothing was looked up for it. The query returns "
             f"{len(rows)} days. " + describe(sid, cols, d1, d2, rows) + '.')
    return prompt, reply


def t_out_of_range():
    n = rng.choice([25, 30, 40, 60, 100])
    sid, cols, d1, d2, sql, rows = pick()
    prompt = f"Give me ds:stations:first:{n}, and this window for {STATIONS[sid]}: ds:sql`{sql}`"
    reply = (f"ds:stations:first:{n} couldn't be resolved: the count must be from 1 to 20. "
             + describe(sid, cols, d1, d2, rows) + '.')
    return prompt, reply


def t_table_form():
    sid, cols, d1, d2, sql, rows = pick()
    prompt = f"What's in ds:stations, and what did {STATIONS[sid]} look like? ds:sql`{sql}`"
    reply = ("ds:stations is the station list: 4 rows with id, name, state, latitude, longitude and elevation. "
             + describe(sid, cols, d1, d2, rows) + '.')
    return prompt, reply


def t_lookalike_sum():
    sid, cols, d1, d2, sql, rows = pick()
    sum_sql = f"SELECT SUM(prcp) AS total FROM observations WHERE station_id = '{sid}' AND date BETWEEN '{d1}' AND '{d2}'"
    top_sql = f"SELECT date, prcp FROM observations WHERE station_id = '{sid}' AND date BETWEEN '{d1}' AND '{d2}' ORDER BY prcp DESC LIMIT 1"
    total, top = q(sum_sql)[0][0], q(top_sql)[0]
    prompt = f"For {STATIONS[sid]} between {d1} and {d2}: ds:sql`{sum_sql}` and ds:sql`{top_sql}`"
    reply = f"{STATIONS[sid]} totalled {total} between {d1} and {d2}; the wettest day was {top[0]} with {top[1]}."
    return prompt, reply


PLAN = ([t_compare] * 14 + [t_station_and_window] * 6 + [t_aggregates] * 6 + [t_typo_table] * 5 +
        [t_bad_column] * 4 + [t_escaped] * 4 + [t_out_of_range] * 3 + [t_table_form] * 3 + [t_lookalike_sum] * 4)
assert len(PLAN) == 49
# The first nine turns hold a look-alike ds:sql, an error and a :first with a count.
head = [t_compare, t_typo_table, t_station_and_window, t_lookalike_sum, t_bad_column, t_aggregates, t_escaped,
        t_out_of_range, t_compare]
rest = list(PLAN)
for t in head:
    rest.remove(t)
rng.shuffle(rest)
order = head + rest

turns, seen = [], set()
for template in order:
    for _ in range(500):
        prompt, reply = template()
        if prompt not in seen and ok(prompt, reply):
            break
    else:
        raise SystemExit(f'no candidate for {template.__name__}')
    seen.add(prompt)
    turns.append((prompt, reply))


def toml_str(s):
    return '"' + s.replace('\\', '\\\\').replace('"', '\\"') + '"'


out = ['# ── Heavy: generated, every reply computed from the data ──────────────────────', '']
for prompt, reply in turns:
    out += ['[[heavy]]', f'prompt = {toml_str(prompt)}', f'reply = {toml_str(reply)}', '']
print('\n'.join(out))
chars = sum(len(synthetic.blocks_for(p, DBS[0], 'role')) + len(p) + len(r) for p, r in turns)
print(f'# blocks+prompts+replies: {chars} chars, ~{chars // 3.2:.0f} tokens', file=sys.stderr)
