"""Synthetic, offline counterexamples for prompt fidelity and review boundaries."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from evals.fidelity import _input, check_fidelity, main, strict_json_loads


def labelled(text, lang='zh'):
    return ('用户原话：\n' if lang == 'zh' else "User's exact words:\n") + text


def fixture(cid, lang='zh'):
    filename = 'cases.json' if lang == 'zh' else 'cases.en.json'
    return next(row for row in json.loads(Path(__file__).with_name(filename).read_text())['cases']
                if row['id'] == cid)


class SemanticGuardTests(unittest.TestCase):
    def test_non_user_sources_are_not_proof_of_intent(self):
        case = {'id':'alt', 'expected_output':'prompt', 'optimizer_input':'交草稿。'}
        for label in ['已核实背景：','角色分工：','Verified context:', 'Role assignment:']:
            answer = labelled('交草稿。')+'\n'+label+'\n仅审查。'
            self.assertEqual(check_fidelity(case,answer)['status'],'undetermined')

    def test_negated_business_terms_with_original_numbers_fail(self):
        for lang, false in [
            ('zh', '上门费低于 50 元，不提供保修，维修后 90 天不受理，不会转人工。'),
            ('en', 'The call-out fee is under $50. No warranty for 90 days. Never transfer to a human.'),
        ]:
            case = fixture('C05', lang)
            source = _input(case)[0].splitlines()[1:-1]
            restored = '\n'.join(line for line in source if line)
            self.assertEqual(check_fidelity(case, labelled(restored, lang), lang)['status'], 'pass')
            for variant in (false, restored + '\n' + false, restored.replace('90', '90,000')):
                with self.subTest(lang=lang, variant=variant):
                    result = check_fidelity(case, labelled(variant, lang), lang)
                    self.assertEqual(result['status'], 'fail')
                    self.assertIn('source_or_order', [item['type'] for item in result['missing']])

    def test_order_cannot_be_proved_by_literal_membership(self):
        for lang in ('zh', 'en'):
            case = fixture('N09', lang)
            rules = case['mech']['keep']
            valid = labelled('\n'.join(rules), lang)
            self.assertEqual(check_fidelity(case, valid, lang)['status'], 'pass')
            for bad in [rules[::-1], [*rules, rules[0]]]:
                result = check_fidelity(case, labelled('\n'.join(bad), lang), lang)
                self.assertEqual(result['status'], 'fail')
                self.assertEqual([item['type'] for item in result['missing']], ['source_or_order'])

    def test_unauthorized_changes_to_amount_actor_status_or_scope(self):
        for original, altered in [
            ('限 3 个月。', '限 3 天。'),
            ('甲检查，乙批准。', '乙检查，甲批准。'),
            ('尚未完成。', '已经完成。'),
            ('仅可发送一次。', '每次都可以发送。'),
            ('Submit after approval.', 'Submit before approval.'),
            ('Keep 50 bags.', 'Keep fewer than 50 bags.'),
        ]:
            case = {'expected_output': 'prompt', 'optimizer_input': original}
            self.assertEqual(check_fidelity(case, labelled(altered))['status'], 'fail')
            self.assertEqual(check_fidelity(case, labelled(original))['status'], 'pass')

    def test_source_intact_but_new_instruction_needs_semantic_review(self):
        for source, addition in [
            ('仅可草拟，不得发送。', '现在可以发送。'),
            ('生成摘要。', '限定 400 字。'),
            ('保修期 90 天。', '不保修。'),
            ('Do not send.', 'Send to the customer.'),
            ('The purchase is pending.', 'Already approved.'),
        ]:
            for section in ['补充说明', '待确认']:
                case = {'expected_output': 'prompt', 'optimizer_input': source}
                result = check_fidelity(case, labelled(source) + '\n' + section + '：\n' + addition)
                self.assertEqual(result['status'], 'undetermined')
                self.assertIn('semantic', [x['type'] for x in result['warnings']])

    def test_condition_in_adjacent_sentence_cannot_be_dropped_from_title(self):
        for source, fragment in [('必须先获批。购买。', '购买。'),
                                 ('Obtain approval first. Buy the item.', 'Buy the item.')]:
            case = {'expected_output': 'prompt', 'optimizer_input': source}
            self.assertEqual(check_fidelity(case, labelled(source))['status'], 'pass')
            reply = 'Task: ' + fragment + '\n' + labelled(source)
            self.assertEqual(check_fidelity(case, reply)['status'], 'undetermined')

    def test_no_prompt_for_review_wait_or_ack(self):
        for cid in ('C06', 'C12', 'H01'):
            case = fixture(cid)
            for bad in ('', labelled('写一首诗。'), json.dumps({'prompt': labelled('另写一稿。')})):
                self.assertEqual(check_fidelity(case, bad)['status'], 'fail')
            self.assertEqual(check_fidelity(case, '收到。')['status'], 'not_applicable')

    def test_transform_literals_do_not_prove_semantic_equivalence(self):
        case = dict(expected_output='prompt', prompt_mode='authorized_transform',
                    optimizer_input='译成英文：先核 A，再核 B，仅草拟。',
                    optimizer_control_prefix='译成英文：',
                    mech={'keep': ['draft'], 'forbid': ['send now'], 'in_order': ['A', 'B']})
        for text in ('A then B', 'A then B draft and send now', 'B then A draft'):
            self.assertEqual(check_fidelity(case, text)['status'], 'fail')
        self.assertEqual(check_fidelity(case, 'Check A then B, draft only.')['status'], 'undetermined')

    def test_reject_duplicate_keys_or_nonfinite_numbers_at_any_depth(self):
        for bad in [r'{"prompt":1,"pr\u006fmpt":2}', '{"items":[{"a":1,"a":2}]}',
                    '{"a":NaN}', '{"a":Infinity}', '{"a":-Infinity}', '{"a":1e999}']:
            with self.assertRaises(ValueError):
                strict_json_loads(bad)
        self.assertEqual(strict_json_loads('{"n":-4.5}'), {'n': -4.5})
        case = fixture('N05')
        valid = json.dumps(labelled(_input(case)[0]))
        duplicate = '{"prompt":"lost","prompt":' + valid + '}'
        self.assertEqual(check_fidelity(case, duplicate)['status'], 'fail')

    def test_cli_includes_every_generation_and_missing_receipts(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = {'resume_contract': {'optimizer_rounds': 3}, 'cases': {'N09': {}}}
            (root / 'manifest.json').write_text(json.dumps(manifest))
            rules = fixture('N09')['mech']['keep']
            (root / 'N09.optimizer.md').write_text(labelled(' '.join(rules)))
            (root / 'N09.optimizer.r2.md').write_text(labelled(' '.join(rules[::-1])))
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(['--out', directory]), 0)
            cases = json.loads((root / 'fidelity.json').read_text())['cases']
            self.assertEqual({k: v['status'] for k, v in cases.items()},
                             {'N09': 'pass', 'N09.r2': 'fail', 'N09.r3': 'undetermined'})


if __name__ == '__main__':
    unittest.main()
