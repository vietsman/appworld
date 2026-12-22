#!/usr/bin/env python3
"""Local ClientAPI dev server for the replacement client work.

Serves the generated store (_site) and answers any missing /ClientAPI/ path
with a minimal XML page so the stock client can be observed step by step.
Logs every request (method, path, headers, body) to stdout.

Usage: python3 tools/devserver.py [--port 8080] [--root _site]
"""

import argparse
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = None
FALLBACK = b'<?xml version="1.0" encoding="UTF-8"?>\n<page/>\n'


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        sys.stdout.write("%s %s\n" % (self.address_string(), fmt % args))
        sys.stdout.flush()

    def _serve(self, method):
        path = self.path.split("?", 1)[0]
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        sys.stdout.write("REQ %s %s from %s\n" % (method, self.path, self.client_address[0]))
        for key, value in self.headers.items():
            sys.stdout.write("  %s: %s\n" % (key, value))
        if body:
            sys.stdout.write("  BODY %r\n" % body[:400])
        sys.stdout.flush()

        local = os.path.join(ROOT, path.lstrip("/"))
        if path.endswith("/") and os.path.isdir(local):
            index = os.path.join(local, "index.xml")
            if os.path.isfile(index):
                local = index
        for marker in ("/images/", "/packages/"):
            if not os.path.isfile(local) and marker in path:
                local = os.path.join(ROOT, path.split(marker, 1)[1].join([marker.strip("/") + "/", ""]))
                local = os.path.join(ROOT, marker.strip("/"), path.split(marker, 1)[1])
        if os.path.isfile(local):
            with open(local, "rb") as fh:
                data = fh.read()
            ctype = ("application/xml" if local.endswith(".xml")
                     else "application/json" if local.endswith(".json")
                     else "image/png" if local.endswith(".png")
                     else "application/octet-stream")
            self.send_response(200)
        elif path.startswith("/ClientAPI/"):
            data = FALLBACK
            ctype = "application/xml"
            self.send_response(200)
        else:
            data = b"not found\n"
            ctype = "text/plain"
            self.send_response(404)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._serve("GET")

    def do_POST(self):
        self._serve("POST")


def main():
    global ROOT
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--root", default=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "_site"))
    args = parser.parse_args()
    ROOT = os.path.abspath(args.root)
    print("serving %s on 0.0.0.0:%d" % (ROOT, args.port))
    ThreadingHTTPServer(("0.0.0.0", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
