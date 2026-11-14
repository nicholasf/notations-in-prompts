# dataset-skill

Skill notations for any SQLite database. Type `ds:<table>`, `ds:<table>:schema` or
`ds:<table>:sample` in a prompt and a hook adds what it refers to, looked up from the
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

To try the hook by hand:

```
echo 'How many rows are in ds:sales?' | DATASET_SKILL_DB=your.sqlite \
  PYTHONPATH=src python3 -m dataset_skill hook prompt
```

## Tests

`pytest dataset-skill/tests` uses a synthetic database built in a temporary directory.
`test_separation.py` fails if anything here refers to the repository the skill is developed
in, so the directory can be lifted out unchanged.
