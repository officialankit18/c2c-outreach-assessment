"""C2C outreach assessment. Run python main.py demo to see a complete local run."""
import argparse
import json
import os
from pathlib import Path
import sys
from http.server import ThreadingHTTPServer

from assessment import review, utcnow
from outreach import build_message, due, file_key, gmail, ledger, load_json, send_once, sync_replies
from report import export
from service import ReviewAPI, validate
from sources import api_source, browser_source

ROOT = Path(__file__).resolve().parent
DATA = ROOT/"runs"
LIVE = DATA/"live"


def deliver(args,db):
    profile_path = args.profile.resolve()
    profile = load_json(profile_path)
    template = load_json(args.template)
    resume = (profile_path.parent/profile["resume"]).resolve()
    if ROOT/"examples" in resume.parents or profile["candidate"]=="Jordan Reed" and profile.get("sender_name")=="Alex at the demo desk":
        raise ValueError("Use a real client profile and authorized resume for live delivery.")
    sender = os.environ["GMAIL_EMAIL"]
    candidate = profile["candidate"]
    follow = args.command=="followup"
    if follow:
        sync_replies(db)
        queue = [(json.loads(h["row_json"]),h) for h in due(db,candidate,args.days)]
    else:
        current = review(load_json(LIVE/"posts.json"))
        queue = [(r,None) for r in current if r["eligible"] and not db.execute(
            "SELECT 1 FROM history WHERE candidate=? AND email=? AND step=0",(candidate,r["email"])).fetchone()]
    used = db.execute("SELECT count(*) FROM history WHERE substr(at,1,10)=?",(utcnow().date().isoformat(),)).fetchone()[0]
    drafts = []
    draft_dir = LIVE/"drafts"/file_key(candidate)
    draft_dir.mkdir(parents=True,exist_ok=True)
    for row,original in queue[:max(0,args.limit-used)]:
        attachment = resume
        if profile.get("resume_docx"):
            from tailor import tailored_pdf
            attachment = tailored_pdf(profile_path.parent/profile["resume_docx"],
                draft_dir/(file_key(row["email"])+"-resume.pdf"),row["text"],profile.get("use_ai",False))
        msg,recipients = build_message(row,profile,template,sender,original,attachment)
        path = draft_dir/(file_key(row["email"])+("-followup" if follow else "")+".eml")
        path.write_bytes(msg.as_bytes())
        print(msg["Subject"], "->", ", ".join(recipients))
        print(msg.get_body(preferencelist=("plain",)).get_content().strip())
        print("Attachment:",attachment.name,"| Draft:",path)
        drafts.append((msg,recipients,row))
    if not drafts:
        print("No eligible contacts within the remaining daily limit.")
        return
    if args.dispatch and input(f"Send {len(drafts)} displayed messages via Gmail? Type SEND: ").strip()=="SEND":
        with gmail() as smtp:
            for msg,recipients,row in drafts:
                print(row["email"],send_once(db,smtp,msg,recipients,row,candidate,int(follow),args.limit))
    else:
        print("Drafts saved for review.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command",required=True)
    commands.add_parser("demo",help="exercise the JSON API and local SMTP capture")
    commands.add_parser("login",help="sign in once in the dedicated LinkedIn browser")
    collect = commands.add_parser("collect",help="find and review posts")
    collect.add_argument("--source",choices=["browser","linkedin-api","json"],required=True)
    collect.add_argument("--file",type=Path,help="JSON array or object with posts")
    server = commands.add_parser("serve",help="serve the loopback review API")
    server.add_argument("--port",type=int,default=8764)
    commands.add_parser("sync",help="read Gmail reply headers for sent messages")
    commands.add_parser("report",help="refresh the live report and CSV files")
    for name in ["outreach","followup"]:
        op = commands.add_parser(name,help="prepare messages from the supplied team template")
        op.add_argument("--profile",required=True,type=Path)
        op.add_argument("--template",required=True,type=Path)
        op.add_argument("--limit",type=int,default=20,help="daily UTC cap across live candidates")
        op.add_argument("--dispatch",action="store_true")
        if name=="followup":
            op.add_argument("--days",type=int,default=7)
    batch = commands.add_parser("batch",help="prepare outreach for multiple candidates from one collection")
    batch.add_argument("--profiles",type=Path,nargs="+",required=True)
    batch.add_argument("--template",type=Path,required=True)
    batch.add_argument("--limit",type=int,default=20)
    batch.add_argument("--dispatch",action="store_true")
    args=parser.parse_args()
    if args.command=="demo":
        from demo import run
        run(DATA)
    elif args.command=="serve":
        with ThreadingHTTPServer(("127.0.0.1",args.port),ReviewAPI) as server:
            print(f"Review API at http://127.0.0.1:{server.server_port}",flush=True)
            server.serve_forever()
    elif args.command=="login":
        browser_source(DATA/"linkedin-profile",login_only=True)
        print("LinkedIn session ready.")
    else:
        LIVE.mkdir(parents=True,exist_ok=True)
        with ledger(LIVE/"history.sqlite") as db:
            if args.command=="collect":
                if args.source=="json":
                    if not args.file:
                        parser.error("--source json requires --file")
                    payload=load_json(args.file)
                    posts=payload.get("posts") if isinstance(payload,dict) else payload
                elif args.source=="linkedin-api":
                    posts=api_source()
                else:
                    posts=browser_source(DATA/"linkedin-profile")
                validate(posts)
                temp=LIVE/("posts-"+os.urandom(8).hex()+".tmp")
                temp.write_text(json.dumps(posts),encoding="utf-8")
                temp.replace(LIVE/"posts.json")
            elif args.command=="sync":
                print("New matched replies:",sync_replies(db))
            elif args.command in ("outreach","followup","batch"):
                if args.limit<1 or getattr(args,"days",1)<1:
                    parser.error("Use positive values for limits and follow-up days.")
                for profile in (args.profiles if args.command=="batch" else [args.profile]):
                    args.profile = profile
                    deliver(args,db)
            path=LIVE/"posts.json"
            rows=review(load_json(path)) if path.exists() else []
            export(LIVE,rows,list(db.execute("SELECT * FROM history")),"Collected posts")
            print(f'{len(rows)} posts reviewed | {sum(r["eligible"] for r in rows)} eligible | {LIVE/"report.html"}')


if __name__=="__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Interrupted.",file=sys.stderr)
        sys.exit(130)
    except Exception as exc:
        print(f"{type(exc).__name__}: {exc}",file=sys.stderr)
        sys.exit(1)
