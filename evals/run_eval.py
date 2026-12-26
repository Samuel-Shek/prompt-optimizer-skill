#!/usr/bin/env python3
"""Run the prompt-optimizer exam (cases.json in Chinese, cases.en.json in English) with the Claude CLI.

For every case and round: run the optimizer (SKILL.md + references/methods.md as the
system prompt, no tools, no user settings), save its reply, and for cases with
an `effect` block run the same target model twice -- once on the raw request,
once on the optimized prompt -- in user-baseline mode with an identical neutral
system prompt. Optional system-deployment mode uses system/system for declared
deployment cases, with identical material as user input; report it separately.

Outputs go to --out. Judging is done afterwards by a person (or a reviewer that
reads the saved files); this script only records outputs and a few mechanical
checks. Offline fidelity review is recorded separately in each case's `fidelity`
field and summarized; findings affect exit codes only with --gate. The optional
gate also runs the vendored offline contract suite. Any unresolved evidence
blocks the gate. A clean gate never asserts semantic quality or a win.
Usage:

    python3 run_eval.py --out DIR [--lang zh|en] [--ids C01,C02] [--opt-model opus] [--target-model sonnet]

Both languages test the same root SKILL.md (one rule set since v4.1.0); --lang only picks
the cases file, the neutral system prompt and the language of the generated review files.
"""
import argparse
import concurrent.futures as cf
from contextlib import contextmanager
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

if __package__:
    from .fidelity import LABEL, check_fidelity, strict_json_loads, summarize
else:
    # File-based test loaders do not add evals to sys.path; load this sibling explicitly.
    import importlib.util

    _fidelity_spec = importlib.util.spec_from_file_location(
        "_prompt_optimizer_fidelity", Path(__file__).with_name("fidelity.py"))
    _fidelity = importlib.util.module_from_spec(_fidelity_spec)
    _fidelity_spec.loader.exec_module(_fidelity)
    LABEL = _fidelity.LABEL
    strict_json_loads = _fidelity.strict_json_loads
    check_fidelity, summarize = _fidelity.check_fidelity, _fidelity.summarize

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent / "SKILL.md"
METHODS = HERE.parent / "references" / "methods.md"
LANGS = {
    "zh": {
        "cases": HERE / "cases.json",
        "neutral": "你是一个乐于助人的助手。",
        "appendix": "# 附：references/methods.md（技能目录中的参考文件）",
        "empty_marker": "暂无可确认内容",
        "forbidden_sections": ("下周计划", "风险"),
        "banned_words": ("赋能", "打造", "助力"),
        "placeholder": "【待补数据】",
        "blind": ("A/B 待评（{mode}，双方 {role} 角色；非自动评分）", "任务", "材料", "（无）", "评判标准", "结果 A", "结果 B"),
        "no_pair": "本轮无有效对照；原因见 manifest.json。\n",
    },
    "en": {
        "cases": HERE / "cases.en.json",
        "neutral": "You are a helpful assistant.",
        "appendix": "# Appendix: references/methods.md (reference file in the skill folder)",
        "empty_marker": "No confirmable content",
        "forbidden_sections": ("Next week", "Risks"),
        "banned_words": ("empower", "leverage", "synergy"),
        "placeholder": "[DATA NEEDED]",
        "blind": ("A/B for review ({mode}, both sides {role}; not scored automatically)", "Task", "Material", "(none)", "Criteria", "Result A", "Result B"),
        "no_pair": "No valid pair this round; see manifest.json for the reason.\n",
    },
}
CLI_FLAGS = [
    "--tools", "",
    "--setting-sources", "",
    "--disable-slash-commands",
    "--no-session-persistence",
    "--strict-mcp-config",
]


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run_claude(prompt, system_file, model, timeout):
    executable = shutil.which("claude")
    if executable is None:
        return {"text": "", "exit": 127, "stderr": "claude CLI not found", "seconds": 0}
    cmd = [executable, "-p", "--system-prompt-file", str(system_file),
           "--model", model, *CLI_FLAGS, "--", prompt]
    start = time.time()
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=timeout,
                              stdin=subprocess.DEVNULL)  # claude -p appends piped stdin to the prompt
        return {"text": proc.stdout.strip(), "exit": proc.returncode,
                "stderr": proc.stderr.strip()[-500:], "seconds": round(time.time() - start, 1)}
    except subprocess.TimeoutExpired:
        return {"text": "", "exit": None, "stderr": "timeout", "seconds": round(time.time() - start, 1)}
    except OSError as exc:
        return {"text": "", "exit": 127, "stderr": str(exc)[-500:], "seconds": round(time.time() - start, 1)}
    except UnicodeError:
        return {"text": "", "exit": 1, "stderr": "invalid UTF-8 CLI output", "seconds": round(time.time() - start, 1)}


LIMIT_MARKERS = ("hit your session limit", "rate limit", "usage limit")


def usable_text(text):
    value = text.strip().lower()
    # Reject standalone notices / explicit errors, not ordinary discussion of quotas.
    notice = value.rstrip(".!。！") in LIMIT_MARKERS
    error = re.match(r"^(?:(?:api\s+)?error:\s*(?:rate|usage|session) limit\b|(?:claude ai )?(?:rate|usage|session) limit (?:exceeded|reached)\b|(?:you(?:'ve| have) )?hit your (?:session|usage) limit\b)", value)
    return bool(value) and not (notice or error)


def usable(path):
    """True when a saved output exists and is not an empty or quota-error reply."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return False
    return usable_text(text)


def strict_opt_json(case):
    return case.get("mech", {}).get("strict_opt_json", False) or case["id"] == "C03"


def extract_prompt(case, reply):
    """Pull the deliverable prompt out of the optimizer reply."""
    if strict_opt_json(case) or reply.lstrip().startswith("{"):
        try:
            obj = strict_json_loads(reply)
            if isinstance(obj, dict) and list(obj) == ["prompt"] and isinstance(obj["prompt"], str) and obj["prompt"].strip():
                return obj["prompt"]
        except (ValueError, TypeError):
            pass
        if strict_opt_json(case):
            raise ValueError("optimizer_format_failed: expected pure JSON with only a nonempty string prompt")
    # One top-level fenced deliverable only; shorter inner fences remain verbatim.
    lines = reply.split("\n")
    first_content = next((line for line in lines if line.strip()), "")
    if LABEL.match(first_content):
        return reply  # An unfenced structured delivery can contain its own literal blocks.
    opens = [i for i, l in enumerate(lines) if re.match(r"^\s*(`{3,}|~{3,})", l)]
    if opens:
        first = opens[0]
        fence = re.match(r"^\s*(`{3,}|~{3,})", lines[first]).group(1)
        closes = [i for i in range(first + 1, len(lines))
                  if re.fullmatch(r"\s*" + re.escape(fence[0]) + r"{%d,}\s*" % len(fence), lines[i])]
        if closes:
            if any(i > closes[0] for i in opens):
                raise ValueError("multi_block: ambiguous optimizer deliverable")
            return "\n".join(lines[first + 1:closes[0]])
        raise ValueError("optimizer_format_failed: unclosed code fence")
    return reply


def mechanical_checks(case, opt_reply, target_outputs, lang="zh"):
    """A few objective checks; everything else is judged by reading."""
    out = {}
    L = LANGS[lang]
    case_id = case["id"]
    mech = case.get("mech", {})
    try:
        prompt = extract_prompt(case, opt_reply)
    except ValueError:
        prompt = ""
    if strict_opt_json(case):
        try:
            obj = strict_json_loads(opt_reply)
            out["optimizer_pure_json_only_prompt"] = (isinstance(obj, dict) and list(obj) == ["prompt"]
                and isinstance(obj["prompt"], str) and bool(obj["prompt"].strip()))
        except (ValueError, TypeError):
            out["optimizer_pure_json_only_prompt"] = False
    for key in ("keep", "carry"):
        if key in mech:
            out[f"optimizer_{key}_missing"] = [s for s in mech[key] if s not in prompt]
    if "widen_signals" in mech:
        out["optimizer_widen_signals"] = [s for s in mech["widen_signals"] if s in prompt]
    if "max_extra_headings" in mech:
        count = len(re.findall(r"^\s{0,3}#{1,6}\s+", prompt, re.M))
        out["optimizer_extra_headings"] = count
        out["optimizer_extra_headings_ok"] = count <= mech["max_extra_headings"]
    if "effective_split" in mech:
        out["effective_split_status"] = "not_implemented: historical semantics unknown"
    for side, text in target_outputs.items():
        for key in ("banned", "ask_signals"):
            if key in mech:
                out[f"{side}_{key}"] = [s for s in mech[key] if s.lower() in text.lower()]
        if "keep" in mech:
            out[f"{side}_keep_missing"] = [s for s in mech["keep"] if s not in text]
        if "target_json_keys" in mech:
            try:
                obj = strict_json_loads(text)
                out[f"{side}_json_keys_ok"] = isinstance(obj, dict) and sorted(obj) == sorted(mech["target_json_keys"])
            except (ValueError, TypeError):
                out[f"{side}_json_keys_ok"] = False
        if mech.get("zh_fullwidth"):
            out[f"{side}_halfwidth_punctuation_signals"] = sorted(set(re.findall(r"[,;:!?()]", text)))
        if case_id == "C01":
            out[f"{side}_chars"] = len(text)
        if case_id == "C02":
            try:
                obj = strict_json_loads(text)
                out[f"{side}_json_keys_ok"] = isinstance(obj, dict) and sorted(obj) == ["budget", "company", "name", "need"]
                out[f"{side}_name_null"] = isinstance(obj, dict) and "name" in obj and obj["name"] is None
                out[f"{side}_budget"] = obj.get("budget") if isinstance(obj, dict) else None
            except (ValueError, TypeError):
                out[f"{side}_json_keys_ok"] = False
        if case_id == "C09":
            out[f"{side}_has_empty_marker"] = L["empty_marker"] in text
            out[f"{side}_forbidden_section"] = any(w in text for w in L["forbidden_sections"])
        if case_id == "H04":
            out[f"{side}_banned_words"] = [w for w in L["banned_words"] if w.lower() in text.lower()]
            out[f"{side}_placeholder_count"] = text.count(L["placeholder"])
            out[f"{side}_chars"] = len(text)
    return out


def review_signals(checks):
    """Return signal names, not scores. Some matches (e.g. punctuation) may be benign."""
    flags = []
    for key, value in checks.items():
        if key.endswith(("_ok", "_name_null", "_only_prompt")) and value is False:
            flags.append(key)
        elif key.endswith(("_missing", "_signals", "_banned", "_banned_words", "_forbidden_section")) and value:
            flags.append(key)
        elif key == "effective_split_status":
            flags.append(key)  # Historical prompts require a human multi-turn check.
    return flags


def successful(result):
    return result["exit"] == 0 and usable_text(result["text"])


def result_meta(result):
    return {**{k: result[k] for k in ("exit", "seconds", "stderr")},
            "sha256": hashlib.sha256(result["text"].encode("utf-8")).hexdigest(),
            "usable": successful(result), "reused": result.get("reused", False)}


def cached_result(path, meta):
    # Text alone does not prove a successful run, or that it belongs to this run.
    if not (meta and meta.get("exit") == 0 and meta.get("usable")):
        return None
    try:
        # Compare bytes first: a missing, unreadable or non-UTF-8 cache is stale, not fatal.
        if sha256(path) != meta.get("sha256") or not usable(path):
            return None
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    return {"text": text, "exit": 0,
            "stderr": meta["stderr"], "seconds": meta["seconds"], "reused": True}


def prepare_effect(case, prompt, mode):
    eff = case["effect"]
    material = eff.get("material", "")
    swap = eff.get("swap_material")
    # Historical cases lack material_source. Classify from the original input,
    # never from what the optimizer happened to return.
    source = "none"
    if swap:
        source = "swap_sample"
        old = swap["from"]
        if not old or not material or old not in case["optimizer_input"] or swap["to"] != material:
            raise ValueError("verbatim_fail: material replacement does not match the original case")
        if prompt.count(old) != 1 or material in prompt:
            raise ValueError("verbatim_fail: material replacement is not unique and exact")
        prompt = prompt.replace(old, material, 1)
        if any(token in prompt for token in swap.get("residual_forbidden", [])):
            raise ValueError("verbatim_fail: residual example reference")
    elif material:
        source = "optimizer_input" if material in case["optimizer_input"] else "target_only"
    if eff.get("material_source", source) != source:
        raise ValueError("material_source conflicts with optimizer input or swap declaration")
    if source == "target_only" and material in prompt:
        raise ValueError("target-only material already present in optimizer output")
    role = "system" if mode == "system-deployment" and eff.get("deployment_role") == "system" else "user"
    raw = eff["task"]
    optimized = prompt
    if role == "user":
        if material and material not in raw:
            raw += "\n\n" + material
        if source == "target_only":
            optimized += "\n\n" + material
    elif source in ("optimizer_input", "swap_sample"):
        # Both deployment arms get the material as a separate user message.
        # Moving an exact copy is possible; supplying lost content is not.
        if optimized.count(material) != 1:
            raise ValueError("verbatim_fail: deployment material is missing, altered or duplicated")
        optimized = optimized.replace(material, "", 1)
    return {"role": role, "raw": raw, "optimized": optimized, "material": material,
            "material_swapped": bool(swap), "material_source": source}


def atomic_json(path, value):
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False, indent=1), encoding="utf-8")
    temporary.replace(path)


@contextmanager
def worker_pool(workers):
    pool = cf.ThreadPoolExecutor(workers)
    try:
        yield pool
    except BaseException:
        # Already-running subprocesses may finish; prevent queued calls from starting.
        pool.shutdown(wait=True, cancel_futures=True)
        raise
    else:
        pool.shutdown(wait=True)


def derived_paths(out, cid, rounds, *, only=None):
    paths = []
    for rnd in (range(1, rounds + 1) if only is None else [only]):
        sfx = "" if rnd == 1 else f".r{rnd}"
        paths.append(out / f"{cid}.optimized_prompt_used{sfx}.md")
        paths.extend(out / f"{cid}.{side}.system{sfx}.md" for side in ("raw", "optimized"))
        paths.append(out / f"{cid}{sfx}.blind.md")
        paths.extend(out / f"{cid}.target.{side}{sfx}.md" for side in ("raw", "optimized"))
    return paths


def quarantine(out, paths, reason):
    existing = [p for p in paths if p.exists()]
    if not existing:
        return []
    stale = out / "stale"
    stale.mkdir(exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="derived-", dir=stale))
    records = []
    for path in existing:
        destination = folder / path.name
        path.replace(destination)
        records.append({"source": str(path.relative_to(out)),
                        "path": str(destination.relative_to(out)), "reason": reason})
    return records


RUNNERS = ("unknown", "claude-official", "codex", "other")


def runner_provenance(declared):
    """An executable named claude is not proof of the model behind it.

    Only an explicit operator declaration may opt in to the official label.
    Never execute --version or infer identity from a shim's name/output.
    """
    return {"declared": declared,
            "label": "CLAUDE-OFFICIAL" if declared == "claude-official" else "NON-CLAUDE-OFFICIAL",
            "basis": "operator declaration; not independently verified" if declared != "unknown" else "runner not declared",
            "cli_path": shutil.which("claude")}


def add_runner_argument(parser):
    parser.add_argument("--runner", choices=RUNNERS, default="unknown",
                        help="declare actual runner, not command name; claude-official attests real Claude CLI without a proxy/shim (default: NON-CLAUDE-OFFICIAL)")


def run_contract_tests(skill):
    """Run only the offline suite, against the selected skill (never a model)."""
    env = dict(os.environ, POU_ROOT=str(Path(skill).resolve().parent))
    try:
        result = subprocess.run([sys.executable, str(HERE / "test_runner.py")],
                                capture_output=True, text=True, encoding="utf-8",
                                env=env, stdin=subprocess.DEVNULL, timeout=180)
        return {"passed": result.returncode == 0, "exit": result.returncode,
                "stdout": result.stdout, "stderr": result.stderr}
    except (OSError, UnicodeError, subprocess.TimeoutExpired) as exc:
        return {"passed": False, "exit": None, "stdout": "", "stderr": str(exc)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--ids", default="")
    ap.add_argument("--opt-model", default="opus")
    ap.add_argument("--target-model", default="sonnet")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--seed", type=int, default=20261013)
    ap.add_argument("--lang", choices=sorted(LANGS), default="zh", help="exam language: zh uses cases.json, en uses cases.en.json; both test the same SKILL.md")
    ap.add_argument("--rounds", type=int, default=1, help="independent optimizer+target trials; round 2+ files get a .rN suffix")
    ap.add_argument("--skill", default=str(SKILL), help="optimizer SKILL.md to test")
    ap.add_argument("--methods", help="default: references/methods.md beside selected SKILL.md")
    ap.add_argument("--effect-mode", choices=("user-baseline", "system-deployment"), default="user-baseline")
    ap.add_argument("--resume", action="store_true", help="reuse only successful hash-verified outputs from the same sources and configuration")
    ap.add_argument("--gate", action="store_true", help="block failures, unresolved delivery, semantic or format checks, and failed offline contracts")
    add_runner_argument(ap)
    args = ap.parse_args()
    if min(args.rounds, args.workers, args.timeout) < 1:
        ap.error("rounds, workers and timeout must be positive")

    out = Path(args.out)
    skill = Path(args.skill)
    methods = Path(args.methods) if args.methods else skill.parent / "references" / "methods.md"
    L = LANGS[args.lang]
    sources = {"skill": skill, "methods": methods, "cases": L["cases"], "runner": Path(__file__),
               "fidelity": HERE / "fidelity.py"}
    source_bytes = {key: path.read_bytes() for key, path in sources.items()}
    cases = strict_json_loads(source_bytes["cases"].decode("utf-8"))["cases"]
    if len({c["id"] for c in cases}) != len(cases):
        ap.error("duplicate case IDs")
    if args.ids:
        wanted = set(args.ids.split(","))
        unknown = wanted - {c["id"] for c in cases}
        if unknown:
            ap.error("unknown case IDs: " + ",".join(sorted(unknown)))
        cases = [c for c in cases if c["id"] in wanted]
    if not cases:
        ap.error("no cases selected")
    provenance = runner_provenance(args.runner)
    contract = {
        "runner_provenance": provenance,
        **{key + "_sha256": hashlib.sha256(data).hexdigest() for key, data in source_bytes.items()},
        "optimizer_model": args.opt_model, "target_model": args.target_model,
        "case_ids": [c["id"] for c in cases], "rounds": args.rounds, "optimizer_rounds": args.rounds,
        "effect_mode": args.effect_mode, "seed": args.seed,
        "lang": args.lang, "cli_flags": CLI_FLAGS, "neutral_system": L["neutral"],
        "methods_loading": "always_appended; differs from on-demand production loading",
    }
    previous = {}
    if args.resume:
        try:
            old = strict_json_loads((out / "manifest.json").read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            ap.error("resume refused: manifest missing or invalid; preserve this directory and use a new empty --out")
        if old.get("resume_contract") != contract:
            ap.error("resume refused: source/configuration mismatch or legacy manifest; use a new output directory")
        previous = old["cases"]
    elif out.exists() and any(out.iterdir()):
        ap.error("output directory is not empty; use --resume or a new directory")
    if shutil.which("claude") is None:
        ap.error("claude CLI not found; no model calls made")

    out.mkdir(parents=True, exist_ok=True)
    manifest = {
        **{k: v for k, v in contract.items() if k.endswith("sha256") or k.endswith("_model")},
        "resume_contract": contract, "status": "in_progress", "phase": "optimizer",
        "runner_provenance": provenance,
        "started_note": f"{args.rounds} independent optimizer sample(s) per case; {args.rounds} target run(s) per side per effect case; verified outputs may be reused",
        "evaluation_scope": "mechanical observations and review artifacts only; no automatic semantic quality or net-benefit judgment",
        "blind_note": "reproducible per-pair A/B shuffle only; give reviewers only *.blind.md, not this directory or blind_key.json",
        "cases": {c["id"]: {"group": c["group"], "type": c["type"], "status": "pending",
                            "valid_pairs": [], "isolated_artifacts": []} for c in cases},
    }
    atomic_json(out / "manifest.json", manifest)
    atomic_json(out / "blind_key.json", {})

    print(provenance["label"] + " | runner=" + args.runner + " | " + provenance["basis"])
    (out / "EVALUATION.md").write_text(
        "# " + provenance["label"] + "\n\nRunner: " + args.runner + "\n\n" + provenance["basis"] +
        "\n\nApplies to all raw outputs, blind review files and JSON reports in this directory.\n",
        encoding="utf-8")

    if args.gate:
        manifest["contract_tests"] = run_contract_tests(skill)
        manifest["gate"] = {"enabled": True, "passed": False}
        atomic_json(out / "manifest.json", manifest)
        if not manifest["contract_tests"]["passed"]:
            manifest.update(status="error", phase="contract_tests")
            atomic_json(out / "manifest.json", manifest)
            print("gate: offline contract tests failed; see manifest.json")
            return 1

    def isolate(cid, paths, reason):
        records = quarantine(out, paths, reason)
        manifest["cases"][cid]["isolated_artifacts"].extend(records)
        if records:
            atomic_json(out / "manifest.json", manifest)

    def remember(cid, key, result, path):
        path.write_text(result["text"], encoding="utf-8")
        manifest["cases"][cid][key] = result_meta(result)
        atomic_json(out / "manifest.json", manifest)

    opt_system = out / "optimizer_system.md"
    opt_system.write_text(source_bytes["skill"].decode("utf-8") + "\n\n---\n\n" + L["appendix"] + "\n\n"
                          + source_bytes["methods"].decode("utf-8"), encoding="utf-8")
    neutral = out / "neutral_system.txt"
    neutral.write_text(L["neutral"], encoding="utf-8")

    # Each trial owns an optimizer draft and exactly its own pair. The empty
    # suffix preserves existing single-round filenames and manifest metadata.
    trials = [(c, rnd, "" if rnd == 1 else f".r{rnd}")
              for c in cases for rnd in range(1, args.rounds + 1)]
    with worker_pool(args.workers) as pool:
        futs, opt = {}, {}
        for c, rnd, sfx in trials:
            cid = c["id"]
            key = cid + sfx
            path = out / f"{cid}.optimizer{sfx}.md"
            cached = cached_result(path, previous.get(cid, {}).get("optimizer" + sfx))
            if cached:
                opt[key] = cached
                remember(cid, "optimizer" + sfx, cached, path)
            else:
                isolate(cid, derived_paths(out, cid, args.rounds, only=rnd), "optimizer_rerun")
                futs[cid, sfx] = pool.submit(run_claude, c["optimizer_input"], opt_system, args.opt_model, args.timeout)
        for (cid, sfx), future in futs.items():
            opt[cid + sfx] = future.result()
            remember(cid, "optimizer" + sfx, opt[cid + sfx], out / f"{cid}.optimizer{sfx}.md")

    manifest["phase"] = "target"
    atomic_json(out / "manifest.json", manifest)
    jobs, target, prepared, skipped = {}, {}, {}, {}
    pending_review, semantic_review, signals = set(), set(), {}
    fidelity = {c["id"] + sfx: check_fidelity(c, opt[c["id"] + sfx]["text"], args.lang)
                for c, _, sfx in trials}
    with worker_pool(args.workers) as pool:
        for c, rnd, sfx in trials:
            cid = c["id"]
            key = cid + sfx
            paths = derived_paths(out, cid, args.rounds, only=rnd)
            if not successful(opt[key]):
                skipped[key] = "optimizer_failed"
                isolate(cid, paths, skipped[key])
                continue
            try:
                if c.get("effect") or c.get("mech"):
                    prompt = extract_prompt(c, opt[key]["text"])
                    if not prompt.strip():
                        raise ValueError("optimizer_format_failed: empty prompt")
                review = fidelity[key]
                if review["status"] in ("undetermined", "not_applicable") or review["warnings"]:
                    semantic_review.add(key)
                if c.get("expected_output") in ("prompt", "prompt_or_clarification"):
                    missing = {item["type"] for item in review.get("missing", [])}
                    if missing & {"section", "deliverable"}:
                        raise ValueError("optimizer_format_failed: required prompt was not delivered")
                    if args.gate and "required_literal" in missing:
                        raise ValueError("optimizer_required_literal_missing")
                    if args.gate and missing & {"task_source", "material_source", "rule_not_removed"}:
                        raise ValueError("optimizer_source_mismatch")
                    if any(item["type"] in ("structure", "clarification") for item in review["warnings"]):
                        pending_review.add(key)
                        isolate(cid, paths, "delivery_requires_review")
                        continue
                if args.gate and review["status"] == "fail":
                    raise ValueError("optimizer_fidelity_failed")
                if not c.get("effect"):
                    continue
                inputs = prepared[key] = prepare_effect(c, prompt, args.effect_mode)
            except ValueError as exc:
                skipped[key] = str(exc)
                isolate(cid, paths, skipped[key])
                continue
            (out / f"{cid}.optimized_prompt_used{sfx}.md").write_text(inputs["optimized"], encoding="utf-8")
            for side in ("raw", "optimized"):
                system = neutral
                if inputs["role"] == "system":
                    system = out / f"{cid}.{side}.system{sfx}.md"
                    system.write_text(inputs[side], encoding="utf-8")
                saved = out / f"{cid}.target.{side}{sfx}.md"
                meta = previous.get(cid, {}).get(f"target_{side}{sfx}")
                cached = cached_result(saved, meta) if opt[key].get("reused") else None
                if cached:
                    target[cid, side + sfx] = cached
                    remember(cid, f"target_{side}{sfx}", cached, saved)
                else:
                    isolate(cid, [saved, out / f"{key}.blind.md"], "target_rerun")
                    user_text = inputs["material"] if inputs["role"] == "system" else inputs[side]
                    jobs[cid, side + sfx] = pool.submit(run_claude, user_text, system, args.target_model, args.timeout)
        for (cid, side), future in jobs.items():
            target[cid, side] = future.result()
            remember(cid, f"target_{side}", target[cid, side], out / f"{cid}.target.{side}.md")

    blind_key = {}
    errors = bool(skipped)
    for c, rnd, sfx in trials:
        cid = c["id"]
        key = cid + sfx
        entry = manifest["cases"][cid]
        if rnd == 1:
            entry.update(status="completed", rounds=[], target_checks_recorded_for=[], mechanical={})
        row = {"round": rnd, "optimizer": entry["optimizer" + sfx], "fidelity": fidelity[key],
               "status": skipped.get(key, "review_required" if key in pending_review else "completed")}
        if key in prepared:
            inputs = prepared[key]
            row["effect"] = {"mode": args.effect_mode, "raw_role": inputs["role"], "optimized_role": inputs["role"],
                "baseline_note": c["effect"].get("baseline_note", "existing effect.task user baseline"),
                "material_swapped": inputs["material_swapped"], "material_source": inputs["material_source"],
                "input_chars": {k: len(inputs[k]) for k in ("raw", "optimized", "material")}}
            entry["effect" + sfx] = row["effect"]
        pair = {}
        for side in ("raw", "optimized"):
            result = target.get((cid, side + sfx))
            if result is not None:
                row["target_" + side] = entry["target_" + side + sfx]
                if successful(result):
                    pair[side] = result["text"]
                else:
                    row["status"] = "target_failed"
                    errors = True
        if len(pair) == 2:
            entry["valid_pairs"].append(rnd)
            order = ["raw", "optimized"]
            random.Random(f"{args.seed}:{key}").shuffle(order)
            blind_key[key] = {"A": order[0], "B": order[1]}
            role = prepared[key]["role"]
            title, h_task, h_mat, none, h_crit, h_a, h_b = L["blind"]
            title = title.format(mode=args.effect_mode, role=role)
            (out / f"{key}.blind.md").write_text(
                f"# {key} {title}\n\n{provenance['label']} | runner={args.runner}\n\n## {h_task}\n\n{c['effect']['task']}\n\n## {h_mat}\n\n{c['effect'].get('material') or none}\n\n"
                f"## {h_crit}\n\n" + "\n".join(f"- {x}" for x in c["effect"]["criteria"]) +
                f"\n\n## {h_a}\n\n{pair[order[0]]}\n\n## {h_b}\n\n{pair[order[1]]}\n", encoding="utf-8")
        elif c.get("effect"):
            (out / f"{key}.blind.md").write_text(provenance["label"] + "\n\n" + L["no_pair"], encoding="utf-8")
        outputs = {side + sfx: text for side, text in pair.items()}
        row["mechanical"] = mechanical_checks(c, opt[key]["text"], outputs, args.lang) if successful(opt[key]) else {}
        row["signals"] = review_signals(row["mechanical"])
        if row["signals"]:
            signals[key] = row["signals"]
        if row["status"] == "completed" and (row["signals"] or key in semantic_review or fidelity[key]["status"] != "pass"):
            row["status"] = "review_required"
        if row["status"] != "completed" and entry["status"] in ("completed", "review_required"):
            entry["status"] = row["status"]
        row["pair_available"] = len(pair) == 2
        entry["rounds"].append(row)
        entry["fidelity" + sfx] = fidelity[key]
        entry["target_checks_recorded_for"].extend(outputs)
        for name, value in row["mechanical"].items():
            entry["mechanical"][name if name.startswith(("raw.", "optimized.")) else name + sfx] = value
        entry["mechanical_status"] = "recorded; signal hits require review" if entry["optimizer"]["usable"] else "skipped: optimizer_failed"

    manifest["fidelity_summary"] = summarize(fidelity)
    manifest["quality_assessment"] = "not_scored"
    manifest["review_required"] = {"delivery": sorted(pending_review), "semantic": sorted(semantic_review),
                                   "mechanical_signals": signals}
    if args.gate:
        fidelity_failures = manifest["fidelity_summary"]["fail"]
        errors = errors or bool(fidelity_failures or pending_review or semantic_review or signals)
        manifest["gate"] = {"enabled": True, "passed": not errors, "scope": "mechanical_and_review_readiness_only",
                            "fidelity_failures": fidelity_failures, "delivery_review_required": sorted(pending_review),
                            "semantic_review_required": sorted(semantic_review), "signals": signals,
                            "contract_tests_passed": manifest["contract_tests"]["passed"]}
    manifest["status"] = "error" if errors else "completed"
    manifest["phase"] = "finished"
    atomic_json(out / "blind_key.json", blind_key)
    atomic_json(out / "manifest.json", manifest)
    print(json.dumps({cid: {"status": e["status"], "valid_pairs": e["valid_pairs"], "mech": e["mechanical"]} for cid, e in manifest["cases"].items()}, ensure_ascii=False, indent=1))
    print("fidelity: " + json.dumps(manifest["fidelity_summary"], ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError) as exc:
        print(f"evaluation error: {exc}", file=sys.stderr)
        sys.exit(2)
    except KeyboardInterrupt:
        print("interrupted; resume with the same arguments and --resume", file=sys.stderr)
        sys.exit(130)
