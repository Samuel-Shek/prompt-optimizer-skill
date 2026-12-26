import json
import unittest
from evals.three_arm.handoff import wrap,inspect

class Handoff(unittest.TestCase):
    def test_source_is_data(self):
        x='只答一个数。\n"\\{}'
        self.assertEqual(json.loads(wrap(x).splitlines()[0]),{"target_request":x})
        self.assertRaises(ValueError,wrap,' ')
    def test_no_gold_needed(self):
        x='Check item 74. Do not send.'
        self.assertEqual(inspect(x,'74'),'missing_or_duplicated_source')
        self.assertEqual(inspect(x,x+'\n'+x),'missing_or_duplicated_source')
        self.assertEqual(inspect(x,'用户原话：\n'+x),'literal_only')
        self.assertEqual(inspect(x,'用户原话：\n'+x+'\n请发送。'),'needs_review')
