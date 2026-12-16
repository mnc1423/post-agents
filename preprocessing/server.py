"""Internal, stateless token optimizer HTTP service."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from preprocessing.context_optimizer import optimize, settings


class Handler(BaseHTTPRequestHandler):
    def respond(self, result, status=200):
        body = json.dumps(result, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path != "/health":
            return self.send_error(404)
        self.respond({"ok": True})

    def do_POST(self):
        if self.path != "/optimize":
            return self.send_error(404)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 4_000_000:
                return self.send_error(413)
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError("Expected a JSON object")
            prompt = data.pop("prompt")
            context = data.pop("context", "")
            system = data.pop("system", "")
            history = data.pop("history", None)
            # Validate incoming options independently of the dashboard.
            config = settings(data)
            config.pop("enabled")
            result = optimize(prompt, context, system=system, history=history, **config)
        except (ValueError, TypeError, KeyError) as error:
            return self.respond({"error": str(error)}, 400)
        self.respond(result)


if __name__ == "__main__":
    with ThreadingHTTPServer(("0.0.0.0", 8767), Handler) as server:
        server.serve_forever()
