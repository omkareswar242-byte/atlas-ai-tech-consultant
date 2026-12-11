"""The inbox and scope modules only know the versioned Knowledge HTTP contract."""
import os
import httpx
from .models import KnowledgeAnswer

async def ask(question, app):
    base = os.getenv("KNOWLEDGE_API_URL")
    transport = None if base else httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(base_url=base or "http://knowledge.local", transport=transport, timeout=50) as client:
        res = await client.post("/api/v1/knowledge/query",json={"question":question[:6000]})
        res.raise_for_status()
        return KnowledgeAnswer.model_validate(res.json())
