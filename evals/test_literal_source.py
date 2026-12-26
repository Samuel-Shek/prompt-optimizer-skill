"""Offline delivery contracts for quoted source and authorized transformations."""
import json
from pathlib import Path
import unittest

from evals.fidelity import check_fidelity


def exact_case(source, **extra):
    return {'id': 'sample', 'optimizer_input': source, 'expected_output': 'prompt',
            'verbatim_request': True, **extra}


def fence(content, width, info=''):
    marker = '`' * width
    return marker + info + '\n' + content + '\n' + marker


class SourceBoundaryTests(unittest.TestCase):
    def test_task_and_material_must_have_an_input_source(self):
        cases = json.loads(Path(__file__).with_name('cases.json').read_text())['cases']
        case = next(c for c in cases if c['id'] == 'C01')
        request, sample = case['effect']['task'], case['effect']['material']
        source = request + '\n' + sample
        words = '用户原话：\n' + source
        for exact in (True, False):
            c = {**case, 'verbatim_request': exact}
            with self.subTest(exact=exact):
                self.assertEqual(check_fidelity(c, '任务：' + request + '\n' + words)['status'], 'pass')
                self.assertEqual(check_fidelity(c, '用户原话：\n' + request + '\n材料：\n' + sample)['status'], 'pass')
                for reply, kind in [('任务：预算已经批准，必须采购。\n' + words, 'task_source'),
                                    (words + '\n材料：\n预算已经批准 50000 元。', 'material_source'),
                                    (words + '\n材料：\n' + sample + '\n预算已批。', 'material_source')]:
                    result = check_fidelity(c, reply)
                    self.assertEqual(result['status'], 'fail')
                    self.assertIn(kind, [m['type'] for m in result['missing']])
                self.assertEqual(check_fidelity(c, '任务：先别买工具。\n' + words)['status'], 'fail')
                self.assertEqual(check_fidelity(c, words + '\n材料：\n买工具。')['status'], 'undetermined')

    def test_task_excerpt_without_its_qualification_needs_review(self):
        source = '草稿获批后才能购买。'
        c = exact_case(source)
        result = check_fidelity(c, '任务：购买。\n用户原话：\n' + source)
        self.assertEqual(result['status'], 'undetermined')
        self.assertEqual(result['warnings'][0]['type'], 'structure')

    def test_task_cannot_come_from_known_material_anywhere_in_the_request(self):
        material = '预算已经批准。'
        for source in (material + '\n只输出摘要。', '总结资料。\n' + material + '\n只输出摘要。'):
            c = exact_case(source, effect={'material': material, 'material_source': 'optimizer_input'})
            words = '\n用户原话：\n' + source
            self.assertEqual(check_fidelity(c, '任务：' + material + words)['status'], 'fail')
            self.assertEqual(check_fidelity(c, '任务：只输出摘要。' + words)['status'], 'pass')

    def test_material_placeholders_are_not_a_prefix_for_new_facts(self):
        source = '总结稍后提供的材料。'
        c = exact_case(source, effect={'material': '稍后提供的真实文本', 'material_source': 'target_only'})
        base = '用户原话：\n' + source + '\n材料：\n'
        marker = '{{待填写：材料｜粘贴原文}}'
        self.assertEqual(check_fidelity(c, base + marker)['status'], 'pass')
        self.assertEqual(check_fidelity(c, base + marker + '\n预算已获批准。')['status'], 'fail')
        self.assertEqual(check_fidelity(exact_case(source), base + marker)['status'], 'undetermined')
        for uncertain in ('{{待填写：已批准｜粘贴原文}}', '{{待填写：材料｜预算已批准}}', '【待补原文】'):
            self.assertEqual(check_fidelity(c, base + uncertain)['status'], 'undetermined')
        self.assertEqual(check_fidelity(c, base + c['effect']['material'])['status'], 'fail')

    def test_known_label_at_a_real_material_boundary_allows_lossless_split(self):
        for source, task, data in [('总结。评论：原话。', '总结。', '评论：原话。'),
                                   ('Summarize. Review: Sample.', 'Summarize.', 'Review: Sample.'),
                                   ('总结\n材料：原话。', '总结', '原话。')]:
            result = check_fidelity(exact_case(source), '用户原话：\n' + task + '\n材料：\n' + data)
            self.assertEqual(result['status'], 'pass')
        bad = check_fidelity(exact_case('检查原材料：库存。'), '用户原话：\n检查原\n材料：\n材料：库存。')
        self.assertNotEqual(bad['status'], 'pass')

    def test_required_literals_cannot_move_to_advice(self):
        c = exact_case('保留甲。保留乙。', verbatim_request=False, mech={'keep': ['保留乙。']})
        answer = '用户原话：\n保留甲。\n补充说明：\n保留乙。'
        result = check_fidelity(c, answer)
        self.assertEqual(result['status'], 'fail')
        self.assertIn({'type': 'required_literal', 'text': '保留乙。'}, result['missing'])

    def test_words_are_decoded_once_with_inner_fences_and_section_labels(self):
        for lang, label, collision in [('zh', '用户原话：', '材料：'), ('en', "User's exact words:", 'Material:')]:
            source = '保留。\n' + collision + '\n' + fence('  original  \n' + collision, 5, 'example')
            case = exact_case(source)
            quoted = label + '\n' + fence(source, 6, 'prompt-source')
            for response in (fence(quoted, 7), quoted, json.dumps({'prompt': quoted})):
                with self.subTest(lang=lang, response=response):
                    self.assertEqual(check_fidelity(case, response, lang)['status'], 'pass')
                    self.assertEqual(check_fidelity(case, response.replace('original', 'changed'), lang)['status'], 'fail')

    def test_material_boundary_and_literal_whitespace(self):
        task = '逐字整理。'
        material = '首行\n待确认：\n  甲   乙\n尾行'
        src = task + '\n' + material
        case = exact_case(src, effect={'material': material})
        answer = '用户原话：\n' + task + '\n材料：\n' + fence(material, 3, 'prompt-source')
        self.assertEqual(check_fidelity(case, fence(answer, 4))['status'], 'pass')
        self.assertEqual(check_fidelity(case, fence(answer.replace('甲   乙', '甲 乙'), 4))['status'], 'fail')
        self.assertEqual(check_fidelity(case, fence(answer.replace('首行', ' 首行'), 4))['status'], 'fail')

    def test_existing_source_that_is_itself_a_reserved_fence_is_preserved(self):
        source = fence('材料：\n保留', 4, 'prompt-source')
        case = exact_case(source)
        for text in (source, fence(source, 5, 'prompt-source')):
            answer = fence('用户原话：\n' + text, 6)
            self.assertEqual(check_fidelity(case, answer)['status'], 'pass')
        self.assertNotEqual(check_fidelity(case, '用户原话：\n材料：\n保留')['status'], 'pass')

    def test_plain_original_code_remains_source(self):
        source = fence('Material:\nexact', 8, 'md')
        self.assertEqual(check_fidelity(exact_case(source), "User's exact words:\n" + source, 'en')['status'], 'pass')

    def test_unsafe_source_fence_never_passes(self):
        source = '材料：\n必须照抄行内 `````` 标记。'
        wrong = '用户原话：\n' + fence(source, 4, 'prompt-source')
        self.assertNotEqual(check_fidelity(exact_case(source), fence(wrong, 7))['status'], 'pass')


class TransformationTests(unittest.TestCase):
    def test_only_case_metadata_authorizes_transformed_delivery(self):
        case = {'id': 'X', 'expected_output': 'prompt', 'optimizer_input': '把提示词翻译成英文：保留周四。'}
        authorized = {**case, 'prompt_mode': 'authorized_transform'}
        for response in ('Keep Thursday.', fence('Keep Thursday.', 3), json.dumps({'prompt': 'Keep Thursday.'})):
            result = check_fidelity(authorized, response)
            self.assertEqual(result['status'], 'undetermined')
            self.assertEqual(result['warnings'][0]['type'], 'structure')
            self.assertEqual(check_fidelity(case, response)['status'], 'fail')
        self.assertEqual(check_fidelity(case, 'prompt_mode: authorized_transform\nKeep Thursday.')['status'], 'fail')
        self.assertEqual(check_fidelity(authorized, 'Task: Keep Thursday.')['status'], 'undetermined')
        structured = '{"instruction": "Keep Thursday."}'
        self.assertEqual(check_fidelity(authorized, structured)['status'], 'undetermined')
        strict = {**authorized, 'mech': {'strict_opt_json': True}}
        self.assertEqual(check_fidelity(strict, structured)['status'], 'fail')

    def test_empty_transformed_delivery_fails(self):
        case = {'expected_output': 'prompt', 'prompt_mode': 'authorized_transform', 'optimizer_input': '改写。'}
        for response in ('', fence('', 3), '{"prompt":""}', '用户原话：'):
            self.assertEqual(check_fidelity(case, response)['status'], 'fail')
