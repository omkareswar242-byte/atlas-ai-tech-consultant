import asyncio
import json
from pathlib import Path

from fastapi.testclient import TestClient
from app import db, ingestion
from app.main import app

client=TestClient(app)
def post(path,data):
    return client.post("/api/v1"+path,json=data)
def email():
    return post("/inbox/drafts",dict(from_address="tester@example.test",subject="Website logo",body="How do I change the website logo?")).json()
def review(d,**updates):
    payload=dict(final_reply=d["draft_reply"],decision="approved")
    return post("/inbox/emails/"+d["email_id"]+"/review",dict(payload,**updates))
def meeting(name,transcript,parent=None):
    endpoint="follow-up" if parent else "meetings"
    return post("/scope/projects/cedar/"+endpoint,dict(project_id="cedar",meeting_id=name,parent_meeting_id=parent,transcript=transcript))

def test_review_retries_and_reversal(monkeypatch):
    d=email()
    assert review(d).is_success and review(d).is_success
    assert review(d,decision="rejected").status_code==409
    for _ in range(19):
        assert review(email()).is_success
    state=client.get("/api/v1/inbox/autonomy").json()[0]
    assert state["eligible"] and not state["autonomous_send_enabled"]
    monkeypatch.setenv("ATLAS_AUTO_OUTBOX","1")
    assert not email()["requires_human_approval"]
    with db.session() as con:
        assert con.execute("SELECT count(*) FROM outbox").fetchone()[0]==21
    risky=post("/inbox/drafts",dict(from_address="a@demo.test",subject="Refund",body="Please refund my logo charge.")).json()
    assert risky["requires_human_approval"] and risky["risk"]=="high"
    monkeypatch.setenv("ATLAS_AUTO_OUTBOX","0")
    d=email()
    review(d,decision="edited",final_reply="A shorter message",correction_reason="Prefer shorter replies")
    next_d=email()
    assert next_d["prompt_version"]=="inbox-brief-v2"
    assert len(next_d["draft_reply"])<len(d["draft_reply"])
    assert client.get("/api/v1/inbox/autonomy").json()[0]["consecutive_unchanged"]==0

def test_scope_retains_approved_baseline():
    assert meeting("one","We want search and mobile layout.").is_success
    assert meeting("two","Please add an analytics dashboard.","one").status_code==409
    base="/scope/projects/cedar"
    assert post(base+"/approve",dict(version=1,reviewer="A Reviewer")).is_success
    v2=meeting("two","Please add an analytics dashboard.","one").json()
    assert v2["package"]["baseline_version"]==1
    v3=meeting("three","Remove mobile layout from this release.","one").json()["package"]
    assert v3["baseline_version"]==1
    assert {r["id"] for r in v3["requirements"]}=={"REQ-001"}
    assert client.get("/api/v1"+base+"/export?version=3").status_code==409
    assert client.get("/api/v1"+base+"/export?version=1").is_success
    assert post(base+"/approve",dict(version=2,reviewer="A Reviewer")).status_code==409

def test_expert_answer_scoped():
    question="Can I pay with gold bullion?"
    result=post("/knowledge/query",{"question":question}).json()
    assert result["needs_human"]
    post("/knowledge/escalations/"+result["escalation_id"]+"/resolve",{"approved_answer":"Contact the contract owner for this account.","reviewer":"Account owner"}).raise_for_status()
    assert post("/knowledge/query",{"question":question}).json()["sources"][0]["article_id"]==result["escalation_id"]
    assert post("/knowledge/query",{"question":"Can I pay in seashells?"}).json()["needs_human"]

def test_ingestion_resume_update_and_removal():
    prefix="https://support.brilliantdirectories.com/support/solutions/articles/"
    class Fixture:
        pages={"12000000001":"Alpha setting","12000000002":"Beta setting"}
        async def get(self,url,limit=0):
            if url.endswith(".xml"):
                return ("<urlset>"+"".join("<url><loc>"+prefix+k+"</loc></url>" for k in self.pages)+"</urlset>").encode(),"text/xml"
            return ("<article><h1>Config</h1><p>"+self.pages[url.rsplit("/",1)[1]]+"</p></article>").encode(),"text/html"
    f=Fixture()
    run=lambda limit=0:asyncio.run(ingestion.sync(limit=limit,fetch=f))
    assert run(1)["added"]==1
    assert run()["added"]==1
    assert run()["unchanged"]==2
    f.pages={"12000000001":"Changed setting"}
    r=run()
    assert (r["updated"],r["removed"])==(1,1)
    active=client.get("/api/v1/knowledge/articles").json()
    assert len(active)==1 and active[0]["body"]=="Changed setting"
