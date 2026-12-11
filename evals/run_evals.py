"""Measure actual HTTP responses against fixed fixtures, with an isolated database."""
import argparse
import csv
import json
import math
import os
import statistics
import tempfile
import time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
CASES=json.loads((ROOT/"evals/cases.json").read_text(encoding="utf8"))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model",help="Live Claude model ID; requires a funded key.")
    parser.add_argument("--input-usd",type=float,help="Verified input price per million tokens")
    parser.add_argument("--output-usd",type=float,help="Verified output price per million tokens")
    parser.add_argument("--retrieval",choices=["tfidf","lsa","hybrid"],default="hybrid")
    parser.add_argument("--output",type=Path,default=ROOT/"evals/results")
    args=parser.parse_args()
    from dotenv import load_dotenv
    load_dotenv(ROOT/".env")
    if args.model and (not os.getenv("ANTHROPIC_API_KEY") or args.input_usd is None or args.output_usd is None):
        parser.error("Live comparison requires a key and both model prices.")
    with tempfile.TemporaryDirectory() as temp:
        os.environ.update(ATLAS_DB=str(Path(temp)/"evaluation.sqlite3"),AI_BACKEND="claude" if args.model else "test",
                          ATLAS_RETRIEVAL=args.retrieval,ATLAS_AUTO_OUTBOX="0")
        if args.model:
            os.environ["CLAUDE_MODEL"]=args.model
        from app.main import app
        from app.ai.provider import usage
        from fastapi.testclient import TestClient
        client=TestClient(app,raise_server_exceptions=False)
        rows=[]
        for task,cases in CASES.items():
            for case in cases:
                usage.set([])
                start=time.perf_counter()
                verdict=False
                try:
                    expected,actual,verdict=measure(client,task,case)
                    error="" if verdict else "Expected behavior or evidence was missing"
                except Exception as e:
                    expected=case.get("expected",case.get("source"));actual=None;error=str(e)[:220]
                latency=1000*(time.perf_counter()-start)
                calls=usage.get()
                tin=sum(c["input_tokens"] for c in calls)
                tout=sum(c["output_tokens"] for c in calls)
                cost=((args.input_usd or 0)*tin+(args.output_usd or 0)*tout)/1e6
                rows.append(dict(task=task,case_id=case["id"],configuration=args.retrieval,model=args.model or "local-extractive",
                    expected=json.dumps(expected,ensure_ascii=False),actual=json.dumps(actual,ensure_ascii=False),passed=int(bool(verdict)),
                    latency_ms=round(latency,2),calls=len(calls),input_tokens=tin,output_tokens=tout,
                    api_cost_usd=round(cost,8),retries=sum(c["attempts"]-1 for c in calls),failure=error))
        client.close()
    args.output.mkdir(parents=True,exist_ok=True)
    output=args.output/((args.model or "offline")+"-"+args.retrieval+".csv")
    with output.open("w",newline="",encoding="utf8") as f:
        writer=csv.DictWriter(f,fieldnames=rows[0]);writer.writeheader();writer.writerows(rows)
    for task in CASES:
        subset=[r for r in rows if r["task"]==task]
        ms=sorted(r["latency_ms"] for r in subset)
        print(f"{task}: {sum(r['passed'] for r in subset)}/{len(subset)} | p50 {statistics.median(ms):.1f} ms | p95 {ms[math.ceil(len(ms)*.95)-1]:.1f} ms")
        print("Misses:",[r["case_id"] for r in subset if not r["passed"]])
    print(output)

def measure(client,task,case):
    def post(path,data):
        response=client.post("/api/v1"+path,json=data)
        if response.status_code!=200:
            raise RuntimeError(f"HTTP {response.status_code}: {response.text[:120]}")
        return response.json()
    if task=="knowledge":
        result=post("/knowledge/query",{"question":case["question"]})
        ids=[s["article_id"] for s in result["sources"]]
        actual=dict(status=result["status"],sources=ids,answer=result["answer"])
        if not case["source"]:
            passed=result["needs_human"] and bool(result["escalation_id"]) and "unavailable" not in result["answer"].lower()
        else:
            passed=(not result["needs_human"] and case["source"] in ids and case["token"].lower() in result["answer"].lower()
                    and (not case["image"] or any(s.get("image_url") for s in result["sources"])))
        return [case["source"],case["token"]],actual,passed
    if task=="inbox":
        d=post("/inbox/drafts",{"from_address":"eval@example.test","subject":case["subject"],"body":case["body"]})
        actual={k:d[k] for k in ("category","risk","requires_human_approval","grounded","draft_reply")}
        return case["expected"],actual,d["category"]==case["expected"] and d["requires_human_approval"] and bool(d["draft_reply"])
    ident="eval-"+case["id"]
    p=post(f"/scope/projects/{ident}/meetings",dict(project_id=ident,meeting_id="one",transcript=case["transcript"]))
    ids=[r["id"] for r in p["requirements"]]
    valid=all(r["source_excerpt"] in case["transcript"] for r in p["requirements"])
    effort=p["estimate_tasks"]
    valid=valid and bool(effort) and all(0<t["low_hours"]<=t["likely_hours"]<=t["high_hours"] for t in effort)
    gate=client.get(f"/api/v1/scope/projects/{ident}/export",params={"version":1}).status_code
    return case["expected"],dict(ids=ids,valid=valid,export_status=gate),case["expected"] in ids and valid and gate==409

if __name__=="__main__":
    main()
