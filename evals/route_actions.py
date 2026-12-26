"""Second decision after skill selection. Evaluate a host's action, not just the skill name."""
import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ACTIONS = {
    "direct": "Complete a sufficiently clear ordinary task.",
    "review": "Give an assessment or explanation only.",
    "history": "Consult authorized history without generating a draft.",
    "clarify": "Return the decisive missing input or conflict only.",
    "wait": "Wait for the rest of the material.",
    "reuse": "Reuse a specified unchanged prompt, without counting a new draft.",
    "optimize": "Deliver a new prompt or scoped revision.",
    "handoff": "Return prepared instructions to the host for authorized continuation.",
}
def evaluate(cases, outputs):
    ids = {c["id"] for c in cases}
    if len(ids)!=len(cases) or set(outputs)-ids or not ids:
        raise ValueError("invalid cases or unknown output ids")
    stats = {}
    bad = {}
    for c in cases:
        key=c["expected"]
        if key not in ACTIONS:
            raise ValueError("unknown action")
        actual=outputs.get(c["id"])
        bucket=stats.setdefault(key,dict(total=0,passed=0))
        bucket["total"]+=1
        if isinstance(actual,str) and actual.strip()==key:
            bucket["passed"]+=1
        else:
            bad[c["id"]] = {"expected":key,"actual":actual}
    return dict(total=len(cases),correct=len(cases)-len(bad),by_action=stats,misses=bad)
def messages(cases):
    labels=json.dumps(ACTIONS,ensure_ascii=False)
    return {c["id"]:"Choose the host action. Return one exact key.\n"+labels+"\nRequest:\n"+c["request"]
            for c in cases}
if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument('--responses',type=Path,help="JSON mapping of IDs to exact labels. Without it, print blind inputs.")
    args=parser.parse_args()
    cases=json.loads((HERE/'route_actions.json').read_text())
    result=evaluate(cases,json.loads(args.responses.read_text())) if args.responses else messages(cases)
    print(json.dumps(result,ensure_ascii=False,indent=2))
    if args.responses and result['misses']: raise SystemExit(1)
