# Changelog

## v0.2.0 - 2026-12-15

Attempt 1 (`161868`) scored 5/100. The retrospective found a blocking packaging
defect and several robustness gaps. This release fixes the control plane; the
layout engine is unchanged.

### Fixed

- `SKILL.md` frontmatter is now a valid YAML block scalar. Attempt 1 had an
  unquoted `description` containing `: ` which made the DeepSeek Harness skill
  loader ignore the skill (`invalid YAML frontmatter` warning, skill skipped).
- `scripts/run_case.py` adds its own directory to `sys.path`, so sibling
  imports work regardless of the caller's working directory.
- `run_case.py` guards module import and `finalize` with a stdlib-only emergency
  result writer: a fatal failure still writes a valid `result.json`.
- `run_case.py` records the run context (entry script, cwd, interpreter,
  dependency and tool availability) in `run_log.jsonl`, `result.json` and
  `input_summary.json`.
- `RunLog` no longer truncates a shared log file created by another stage.

### Added

- `SKILL.md` runtime card at the top: install root, inputs, single absolute
  entry command, completion gate, failure behaviour; long detail moved to
  `references/`.
- `requirements.txt`, `LICENSE`, `scripts/preflight.py` (frontmatter YAML parse,
  package limits, entry smoke test, dependency declaration).
- Input role decisions now follow explicit case field -> `task.md` mention ->
  filename hint -> content heuristic, record the decision source, and flag
  ambiguity instead of silently guessing.
- `input_manifest` (path, role, size, sha256) and `plan_provenance` (case /
  paper / template hashes, plan origin) in `result.json`.
- `contract_report.json`: every declared contract field, its mapping and the
  unmapped list; nested object/array contracts are flattened for field names.
- Honest failure: with no readable paper, no starting deck and no external plan
  the run ends `failed` with `next_action` instead of building an empty deck.
- `selftest.py` gates on frontmatter YAML, runs the entry from an unrelated CWD
  as a subprocess, and covers the empty-input and nested-contract cases.

## v0.1.0 - 2026-12-14

First attempt (`161868`, score 5/100). The skill package, layout engine,
evidence gate, render verification and self-test suite. Broken YAML frontmatter
made the harness ignore the skill, so no case output was produced.
