"""Support triage, review and idempotent simulated delivery."""
import json
import os
import re
from uuid import uuid4

from fastapi import HTTPException
from .. import db
from ..ai import provider
from ..knowledge_client import ask
from ..models import EmailDraft

RULES = [
    ("refund_or_cancellation","high",r"refund|cancel|stop renewal|charged twice"),
    ("complaint","high",r"complaint|unhappy|terrible|missed.*deadline|serious problems|quality of the service"),
    ("quote_request","high",r"\b(quote|price|pricing|cost|estimate)\b|how much"),
    ("follow_up","medium",r"follow[ -]?(ing )?up|status update|checking status|previous email|provide an update|check the status|any update"),
    ("troubleshooting","medium",r"broken|broke\b|error|fail|stopped working|not working|not (showing|receiving)|slow|timed out|won.t load"),
    ("project_request","medium",r"\b(build|develop|custom|implement)\b|add (a|an) (new feature|reporting|dashboard)|new integration"),
]
GUARDED = re.compile(r"legal|payment|refund|\bcancel|password|account access|security|credentials|contract|chargeback",re.I)
ACTIONS = {
    "refund_or_cancellation":"I can pass this to billing for a review of the charge and the applicable terms. Please share the invoice reference.",
    "quote_request":"We can prepare an estimate after reviewing the deliverables. Which outcome and target date should we plan around?",
    "complaint":"I understand this has disrupted your work. Which workflow was affected and when did you first notice the problem?",
    "project_request":"What would a successful first version let your team do? We can use that example to review feasibility and scope.",
    "follow_up":"Could you share the earlier ticket reference so we can check its history and confirm the next step?",
    "troubleshooting":"Please share the exact error and the step immediately before it so we can investigate.",
    "how_to":"I need a product specialist to verify the steps for your setup. Which screen are you working on?"
}

def classify(subject,body):
    text=subject+" "+body
    for category,risk,pattern in RULES:
        if re.search(pattern,text,re.I):
            return category,risk
    return "how_to","high" if GUARDED.search(text) else "low"

def record_review(con,email_id,review):
    row=con.execute("SELECT * FROM emails WHERE id=?",(email_id,)).fetchone()
    if not row:
        raise HTTPException(404,"Email not found")
    if row["review"]:
        existing=json.loads(row["review"])
        if existing!=review:
            raise HTTPException(409,"Review already recorded")
        return
    draft=json.loads(row["draft"])
    same=(review["decision"]=="approved" and review["final_reply"].strip()==draft["draft_reply"].strip())
    qualifies=same and draft["risk"]=="low" and draft["grounded"]
    cat=draft["category"]
    con.execute("INSERT INTO streaks VALUES(?,?) ON CONFLICT(category) DO UPDATE SET count=CASE WHEN excluded.count=1 THEN count+1 ELSE 0 END",(cat,int(qualifies)))
    con.execute("UPDATE emails SET review=?,reviewed=? WHERE id=?",(json.dumps(review),db.now(),email_id))
    if review["decision"] in ("approved","edited"):
        con.execute("INSERT INTO outbox VALUES(?,?,?)",(email_id,review["final_reply"],db.now()))

def review_email(email_id,request):
    review=request.model_dump()
    with db.session(True) as con:
        record_review(con,email_id,review)
        draft=json.loads(con.execute("SELECT draft FROM emails WHERE id=?",(email_id,)).fetchone()[0])
    return {"email_id":email_id,"review":review,"status":"recorded",
            "unchanged":review["decision"]=="approved" and review["final_reply"].strip()==draft["draft_reply"].strip()}

def autonomy():
    with db.session() as con:
        return [{"category":r[0],"consecutive_unchanged":r[1],"eligible_after":20,
                 "eligible":r[0]=="how_to" and r[1]>=20,
                 "autonomous_send_enabled":r[0]=="how_to" and r[1]>=20 and os.getenv("ATLAS_AUTO_OUTBOX")=="1"}
                for r in con.execute("SELECT category,count FROM streaks ORDER BY category")]

def emails():
    with db.session() as con:
        return [{"input":json.loads(r["payload"]),"draft":json.loads(r["draft"]),
                 "review":json.loads(r["review"]) if r["review"] else None,"created":r["created"]}
                for r in con.execute("SELECT * FROM emails ORDER BY rowid DESC")]

async def create(request,app):
    cat,risk=classify(request.subject,request.body)
    if GUARDED.search(request.subject+" "+request.body):
        risk="high"
    evidence=await ask(request.body,app)
    good=not evidence.needs_human
    fact=evidence.answer if good and cat in ("how_to","troubleshooting") else ""
    with db.session() as con:
        history=con.execute("SELECT review FROM emails WHERE json_extract(draft,'$.category')=? AND review IS NOT NULL ORDER BY rowid DESC LIMIT 20",(cat,)).fetchall()
    brief=any("short" in (json.loads(r[0]).get("correction_reason") or "").lower()
              for r in history if json.loads(r[0])["decision"]=="edited")
    content=fact or ACTIONS[cat]
    if fact and cat=="troubleshooting":
        content+=" "+ACTIONS[cat]
    if provider.live() and cat in ("how_to","troubleshooting") and good:
        result=provider.generate("Draft a support reply using only supplied facts. Avoid monetary commitments or promises of completed actions. Return {reply:string}.",
            {"email":request.body,"evidence":evidence.answer,"style":"concise" if brief else "plain and professional"})
        content=result["reply"]
        if not isinstance(content,str) or not content.strip():
            raise HTTPException(502,"Claude returned an invalid draft")
    reply=content.strip() if brief else "Hello,\n\n"+content.strip()+"\n\nBest,\nSupport team"
    ident="email-"+uuid4().hex[:12]
    draft=EmailDraft(email_id=ident,category=cat,summary=request.subject,draft_reply=reply,risk=risk,
        sources=evidence.sources if fact else [],grounded=bool(fact),prompt_version="inbox-brief-v2" if brief else "inbox-v1",
        next_action="Review the source and the response." if fact else ACTIONS[cat],
        urgency="urgent" if re.search(r"urgent|outage|down today|production is down",request.body,re.I) else "normal",
        escalation_id=evidence.escalation_id)
    with db.session(True) as con:
        counter=con.execute("SELECT count FROM streaks WHERE category=?",(cat,)).fetchone()
        auto=bool(cat=="how_to" and risk=="low" and draft.grounded and counter and counter[0]>=20 and os.getenv("ATLAS_AUTO_OUTBOX")=="1")
        draft.requires_human_approval=not auto
        con.execute("INSERT INTO emails VALUES(?,?,?,NULL,?,NULL)",(ident,request.model_dump_json(),draft.model_dump_json(),db.now()))
        if not draft.grounded and counter:
            con.execute("UPDATE streaks SET count=0 WHERE category=?",(cat,))
        if auto:
            record_review(con,ident,{"decision":"approved","final_reply":reply,"reviewer":"local outbox automation","correction_reason":None})
    return draft
