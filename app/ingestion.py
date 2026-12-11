"""Polite asynchronous sitemap sync. Run with python -m app.ingestion [--daily]."""
import argparse
import asyncio
import base64
import hashlib
import json
import re
import time
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser
from uuid import uuid4
from xml.etree import ElementTree as ET

import httpx
from bs4 import BeautifulSoup, Tag
from . import db
from .ai import provider

HOST = "support.brilliantdirectories.com"
SITEMAP = "https://"+HOST+"/support/sitemap.xml"
AGENT = "AtlasCapstone/1.0"
ARTICLE = re.compile(r"/support/solutions/articles/(\d+)(?:-|/|$)")

def allowed(url):
    p = urlsplit(url)
    return p.scheme=="https" and not p.username and not p.password and p.port in (None,443) and (
        p.hostname==HOST or p.hostname=="s3.amazonaws.com" and p.path.startswith("/cdn.freshdesk.com/"))

class Fetcher:
    def __init__(self,client,delay):
        self.client,self.delay = client,delay
        self.rules,self.next = {},0.
        self.lock = asyncio.Lock()

    async def get(self,url,limit=6_000_000):
        for _ in range(5):
            if not allowed(url):
                raise ValueError("Source outside approved documentation hosts")
            host = urlsplit(url).hostname
            async with self.lock:
                if host not in self.rules:
                    res = await self.client.get("https://"+host+"/robots.txt")
                    if res.status_code not in (200,404):
                        raise ValueError(f"Robots policy unavailable ({res.status_code})")
                    rules = RobotFileParser()
                    rules.parse(res.text.splitlines() if res.status_code==200 else [])
                    self.rules[host] = rules
                rules = self.rules[host]
                if not rules.can_fetch(AGENT,url):
                    raise ValueError("Disallowed by robots.txt")
                await asyncio.sleep(max(0,self.next-time.monotonic()))
                delay = max(self.delay,rules.crawl_delay(AGENT) or 0)
                self.next = time.monotonic()+delay
            for attempt in range(3):
                try:
                    async with self.client.stream("GET",url) as res:
                        if res.is_redirect and res.headers.get("location"):
                            url=urljoin(url,res.headers["location"])
                            break
                        if res.status_code in (429,500,502,503,504) and attempt<2:
                            await asyncio.sleep(max(2**attempt,int(res.headers.get("retry-after","0")) if res.headers.get("retry-after","").isdigit() else 0))
                            continue
                        res.raise_for_status()
                        data=bytearray()
                        async for chunk in res.aiter_bytes():
                            data.extend(chunk)
                            if len(data)>limit:
                                raise ValueError("Source exceeds size limit")
                        return bytes(data),res.headers.get("content-type","").split(";")[0]
                except httpx.TransportError:
                    if attempt==2:
                        raise
                    await asyncio.sleep(2**attempt)
        raise ValueError("Too many redirects")

async def discover(fetch, url=SITEMAP, seen=None):
    seen = set() if seen is None else seen
    if url in seen:
        return {}
    seen.add(url)
    raw,_=await fetch.get(url)
    root=ET.fromstring(raw)
    urls={}
    if root.tag.split("}")[-1]=="sitemapindex":
        for item in root.findall("{*}sitemap/{*}loc"):
            urls.update(await discover(fetch,item.text.strip(),seen))
    elif root.tag.split("}")[-1]=="urlset":
        for child in root.findall("{*}url"):
            loc=(child.findtext("{*}loc") or "").strip()
            match=ARTICLE.search(urlsplit(loc).path)
            if allowed(loc) and urlsplit(loc).hostname==HOST and match:
                urls[match[1]]=(loc,child.findtext("{*}lastmod") or "")
    else:
        raise ValueError("Unrecognized sitemap")
    return urls

def parse(raw,url):
    soup=BeautifulSoup(raw,"html.parser")
    root=soup.select_one("article, [itemprop=articleBody], .article-body, .article_body, .article-content, .solution-article, .description, main")
    if not root:
        raise ValueError("No article body found")
    for node in root.select("script, style, nav, footer, form, aside"):
        node.decompose()
    title=soup.find("h1") or soup.find("title")
    heading=title.get_text(" ",strip=True) if title else "Documentation"
    article_title=heading
    sections=[]
    for node in root.find_all(["h1","h2","h3","h4","p","li","table","img"]):
        if node.name.startswith("h"):
            heading=node.get_text(" ",strip=True) or heading
            continue
        if node.name=="img":
            image=urljoin(url,node.get("data-src") or node.get("src",""))
            if image!=url and allowed(image):
                sections.append({"heading":heading,"body":node.get("alt","").strip(),"image_url":image,
                                 "context":sections[-1]["body"][-300:] if sections else heading})
            continue
        if node.find_parent(["table","li","p"]) is not None:
            continue
        if node.name=="table":
            rows=[" | ".join(c.get_text(" ",strip=True) for c in tr.find_all(["th","td"])) for tr in node.find_all("tr")]
            parts=[rows[0]+" / "+r for r in rows[1:]] if len(rows)>1 else rows
        else:
            parts=[node.get_text(" ",strip=True)]
        for part in parts:
            tokens=part.split()
            for start in range(0,len(tokens),140):
                sections.append({"heading":heading,"body":" ".join(tokens[start:start+165])})
                if start+165>=len(tokens):
                    break
    if not any(s['body'] for s in sections):
        raise ValueError("Article contained no indexable text")
    return article_title,sections

async def describe(fetch,sections):
    for s in sections:
        if not s.get("image_url"):
            continue
        if not provider.live():
            s["image_origin"]="publisher alt text"
            continue
        raw,mime=await fetch.get(s["image_url"],4_500_000)
        if mime not in ("image/png","image/jpeg","image/webp","image/gif"):
            continue
        result=await asyncio.to_thread(provider.generate,
            "Transcribe legible interface labels and describe visible relationships. Mark unreadable details as uncertain. Return {description:string}.",
            {"nearby_text":s["context"]}, {"type":"base64","media_type":mime,"data":base64.b64encode(raw).decode()})
        s["body"]=str(result["description"])
        s["image_origin"]="Claude vision"

def mark(url,status,detail=""):
    with db.session(True) as con:
        con.execute("""INSERT INTO crawl VALUES(?,?,1,?,?) ON CONFLICT(url) DO UPDATE SET state=excluded.state,
          attempts=crawl.attempts+1,detail=excluded.detail,updated=excluded.updated""",(url,status,detail,db.now()))

async def sync(limit=0,delay=1.2,fetch=None):
    db.initialize()
    job=uuid4().hex[:12]
    counts=dict(added=0,updated=0,unchanged=0,removed=0,failed=0)
    with db.session(True) as con:
        con.execute("INSERT INTO jobs VALUES(?,?,?,?)",(job,"running","{}",db.now()))
    try:
        async with httpx.AsyncClient(headers={"User-Agent":AGENT},timeout=20) as client:
            fetch=fetch or Fetcher(client,delay)
            urls=await discover(fetch)
            if not urls:
                raise ValueError("No article URLs; existing index preserved")
            sem=asyncio.Semaphore(3)
            async def process(aid,entry):
                url,stamp=entry
                async with sem:
                    try:
                        with db.session() as con:
                            old=con.execute("SELECT * FROM articles WHERE id=?",(aid,)).fetchone()
                        if old and old["active"] and stamp and old["stamp"]==stamp and old["origin"]=="crawl":
                            counts['unchanged']+=1
                            return
                        raw,_=await fetch.get(url)
                        digest=hashlib.sha256(raw).hexdigest()
                        if old and old["active"] and old["digest"]==digest:
                            with db.session(True) as con:
                                con.execute("UPDATE articles SET stamp=? WHERE id=?",(stamp,aid))
                            counts['unchanged']+=1
                            mark(url,'unchanged')
                            return
                        title,sections=parse(raw,url)
                        await describe(fetch,sections)
                        article=dict(id=aid,title=title,url=url,sections=[s for s in sections if s["body"]])
                        with db.session(True) as con:
                            db.put_article(con,article,"crawl",digest,stamp)
                        counts["updated" if old else "added"]+=1
                        mark(url,"indexed")
                    except Exception as error:
                        counts['failed']+=1
                        mark(url,"failed",str(error)[:240])
            entries=list(urls.items())
            await asyncio.gather(*(process(a,e) for a,e in (entries[:limit] if limit else entries)))
            if not limit:
                with db.session(True) as con:
                    removed=[r["id"] for r in con.execute("SELECT id FROM articles WHERE active=1 AND origin IN ('crawl','snapshot')") if r["id"] not in urls]
                    con.executemany("UPDATE articles SET active=0 WHERE id=?",[(i,) for i in removed])
                    counts['removed']=len(removed)
                    if removed:
                        con.execute("UPDATE meta SET value=value+1 WHERE key='revision'")
        state="partial" if counts["failed"] else "complete"
    except Exception as error:
        state="failed"
        counts["error"]=str(error)[:240]
    with db.session(True) as con:
        con.execute("UPDATE jobs SET status=?,summary=?,updated=? WHERE id=?",(state,json.dumps(counts),db.now(),job))
    return {"id":job,"status":state,**counts}

if __name__=="__main__":
    from dotenv import load_dotenv
    load_dotenv()
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit",type=int,default=0)
    parser.add_argument("--daily",action="store_true")
    opts=parser.parse_args()
    while True:
        print(asyncio.run(sync(opts.limit)),flush=True)
        if not opts.daily:
            break
        time.sleep(86400)
