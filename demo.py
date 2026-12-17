"""Exercise the real HTTP and SMTP protocols against two loopback servers."""
import asyncio
import json
import smtplib
from contextlib import contextmanager
from datetime import timedelta
from email import message_from_bytes, policy
from pathlib import Path
from threading import Thread
from urllib.request import Request, urlopen
from http.server import ThreadingHTTPServer
from aiosmtpd.smtp import SMTP

from assessment import utcnow
from outreach import build_message, file_key, ledger, load_json, send_once
from report import export
from service import ReviewAPI

ROOT = Path(__file__).resolve().parent


@contextmanager
def capture_smtp(folder):
    class Receiver:
        async def handle_DATA(self, server, session, envelope):
            msg = message_from_bytes(envelope.original_content,policy=policy.default)
            (folder/(file_key(str(msg["To"]))+".eml")).write_bytes(envelope.original_content)
            return "250 stored in local capture"
    loop = asyncio.new_event_loop()
    async def listen():
        return await loop.create_server(lambda: SMTP(Receiver(),loop=loop),"127.0.0.1",0)
    server = loop.run_until_complete(listen())
    thread = Thread(target=loop.run_forever,daemon=True)
    thread.start()
    try:
        yield server.sockets[0].getsockname()[1]
    finally:
        loop.call_soon_threadsafe(loop.stop)
        thread.join()
        server.close()
        loop.run_until_complete(server.wait_closed())
        loop.close()


def run(base):
    folder = base / utcnow().strftime("demo-%Y%m%d-%H%M%S-%f")
    folder.mkdir(parents=True)
    now = utcnow()
    posts = load_json(ROOT/"examples/posts.json")
    for post in posts:
        post["published_at"] = (now-timedelta(hours=post.pop("hours_ago"))).isoformat()
    data = json.dumps({"posts":posts}).encode()
    (folder/"request.json").write_bytes(data)
    with ThreadingHTTPServer(("127.0.0.1",0),ReviewAPI) as api:
        thread = Thread(target=api.serve_forever,daemon=True)
        thread.start()
        try:
            with urlopen(Request(f"http://127.0.0.1:{api.server_port}/v1/review",data,
                         {"Content-Type":"application/json"}),timeout=10) as response:
                result = json.load(response)
        finally:
            api.shutdown()
            thread.join()
    rows = result["rows"]
    print(f"POST /v1/review   200 OK   |   {len(rows)} sample posts")
    for row in rows:
        print(f'{row["id"]}  {row["reason"]:<28} {row["email"] or row["title"]}')
    profile = load_json(ROOT/"examples/profile.json")
    template = load_json(ROOT/"examples/template.json")
    outbox = folder/"mail"
    outbox.mkdir()
    with ledger(folder/"history.sqlite") as db, capture_smtp(outbox) as port, smtplib.SMTP("127.0.0.1",port,timeout=10) as smtp:
        for row in rows:
            if row["eligible"]:
                msg, recipients = build_message(row,profile,template,"desk@example.org",resume=ROOT/"examples"/profile["resume"])
                status = send_once(db,smtp,msg,recipients,row,profile["candidate"])
                print(f'SMTP capture   {row["email"]:<24} {status}')
                retry = send_once(db,smtp,msg,recipients,row,profile["candidate"])
                print(f'Repeat send    {row["email"]:<24} {retry}')
        export(folder,rows,list(db.execute("SELECT * FROM history")),"Sample posts")
    print("Report:", folder/"report.html")
    return folder
