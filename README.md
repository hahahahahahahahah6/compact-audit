# compact-audit

An offline, deterministic Python CLI that compares a pre-compaction transcript
with the summary or handover note that replaced it. It extracts critical items
and reports which surfaces were kept or dropped, with category totals and
severity for triage. No LLM, network calls, keys, or runtime dependencies.
Python 3.9+; MIT licensed.

## Usage

Install the locally built wheel with `python3 -m pip install --no-index dist/compact_audit-0.2.0-py3-none-any.whl`.

```sh
compact-audit --version
compact-audit audit examples/sample-transcript.jsonl examples/sample-summary.md
compact-audit audit examples/sample-transcript.jsonl examples/sample-summary.md --json
compact-audit audit transcript.txt summary.md --min-severity medium
python3 -m compact_audit --help
```

The included examples are entirely synthetic. Their full-coverage summary
returns PASS (exit 0). Removing its migration decision makes the audit FAIL
(exit 2). JSON reports contain the same totals, dropped items, parse-error count,
truncation indicator, verdict, and limitation as human reports.

## Inputs and extraction

Transcripts and summaries are UTF-8, with an optional BOM. Plain text files
are split into non-empty lines. JSONL (`.jsonl`, case insensitive) requires one
object per non-empty line. JSON (`.json`) accepts an array of strings or message
objects, or an object with a `messages` array. Message fields use the first
present of `content`, `text`, and `message`. Values may be strings, nested
message objects, or lists of text blocks; non-text blocks are skipped, including
image blocks, and nested tool-result content is supported. Missing fields yield
no lines. Unsupported selected values, invalid entries, and malformed JSON
count as parse errors. Multiline text is split into non-empty source lines.

Use `-` for either the transcript or the summary to read it from stdin, but not
both. For a stdin transcript, the first non-empty line starting with `{` selects
JSONL; otherwise it is treated as plain text. Empty transcripts yield zero items;
empty summaries drop every extracted item.

```sh
cat transcript.jsonl | compact-audit audit - summary.md
cat summary.md | compact-audit audit transcript.txt -
```

These short, case-insensitive pattern lists are heuristic:

| Category | Triggers | Severity if dropped |
| --- | --- | --- |
| decision | `Decision:`, `decided to`, `we will use`, `chosen`, `agreed to`, `going with` | HIGH |
| constraint | `must not`, `never `, `do not`, `must always`, `only ` followed by a non-empty clause, `required` | HIGH |
| error | word `Error`, `Traceback`, `FAILED`, `failed with`, or `exit code` followed by a non-zero integer | HIGH |
| file_edit | `edited`, `changed`, `created`, `deleted`, `modified`, `wrote`, `rewrote`, `updated` plus a recognized path | MEDIUM |
| todo | `TODO`, `FIXME`, `not done`, `remaining`, `next step`, `still need` | MEDIUM |

Recognized paths include absolute, tilde, relative, and Windows paths, with
forward or backslash separators. They end in `.py`, `.js`, `.ts`, `.tsx`,
`.jsx`, `.md`, `.json`, `.yaml`, `.yml`, `.toml`, `.go`, `.rs`, `.css`,
`.scss`, `.html`, `.htm`, `.sh`, `.bash`, `.zsh`, `.c`, `.h`, `.cpp`, `.hpp`,
`.java`, `.rb`, `.php`, `.txt`, `.cfg`, `.ini`, `.sql`, `.xml`, `.svg`,
`.vue`, `.svelte`, or `.lock`; special names include `Dockerfile`, `Makefile`,
`.gitignore`, `.env.example`, and `LICENSE`. Paths under `src/`, `tests/`, or
`docs/` are also recognized. URLs are excluded. Each matched path becomes a
separate item. A line can produce several categories. Items deduplicate by
category and normalized key. The first 500 unique items in transcript order
are retained; additional unique items set `truncated` to true and prevent PASS.
Within a line, category order is decision, constraint, error, file_edit, todo.
Source text is truncated to 500 characters; matching keys retain the full line.

Matching uses Unicode NFC normalization and casefolding, then collapses
punctuation, underscores, and whitespace to single spaces. Normalized keys must
occur at word boundaries in the normalized summary. Error keys strip digits;
the summary also strips digits for error matching. File edits match either their
normalized full path or basename.

## Exit codes

| Code | Verdict | Meaning |
| --- | --- | --- |
| 0 | PASS | No dropped items, parse errors, or truncation |
| 1 | WARN | Truncated, or dropped items exist but none reach the selected threshold |
| 2 | FAIL | A dropped item reaches the threshold, or any parse error occurred |

The default threshold is `high`: MEDIUM-only drops warn with exit 1. With
`--min-severity medium`, any drop fails with exit 2. Thus an audit with no
threshold-level drops can still warn; PASS requires no drops or truncation. Input I/O,
encoding, and CLI usage errors also return 2 with an explanatory diagnostic.

## Honest limitations

This is surface matching, not semantic judgement. Paraphrase is not detected
and causes false DROPPED results. DROPPED means **not found by surface matching —
verify manually**, rather than certainty that meaning was lost. Severity and
thresholds are triage signals, not evidence that a summary is safe or complete.

Heuristic patterns can miss implicit decisions or overmatch incidental language
(such as unrestricted uses of “only”). Basename matches may conflate different
files; surface matches can accept negated statements. Digit stripping can
conflate distinct errors. A PASS covers only extracted surfaces, and truncation
leaves later items unaudited. Review truncation and the original context manually.
The tool does not inspect repositories, execute transcript content, validate
claims, or recover missing context.

## Differentiation

- **Succession** is a Claude-Code-only plugin with git-pointer claim checks;
  compact-audit is an offline cross-harness CLI over transcript and summary text.
- **session-handover** generates a handover pack; compact-audit audits any summary,
  including auto-compaction output, for loss.
- **catnap** prevents mid-task compaction; compact-audit measures surface items a
  completed compaction left out.
- **model-canary** probes model drift; compact-audit audits context loss.

## Development

Runtime and tests use only the Python standard library. Packaging uses setuptools
and wheel through `pyproject.toml`, with the standard `build` frontend.

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
python3 -m build
```

For an offline environment with build, setuptools, and wheel already installed,
use `python3 -m build --no-isolation` to avoid dependency downloads. Build outputs
are artifacts under `dist/`, not source files.

## Changelog

- **0.2.0:** Added structured JSON and stdin support, BOM-tolerant input,
  broader path recognition, Unicode and word-boundary matching, and regression
  coverage. Truncated audits now WARN unless a FAIL condition takes precedence.
