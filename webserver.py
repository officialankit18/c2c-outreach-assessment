"""Run the web demo locally with python webserver.py."""
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from functools import partial
from pathlib import Path
from api.index import handler


class WebHandler(SimpleHTTPRequestHandler):
    respond = handler.respond

    def do_GET(self):
        if self.path.split("?")[0] == "/api/review":
            return handler.do_GET(self)
        return super().do_GET()

    def do_POST(self):
        if self.path == "/api/review":
            return handler.do_POST(self)
        self.send_error(404)


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "public"
    with ThreadingHTTPServer(("127.0.0.1", 8766), partial(WebHandler, directory=str(directory))) as server:
        print("Open http://127.0.0.1:8766", flush=True)
        server.serve_forever()
