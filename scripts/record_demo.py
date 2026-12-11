"""Record the review desk in a real browser against an isolated local server."""
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
import imageio_ffmpeg
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]

def record():
    dest=ROOT/"demo/ATLAS-walkthrough.mp4"
    dest.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        with socket.socket() as s:
            s.bind(("127.0.0.1",0))
            port=s.getsockname()[1]
        url=f"http://127.0.0.1:{port}"
        env={**os.environ,"ATLAS_DB":str(Path(tmp)/"demo.sqlite3"),"AI_BACKEND":"test","ATLAS_AUTO_OUTBOX":"0"}
        server=subprocess.Popen([sys.executable,"-m","uvicorn","app.main:app","--port",str(port),"--host","127.0.0.1"],cwd=ROOT,env=env)
        try:
            for _ in range(80):
                try:
                    if httpx.get(url+"/api/v1/health",timeout=1).is_success:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(.5)
            with sync_playwright() as pw:
                browser=pw.chromium.launch()
                ctx=browser.new_context(viewport={"width":1440,"height":900},reduced_motion="reduce",record_video_dir=tmp,
                    record_video_size={"width":1440,"height":900})
                page=ctx.new_page()
                page.goto(url)
                page.locator("#connection").filter(has_text="Offline demo").wait_for()
                page.add_style_tag(content="main{padding-bottom:85px}html{scroll-padding-bottom:85px}#status{bottom:80px!important}")
                page.evaluate("""() => {const c=document.createElement('div'); c.id='walkthrough-caption';
                    c.style.cssText='position:fixed;z-index:50;bottom:0;left:0;right:0;background:#142e29;color:white;padding:15px 70px;font:21px/1.5 system-ui;border-top:3px solid #bddba4;pointer-events:none';
                    document.body.append(c)}""")
                def caption(message,ms=3500):
                    page.locator("#walkthrough-caption").evaluate("(e,t)=>e.textContent=t",message)
                    page.wait_for_timeout(ms)
                caption("ATLAS  /  A support question, an inbox decision and an approved scope share one knowledge service.",4500)
                page.locator("#ask button.primary").click()
                page.locator("#answer .source").first.wait_for()
                caption("The logo answer cites the official Brand Images article. The evidence can be opened and checked.",4500)
                page.locator("#unknown").click()
                page.locator("#ask button.primary").click()
                page.get_by_text("Question escalated",exact=True).wait_for()
                caption("Failure case  /  The sources do not cover gold-bullion payments. ATLAS creates an expert review record.",4500)
                page.click('[data-page="mail"]')
                page.select_option("#example","0")
                page.click("#draft button")
                page.locator("#reply").wait_for()
                caption("Inbox  /  The customer asks to change their logo. The draft uses the same Knowledge API.",4500)
                page.fill("#reply","Open General Settings, choose Brand Images, and upload the new Website Logo under Logos.")
                page.fill("#reason","Use a shorter reply for this category.")
                page.click("#decision button")
                page.locator("#draftout .tag").filter(has_text="edited").wait_for()
                caption("The reviewer edits the reply. The local outbox records one copy and the category streak resets.",4500)
                page.click('[data-page="scope"]')
                page.click("#analyze button")
                page.locator("#approve").wait_for()
                caption("Scope  /  Cedar Guild requests search, filters and a mobile layout. Undocumented work receives discovery hours.",5000)
                page.locator("#scopeout details").first.locator("summary").click()
                caption("Every requirement retains its original passage and an acceptance test.",3500)
                page.fill("#approver","Demo reviewer")
                page.click("#approve button")
                page.get_by_text("Open approved proposal",exact=False).wait_for()
                caption("Approval freezes version 1 and enables export of that exact proposal.",3500)
                page.select_option("#meeting","meeting-a-followup")
                page.click("#analyze button")
                page.get_by_text("Changes from approved v1",exact=True).wait_for()
                page.locator("#scopeout").scroll_into_view_if_needed()
                caption("Follow-up  /  Brand is added to the filters, mobile work is removed and analytics needs separate approval.",5500)
                caption("The new four-week target remains a client request. Version 2 is a draft until a reviewer approves it.",4500)
                video=page.video
                ctx.close()
                source=video.path()
                browser.close()
            subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),"-y","-loglevel","error","-i",str(source),"-c:v","libx264",
                            "-crf","23","-preset","fast","-pix_fmt","yuv420p","-movflags","+faststart",str(dest)],check=True)
            print(f"Recorded {dest.name} ({dest.stat().st_size:,} bytes)")
        finally:
            server.terminate()
            server.wait(timeout=12)
if __name__=="__main__":
    record()
