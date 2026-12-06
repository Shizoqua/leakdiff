"""A local stand-in for an embeddings server, for demos and tests only (not for real evaluations).

It speaks the two calls Scout makes: POST /v1/embeddings and GET /api/tags. Vectors are hashed
bags of words, so texts sharing words score high. Real runs use Ollama with a pinned model digest.

    python fake_embeddings.py --port 11435
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DIM = 256


def embed(text: str) -> list[float]:
    vec = [0.0] * DIM
    for word in re.findall(r"[a-z]+", text.lower()):
        vec[int(hashlib.sha256(word.encode()).hexdigest(), 16) % DIM] += 1.0
    return vec


class Handler(BaseHTTPRequestHandler):
    def _send(self, payload: dict) -> None:
        raw = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:  # noqa: N802
        if self.path != "/api/tags":
            self.send_error(404)
            return
        name = "nomic-embed-text:latest"
        self._send({"models": [{"name": name, "model": name, "digest": "fake-bag-of-words"}]})

    def do_POST(self) -> None:  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        inputs = body["input"] if isinstance(body["input"], list) else [body["input"]]
        self._send({"data": [{"index": i, "embedding": embed(t)} for i, t in enumerate(inputs)]})

    def log_message(self, *args) -> None:
        pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=11435)
    args = parser.parse_args()
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()
