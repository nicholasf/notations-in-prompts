# Raw requests

Each file is the HTTP request a harness sent to the model on turn 1 of a case: the request line,
the headers and the body, exactly as the harness sent them. Unlike the recordings in `../contexts/`,
nothing of ours is added around them and nothing is re-encoded. The body is the harness's own
compact JSON.

| File | Harness | API |
|---|---|---|
| `pi/first-count--skill.http` | pi 1.5.0 | OpenAI chat completions |
| `claude-code/first-count--skill.http` | Claude Code 2.1.346 | Anthropic Messages |

Beside each is a `.pretty.http` copy for reading: the same request line and headers, then the
body's JSON indented, keys in the order the harness sent them. Strings are unchanged, so a long
prompt is still one line with `\n` escapes. The copy is not what was sent: its line endings and
spacing differ, and its `Content-Length` is the raw body's.

Both are one prompt, recorded with the skill on the Australian dataset: the `first-count` case,
"Among the rows `ds:observations:first:8` shows, what is the lowest tmin value?", exactly as
`eval/au/cases.toml` asks it. It is the example the blog post walks through.

## The one change

The recording machine's home directory is replaced with `/home/REDACTED-HOME-DIRECTORY`, and
`Content-Length` is corrected to match. Only pi's request names it: pi lists its documentation
under the directory it is installed in. Everything else is as sent:
- the throwaway directory each recording runs in (`/tmp/dataset-world-…`);
- per-run ids, such as Claude Code's `X-Claude-Code-Session-Id`;
- `127.0.0.1` and the port of the stand-in model;
- the API key headers, which carry only `stub-key`.

No real model was called. The harness was pointed at `eval/harness/stub_model.py`, which saved each
request as it arrived.

## Recording

```
python3 eval/harness/record.py --dataset au --harness pi --instruction role \
    --prompt 'Among the rows `ds:observations:first:8` shows, what is the lowest tmin value?' \
    --out /tmp/pi.json --raw-out eval/au/raw-requests/pi/first-count--skill.http
```
