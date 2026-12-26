import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

def load(name):
    spec=importlib.util.spec_from_file_location("trial",Path(__file__).parent/name)
    m=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m
t=load("three_arm/run.py")
r=load("route_actions.py")
class ThreeArm(unittest.TestCase):
    def test_routes(self):
        rows=json.loads((r.HERE/'route_actions.json').read_text())
        answers={c["id"]:c["expected"] for c in rows}
        self.assertEqual(set(answers.values()),set(r.ACTIONS))
        self.assertEqual(r.evaluate(rows,answers)["correct"],16)
        answers.pop('R01')
        answers['R02']='optimize'
        self.assertEqual(set(r.evaluate(rows,answers)["misses"]),{'R01','R02'})
        self.assertEqual(len(r.messages(rows)),16)

    def test_materials(self):
        rows=t.load()
        self.assertEqual(len(rows),60)
        self.assertEqual(len({c["raw"] for c in rows}),60)
        for split,n in [('cases',4),('holdout',1)]:
            counts=t.collections.Counter(c['category'] for c in rows if c['split']==split)
            self.assertEqual(len(counts),12)
            self.assertEqual(set(counts.values()),{n})
        for c in rows:
            self.assertTrue(t.inputs(c).startswith(c['raw']))
            self.assertEqual(t.inputs(c)==c['raw'], c['context_type']=='none')
            self.assertFalse(t.re.fullmatch(c['regex'],"",t.re.S|t.re.I))
    def test_input_isolation_and_short_output(self):
        def reply(endpoint,req):
            self.assertEqual([m['content'] for m in req['messages']],['sys','raw'])
            return dict(model='m',done=True,created_at='t',message={'content':'1'},done_reason='length')
        with patch.object(t,'fetch',reply):
            self.assertFalse(t.call('m','sys','raw',71,1)['ok'])
    def test_paired_outcomes(self):
        summary=t.metrics([dict(A=True,A_available=True,B=x,C=y,failures=[],time=dict(A=1,B=2,C=5,O=3))
                           for x,y in [(True,False),(False,True),(True,True),(False,True)]])
        self.assertEqual(summary['rewrite']['better'],2)
        self.assertEqual(summary['rewrite']['worse'],1)
        self.assertEqual(summary['added_vs_B'],3)
