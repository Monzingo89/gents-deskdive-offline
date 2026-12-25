"""Tiny, loopback-only Whisper adapter for DeskDive's documented WAV protocol.
Uses a verified, already-downloaded OpenAI Whisper checkpoint. No API keys.
No audio files or transcripts are written to disk by this bridge.
"""
import argparse
import hashlib
import io
import json
import wave
import subprocess
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import numpy as np
import whisper
import torch

SHA = "65147644a518d12f04e32d6f3b26facc3f8dd46e5390956a9424a650c0ce22b9"
MAX_BYTES = 10_000_000

def transcribe_payload(content_type, data, model):
    if not content_type.startswith("multipart/form-data"):
        raise ValueError("expected multipart/form-data")
    msg = BytesParser(policy=policy.default).parsebytes(
        ("Content-Type: " + content_type + "\r\nMIME-Version: 1.0\r\n\r\n").encode() + data
    )
    fields = {}
    for p in msg.iter_parts():
        key = p.get_param("name", header="content-disposition")
        if key not in {"file", "model", "language", "stream"} or key in fields:
            raise ValueError("unexpected or duplicate field")
        fields[key] = p.get_payload(decode=True)
    if fields.get("model") != b"whisper-1" or fields.get("language", b"en") != b"en":
        raise ValueError("model/language not supported")
    if fields.get("stream", b"false") != b"false":
        raise ValueError("streaming not supported")
    # Open WebUI records WebM/OGG/MP3/WAV according to browser. Decode
    # through local ffmpeg on bounded stdin; no URL protocols or file paths.
    raw = fields["file"]
    decoded=subprocess.run(["/opt/homebrew/bin/ffmpeg","-v","error","-nostdin","-protocol_whitelist","pipe","-i","pipe:0","-vn","-t","30","-ac","1","-ar","16000","-f","s16le","pipe:1"],input=raw,capture_output=True,timeout=20)
    if decoded.returncode or not 0<len(decoded.stdout)<=960000:raise ValueError("invalid or too long audio")
    audio=np.frombuffer(decoded.stdout,dtype="<i2").astype(np.float32)/32768
    return model.transcribe(audio, language="en", fp16=False, temperature=0, condition_on_previous_text=False)["text"].strip()

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("checkpoint", type=Path)
    args = parser.parse_args()
    if hashlib.file_digest(args.checkpoint.open("rb"), "sha256").hexdigest() != SHA:
        raise SystemExit("Whisper checkpoint hash mismatch")
    torch.set_num_threads(4)
    model = whisper.load_model(str(args.checkpoint.resolve()), device="cpu")

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(10)
        def log_message(self, *args): pass
        def reply(self, code, value):
            body = json.dumps(value).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        def do_GET(self):
            if self.path in {"/", "/v1", "/health", "/v1/models"}:
                return self.reply(200, {"status": "ready", "data": [{"id": "whisper-1", "object": "model"}]})
            self.reply(404, {"error": "not found"})
        def do_POST(self):
            if self.path != "/v1/audio/transcriptions":
                return self.reply(404, {"error": "not found"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= MAX_BYTES:
                    raise ValueError("request too large or empty")
                body = self.rfile.read(length)
                text = transcribe_payload(self.headers.get("Content-Type", ""), body, model)
                self.reply(200, {"text": text})
            except (KeyError, ValueError, EOFError, wave.Error, subprocess.TimeoutExpired):
                self.reply(400, {"error": "invalid or unsupported audio"})
            except Exception:
                self.reply(500, {"error": "local transcription failed"})
    HTTPServer(("127.0.0.1", 18796), Handler).serve_forever()

if __name__ == "__main__": main()
