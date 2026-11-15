# dataset-skill

Skill notations for any SQLite database. Type `ds:{table}`, `ds:{table}:schema`,
`ds:{table}:sample` or ``ds:sql`{select}` `` in a prompt and a hook adds what it refers to, looked up from the
database, after your prompt:

```xml
<skill-notation skill="dataset">
  <notation>ds:sales</notation>
  <expanded>
    Table sales: 7 rows.
    Columns: id, shop, amount, note.
    Foreign keys: shop references shops(code).
  </expanded>
</skill-notation>
```

`ds:sql` runs a query: put one `SELECT` in backticks straight after it, as in
``ds:sql`SELECT shop, amount FROM sales WHERE shop = 'AAA'` ``. The expanded form is the query and
the rows it returns, at most 20. The query runs on a read-only connection with an authorizer that
allows only reads, and is stopped after 2 seconds; anything else (a write, `ATTACH`, `PRAGMA`, a
second statement, a misspelt column) gives an `<error>` block instead. The SQL cannot contain a
backtick: quote identifiers with double quotes.

Standard library only. Nothing about any particular database is built in.

## Configuration

| Variable | Meaning |
|---|---|
| `DATASET_SKILL_DB` | the SQLite file to describe (opened read-only) |
| `DATASET_SKILL_HINT` | `1` (default) or `0`: add a one-line notation hint at session start |
| `DATASET_SKILL_INSTRUCTION` | `0` (default) or `1`: add an `<instruction>` line to each block |
| `DATASET_SKILL_HOME` | where this directory lives, for the hook commands (default `~/.agents/skills/dataset-skill`) |

## Installing the hooks

**Claude Code.** Merge `hooks/claude-code/settings.example.json` into your `settings.json`,
setting `DATASET_SKILL_DB`. It adds a `SessionStart` hook (the hint) and a `UserPromptSubmit`
hook (the expansions), both returning `additionalContext`.

**pi.** Symlink `hooks/pi/dataset.ts` into pi's extensions directory and run `/reload`. The
extension adds the hint with the first prompt and the expansions with every prompt, as a
message rather than in the system prompt, so the cached prefix stays valid.

**Hermes Agent.** Add the `hooks:` entry in `hooks/hermes/config.example.yaml` to
`~/.hermes/config.yaml`, and set `DATASET_SKILL_DB` in the environment Hermes runs in. Both
commands run `hooks/hermes/hook.sh` on `pre_llm_call`: one adds the hint on the first turn, the
other the expansions. Hermes appends what they print to the user's message (the copy sent to the
model, not the one it stores), so the blocks arrive in the same message as the notation rather
than after it. Hermes asks once before running a new hook unless started with `--accept-hooks`.

To try the hook by hand:

```
echo 'How many rows are in ds:sales?' | DATASET_SKILL_DB=your.sqlite \
  PYTHONPATH=src python3 -m dataset_skill hook prompt
```

## Tests

`pytest dataset-skill/tests` uses a synthetic database built in a temporary directory.
`test_separation.py` fails if anything here refers to the repository the skill is developed
in, so the directory can be lifted out unchanged.
