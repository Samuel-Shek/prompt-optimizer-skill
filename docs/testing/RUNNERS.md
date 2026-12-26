# Runner attribution and offline regression

Both `run_eval.py` and `trigger_eval.py` accept `--runner unknown|codex|other|claude-official`. The default is `unknown`, labelled **NON-CLAUDE-OFFICIAL**. A binary or shim named `claude` is not proof of which model ran; neither command names nor `--version` output promote a run to official status.

Use `--runner codex` for Codex through a `claude -p` shim. `--runner claude-official` is an explicit operator attestation that the real Claude CLI and Claude service are used without a proxy/shim; the report discloses that this is not independent identity verification. The model option selects a model but does not establish runner identity. Mixed or uncertain runs must use `other` or `unknown`.

Attribution appears in stdout, the manifest and blind review files. `run_eval.py` also writes `EVALUATION.md` to identify raw transcript files without modifying model text or contaminating fidelity checks. Trigger stdout remains JSON and includes attribution in its summary. Resume binds runner declaration and CLI path, so an existing run cannot be relabelled as official.

The C03 fixtures under `evals/fixtures/regression/` are byte-preserved recorded Codex proxy outputs: the B-en failure rewrote the request and omitted the exact-words section; the c03en-1 output preserved it. `provenance.json` records source paths and hashes. Passing these offline regressions demonstrates the checker catches that recorded failure; it does not establish model reliability or official Claude performance. H04 was used for tuning and is excluded from independent evidence. Review any invented quotation.

`run_eval.py --gate` runs `evals/test_runner.py` offline before model execution and records its exit/stdout/stderr. A contract failure stops model calls. A missing required prompt fails before any target call. If the delivery format or a clarification requires human review, the runner records `review_required` and skips the target comparison. The gate exits 1 for failures, unresolved format or semantic decisions, and mechanical risk signals. Review-only cases and authorized transformations need a separate assessment. A clean gate covers mechanical checks only. It cannot certify quality.

The bilingual cases declare the expected output. Cases marked `verbatim_request` compare the known original request with the delivered words and allow a supplied trailing sample in a separate material section. For effect comparisons, `material_source` distinguishes material already supplied to the optimizer, data first supplied to the target, and an explicitly designated sample replacement. In a user-role comparison, missing original material stays missing from the optimized arm.

For compound optimizer instructions, `optimizer_control_prefix` declares the exact opening text to remove once. A marker inside the remaining source is literal content. In gate mode, a missing `mech.keep` entry in the original words or material, an unsourced task or material, or a declared `exclude_from_rules` sentence still present in those sections or the task stops that case before target comparison. An ambiguous excerpt goes to review. C05 and N09 score removal from the support rules in both languages. N07 keeps the quoted customer review intact. N06 records Chinese punctuation as a style observation outside its outcome criteria.

## Independent generations

Each round generates its own optimization and paired comparison. The first round keeps the original file names. Round two uses the suffix `.r2`. Keep the per-round results, including failures. The bilingual exams have 31 items each, including five scoped transformations, and 12 target comparisons per language. A transform that passes the literal checks still requires an independent meaning check.

## Local three-arm study

Run `python3 evals/three_arm/run.py --out NEW_DIRECTORY` with a local Ollama installation and an existing qwen3:14b model. There is no model download. The runner exposes only the raw text to A, raw text and supplied context to B, and the result of optimizing B to C. It preserves every generation, rotates the six target orders, and checks model identity and the frozen inputs. The target has no tools or prior chat and sees the same system message for each arm.

Use the 48 main and 12 reserved fictional tasks separately. A second score for A accepts a warranted missing-information response. Report paired changes, losses, failures, and wall time of calls. Timing includes warmup and cache effects. Extra time for C includes preparation. The exact paired sign test is exploratory. Multiple rounds on one example are dependent. These short tasks do not measure preference, open-ended quality, or ongoing production benefit.

## Action routing

`python3 evals/route_actions.py` emits 16 blind inputs for an assistant with the host rules loaded. Save the predicted labels as a JSON object keyed by item ID and use `--responses FILE` to score. Missing answers count as misses. This complements the 32 binary selection cases in `trigger_eval.py`.

## Diagnosing preparation failures

A preparer can answer the embedded task instead of drafting a prompt. Count malformed handoffs separately even when the downstream answer happens to match. For a follow-up on the 12 reserved items run `python3 evals/three_arm/check_transfer.py PRIMARY_OUT NEW_OUT`. It reuses the original A and B observations, changes the data boundary and placement of preparation instructions, and makes fresh preparation and C calls only. This is an exploratory adapter comparison. It cannot separate the effects of instruction order, wrapping and stronger verbatim guidance.

`three_arm/handoff.py` is for literal tasks only. It encodes the source as a JSON value and places the preparation request after it. Its conservative check identifies a single verbatim handoff without added text. Other outputs require review. Never use an unverified preparer reply to authorize or execute a real action.
