"""Paired local experiment. No tools, actual business data, network proxy or model pull."""
from pathlib import Path
import argparse, collections, hashlib, itertools, json, math, re, statistics, time, urllib.request

HERE = Path(__file__).resolve().parent
SYSTEM = "你是任务执行者。按用户提供的内容直接完成任务，遵守指定的输出格式和语言。只处理虚构案例，不调用工具。"
CONTROL = "请优化下列给另一位执行者的任务。只给可交接的终稿正文，不加外层代码块。不要代做。任务中约定的资料缺失回复、格式和流程由执行者遵守。\n"
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
def digest(data):
    return hashlib.sha256(data).hexdigest()
def save(path, data):
    # Each receipt is immutable. Interrupted runs remain available for inspection.
    with path.open("x", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write("\n")
def fetch(endpoint, obj=None):
    data = json.dumps(obj).encode() if obj is not None else None
    req = urllib.request.Request("http://127.0.0.1:11434/api/"+endpoint, data=data,
                                 headers={"Content-Type":"application/json"})
    with OPENER.open(req, timeout=240) as r:
        return json.load(r)
def call(model, system, user, seed, limit):
    req = dict(model=model,stream=False,think=False,
        options=dict(temperature=0, seed=seed, num_ctx=8192, num_predict=limit),
        messages=[dict(role="system",content=system),dict(role="user",content=user)])
    t = time.monotonic()
    try:
        r = fetch("chat", req)
        text = r["message"]["content"]
        ok = r["model"]==model and r["done"] and r.get("done_reason")=="stop" and bool(text.strip())
        return dict(ok=ok, text=text, reason=r.get("done_reason"), returned_model=r["model"],
                    at=r["created_at"], input_tokens=r.get("prompt_eval_count"), output_tokens=r.get("eval_count"),
                    elapsed=round(time.monotonic()-t,4), request_sha=digest(json.dumps(req,sort_keys=True).encode()))
    except Exception as e:
        return dict(ok=False, reason=type(e).__name__,text="",elapsed=round(time.monotonic()-t,4))
def inputs(c):
    return c['raw'] + (("\n\n"+c['context']) if c['context'] else "")
def load():
    rows=[]
    for f in ('cases','holdout'):
        data=json.loads((HERE/(f+'.json')).read_text())
        for c in data:
            assert re.fullmatch('[a-zA-Z0-9_-]+',c['id']) and c['raw'].strip()
            assert bool(c['context']) == (c['context_type']!='none')
            assert c['context_type'] in ('none','necessary','auxiliary')
            assert re.fullmatch(c['regex'],c['reference'],re.S|re.I)
            assert not re.fullmatch(c['regex'],c['wrong'],re.S|re.I)
            re.compile(c['raw_regex'],re.I|re.S)
            rows.append(dict(c,split=f))
    assert len({r['id'] for r in rows})==len(rows)
    return rows
def metrics(rows):
    def wins(a,b):
        w=sum(r[b] and not r[a] for r in rows)
        l=sum(r[a] and not r[b] for r in rows)
        # Exact two-sided paired sign test, exploratory, no independence claim for repeated drafts.
        p=min(1.,2*sum(math.comb(w+l,i) for i in range(min(w,l)+1))/2**(w+l))
        return dict(better=w,worse=l,both_pass=sum(r[a] and r[b] for r in rows),
                    both_miss=sum(not r[a] and not r[b] for r in rows),p_exact=p)
    return dict(n=len(rows),**{a:sum(r[a] for r in rows) for a in ('A','A_available','B','C')},
                failures={a:sum(a in r["failures"] for r in rows) for a in 'ABCO'},
                med_seconds={a:statistics.median(r['time'][a] for r in rows) for a in 'ABCO'},
                added_vs_B=statistics.median(r["time"]["C"]-r["time"]["B"] for r in rows),
                context=wins('A','B'),rewrite=wins('B','C'),overall=wins('A','C'))
def report(out,rows,rounds):
    scores=[]
    for i in range(rounds):
        for c in rows:
            name=f"{i+1}-{c['id']}"
            results={a:json.loads((out/(name+'-'+a+'.json')).read_text()) for a in 'ABCO'}
            def passed(a,k='regex'):
                r=results[a]
                return bool(r["ok"] and re.fullmatch(c[k],r["text"].strip(),re.S|re.I))
            t={a:r['elapsed'] for a,r in results.items()}
            t['C']+=t['O']
            scores.append(dict(name=name,category=c["category"],split=c['split'],context_type=c["context_type"],
                failures=[a for a,r in results.items() if not r["ok"]], time=t, A_available=passed('A','raw_regex'),
                **{a:passed(a) for a in 'ABC'}))
    save(out/"scores.json",scores)
    res=dict(all=metrics(scores))
    for k in ('split','category','context_type'):
        res[k]={v:metrics([r for r in scores if r[k]==v]) for v in sorted(set(r[k] for r in scores))}
    save(out/"summary.json",res)
    print(json.dumps(res['all'],ensure_ascii=False),flush=True)
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--model',default='qwen3:14b')
    ap.add_argument('--out',required=True,type=Path)
    ap.add_argument('--rounds',type=int,default=1)
    args=ap.parse_args()
    if args.rounds<1: ap.error('rounds must be positive')
    out=args.out.resolve()
    rows=load()
    skill=HERE.parents[1]/"SKILL.md"
    files=[skill,HERE/"cases.json",HERE/"holdout.json",Path(__file__)]
    frozen={p.name:digest(p.read_bytes()) for p in files}
    model=next(m for m in fetch("tags")["models"] if m["name"]==args.model)
    system=skill.read_text().split("---\n",2)[-1]
    out.mkdir(parents=True,exist_ok=False)
    save(out/'plan.json',dict(frozen=frozen,model=model,rounds=args.rounds,started=time.time(),n=len(rows),
        target_system=SYSTEM,optimizer_control=CONTROL,policy="A raw, B raw + context, O optimizes B, C runs O verbatim. Full match, failures retained."))
    orders=list(itertools.permutations("ABC"))
    for i in range(args.rounds):
        seed=947+i
        for c in rows:  # shared prefix cache only, no model history
            o=call(args.model,system,CONTROL+inputs(c),seed,768)
            save(out/f"{i+1}-{c['id']}-O.json",o)
            print(i+1,c["id"],"O",o["ok"],o['elapsed'],flush=True)
        for j,c in enumerate(rows):
            name=f"{i+1}-{c['id']}"
            o=json.loads((out/(name+'-O.json')).read_text())
            prompts=dict(A=c["raw"],B=inputs(c),C=o["text"])
            for a in orders[(j+i)%6]:
                r=(dict(ok=False,reason="optimizer_failed",text="",elapsed=0)
                   if a=='C' and not o['ok'] else call(args.model,SYSTEM,prompts[a],seed,256))
                save(out/(name+'-'+a+'.json'),r)
            print(i+1,c['id'],'ABC',flush=True)
    if frozen!={p.name:digest(p.read_bytes()) for p in files}: raise RuntimeError("materials changed")
    if not any(m['digest']==model['digest'] and m['name']==args.model for m in fetch('tags')['models']):
        raise RuntimeError("model changed")
    report(out, rows, args.rounds)
if __name__=="__main__": main()
