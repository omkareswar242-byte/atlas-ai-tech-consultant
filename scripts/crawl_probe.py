"""Small live ingestion probe, isolated from reviewer and evaluation databases."""
import asyncio
import json
import os
import tempfile
from pathlib import Path

def main():
    root=Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.update(ATLAS_DB=str(Path(tmp)/"crawl.sqlite3"),AI_BACKEND="test")
        from app.ingestion import sync
        from app import db
        result=asyncio.run(sync(limit=10))
        with db.session() as con:
            result["pages"]=[dict(r) for r in con.execute("SELECT * FROM crawl")]
    folder=root/"evals/results"
    folder.mkdir(exist_ok=True)
    (folder/"live-ingestion.json").write_text(json.dumps(result,indent=2),encoding="utf8")
    print(json.dumps({k:v for k,v in result.items() if k!="pages"}))

if __name__=="__main__":
    main()
