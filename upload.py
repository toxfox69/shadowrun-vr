#!/usr/bin/env python3
"""Temporary file upload server. Auto-kills after first upload."""
from http.server import HTTPServer, BaseHTTPRequestHandler
import os, signal

UPLOAD_DIR = '/root/shadowrun-vr/rom'

HTML = b'''<!DOCTYPE html><html><head><title>Upload ROM</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>body{background:#111;color:#0f0;font-family:monospace;text-align:center;padding:40px}
input{margin:20px;font-size:18px}button{background:#0f0;color:#000;border:none;padding:15px 40px;
font-size:20px;font-family:monospace;cursor:pointer;border-radius:4px}</style></head>
<body><h1>SHADOWRUN VR</h1><h2>Upload ROM</h2>
<form method="POST" enctype="multipart/form-data">
<input type="file" name="rom" accept=".zip,.bin,.gen,.smd"><br>
<button type="submit">UPLOAD</button></form></body></html>'''

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header('Content-Type','text/html')
        self.end_headers()
        self.wfile.write(HTML)

    def do_POST(self):
        content_type = self.headers.get('Content-Type','')
        boundary = content_type.split('boundary=')[1].encode()
        content_length = int(self.headers['Content-Length'])
        body = self.rfile.read(content_length)

        # Parse multipart
        parts = body.split(b'--' + boundary)
        for part in parts:
            if b'filename="' in part:
                fn_start = part.index(b'filename="') + 10
                fn_end = part.index(b'"', fn_start)
                filename = part[fn_start:fn_end].decode()
                file_data = part.split(b'\r\n\r\n', 1)[1].rsplit(b'\r\n', 1)[0]
                save_path = os.path.join(UPLOAD_DIR, filename)
                with open(save_path, 'wb') as f:
                    f.write(file_data)
                self.send_response(200)
                self.send_header('Content-Type','text/html')
                self.end_headers()
                msg = f'<html><body style="background:#111;color:#0f0;font-family:monospace;text-align:center;padding:40px"><h1>UPLOADED</h1><p>{filename} ({len(file_data)} bytes)</p><p>Shutting down upload server...</p></body></html>'
                self.wfile.write(msg.encode())
                print(f"\nReceived: {filename} ({len(file_data)} bytes) -> {save_path}")
                # Kill server after upload
                os.kill(os.getpid(), signal.SIGTERM)
                return

    def log_message(self, format, *args):
        pass

print("Upload server running at http://159.89.38.17:9876")
print("Open this URL on your phone and upload the ROM.")
print("Server will auto-shutdown after upload.\n")
HTTPServer(('0.0.0.0', 9876), Handler).serve_forever()
