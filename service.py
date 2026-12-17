"""Local JSON interface for an authorized provider or a review client."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from assessment import review


def validate(posts):
    if not isinstance(posts,list) or len(posts)>1000:
        raise ValueError("posts must be an array with at most 1000 entries")
    for post in posts:
        if not isinstance(post,dict) or not all(isinstance(post.get(k),str) for k in ("id","text","published_at")):
            raise ValueError("Each post needs string fields id, text and published_at")
        if any(not isinstance(post.get(k,""),str) for k in ("title","author","location","country","url")):
            raise ValueError("Metadata fields must be strings")
    return posts


class ReviewAPI(BaseHTTPRequestHandler):
    def reply(self,status,body):
        data=json.dumps(body,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Content-Length",str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path=="/health":
            self.reply(200,{"status":"ok"})
        else:
            self.reply(404,{"error":"Unknown endpoint"})

    def do_POST(self):
        if self.path!="/v1/review":
            return self.reply(404,{"error":"Unknown endpoint"})
        try:
            size = int(self.headers.get("Content-Length","0"))
            if not 0<size<=2_000_000:
                return self.reply(413,{"error":"Send 1 to 2000000 bytes"})
            data=json.loads(self.rfile.read(size))
            if not isinstance(data,dict):
                raise ValueError("Expected a JSON object")
            rows=review(validate(data.get("posts")))
        except (ValueError,UnicodeError) as err:
            return self.reply(400,{"error":str(err)})
        self.reply(200,{"reviewed":len(rows),"eligible":sum(r["eligible"] for r in rows),"rows":rows})
