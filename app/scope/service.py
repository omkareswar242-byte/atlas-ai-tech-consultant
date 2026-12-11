"""Transcript extraction → feasibility → scope → estimation → proposal review."""
import asyncio
import hashlib
import json
import re

from fastapi import HTTPException
from .. import db
from ..ai import provider
from ..knowledge_client import ask
from ..models import Requirement, ScopePackage

# Stable topic IDs preserve compatibility with the earlier ATLAS workspaces.
TOPICS = [
 ("REQ-001",r"\bsearch\b","Search experience","Run the agreed sample queries and review the expected results."),
 ("REQ-002",r"\bfilter\w*|price range|product type","Search filters","Select each agreed attribute and check matching and empty results."),
 ("REQ-003",r"mobile|responsive","Mobile layout","Complete the agreed user journey on the two approved mobile viewport sizes."),
 ("REQ-004",r"analytics|reporting dashboard","Analytics dashboard","Compare the agreed metrics with a fixed event sample."),
 ("REQ-005",r"checkout","Checkout flow","Complete a test purchase and review the confirmation state."),
 ("REQ-006",r"payment provider|payment gateway|payment integration","Payment integration","Verify a test payment and a declined transaction with the chosen provider."),
 ("REQ-007",r"order notification|order email","Order notification","Verify one notification for a successful test order."),
 ("REQ-008",r"order record|order histor","Order record","Match the saved order reference to the completed checkout."),
 ("REQ-009",r"website logo|header logo","Website logo","Compare the rendered header with the supplied logo asset."),
 ("REQ-010",r"favicon|browser icon","Browser icon","Verify the supplied icon on a newly opened site tab."),
 ("REQ-011",r"welcome email","Welcome email","Create a test signup and verify the chosen template."),
 ("REQ-012",r"homepage search module","Homepage search module","Open the homepage and run a test search through the selected module."),
]
REMOVE=re.compile(r"\b(remove|drop|exclude|cancel|skip|no longer|defer|without|do not need|don.t need)\b",re.I)
UNCLEAR=re.compile(r"maybe|might|possibly|not sure|need to confirm|not decided",re.I)
TIMING=re.compile(r"\b(?:\d+|one|two|three|four|five|six|eight|ten|twelve)\s+(?:weeks?|days?|months?)\b|\b20\d\d-\d\d-\d\d\b",re.I)
def slug(text):
    return "R-"+hashlib.sha256(" ".join(text.lower().split()).encode()).hexdigest()[:8]

def extract(text,meeting,baseline):
    lines=[]
    for n,raw in enumerate(text.splitlines(),1):
        for sentence in re.split(r"(?<=[.!?])\s+|;\s*|,\s*(?=(?:keep|add|remove|drop|change|defer)\b)|,?\s+(?:but|and)\s+(?=(?:add|remove|drop|keep|we |change|defer))",raw.strip(),flags=re.I):
            if sentence.strip():
                lines.append((n,sentence.strip()))
    found={}; deleted=set(); questions=[]; deadline=None
    def insert(ident,description,source,n,criteria,unclear=False):
        removed=bool(REMOVE.search(source))
        if removed:
            deleted.add(ident)
            found.pop(ident,None)
            return
        deleted.discard(ident)
        found[ident]=dict(id=ident,description=description,source_excerpt=source,line=n,meeting_id=meeting,
            priority="optional" if unclear else "must_have",status="unclear" if unclear else "confirmed",
            feasibility="needs_clarification",acceptance_criteria=[criteria],sources=[])
    if provider.live():
        for start in range(0,len(lines),60):
            block=lines[start:start+60]
            # Further split by character budget for pasted long transcripts.
            for group in batches(block):
                result=provider.generate(
                  "Extract client decisions only. Return {items:[{id,description,quote,line,action,status,criterion}],questions:[string],deadline:string|null}. "
                  "Use existing topic/baseline IDs when applicable; otherwise give a short stable topic key. action is add, modify, keep or remove. "
                  "Quote verbatim from supplied lines. Distinguish uncertainty. Return deadline verbatim.",{"lines":group,"topics":[(x[0],x[2]) for x in TOPICS],
                     "baseline":[(r.id,r.description) for r in baseline]})
                for item in result["items"]:
                    n=item["line"]; quote=item["quote"]
                    if not quote or not any(i==n and quote in line for i,line in group):
                        raise ValueError("Unverifiable source passage")
                    ident=item["id"]
                    if item["action"]=="remove":
                        deleted.add(ident); found.pop(ident,None)
                    elif item["action"]!="keep" or not any(r.id==ident for r in baseline):
                        insert(ident,item["description"],quote,n,item["criterion"],item["status"]!="confirmed")
                questions.extend(str(q) for q in result.get("questions",[]))
                date=result.get("deadline")
                if date and any(date in s for _,s in group):
                    deadline=date
        return found,deleted,questions,deadline
    for n,source in lines:
        phrase=re.sub(r"^(?:\[?[\d:]+\]?\s*)?(?:client|consultant|advisor|analyst|facilitator):\s*","",source,flags=re.I)
        if not phrase or re.match(r"(meeting|date|project)\s*:",phrase,re.I):
            continue
        if "?" in phrase or UNCLEAR.search(phrase):
            questions.append(source)
            if "?" in phrase or "confirm" in phrase.lower():
                continue
        if re.match(r"(?:\[?[\d:]+\]?\s*)?(consultant|advisor|facilitator):",source,re.I):
            continue
        target=TIMING.search(phrase)
        if target:
            deadline=target[0]
        matched=False
        for ident,pat,name,criterion in TOPICS:
            if not re.search(pat,phrase,re.I):
                continue
            if ident=="REQ-002" and REMOVE.search(phrase) and "mobile" in phrase.lower():
                continue
            if ident=="REQ-001" and re.search("search usage|search module",phrase,re.I):
                continue
            matched=True
            if re.search(r"\bkeep\b",phrase,re.I) and any(r.id==ident for r in baseline) and not re.search(r"brand|price|change|add",phrase,re.I):
                continue
            detail=name
            if ident=="REQ-002":
                attrs=[t for t in ("product type","price range","brand","location") if t in phrase.lower()]
                if attrs:
                    detail+=" by "+", ".join(attrs)
            insert(ident,detail,source,n,criterion,bool(UNCLEAR.search(phrase)))
        if not matched and not target and re.search(r"we (?:need|want)|please add|must |we would like",phrase,re.I):
            name=phrase.strip(".")
            base=next((r.id for r in baseline if r.description.lower() in name.lower()),None)
            insert(base or slug(name),name,source,n,"Confirm an example input and expected result with the client.",True)
    return found,deleted,questions,deadline

def batches(lines):
    group=[]; length=0
    for n,line in lines:
        for off in range(0,len(line),7000):
            part=line[off:off+7000]
            if group and length+len(part)>9000:
                yield group
                group=[]; length=0
            group.append((n,part)); length+=len(part)
    if group:
        yield group

async def feasibility(item,app):
    result=await ask(item["description"],app)
    item["sources"]=result.sources
    # A similar article does not establish the full client requirement.
    if not result.needs_human and item["id"] in {"REQ-009","REQ-010","REQ-011","REQ-012"} and item["status"]=="confirmed":
        expected={"REQ-009":"12000043370","REQ-010":"12000043370","REQ-011":"12000048891","REQ-012":"12000078953"}[item["id"]]
        if any(s.article_id==expected for s in result.sources):
            item["feasibility"]="existing_configuration"
    elif not result.needs_human:
        item["feasibility"]="related_documentation"
    return Requirement(**item)

def estimate(req):
    documented=req.feasibility=="existing_configuration"
    steps=[("Configure and verify",1,2,4,"One existing setting, one site and supplied content.")] if documented else [
        ("Clarify and prototype",2,4,8,"Time-boxed discovery; implementation requires feasibility sign-off.")]
    if req.id in ("REQ-004","REQ-006","REQ-008") and not documented:
        steps.append(("Validate data or provider dependency",1,3,6,"Client provides sample events and sandbox access."))
    return [dict(requirement_id=req.id,description=f"{req.description} · {name}",low_hours=l,likely_hours=m,high_hours=h,assumption=a) for name,l,m,h,a in steps]

def package(project,version,reqs,questions,deadline,baseline):
    tasks=[t for req in reqs for t in estimate(req)]
    excluded=["Production rollout, third-party fees and unverified custom implementation require separate approval."]
    questions=list(dict.fromkeys(questions+[f"Can the client sign off the test for {r.description.lower()}?" for r in reqs if r.feasibility!="existing_configuration"]))
    objective="Prepare "+(", ".join(r.description.lower() for r in reqs[:3]) or "a discovery brief")+" for client review"
    totals=[sum(t[k] for t in tasks) for k in ("low_hours","likely_hours","high_hours")]
    deliverables="\n".join(f"• {r.description} — {r.acceptance_criteria[0]}" for r in reqs)
    proposal=(f"Project objective\n{objective.capitalize()}.\n\nDeliverables and acceptance\n{deliverables or 'Client clarification required.'}"
       f"\n\nWork plan\nConfirm the examples and access. Configure documented settings or run a discovery spike. Review results together."
       f"\n\nEffort\n{totals[1]} likely hours ({totals[0]}–{totals[2]} hours). This covers only the listed work."
       f"\n\nSchedule\nClient target: {deadline or 'to be agreed'}. Timing depends on access and sign-off."
       f"\n\nClient responsibilities\nProvide sample data, site access and an acceptance reviewer."
       f"\n\nExclusions\n{excluded[0]}\n\nOpen questions\n"+"\n".join(questions or ["Confirm the acceptance review date."]))
    return ScopePackage(project_id=project,version=version,objective=objective,requirements=reqs,
        estimate_tasks=tasks,proposal_text=proposal,deadline=deadline,open_questions=questions,exclusions=excluded,baseline_version=baseline)

def saved(project,approved=False):
    with db.session() as con:
        return con.execute("SELECT * FROM scopes WHERE project=? "+("AND approved_at IS NOT NULL " if approved else "")+"ORDER BY version DESC LIMIT 1",(project,)).fetchone()

async def process(project,request,app,follow=False):
    if project!=request.project_id:
        raise HTTPException(422,"Project IDs must match")
    with db.session() as con:
        prior=con.execute("SELECT * FROM scopes WHERE project=? AND meeting=?",(project,request.meeting_id)).fetchone()
    if prior:
        if prior["transcript"]==request.transcript and prior["parent"]==request.parent_meeting_id:
            p=json.loads(prior["result"])
            return {"package":p,"changes":json.loads(prior["changes"])} if follow else p
        raise HTTPException(409,"Meeting ID already has a different transcript")
    last=saved(project)
    base=saved(project,True)
    if follow and (not base or request.parent_meeting_id and request.parent_meeting_id!=base["meeting"]):
        raise HTTPException(409,"Approve the parent baseline and use its meeting ID")
    if not follow and last:
        raise HTTPException(409,"Project already exists; use follow-up")
    old=ScopePackage.model_validate_json(base["result"]) if base else None
    previous={r.id:r for r in old.requirements} if old else {}
    found,deleted,questions,deadline=extract(request.transcript,request.meeting_id,list(previous.values()))
    changed=await asyncio.gather(*(feasibility(x,app) for x in found.values()))
    result={key:r for key,r in previous.items() if key not in deleted}
    result.update({r.id:r for r in changed})
    version=last["version"]+1 if last else 1
    p=package(project,version,list(result.values()),questions,deadline or (old.deadline if old else None),old.version if old else None)
    changes=[]
    if old:
        for key in sorted(previous.keys()|result.keys()):
            if key not in result:
                changes.append(dict(change_type="removed",description=previous[key].description))
            elif key not in previous:
                changes.extend(dict(change_type=t,description=result[key].description) for t in ("added","out_of_scope"))
            elif (result[key].description,result[key].status,result[key].acceptance_criteria)!=(previous[key].description,previous[key].status,previous[key].acceptance_criteria):
                changes.append(dict(change_type="modified",description=previous[key].description+" → "+result[key].description))
        if p.deadline!=old.deadline:
            changes.append(dict(change_type="modified",description=f"Delivery target: {old.deadline or 'unset'} → {p.deadline}"))
        if not changes:
            changes.append(dict(change_type="unchanged",description="No changes to approved deliverables or timing."))
    with db.session(True) as con:
        head=con.execute("SELECT max(version),max(CASE WHEN approved_at IS NOT NULL THEN version END) FROM scopes WHERE project=?",(project,)).fetchone()
        if (head[0] or 0)!=version-1 or head[1]!=(old.version if old else None):
            raise HTTPException(409,"Project changed during analysis; retry against its current baseline")
        con.execute("INSERT INTO scopes VALUES(?,?,?,?,?,?,?,NULL,NULL,?)",(project,version,request.meeting_id,request.parent_meeting_id,
                    request.transcript,p.model_dump_json(),json.dumps(changes),db.now()))
    return {"package":p,"changes":changes} if follow else p

def approve(project,request):
    with db.session(True) as con:
        row=con.execute("SELECT * FROM scopes WHERE project=? ORDER BY version DESC LIMIT 1",(project,)).fetchone()
        if not row:
            raise HTTPException(404,"Project not found")
        if row["version"]!=request.version:
            raise HTTPException(409,"Version changed")
        p=ScopePackage.model_validate_json(row["result"])
        if not row["approved_at"]:
            p.approval_status="approved"
            con.execute("UPDATE scopes SET result=?,reviewer=?,approved_at=? WHERE project=? AND version=?",
                        (p.model_dump_json(),request.reviewer,db.now(),project,request.version))
    return p
