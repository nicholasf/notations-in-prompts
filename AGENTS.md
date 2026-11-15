# AGENTS.md

Notes for agents working in this repository. The plan and working rules are in `PROMPT.md`.

## Writing placeholders in notation forms

Write a placeholder in a notation form with braces: `ds:{table}`, `ds:{table}:schema`,
`ds:{table}:first`, `ds:{table}:first:{n}`, ``ds:sql`{select}` ``. Never with angle brackets (`ds:<table>`).

Angle brackets are the usual documentation convention for a placeholder, but this project puts
notations inside XML (`<skill-notation>` blocks), where `<table>` reads as a tag and has to be
escaped as `&lt;table&gt;`. Braces mean nothing to XML, so a form reads the same in the docs, in
SKILL.md, in hook output and inside a block.

To write a concrete notation that must not be resolved (an example in a prompt, a mention), escape
it with a backslash: `\ds:observations:first`. Placeholder forms never resolve, so they need no
escape.

This applies everywhere a notation form is written: SKILL.md, READMEs, docstrings, hook and
error text the model sees, cases and tests. Command-line usage (`--model <name>`) and paths
(`results/<runner>/`) are not notation forms and keep the usual convention.
