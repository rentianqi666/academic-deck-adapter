# Contract: what goes in, what comes out

## 1. Case discovery

`ingest.py` never trusts a fixed schema. It flattens `case.json` into dotted keys,
resolves every string that looks like a path against the case directory, its
parent, the working directory, and the conventional roots `/input`, `/app/input`,
`/app/work`, `/app/data`, then classifies the files it actually found.

Classification is by name *and* by content:

| role | name hints | content test |
|-|-|-|
| template | `template`, `master`, `theme`, `模板`, `母版` | few slides, many layouts |
| starting deck | `deck`, `slides`, `start`, `source`, `演示`, `稿` | ≥3 slides with real text |
| paper | any document extension | readable text ≥ 200 chars |

When only one pptx exists:

* ≥3 content slides and ≥120 characters of text → used as **both** template and
  deck: the run mode becomes `reflow` (content is kept, layout is rebuilt);
* otherwise → used as a **template**, the deck is built from the paper
  (`build` mode).

With two pptx files the role is decided in this priority order:

1. an explicit case field (`template*` / `*deck*`, `starting_deck`, …);
2. a `task.md` mention on a line that names `template` / `模板` or
   `deck` / `starting` / `旧稿`;
3. filename hints;
4. content heuristics (fewest content slides = template, most text = deck).

The decision source for each role is written to
`input_summary.json.roles.decision_source` and `input_manifest.roles`. When two
pptx candidates exist and only content heuristics separated them, the run records
`ambiguous: true` and `result.json` becomes `partial` with a `next_action` — it
does not pretend the guess was certain.

Everything discovered is written to `input_summary.json`, including
`case_keys` (which keys the case actually had) and the rationale for the role
decision, so an unexpected schema is visible rather than invisible.

### Contract discovery

Besides `case.json`, files in the case directory and `/input` whose names look
like `execution-contract`, `contract`, `schema`, `interface-example`,
`deliverable` or `output` are read for field declarations (JSON contract blocks,
Markdown/text `field: description` lines and backticked identifiers). Their
fields are merged into the requested contract, with per-field provenance in
`contract_report.json.field_sources` and every source file listed under
`documents`. An interface *example* that merely shows case inputs is ignored
unless it contains an explicit `output_contract` / `required` / `fields` block.

## 2. Figure assets

Preference order when a slide needs a figure:

1. `figure.path` on the plan (migrated decks and case-supplied files);
2. a raster embedded in the paper PDF on the **same page** as the caption;
3. any image file the case supplied (used once each, largest first);
4. a page crop above the caption, for vector-only figures (needs `pdftoppm`);
5. otherwise a caption card plus `figure-missing` in the audit.

A figure is never borrowed from a different page just because one was available:
showing the wrong figure is worse than showing a caption card.

## 3. Page plan (`plan.json`)

```json
{
 "schema": "deck_plan/v1",
 "case_id": "…",
 "meta": {
   "title": "…", "subtitle": "…", "footer": "…",
   "language": "en|zh|mixed", "audience": "…", "duration_min": 10,
   "slide_count_target": 12
 },
 "slides": [
   {
     "id": "s03",
     "role": "title|section|content|two|picture",
     "title": "…",
     "claim": "one-page claim (title may be edited to a claim sentence)",
     "claim_support": {"status": "deterministic-extract|migrated-from-deck|agent-authored|title",
                       "quotes": [{"page": 4, "section": "2 Methods", "quote": "…"}]},
     "subtitle": "…",
     "bullets": [{"text": "…", "level": 0, "evidence": [{"page": 4, "section": "2 Methods", "quote": "…"}]}],
     "columns": [{"title": "…", "bullets": [{"text": "…", "level": 0}]}],
     "figure": {"ref": "Figure 2", "path": "/abs/path.png", "caption": "…", "page": 5},
     "figures": [{"ref": "Figure 3", "path": "…"}],
     "table": {"header": ["col"], "rows": [["cell"]], "note": "…"},
     "notes": "speaker script",
      "source_slide": 4,
      "evidence": [{"kind": "quote|figure|table|deck|chart", "page": 4, "section": "…", "quote": "…", "ref": "Figure 2"}]
   }
 ]
}
```

Rules enforced by `plan_lint.py`:

* `role` is normalised (`cover→title`, `divider→section`, `image→picture`,
  `text→content`, `two-column→two`); unknown roles become `content`;
* empty bullets, boilerplate placeholders ("Click to add text") and empty slides
  are dropped and the drop is recorded;
* a title longer than 120 characters is clipped at a word boundary and recorded;
* `figure.path` that does not exist is dropped so the resolver can find another
  asset;
* a table needs a header and at least one row to survive;
* notes are generated when missing (claim + evidence pointer), never left empty.
* every content page gets a `claim` (the title is a valid fallback) and
  `claim_support.quotes` are verified with the same verbatim/number/figure gates
  as bullet evidence;
* `claim` longer than 110 characters is clipped and recorded;
* generic titles (Background, Methods, Results, Discussion, …) are flagged by
  `claim_like_rate`; the deterministic planner writes claim sentences instead.

### Evidence digest and claim-first planning

`run_case.py` writes `digest.json`/`digest.md` (and `digest.py` can be run on its
own) before planning. The digest contains: paper identity, brief, contract
fields, section list, bounded verbatim evidence sentences with page/section ids,
two-digit number registry, figure/table registry, template layout inventory, and
a migrated-deck outline. It is the only thing an agent should use to author or
edit a plan: claim titles may be editorial summaries, bullets/numbers/quotes must
come from the digest verbatim.

The plan is rewritten in normalised form and saved again before the build, so
`plan.json` in the output is exactly what produced the deck.

## 4. `result.json`

Canonical block (always present):

```json
{
 "schema": "academic-deck-adapter/result/v1",
 "case_id": "…",
 "run_id": "…",
 "generated_at": "…",
 "status": "ok | partial | failed",
 "summary": "one line",
 "deck": {"path","exists","bytes","sha256","slides","title","language","mode",
          "template_source","template_path","source_deck","layout_per_page",
          "page_count_target","page_count_deviation"},
 "quality": {
   "inheritance": {"layouts_available","chosen","pages_on_template_layout",
                   "pages_with_placeholder_text","fallback_shapes",
                   "inheritance_violations","distinct_title_boxes"},
   "fit": {"min_body_pt","max_body_pt","splits","truncations","pages_missing_notes"},
   "figures": {"figure_pages","max_aspect_deviation","min_dpi"},
   "rendering": {"status","pages","page_count_matches","text_recall_min",
                 "images_missing_pages","ink_within_page","font_substitutions",
                 "preview_pages"},
   "evidence": {"anchors","unverified_anchors","verbatim_rate",
                "paper_verbatim_rate","deck_traceable","numbers_checked",
                "completeness","coverage","claims"}
  },
  "quality_summary": {"flat quality metrics; also written to quality_summary.json"},
  "evidence": {"map_path", "...counts"},
  "contract": {"source","requested_fields","satisfied_fields","unmapped_fields",
               "raw_present","report_path","field_sources","documents"},
  "contract_echo": {"<field>": {"value": …, "mapped": true|false}},
  "contract_tree": {"nested echo of the declared contract shape"},
  "contract_report_path": "…/contract_report.json",
  "quality_summary_path": "…/quality_summary.json",
  "evidence_summary_path": "…/evidence_summary.json",
  "speaker_notes_path": "…/speaker_notes.md",
 "input_manifest": {"schema","case_path","case_sha256","mode","roles","task_md","files"},
 "plan_provenance": {"case_id","case_sha256","paper","template","starting_deck",
                     "plan_generated_by","plan_slides","recorded_at"},
 "run_context": {"entry_script","cwd","python","python_executable","platform",
                 "dependencies","missing_required","tools","started_at"},
 "next_action": ["…"],
 "artifacts": [{"name","path","exists","bytes","sha256","description"}],
 "uncertainty": ["…"],
 "limitations": ["…"],
 "changes": [{"page","decision"} | {"slide","decision","detail"}],
 "errors": [{"stage","error","traceback"}]
}
```

### Contract echo

Every key declared by the case under `output_contract` appears three times:

1. as a top-level field when the name is a valid identifier;
2. inside `contract_echo` with `mapped` and the value actually used;
3. inside `contract.satisfied_fields` / `contract.unmapped_fields`.

The full mapping is also written to `contract_report.json`: the raw contract as
received, every requested field, its value, its type, its mapped flag, the
source field description, per-field provenance (`field_sources`), the discovered
contract documents and a nested `tree` echo that preserves the declared shape.
Nested contracts (object / array / `required` / `properties`) are flattened to
field names; a field the mapper cannot recognise is kept in `result.json` as a
key with `null` and listed under `unmapped`, never silently dropped.
`satisfied_fields` only contains fields that were actually mapped.

## 4.1 Honest status and next_action

* `ok` — a deck was produced, the render check is `ok`, the plan gate raised no
  errors, there are no stage errors, and there is no split/truncation/content
  loss/dropped object/ambiguous role.
* `partial` — a deck exists but one of those checks degraded; `uncertainty` and
  `next_action` explain what to fix.
* `failed` — no deck was produced **or** the case has no readable source material
  (no paper, no starting deck, no external plan). `next_action` lists concrete
  steps and `errors[]` names the stage. An empty deck is never returned as a
  success.

`input_manifest.files` lists every resolved input with role, origin, size and
SHA-256, so a reviewer can prove the output came from this case's files.

Mapping is by name hints: `deck*|pptx|editable_pptx|presentation*|slide_path|file`
→ deck path, `pdf*|export*` → pdf path, `slide_count|pages|num_slides|page_count`
→ page count, `status` → status, `summary|abstract|description` → summary,
`evidence|citation|source_map|sources|page_evidence` → evidence map path,
`render*|export_status` → render summary, `template|layout|master|theme` →
template block, `uncertain*|limitation*` → uncertainty, `figure*|chart*|images`
→ figure page count, `notes*|speaker_notes*|script` → speaker notes path,
`font*|typeface*` → fonts. Unmatched fields are echoed as `null` and listed in
`unmapped_fields` — never omitted.

## 5. Exit behaviour

`run_case.py` resolves its own directory (`sys.path` bootstrap), so it runs from
any CWD. It returns 0 when `status` is `ok` or `partial`, 1 when `failed`. A
grader that only reads `result.json` can distinguish:

* `ok` — every gate passed and rendering was verified;
* `partial` — a deck exists, but a check degraded or content was split;
* `failed` — no deck or no source material; `errors[]` and `next_action` say where.

If the pipeline itself breaks (missing package, import error, `finalize` crash),
a stdlib-only emergency writer still writes a valid `result.json` with
`status: failed`, the failing stage and a `next_action`.
