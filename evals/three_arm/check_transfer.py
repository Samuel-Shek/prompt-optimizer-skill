"""Secondary role-separation experiment on the entire pre-existing reserved split.
No new A/B runs and no tuning on reference answers. Use fictional data only.
"""
import argparse, hashlib, json
from pathlib import Path
import run as trial
import handoff

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("primary",type=Path)
    ap.add_argument("out",type=Path)
    args=ap.parse_args()
    r=args.primary
    out=args.out
    plan=json.loads((r/"plan.json").read_text())
    model=plan["model"]["name"]
    assert plan["rounds"]==1 and (r/'summary.json').is_file()
    assert any(m['digest']==plan['model']['digest'] and m['name']==model for m in trial.fetch('tags')['models'])
    skill=trial.HERE.parents[1]/'SKILL.md'
    for f in (skill,Path(trial.__file__),trial.HERE/'cases.json',trial.HERE/'holdout.json'):
        assert trial.digest(f.read_bytes())==plan['frozen'][f.name]
    cases=[c for c in trial.load() if c['split']=='holdout']
    out.mkdir(parents=True,exist_ok=False)
    trial.save(out/'plan.json',dict(controls='original A/B',split='all reserved',model=plan['model'],
        primary=trial.digest((r/'plan.json').read_bytes()),
        code={p.name:trial.digest(p.read_bytes()) for p in (Path(__file__),Path(handoff.__file__))}))
    sys=skill.read_text().split('---\n',2)[-1]
    for c in cases:
        n='1-'+c['id']
        for a in ('A','B'):
            old=json.loads((r/(n+'-'+a+'.json')).read_text())
            trial.save(out/(n+'-'+a+'.json'),dict(old,paired_original=True))
        o=trial.call(model,sys,handoff.wrap(trial.inputs(c)),947,768)
        trial.save(out/(n+'-O.json'),o)
        print(n,'O',o['ok'],o['elapsed'],flush=True)
    for c in cases:
        n='1-'+c['id']
        o=json.loads((out/(n+'-O.json')).read_text())
        # As in the original trial, record the result even if the handoff failed
        # the separate compliance check. This sandbox performs no external actions.
        target=(trial.call(model,trial.SYSTEM,o['text'],947,256) if o['ok']
                else dict(ok=False,text='',elapsed=0,reason="optimizer_failed"))
        trial.save(out/(n+'-C.json'),target)
        print(n,'C',target['ok'],flush=True)
    trial.report(out,cases,1)
if __name__=="__main__":main()
