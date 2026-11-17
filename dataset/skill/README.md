# dataset-skill

Skill notations for any SQLite database. Type `ds:{table}`, `ds:{table}:schema`,
`ds:{table}:first`, `ds:{table}:first:{n}` or ``ds:sql`{select}` `` in a prompt and a hook adds what it refers to, looked up from the
database, after your prompt:

```xml
<skill-notation skill="dataset" key="ds">
  <notation>ds:sales</notation>
  <expanded>
    Table sales: 7 rows.
    Columns: id, shop, amount, note.
    Foreign keys: shop references shops(code).
  </expanded>
</skill-notation>
```

`ds:{table}:first` shows a table's first 5 rows, in table order. A count after it is a
parameter: `ds:sales:first:10` shows the first 10 (from 1 to 20; another count gives an `<error>`).

`ds:sql` runs a query: put one `SELECT` in backticks straight after it, as in
``ds:sql`SELECT shop, amount FROM sales WHERE shop = 'AAA'` ``. The expanded form is the query and
the rows it returns, at most 20. The query runs on a read-only connection with an authorizer that
allows only reads, and is stopped after 2 seconds; anything else (a write, `ATTACH`, `PRAGMA`, a
second statement, a misspelt column) gives an `<error>` block instead. The SQL cannot contain a
backtick: quote identifiers with double quotes.

To talk about a notation without resolving it, escape it with a backslash: `\ds:sales:first`
is a mention, so the hook adds nothing for it (the model still sees the backslash, since a hook
cannot change the prompt). Forms written with brace placeholders, such as `ds:{table}` and
``ds:sql`{select}` ``, are never resolved, so documentation can show them freely.

At the start of a session a second hook declares the notation key and its forms, once:

```xml
<skill-notation-key skill="dataset" key="ds">
  <form>
    <pattern>ds:{table}</pattern>
    <description>row count, columns, foreign keys</description>
  </form>
  <form>
    <pattern>ds:{table}:first:{n}</pattern>
    <description>the first n rows, in table order (n from 1 to 20)</description>
  </form>
  ...
</skill-notation-key>
```

The declaration is generated from the front matter of `SKILL.md`: `metadata.notation-key` is the
key, and every other `metadata` entry whose key starts with `ds:` is a form, its value the
description (metadata values are strings, as the Agent Skills spec requires; a YAML `|` block
keeps several lines). The front matter itself never reaches the model.

Standard library only. Nothing about any particular database is built in.

## Configuration

| Variable | Meaning |
|---|---|
| `DATASET_SKILL_DB` | the SQLite file to describe (opened read-only) |
| `DATASET_SKILL_DECLARATION` | `described` (default), `patterns` or `off`: the declaration at session start, with each form's description, without, or none |
| `DATASET_SKILL_INSTRUCTION` | `off` (default), `link` or `role`: an `<instruction>` line in each block, stating the link to the notation (`link`) or also that the data is already looked up and the model's role is to evaluate it (`role`) |
| `DATASET_SKILL_HOME` | where this directory lives, for the hook commands (default `~/.agents/skills/dataset-skill`) |

## Installing the hooks

**Claude Code.** Merge `harnesses/claude-code/settings.example.json` into your `settings.json`,
setting `DATASET_SKILL_DB`. It adds a `SessionStart` hook (the declaration) and a `UserPromptSubmit`
hook (the blocks), both returning `additionalContext`.

**pi.** Symlink `harnesses/pi/dataset.ts` into pi's extensions directory and run `/reload`. The
extension adds the declaration with the first prompt and the blocks with every prompt, as a
message rather than in the system prompt, so the cached prefix stays valid.

**Hermes Agent.** Add the `hooks:` entry in `harnesses/hermes/config.example.yaml` to
`~/.hermes/config.yaml`, and set `DATASET_SKILL_DB` in the environment Hermes runs in. Both
commands run `harnesses/hermes/hook.sh` on `pre_llm_call`: one adds the declaration on the first turn,
the other the blocks. Hermes appends what they print to the user's message (the copy sent to the
model, not the one it stores), so the blocks arrive in the same message as the notation rather
than after it. Hermes asks once before running a new hook unless started with `--accept-hooks`.

To try the hook by hand:

```
echo 'How many rows are in ds:sales?' | DATASET_SKILL_DB=your.sqlite \
  PYTHONPATH=src python3 -m dataset_skill hook prompt
```

## Tests

`pytest dataset/skill/tests` uses a synthetic database built in a temporary directory.
`test_separation.py` fails if anything here refers to the repository the skill is developed
in, so the directory can be lifted out unchanged.
