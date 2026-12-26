# Frozen offline contract inputs

Vendored from the local `pou404-20261108` review archive. The source
`candidate-tests-4.0.4/test_runner.py` was 75,055 bytes, SHA-256
`b5e7ed1185b4e27eeca3fc7fb56f6396ae90c46b0050db9a999147cc68c3257d`,
and passed 76/76 against shared-skills HEAD 08dacff before changes.
Only files actually read by those contracts are included. Historical SKILL.md
and manual-only strings are frozen test data, never current routing rules.
The fake CLIs are created in temporary directories by the tests themselves.

The suite now defaults to its containing skill directory; POU_ROOT remains an
explicit override. Historical rule/case/method checks remain intact. Because
this task explicitly changes the runner, the old whole-runner byte hash is
replaced with fixed source-span hashes of all 15 pre-existing helpers at 08dacff
(excluding main, which is covered by execution and gate tests). AST locates each
function's lines but is never serialized: `ast.dump()` changes across Python
versions. Each fingerprint covers the decorators, signature and complete body,
including comments and whitespace, encoded as UTF-8 with LF line endings and one
final newline. Duplicate helper definitions are rejected; missing helpers fail.

The baseline is `git show 08dacff:prompt-optimizer/evals/run_eval.py`, SHA-256
`46de9775347343d00d9a01380b49d01814d61a3f3d18b145d77f61c1883134d3`.
All 15 prior Python 3.12 AST digests were verified against that committed source
before converting the same helper set to source fingerprints. Expected values
were not generated from the current file under test. These hashes must not be
regenerated merely to hide a regression. `test_helper_fingerprints.py` verifies
that the real contract rejects body changes to every protected helper, plus
separate decorator/signature/removal/duplicate and line-ending checks. The
original contract suite still has exactly 76 tests. No network or account is used.
