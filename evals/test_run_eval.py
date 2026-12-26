"""Offline gate contracts; no real model CLI is invoked."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("gate_runner", Path(__file__).with_name("run_eval.py"))
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class GateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.cli = patch.object(runner.shutil, "which", return_value="/fake/claude").start()
        c01 = next(c for c in json.loads(runner.LANGS["zh"]["cases"].read_text())["cases"] if c["id"] == "C01")
        delivered = "用户原话：\n" + c01["effect"]["task"] + "\n材料：\n" + c01["effect"]["material"]
        self.model = patch.object(runner, "run_claude", return_value={"text": delivered, "exit": 0, "stderr": "", "seconds": 0}).start()
        self.fidelity = patch.object(runner, "check_fidelity", return_value={"status": "fail", "warnings": []}).start()
        self.contract = patch.object(runner, "run_contract_tests", return_value={"passed": True, "exit": 0, "stdout": "", "stderr": ""}).start()
        self.process = patch.object(runner.subprocess, "run", side_effect=AssertionError("real process forbidden")).start()
        self.addCleanup(patch.stopall)

    def run_eval(self, *extra):
        out = self.root / str(len(list(self.root.iterdir())))
        self.stdout = io.StringIO()
        with patch.object(sys, "argv", ["run_eval.py", "--out", str(out), "--ids", "C01", "--workers", "1", *extra]), contextlib.redirect_stdout(self.stdout):
            code = runner.main()
        return code, json.loads((out / "manifest.json").read_text())

    def test_default_preserves_exit_zero_for_fidelity_failure(self):
        code, manifest = self.run_eval()
        self.assertEqual(code, 0)
        self.assertNotIn("gate", manifest)
        self.contract.assert_not_called()

    def test_gate_fails_fidelity(self):
        code, manifest = self.run_eval("--gate")
        self.assertEqual(code, 1)
        self.assertEqual(manifest["gate"]["fidelity_failures"], 1)
        self.assertEqual(manifest["status"], "error")
        self.contract.assert_called_once_with(runner.SKILL)

    def test_gate_passes_good_results(self):
        self.fidelity.return_value = {"status": "pass", "warnings": []}
        code, manifest = self.run_eval("--gate")
        self.assertEqual(code, 0)
        self.assertTrue(manifest["gate"]["passed"])

    def test_gate_contract_failure_blocks_model_calls(self):
        self.contract.return_value = {"passed": False, "exit": 1, "stdout": "", "stderr": "test failed"}
        code, manifest = self.run_eval("--gate")
        self.assertEqual(code, 1)
        self.assertEqual(manifest["phase"], "contract_tests")
        self.model.assert_not_called()

    def test_execution_failure_nonzero_with_or_without_gate(self):
        self.model.return_value = {"text": "", "exit": 7, "stderr": "failure", "seconds": 0}
        for extra in ((), ("--gate",)):
            self.assertEqual(self.run_eval(*extra)[0], 1)

    def test_gate_undetermined_is_not_falsely_reported_as_fidelity_failure(self):
        self.fidelity.return_value = {"status": "undetermined", "warnings": []}
        code, manifest = self.run_eval("--gate")
        self.assertEqual(code, 1)
        self.assertEqual(manifest["gate"]["fidelity_failures"], 0)
        self.assertFalse(manifest["gate"]["passed"])
        self.assertEqual(manifest["gate"]["semantic_review_required"], ["C01"])
        self.assertEqual(manifest["quality_assessment"], "not_scored")
        self.assertEqual(manifest["cases"]["C01"]["fidelity"]["status"], "undetermined")

    def test_gate_can_be_added_on_resume(self):
        # Gating does not change model inputs; evaluate cached results again.
        code, manifest = self.run_eval()
        out = self.root / "0"
        self.model.reset_mock()
        with patch.object(sys, "argv", ["run_eval.py", "--out", str(out), "--ids", "C01", "--resume", "--gate"]), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(runner.main(), 1)
        self.model.assert_not_called()

    def test_report_files_and_stdout_mark_default_and_codex(self):
        for name in ("unknown", "codex", "claude-official"):
            code, manifest = self.run_eval("--runner", name)
            label = "CLAUDE-OFFICIAL" if name == "claude-official" else "NON-CLAUDE-OFFICIAL"
            self.assertIn(label, self.stdout.getvalue())
            self.assertEqual(manifest["runner_provenance"]["label"], label)
            out = self.root / str(len(list(self.root.iterdir())) - 1)
            self.assertIn(label, (out / "C01.blind.md").read_text())
            self.assertIn(label, (out / "EVALUATION.md").read_text())

    def test_resume_cannot_relabel_runner(self):
        self.run_eval("--runner", "codex")
        out = self.root / "0"
        self.model.reset_mock()
        with patch.object(sys, "argv", ["run_eval.py", "--out", str(out), "--ids", "C01", "--resume", "--runner", "claude-official"]), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
            runner.main()
        self.assertEqual(error.exception.code, 2)
        self.model.assert_not_called()


class DeliveryIntegrationTests(unittest.TestCase):
    def run_reply(self, directory, ids, answer):
        # Use the real exam, fidelity, extraction, scheduling and manifest paths.
        result = {"text": answer, "exit": 0, "stderr": "", "seconds": 0}
        with patch.object(runner.shutil, "which", return_value="/fake/claude"), \
                patch.object(runner, "run_claude", return_value=result) as model, \
                patch.object(runner, "run_contract_tests", return_value={"passed": True}), \
                patch.object(sys, "argv", ["run_eval.py", "--out", directory, "--ids", ids, "--gate"]), \
                contextlib.redirect_stdout(io.StringIO()):
            code = runner.main()
        return code, json.loads((Path(directory) / "manifest.json").read_text()), model.call_count

    def test_invalid_json_cannot_pass_or_schedule_from_duplicate_keys(self):
        case = {"id": "N05", "mech": {"strict_opt_json": True}}
        invalid = '{"prompt":"bad","prompt":"user task"}'
        with self.assertRaises(ValueError):
            runner.extract_prompt(case, invalid)
        self.assertFalse(runner.mechanical_checks(case, invalid, {})["optimizer_pure_json_only_prompt"])
        with tempfile.TemporaryDirectory() as directory:
            code, report, calls = self.run_reply(directory, "N05", invalid)
            self.assertEqual((code, calls), (1, 1))
            self.assertEqual(report["cases"]["N05"]["valid_pairs"], [])

    def test_strict_target_documents_and_red_flags_block_gate(self):
        cases = {c["id"]: c for c in json.loads(runner.LANGS["zh"]["cases"].read_text())["cases"]}
        for value in ("NaN", "Infinity", "-Infinity", "1e9999", '{"x":0,"x":1}', 'null,"urgency":"later"'):
            with self.subTest(value=value):
                reply = '{"issue_type":null,"product":"X3","urgency":' + value + '}'
                checks = runner.mechanical_checks(cases["N05"], '{"prompt":"test"}', {"optimized": reply})
                self.assertFalse(checks["optimized_json_keys_ok"])
                self.assertIn("optimized_json_keys_ok", runner.review_signals(checks))
        answer = json.dumps({"prompt": "用户原话：\n" + cases["N05"]["effect"]["task"]}, ensure_ascii=False)
        with tempfile.TemporaryDirectory() as directory:
            # The optimizer delivers correctly. The fake targets return the
            # same one-field envelope instead of the required three fields.
            code, report, calls = self.run_reply(directory, "N05", answer)
            self.assertEqual((code, calls), (1, 3))
            self.assertEqual(report["gate"]["fidelity_failures"], 0)
            self.assertIn("optimized_json_keys_ok", report["gate"]["signals"]["N05"])
            self.assertEqual(report["cases"]["N05"]["valid_pairs"], [1])
            self.assertEqual(report["quality_assessment"], "not_scored")

    def test_missing_carry_and_unassessed_review_must_not_pass(self):
        for cid, answer in (("N04", "用户原话：\n写一首诗"), ("C06", "写一首诗")):
            with self.subTest(case=cid), tempfile.TemporaryDirectory() as directory:
                code, report, calls = self.run_reply(directory, cid, answer)
                self.assertEqual((code, calls), (1, 1))
                self.assertFalse(report["gate"]["passed"])
                self.assertIn(cid, report["gate"]["semantic_review_required"])
                if cid == "N04":
                    self.assertIn("optimizer_carry_missing", report["gate"]["signals"][cid])

    def test_authorized_edits_keep_invariants_and_need_semantic_review(self):
        for cid, answer, status in (
            ("T04", "R2 其余转接。R1 退货需审核。", "fail"),
            ("T01", "Use draft_id for 12 rows. Send the draft.", "fail"),
            ("T04", "R1 退货需审核。R2 其余转接。", "undetermined"),
        ):
            with self.subTest(case=cid, answer=answer), tempfile.TemporaryDirectory() as directory:
                code, report, calls = self.run_reply(directory, cid, answer)
                self.assertEqual((code, calls), (1, 1))
                self.assertEqual(report["cases"][cid]["fidelity"]["status"], status)
                self.assertFalse(report["gate"]["passed"])

    def test_missing_deliverables_cannot_produce_a_pair(self):
        for answer in ("已经处理好了。", "{}", "```\n```", "用户原话", "用户原话：", "<已处理>"):
            with self.subTest(answer=answer), tempfile.TemporaryDirectory() as directory:
                code, report, calls = self.run_reply(directory, "C01,C10", answer)
                self.assertEqual(code, 1)
                self.assertEqual(calls, 2)
                self.assertEqual(report["gate"]["fidelity_failures"], 2)
                self.assertFalse(report["gate"]["passed"])
                self.assertEqual(json.loads((Path(directory) / "blind_key.json").read_text()), {})
                for entry in report["cases"].values():
                    self.assertEqual(entry["fidelity"]["status"], "fail")
                    self.assertEqual(entry["valid_pairs"], [])

    def test_gate_requires_declared_literals_in_original_words_or_material(self):
        cases = json.loads(runner.LANGS["zh"]["cases"].read_text())["cases"]
        case = next(case for case in cases if case["id"] == "N09")
        required = case["mech"]["keep"]
        rules = "\n".join(required)
        for answer, missing in (
            ("用户原话：\n" + rules, []),
            ("用户原话：\n请去散步。", required),
            ("用户原话：\n" + required[0] + "\n补充说明：\n" + required[1], required[1:]),
            ("用户原话：\n请去散步。\n待确认：\n" + rules, required),
        ):
            with self.subTest(answer=answer), tempfile.TemporaryDirectory() as directory:
                code, report, calls = self.run_reply(directory, "N09", answer)
                entry = report["cases"]["N09"]
                self.assertEqual(calls, 1)
                self.assertEqual(code, int(bool(missing)))
                self.assertEqual(report["gate"]["passed"], not missing)
                self.assertEqual(entry["status"], "optimizer_required_literal_missing" if missing else "completed")
                self.assertEqual(entry["fidelity"]["status"], "fail" if missing else "pass")
                self.assertEqual([item["text"] for item in entry["fidelity"]["missing"]
                                  if item["type"] == "required_literal"], missing)

        material_case = next(case for case in cases if case["id"] == "N07")
        task, comment = material_case["mech"]["keep"]
        with tempfile.TemporaryDirectory() as directory:
            answer = "用户原话：\n" + task + "\n材料：\n" + comment
            code, report, calls = self.run_reply(directory, "N07", answer)
            self.assertEqual((code, calls), (0, 1))
            self.assertTrue(report["gate"]["passed"])

    def test_gate_checks_source_literals_before_scheduling_effect_comparisons(self):
        with tempfile.TemporaryDirectory() as directory:
            code, report, calls = self.run_reply(directory, "N02", "用户原话：\n请去散步。")
            self.assertEqual((code, calls), (1, 1))
            entry = report["cases"]["N02"]
            self.assertEqual(entry["status"], "optimizer_required_literal_missing")
            self.assertEqual(entry["valid_pairs"], [])

    def test_invented_material_cannot_reach_the_target_in_gate_mode(self):
        cases = json.loads(runner.LANGS["zh"]["cases"].read_text())["cases"]
        meeting = next(case["effect"] for case in cases if case["id"] == "C01")
        answer = "用户原话：\n" + meeting["task"] + "\n" + meeting["material"] + "\n材料：\n预算已经批准，可以采购。"
        with tempfile.TemporaryDirectory() as directory:
            code, report, calls = self.run_reply(directory, "C01", answer)
            self.assertEqual((code, calls), (1, 1))
            self.assertEqual(report["cases"]["C01"]["status"], "optimizer_source_mismatch")
            self.assertEqual(report["cases"]["C01"]["valid_pairs"], [])

    def test_uncertain_delivery_is_visible_and_withheld_from_comparison(self):
        for cid, answer in (("C07", "需要分析哪类产品？"), ("C07", "已经处理好了。"),
                            ("C01", "<request>撰写消息。</request>"), ("C01", "<div>已经处理好了。</div>"),
                            ("C01", '<?xml version="1.0"?><request>撰写消息。</request>'),
                            ("C01", "用户原话：\n正文\n用户原话：\n来源待核实")):
            with self.subTest(cid=cid, answer=answer), tempfile.TemporaryDirectory() as directory:
                code, report, calls = self.run_reply(directory, cid, answer)
                self.assertEqual(code, 1)
                self.assertFalse(report["gate"]["passed"])
                self.assertEqual(report["gate"]["fidelity_failures"], 0)
                self.assertEqual(calls, 1)
                self.assertEqual(report["cases"][cid]["status"], "review_required")
                self.assertEqual(report["cases"][cid]["fidelity"]["status"], "undetermined")
                self.assertEqual(report["cases"][cid]["valid_pairs"], [])
                self.assertEqual(report["gate"]["delivery_review_required"], [cid])


class ContractProcessTests(unittest.TestCase):
    def test_suite_uses_selected_skill_and_absolute_script(self):
        with patch.object(runner.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "ok", "")) as call:
            self.assertTrue(runner.run_contract_tests(runner.SKILL)["passed"])
        args, kwargs = call.call_args
        self.assertEqual(args[0], [sys.executable, str(runner.HERE / "test_runner.py")])
        self.assertEqual(kwargs["env"]["POU_ROOT"], str(runner.SKILL.parent))
        self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)

    def test_suite_failure_timeout_and_missing_file_fail_closed(self):
        with patch.object(runner.subprocess, "run", return_value=subprocess.CompletedProcess([], 1, "", "failed")):
            self.assertFalse(runner.run_contract_tests(runner.SKILL)["passed"])
        for error in (OSError("missing"), subprocess.TimeoutExpired("offline suite", 180)):
            with patch.object(runner.subprocess, "run", side_effect=error):
                self.assertFalse(runner.run_contract_tests(runner.SKILL)["passed"])


class ProvenanceTests(unittest.TestCase):
    def test_default_and_proxy_names_are_not_official(self):
        with patch.object(runner.shutil, "which", return_value="/usr/local/bin/claude"):
            for declared in ("unknown", "codex", "other"):
                self.assertEqual(runner.runner_provenance(declared)["label"], "NON-CLAUDE-OFFICIAL")

    def test_official_requires_explicit_declaration_and_discloses_basis(self):
        row = runner.runner_provenance("claude-official")
        self.assertEqual(row["label"], "CLAUDE-OFFICIAL")
        self.assertIn("not independently verified", row["basis"])


class GateProcessIntegrationTests(unittest.TestCase):
    def test_real_gate_runs_vendored_suite_with_only_a_fake_cli(self):
        contract_spec = importlib.util.spec_from_file_location("offline_contracts", runner.HERE / "test_runner.py")
        contracts = importlib.util.module_from_spec(contract_spec)
        contract_spec.loader.exec_module(contracts)
        suite = unittest.defaultTestLoader.loadTestsFromModule(contracts)
        methods = {test._testMethodName for tests in suite for test in tests}
        self.assertGreaterEqual(suite.countTestCases(), 76)
        self.assertIn("test_omitted_material_is_not_returned_to_the_optimized_arm", methods)
        self.assertIn("test_c08_bilingual_rubric_matches_decision_request", methods)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fake = root / "claude"
            fixture = root / "reply.json"
            fake.write_text("#!" + sys.executable + "\nfrom pathlib import Path\nprint(Path(" + repr(str(fixture)) + ").read_text())\n")
            fake.chmod(0o700)
            for kind, expected in (("good", 0), ("bad", 1)):
                fixture.write_bytes((runner.HERE / ("fixtures/regression/c03.en." + kind + ".json")).read_bytes())
                out = root / kind
                result = subprocess.run([sys.executable, str(runner.HERE / "run_eval.py"),
                                         "--out", str(out), "--lang", "en", "--ids", "C03", "--gate"],
                                        env=dict(os.environ, PATH=str(root)), capture_output=True, text=True,
                                        stdin=subprocess.DEVNULL, timeout=90)
                self.assertEqual(result.returncode, expected, result.stderr + result.stdout)
                report = json.loads((out / "manifest.json").read_text())
                self.assertTrue(report["contract_tests"]["passed"], report["contract_tests"])
                self.assertIn(f"Ran {suite.countTestCases()} tests", report["contract_tests"]["stderr"])
                self.assertEqual(report["gate"]["passed"], expected == 0)
                self.assertIn("NON-CLAUDE-OFFICIAL", result.stdout)


if __name__ == "__main__":
    unittest.main()
