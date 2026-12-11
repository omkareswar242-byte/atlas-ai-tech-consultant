"""ATLAS API and local reviewer workspace."""
import json
import os

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from . import db, knowledge
from .inbox import service as inbox
from .scope import service as scope
from .models import (EmailDraft, EmailInput, EmailReview, EscalationResolve, FollowUpResult,
                     KnowledgeAnswer, KnowledgeQuery, MeetingInput, ScopeApproval, ScopePackage)

load_dotenv(db.ROOT/".env",override=False)
db.initialize()
app=FastAPI(title="ATLAS · AI Tech Consultant",version="0.2.0")
app.add_middleware(CORSMiddleware,allow_origins=["http://localhost:5173","http://127.0.0.1:5173",
    *filter(None,os.getenv("CORS_ORIGINS","").split(","))],allow_methods=["GET","POST"],allow_headers=["Content-Type"])
app.mount("/assets",StaticFiles(directory=db.ROOT/"review"),name="review-assets")

@app.exception_handler(httpx.HTTPError)
async def unavailable(request,error):
    return JSONResponse({"detail":"A required knowledge or model service could not complete the request."},status_code=503)

@app.exception_handler(ValueError)
async def invalid_result(request,error):
    return JSONResponse({"detail":str(error)[:180]},status_code=422)

@app.get("/",include_in_schema=False)
def home():
    return FileResponse(db.ROOT/"review/index.html")

@app.get("/api/v1/health")
def health():
    with db.session() as con:
        count=con.execute("SELECT count(*) FROM articles WHERE active=1").fetchone()[0]
    return {"service":"ai-tech-consultant","status":"ok","ai_backend":os.getenv("AI_BACKEND","test"),"article_count":count}

@app.get("/api/v1/samples")
def samples():
    root=db.ROOT/"data"
    meetings={p.stem:p.read_text(encoding="utf8") for p in sorted((root/"meetings").glob("*.txt"))}
    return {"emails":json.loads((root/"inbox/sample_emails.json").read_text(encoding="utf8")),"meetings":meetings}

@app.get("/api/v1/knowledge/articles")
def articles():
    return knowledge.articles()

@app.post("/api/v1/knowledge/query",response_model=KnowledgeAnswer)
def query(request:KnowledgeQuery):
    return knowledge.query(request)

@app.get("/api/v1/knowledge/escalations")
def escalations():
    with db.session() as con:
        return [dict(r) for r in con.execute("SELECT * FROM escalations ORDER BY rowid DESC")]

@app.get("/api/v1/knowledge/escalations/{ident}")
def escalation(ident:str):
    with db.session() as con:
        row=con.execute("SELECT * FROM escalations WHERE id=?",(ident,)).fetchone()
    if not row:
        raise HTTPException(404,"Expert record not found")
    return dict(row)

@app.post("/api/v1/knowledge/escalations/{ident}/resolve")
def resolve(ident:str,request:EscalationResolve):
    try:
        return knowledge.resolve(ident,request)
    except KeyError:
        raise HTTPException(404,"Expert record not found")

@app.get("/api/v1/ingestion/status")
def status():
    with db.session() as con:
        return [{**dict(r),"summary":json.loads(r["summary"])} for r in con.execute("SELECT * FROM jobs ORDER BY rowid DESC LIMIT 15")]

@app.post("/api/v1/inbox/drafts",response_model=EmailDraft)
async def draft(request:EmailInput):
    return await inbox.create(request,app)

@app.post("/api/v1/inbox/emails/{email_id}/review")
def review(email_id:str,request:EmailReview):
    return inbox.review_email(email_id,request)

app.get("/api/v1/inbox/emails")(inbox.emails)
app.get("/api/v1/inbox/autonomy")(inbox.autonomy)

@app.post("/api/v1/scope/projects/{project_id}/meetings",response_model=ScopePackage)
async def new_scope(project_id:str,request:MeetingInput):
    return await scope.process(project_id,request,app)

@app.post("/api/v1/scope/projects/{project_id}/follow-up",response_model=FollowUpResult)
async def follow_up(project_id:str,request:MeetingInput):
    return await scope.process(project_id,request,app,True)

@app.get("/api/v1/scope/projects/{project_id}",response_model=ScopePackage)
def get_scope(project_id:str):
    row=scope.saved(project_id)
    if not row:
        raise HTTPException(404,"Project not found")
    return json.loads(row["result"])

@app.get("/api/v1/scope/projects/{project_id}/history")
def history(project_id:str):
    with db.session() as con:
        rows=con.execute("SELECT * FROM scopes WHERE project=? ORDER BY version DESC",(project_id,)).fetchall()
    return [{**dict(r),"result":json.loads(r["result"]),"changes":json.loads(r["changes"])} for r in rows]

@app.post("/api/v1/scope/projects/{project_id}/approve",response_model=ScopePackage)
def approve(project_id:str,request:ScopeApproval):
    return scope.approve(project_id,request)

@app.get("/api/v1/scope/projects/{project_id}/export",response_class=PlainTextResponse)
def export(project_id:str,version:int):
    with db.session() as con:
        row=con.execute("SELECT * FROM scopes WHERE project=? AND version=?",(project_id,version)).fetchone()
    if not row:
        raise HTTPException(404,"Version not found")
    if not row["approved_at"]:
        raise HTTPException(409,"Human approval required before export")
    return f"{project_id} · Version {version}\nApproved by {row['reviewer']} on {row['approved_at']}\n\n"+json.loads(row["result"])["proposal_text"]
