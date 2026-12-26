"""Offline copy auditing, including incomplete plugin-cache packages."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("check_copies", Path(__file__).with_name("check_copies.py"))
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


class SkillDiscoveryTests(unittest.TestCase):
    def test_eval_tree_has_no_discoverable_skill_entry(self):
        evals = Path(__file__).resolve().parent
        entries = sorted(path.relative_to(evals) for path in evals.rglob("SKILL.md"))
        self.assertEqual(entries, [])


class CopyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = self.make("source")
        self.copy = self.make("copy")

    def make(self, name, version="4.1.3", description="Automatic use", policy="true"):
        p = self.root / name
        p.mkdir()
        (p / "SKILL.md").write_text('---\ndescription: >\n  ' + description + '\nmetadata:\n  version: "' + version + '"\n---\nBody\n')
        if policy is not None:
            (p / "agents").mkdir()
            (p / "agents/openai.yaml").write_text("policy:\n  allow_implicit_invocation: " + policy + "\n")
        return p

    def run_check(self, *copies, flags=()):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = check.main(["--source", str(self.source), "--json", *flags, *map(str, copies or [self.copy])])
        return code, json.loads(out.getvalue())

    def test_matching_and_no_writes(self):
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        code, report = self.run_check()
        self.assertEqual(code, 0)
        self.assertTrue(report["ok"])
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})

    def test_symlink_reports_realpath(self):
        link = self.root / "link"
        link.symlink_to(self.source)
        code, report = self.run_check(link)
        self.assertEqual(code, 0)
        self.assertTrue(report["copies"][0]["is_symlink"])
        self.assertEqual(report["copies"][0]["realpath"], str(self.source.resolve()))

    def test_missing_and_broken_copy(self):
        link = self.root / "broken"
        link.symlink_to(self.root / "missing")
        for path in (link, self.root / "missing"):
            self.assertEqual(self.run_check(path)[0], 1)

    def test_version_and_body_drift(self):
        for name, version in (("old", "4.0.0"), ("body", "4.1.3")):
            p = self.make(name, version=version)
            if name == "body":
                with (p / "SKILL.md").open("a") as f:
                    f.write("changed")
            self.assertEqual(self.run_check(p)[0], 1)

    def test_manual_only_source_and_copy(self):
        for i, description in enumerate(("Manual-only use", "仅手动调用", "manual-only")):
            p = self.make("manual" + str(i), description=description)
            self.assertTrue(check.inspect(p)["manual_only"])
            self.assertEqual(self.run_check(p)[0], 1)
            self.source = p
            self.assertEqual(self.run_check(p)[0], 1)

    def test_body_manual_only_is_not_metadata(self):
        with (self.source / "SKILL.md").open("a") as f:
            f.write("Manual-only historical note")
        self.assertFalse(check.inspect(self.source)["manual_only"])

    def test_missing_yaml_warning_or_required_failure(self):
        p = self.make("cache", policy=None)
        code, report = self.run_check(p)
        self.assertEqual(code, 0)
        self.assertEqual(report["copies"][0]["allow_implicit_invocation"], "absent")
        self.assertTrue(report["copies"][0]["warnings"])
        self.assertEqual(self.run_check(p, flags=("--require-openai-yaml",))[0], 1)

    def test_policy_drift_and_invalid_policy(self):
        for policy in ("false", "maybe"):
            self.assertEqual(self.run_check(self.make(policy, policy=policy))[0], 1)

    def test_invalid_frontmatter_fails(self):
        for text in ("no frontmatter", "---\ndescription: x", "---\ndescription: x\n---", "---\ndescription: []\nmetadata:\n  version: '4'\n---"):
            (self.copy / "SKILL.md").write_text(text)
            self.assertEqual(self.run_check()[0], 1)

    def test_quoted_description_and_metadata_scope(self):
        (self.copy / "SKILL.md").write_text("---\ndescription: 'Automatic use'\nmetadata:\n  version: '4.1.3'\nother:\n  version: ignored\n---")
        self.assertEqual(check.inspect(self.copy)["version"], "4.1.3")
        self.assertFalse(check.inspect(self.copy)["errors"])

    def test_text_output(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(check.main(["--source", str(self.source), str(self.copy)]), 0)
        self.assertIn("SHA-256=", out.getvalue())
        self.assertIn("PASS", out.getvalue())


if __name__ == "__main__":
    unittest.main()
