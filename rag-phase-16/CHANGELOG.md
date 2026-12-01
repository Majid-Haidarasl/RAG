# Changelog

All versions of rag-core, newest first. Phase N of the plan shipped as version 0.N.0;
Phases 1 and 2 were planning kits in their own folders (`rag-phase-01`, `rag-phase-02`).

## [Unreleased]

- Possible answer / solution for an issue (spec 12.5): `PossibleAnswerService`
  and `PossibleSolution` in the IKE context. Direct answer and citations come
  from the node-scoped Q&A (kept only when grounded and, with a judge,
  accepted); solution path, research needed, suggested executors, known limits
  and related unresolved issues come from the IKE graph and records. Without a
  usable answer it says the knowledge is insufficient (fa + en) instead of
  answering. `ike/infrastructure/solution_acl.py` adapts the Q&A service and
  judge.
- TransferPackage carries typed content (spec 10.3) next to its text fields:
  `TransferContent` in `transfer/domain/content.py` with node identity, projects
  and their research, achievements, challenges, issues with sub-issues and
  progress (recorded or the 14.1 estimate), unresolved issues, research gaps,
  executor note, RFP status, decisions needed, citations and judge notes. Filled
  from existing data only; project, gap and RFP data come through
  `transfer/infrastructure/tracking_acl.py`. Stored payloads include it (one new
  revision per package); older payloads still load via `from_payload`.
- Generated RFPs, proposal evaluation reports and bidder feedback are recorded
  as knowledge items (spec 7.1, 15.1): `GeneratedDocument` and
  `GeneratedKnowledgeRecorder` in the knowledge context, ACLs in `rfp` and
  `proposals`, with the kind as `subject_domain`, origin issues and source
  references in the version metadata and the normal version lifecycle.
  `run_rfp_check.py` reports them as `knowledge_records`.
- Central prompt registry (spec 8.3): `config/prompts/registry.yaml` with
  `models/domain/prompt_registry.py` and a soft-fail loader. It lists every
  kit prompt with category, task type, version (from the prompt file), a
  content hash that locks the text, output format, citation behaviour, rubric
  link, placeholders and test records. All twelve 8.3 categories are listed;
  issue decomposition is external (Phase 2 prompt) and four categories are
  deterministic with no prompt. No new prompt text.
- Issue progress follows the spec 14.1 factors when no progress is recorded:
  `factor_progress` in `issues/domain/progress.py` (sub-issues defined,
  supporting knowledge, executor mapping, proposed answer, required research,
  sub-issue resolution, review). Resolved stays 100 and `explicit_progress`
  stays an override. Weights are in `config/rag.yaml` `issues.progress`. The
  IKE view uses it; `Issue.progress()` keeps the Phase 7 roll-up. The spec
  sample statuses map onto the seven states as a read-only `stage` label.
- Issue intake suggests a category, an AR-SW-022 priority (P1 only for a
  complete outage), sub-issue codes and executors (spec 12.1):
  `IntakeSuggester`, `IntakeOutcome.suggestions`, the `ExecutorSuggester`
  port and `MatcherExecutorSuggester` in the executors ACL. Suggestions never
  change the issue.
- Issue comparison also covers prior promoted answers, projects and
  challenges / unsolved issues (spec 12.4): `IssueComparator.compare_references`,
  `IssueProfile.of_reference`, the `issues/infrastructure/references_acl.py`
  ACL, and `IntakeOutcome.references` when `IssueService` gets `references=`.
- Duplicate detection reports same (exact or near) content recorded with
  different metadata (`MetadataDuplicate`: document id, version, owner node,
  type, titles, status, date, confidentiality) when `compare_metadata` is on;
  the document-level corpus dedup run turns it on.
- Judge results carry a spec 16.2 `report` (score, accept/reject, explanation,
  missing information, unsupported claims, too much / too little detail,
  revision suggestions, follow-up actions) and `needs_human_review` when not
  accepted; transfer package reviews expose `needs_human_review` too.
- Live Q&A opens a `RetrievalSession` (`RetrievalQuery`, `RetrievedChunk`,
  `SimilarityScore`) per question and closes it grounded or abstained
  (`QaAnswer.session`, not serialized). Rule and LLM judges attach a
  `JudgeEvaluation` built from `Rubric.judge_rubric` (`JudgeResult.evaluation`).
- DDD layering: application modules no longer import infrastructure and domain
  modules no longer import application code (AST test in
  `tests/unit/hardening/`). File loaders and default wiring moved to
  `*/infrastructure/` (`loading.py`, `factories.py`, `pipeline.py`,
  `corpus.py`); `estimate_tokens` moved to `shared_kernel.tokens`;
  `InMemoryChunkStore` moved to `rag.domain.memory_store`.
  `rag/application/corpus.py` stays as a re-export for rag-app.
- `FeedbackReport` adds `strengths`, `weaknesses`, `unclear_assumptions`,
  `technical_risks` and `ambiguities` (spec 15.3), derived from the criterion
  scores, missing sections, recorded evaluator note and clarification requests.
  `IkeRelation` adds optional `created_at` and `provenance`; the builder stamps
  provenance on every relation and `created_at` when given a clock. Older graph
  JSON without the fields still loads.
- Ship `config/model-registry.yaml` 0.3.0 (verbatim from rag-phase-02). Production
  `InMemoryModelRegistry(path=...)` soft-loads it (`lvm_factory`); missing or
  invalid file warns once and falls back to `PHASE2_BASELINE`. Checklist marks
  the kit path `done` (done=64 / external=12; phase 2 `done`; other phase-2
  items remain external in rag-phase-02).
- Issue comparison thresholds and score mix live under `issues.comparison` in
  `config/rag.yaml` (loaded into `ComparisonConfig`); domain constants remain
  fallback defaults. Transfer detail rules load from
  `config/transfer/detail_rules.yaml` with soft-fail to `DEFAULT_RULES`.
  Package `min_judge_score` comes from the receiving layer registry (blank →
  rubric `accept_total`, never a silent `0`).
- Wire LVM extraction into ingest, research-gap quality inputs, embedding near-dedup,
  answer promotion, and IKE relation emission that were left unfinished after v1.0.
- Optional knowledge metadata fields (`subdomain`, `author`, `priority`,
  `target_transfer_layer`, `suggested_detail_level`); `MetadataRecord` and
  `FeedbackReport` value objects; cross-cycle delivery fallback for
  `DeliverLatestPackage`; prioritization advice prompts moved to YAML; domain
  layers no longer import infrastructure prompt loaders.
- `QaAnswer.related` is now a `RelatedRefs` object (documents, issues, executors)
  with IKE-backed issue and executor ids; readers accept the legacy list shape.
- Soft-fail `resolve_ike_graph` loads `ike.graph_path` when `qa.related_refs.use_ike`
  is true; `scripts/run_ike_check.py` writes `IkeGraph.to_dict()` JSON there.
  API startup, `run_rag_demo.py`, and `run_eval_check.py` pass the graph into QA
  so related issues/executors fill when the file exists.
- Core test suite: 1980 tests pass (full `pytest` in rag-phase-16, 10 Azar 1405 / 1 Dec 2026);
  the api suite (46 at release) was not re-counted. A few may be skipped depending on the machine.

## [1.0.0] — 1405-09-03, Phase 16, release

- Release check `scripts/run_release_check.py` with `config/release.yaml`: one version everywhere,
  release documents complete, phrase scan of every text file, slide deck, evidence of the run,
  changelog, checklist and the evaluation defaults. New tests in `tests/unit/release/`.
- `config/eval.yaml`: `ai_ids` back to `baseline`, as measured in the Phase 15 run (2/4 accepted,
  0 invented ids, against 1/4 for `listed_guarded`). `listed_guarded` stays as a variant.
- Checklist: every deliverable is done; only the `v1.0` tag is left. A phase whose items are
  done here or delivered in their own folder now counts as `done`.
- New documents: `README.md`, `docs/user-guide.md`, `docs/final-report.md`, `docs/technical/`,
  `docs/phase-16/final-checklist.md`, `eval/evidence/`, `presentation/`, `training/`.
- Install guide for Ubuntu and Windows 11 (WSL 2).
- Final run: line coverage 96.3 %, branch coverage 89.8 %, every phase PASS; tag `v1.0`.
  Current suite size is about 1840 core tests and 46 api tests; a few may be skipped depending on the machine.
- Presentation redesigned after the release: 15 slides edited in PowerPoint (font B Nazanin);
  `presentation/build_slides.js` keeps the earlier 12-slide draft. The deck check now allows 10-15 slides.
- Cleaner output: every summary block now starts with `======== PHASE N SUMMARY ========`;
  the run notes in the READMEs and scripts were shortened and made consistent.

## [0.15.0] — 1405-09-03, Phase 15, unit-test completion and hardening

- 150 new tests for edge cases and error paths; coverage with pytest-cov and a gate of 80 %.
- Three small fixes found by those tests; fact pre-check in front of the strict judge
  (`strict_precheck`) and the invented-id guard (`listed_guarded`).
- Release checklist `config/release-checklist.yaml`; tag `v0.9` (final trial core).
- Reference run: 1643 tests passed, line coverage 96.3 %, branch coverage 89.6 %.

## [0.14.0] — Phase 14, prompt testing and model tuning

- Bilingual gold set (16 pairs, 32 items), ranking metrics, judge agreement and a selection
  rule with tie-breakers; variants for retrieval, QA prompt, judge prompt and required ids.
- `config/eval.yaml` and `docs/phase-14/updated-metrics.md`.

## [0.13.0] — Phase 13, RFPs and proposals

- RFP blueprints, validation and grounding; proposal registry, weighted evaluation, decision
  check and feedback; AI texts checked for required ids.

## [0.12.0] — Phase 12, project tracking and key issues

- Projects, achievements, challenges, research gaps, unsolved issues and a scorecard;
  weighted key-issue priority with a sensitivity check.

## [0.11.0] — Phase 11, cyclic processing and knowledge transfer

- Bottom-up cycle over the hierarchy, TransferPackage generation with detail levels,
  review, suggestions and CSV export.

## [0.10.0] — Phase 10, judge and rubric

- Rubric, score parser, thresholds, a rule judge and an LLM judge; calibration set of 14 cases.

## [0.9.0] — Phase 9, executors and IKE

- Executor profiles, expertise, capacity and matching; issue-knowledge relations and summaries.

## [0.8.0] — Phase 8, hybrid retrieval and node-scoped Q&A

- SQLite index, BM25 + embedding retrieval, context assembly, answers with citations and a fact check.

## [0.7.0] — Phase 7, issues and sub-issues

- Issue / sub-issue model, status, comparison with knowledge and decomposition.

## [0.6.0] — Phase 6, layer and node registry

- Layers L0–L4 and nodes of ArmanRayan, workflows and retrieval scope.

## [0.5.0] — Phase 5, knowledge lifecycle and duplicates

- KnowledgeItem / Version / Chunk lifecycle; exact, near-duplicate and overlap detection.

## [0.4.0] — Phase 4, ingestion and chunking

- DOCX / DOC / PDF parsers, metadata schema, source references and chunking.

## [0.3.0] — Phase 3, DDD architecture

- Bounded contexts, domain model, context map, unit-test plan and the project skeleton.
