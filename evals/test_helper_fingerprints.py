"""Offline regression checks for version-independent source fingerprints."""
import ast
import importlib.util
import json
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("fingerprint_contracts", HERE / "test_runner.py")
contracts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(contracts)


class HelperFingerprintTests(unittest.TestCase):
    def test_line_endings_and_unrelated_line_offsets_are_normalized(self):
        source = "def sample():\n    return '汉\u2028字'\n"
        expected = contracts.helper_source_hashes(source)
        for variant in (source.replace('\n', '\r\n'), source.replace('\n', '\r'),
                        '# unrelated prefix\n\n' + source, source.rstrip('\n')):
            with self.subTest(variant=variant):
                self.assertEqual(contracts.helper_source_hashes(variant), expected)

    def test_contract_rejects_body_changes_to_each_of_the_15_protected_helpers(self):
        # Exercise the actual contract assertion against its temporary skill copy.
        contract = contracts.CandidateContracts('test_403_protected_sections_and_runtime_are_unchanged')
        contract.setUp()
        self.addCleanup(contract.doCleanups)
        contract.test_403_protected_sections_and_runtime_are_unchanged()
        path = contract.tree / 'evals/run_eval.py'
        original = path.read_text()
        expected = json.loads((contracts.PROJECT_ROOT / 'runner_helpers.json').read_text())
        self.assertEqual(len(expected), 15)
        nodes = {n.name: n for n in ast.parse(original).body if isinstance(n, ast.FunctionDef)}
        for name in expected:
            with self.subTest(helper=name):
                lines = original.splitlines(keepends=True)
                lines.insert(nodes[name].body[0].lineno - 1,
                             "    raise RuntimeError('intentional test mutation')\n")
                path.write_text(''.join(lines))
                with self.assertRaisesRegex(AssertionError, name):
                    contract.test_403_protected_sections_and_runtime_are_unchanged()
        path.write_text(original)

    def test_decorators_signatures_bodies_and_missing_helpers_are_protected(self):
        source = '@decorate(flag=True)\nasync def sample(value=1):\n    return value\n'
        expected = contracts.helper_source_hashes(source)['sample']
        for changed in (source.replace('flag=True', 'flag=False'),
                        source.replace('@decorate(flag=True)\n', ''),
                        source.replace('value=1', 'value=2'),
                        source.replace('return value', 'return value + 1'),
                        source.replace('sample(', 'renamed('), ''):
            with self.subTest(changed=changed):
                self.assertNotEqual(contracts.helper_source_hashes(changed).get('sample'), expected)

    def test_duplicate_definitions_cannot_mask_a_change(self):
        source = 'def sample():\n    return 1\n'
        with self.assertRaisesRegex(ValueError, 'duplicate helper definition: sample'):
            contracts.helper_source_hashes(source + source)


if __name__ == '__main__':
    unittest.main()
