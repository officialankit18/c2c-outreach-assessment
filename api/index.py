"""Stateless review endpoint for the public assessment demo."""
import base64
import json
import sys
from datetime import timedelta
from http.server import BaseHTTPRequestHandler
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from assessment import review, utcnow
from outreach import build_message, load_json
from service import validate


def evaluate(posts):
    validate(posts)
    if len(posts) > 200:
        raise ValueError("The web demo supports up to 200 posts per review.")
    identifiers = [post["id"] for post in posts]
    if any(not identifier.strip() for identifier in identifiers) or len(set(identifiers)) != len(identifiers):
        raise ValueError("Each post needs a unique, nonempty id.")
    rows = review(posts)
    profile = load_json(ROOT / "examples/profile.json")
    template = load_json(ROOT / "examples/template.json")
    drafts = {}
    for row in rows:
        if row["eligible"]:
            message, _ = build_message(row, profile, template, "desk@example.org",
                                      resume=ROOT / "examples" / profile["resume"])
            drafts[row["id"]] = {
                "subject": str(message["Subject"]),
                "body": message.get_body(preferencelist=("plain",)).get_content(),
                "eml": base64.b64encode(message.as_bytes()).decode(),
            }
    return {"rows": rows, "drafts": drafts, "reviewed_at": utcnow().isoformat()}


class handler(BaseHTTPRequestHandler):
    def respond(self, status, payload):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        now = utcnow()
        posts = load_json(ROOT / "examples/posts.json")
        for post in posts:
            post["published_at"] = (now - timedelta(hours=post.pop("hours_ago"))).isoformat()
        self.respond(200, evaluate(posts))

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 2_000_000:
                return self.respond(413, {"error": "Choose a JSON file smaller than 2 MB."})
            payload = json.loads(self.rfile.read(length))
            posts = payload.get("posts") if isinstance(payload, dict) else payload
            result = evaluate(posts)
        except (ValueError, TypeError, UnicodeError) as error:
            return self.respond(400, {"error": str(error)})
        self.respond(200, result)
