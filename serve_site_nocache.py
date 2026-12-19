#!/usr/bin/env python3
"""No-cache static server for the photo site (demo/verification).
Cache-Control: no-cache + allow_reuse_address to avoid TIME_WAIT port locks.
Usage: python3 serve_site_nocache.py [port]
"""
import sys, os
from http.server import HTTPServer, SimpleHTTPRequestHandler

os.chdir("/home/dave/photo_tagging/_site")

class H(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
        self.send_header("Pragma", "no-cache")
        self.send_header("Expires", "0")
        super().end_headers()

if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8899
    HTTPServer.allow_reuse_address = True
    print(f"serving {os.getcwd()} on :{port}")
    HTTPServer(("0.0.0.0", port), H).serve_forever()