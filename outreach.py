"""Message preparation, durable send reservations and threaded reply matching."""
import hashlib
import imaplib
import json
import os
import re
import smtplib
import sqlite3
import ssl
from contextlib import contextmanager
from email import message_from_bytes, policy
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid, parseaddr
from pathlib import Path

from assessment import parse_time, utcnow, valid_mailbox


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def build_message(row, profile, template, sender, original=None, resume=None):
    msg = EmailMessage()
    name = row.get("author", "").strip()
    skills = [s for s in profile["skills"] if re.search(r"(?<!\w)" + re.escape(s) + r"(?!\w)", row["text"], re.I)]
    hook = ("The posting mentions " + ", ".join(skills[:3]) + ", which also appear in the candidate profile."
            if skills else "I’d be glad to hear more about the project and its requirements.")
    fields = dict(first_name=name.split()[0] if name else "there", location=row["location"],
                  title=row["title"], candidate=profile["candidate"], sender_name=profile["sender_name"],
                  hook=hook, post_url=row.get("url",""))
    if original:
        msg["Subject"] = "Re: " + original["subject"]
        msg["In-Reply-To"] = msg["References"] = original["message_id"]
        body = template["followup"].format(**fields)
    else:
        msg["Subject"] = template["subject"].format(**fields)
        body = template["body"].format(**fields)
    msg["To"], msg["From"] = row["email"], sender
    if profile.get("cc"):
        msg["Cc"] = ", ".join(profile["cc"])
    envelope = list(dict.fromkeys([row["email"], *profile.get("cc",[]), *profile.get("bcc",[])]))
    if not all(valid_mailbox(value) for value in [sender, *envelope]):
        raise ValueError("Invalid envelope address")
    msg["Message-ID"] = make_msgid(domain=sender.split("@")[-1])
    msg["Date"] = format_datetime(utcnow())
    msg.set_content(body)
    resume = Path(resume or profile["resume"])
    if resume.suffix.lower() != ".pdf" or not resume.read_bytes().startswith(b"%PDF-"):
        raise ValueError("The attachment must be a PDF resume.")
    msg.add_attachment(resume.read_bytes(), maintype="application", subtype="pdf", filename=resume.name)
    return msg, envelope


@contextmanager
def ledger(path):
    db = sqlite3.connect(path, timeout=15)
    db.row_factory = sqlite3.Row
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS history(
            candidate TEXT, email TEXT, step INTEGER, status TEXT, at TEXT, subject TEXT,
            message_id TEXT, replied INTEGER DEFAULT 0, row_json TEXT,
            PRIMARY KEY(candidate,email,step))""")
        yield db
    finally:
        db.close()


def send_once(db, smtp, msg, envelope, row, candidate, step=0, limit=20):
    key = (candidate, row["email"].lower(), step)
    now = utcnow().isoformat()
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM history WHERE candidate=? AND email=? AND step=?", key).fetchone():
            return "Duplicate skipped"
        if step and not db.execute("SELECT 1 FROM history WHERE candidate=? AND email=? AND step=0 AND status='sent' AND replied=0",key[:2]).fetchone():
            return "Reply or pending delivery"
        if db.execute("SELECT count(*) FROM history WHERE substr(at,1,10)=?", (now[:10],)).fetchone()[0] >= limit:
            return "Daily limit reached"
        db.execute("INSERT INTO history VALUES(?,?,?,?,?,?,?,0,?)",
                   (*key,"reserved",now,msg["Subject"],msg["Message-ID"],json.dumps(row)))
    # A lost SMTP acknowledgement is ambiguous. Keep the reservation until the operator reconciles it.
    try:
        refused = smtp.send_message(msg, to_addrs=envelope)
        status = "partial" if refused else "sent"
    except Exception:
        with db:
            db.execute("UPDATE history SET status='check delivery' WHERE candidate=? AND email=? AND step=?",key)
        raise
    with db:
        db.execute("UPDATE history SET status=? WHERE candidate=? AND email=? AND step=?", (status,*key))
    return status


def gmail():
    tls = ssl.create_default_context()
    try:
        server = smtplib.SMTP("smtp.gmail.com", 587, timeout=20)
    except (OSError, smtplib.SMTPConnectError):
        server = smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20, context=tls)
    else:
        try:
            server.starttls(context=tls)
        except Exception:
            server.close()
            raise
    try:
        server.login(os.environ["GMAIL_EMAIL"], os.environ["GMAIL_APP_PASSWORD"])
    except Exception:
        server.close()
        raise
    return server


def match_reply(db, raw):
    msg = message_from_bytes(raw, policy=policy.default)
    sender = parseaddr(msg.get("From",""))[1].lower()
    refs = re.findall(r"<[^<>\s]+>", str(msg.get("References","")) + " " + str(msg.get("In-Reply-To","")))
    total = 0
    with db:
        for ref in set(refs):
            for record in db.execute("SELECT candidate,email FROM history WHERE message_id=? AND email=?", (ref,sender)):
                total += db.execute("UPDATE history SET replied=1 WHERE candidate=? AND email=? AND replied=0 AND step=0", tuple(record)).rowcount
    return total


def sync_replies(db):
    first = db.execute("SELECT min(at) FROM history WHERE step=0 AND replied=0 AND status='sent'").fetchone()[0]
    if not first:
        return 0
    since = parse_time(first).strftime("%d-%b-%Y")
    count = 0
    with imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=30) as inbox:
        inbox.login(os.environ["GMAIL_EMAIL"],os.environ["GMAIL_APP_PASSWORD"])
        if inbox.select("INBOX", readonly=True)[0] != "OK":
            raise RuntimeError("Could not open INBOX")
        status, data = inbox.uid("search", None, "SINCE", since)
        if status != "OK":
            raise RuntimeError("IMAP search failed")
        ids = data[0].split()
        for start in range(0,len(ids),100):
            status, parts = inbox.uid("fetch", b",".join(ids[start:start+100]), "(BODY.PEEK[HEADER.FIELDS (FROM IN-REPLY-TO REFERENCES)])")
            if status != "OK":
                raise RuntimeError("IMAP fetch failed")
            for item in parts:
                if isinstance(item,tuple):
                    count += match_reply(db,item[1])
    return count


def due(db, candidate, days):
    return [r for r in db.execute("""SELECT * FROM history h WHERE candidate=? AND step=0 AND
        status='sent' AND replied=0 AND NOT EXISTS (SELECT 1 FROM history f WHERE f.candidate=h.candidate
        AND f.email=h.email AND f.step=1)""",(candidate,))
        if (utcnow()-parse_time(r["at"])).total_seconds() >= days*86400]


def file_key(email):
    return hashlib.sha256(email.lower().encode()).hexdigest()[:14]
