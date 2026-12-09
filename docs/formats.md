# Set file formats

Three plain JSON files, each with `"format"` and `"version"` at the top (version 1). A file of another
kind or version is refused with a message saying so. The full description with examples is the header of
`vm/jobs.py`; this is the short form.

| file | holds | made by |
|---|---|---|
| `aether-context` | a table of meanings (name, number 0..255) and its web (earlier, later, strength 1..7, lean -8..+7) | `python3 -m vm.ingest text.txt --name N --out N.json`, the page's "Save context file", or any program |
| `aether-job` | a batch of token streams, which context to use, whether the web may learn | the LLM's side, or any script |
| `aether-reply` | per stream: tokens with no meaning, the pairs the cells joined (strength, lean, whether the context already knew it), a score per context and a clear best, ticks, stall, watchdog flags, unmatched values | `Session` via `vm.jobs.run_job`, the page's "Run a job file", `POST /job` |

How a job runs: each stream goes in twice, as an earlier lane and as a later lane one place on, so the
learning cell sees one ordered pair per tick. Tokens with no meaning are dropped and listed. With `learn`
false every stream starts from the same web and cell links (answers do not depend on stream order); with
`learn` true they build on each other, each stream ends with a save point, and the learned context comes
back in the reply and in the library. The work is done on a copy, so a job never disturbs the open session.

Page and server: `POST /exportcontext`, `/importcontext`, `/job` (requests up to 8 MB). Loading a file
checks every name, number, strength and lean before anything is stored.

A stream in a job may also carry `"truth"`: the stored context it really belongs to. Running a job ignores it
(the reply echoes it). `calibrate` uses it: see `docs/cli.md`.

## Version 2 of the context file, number tokens, related

`aether-context` version 2 may carry `"aliases"` (token to concept, any case, every concept must be in the table) and
`"other"` (the catch-all concept). A version 1 file with either is refused; a file with neither is written as version 1.
A token in a job is looked up as text (so tokenizer ids work): a name in the table, else an alias, else `other`,
else it is unknown. The reply's stream entry then has `to_other` (how many went to the catch-all).
A job may carry `"related": [tokens]` and `"top": n`; the reply then has `"related"`: for each token its `concept`
and the `after` and `before` lists of `[concept, strength, lean]`. See docs/llm-side.md.
