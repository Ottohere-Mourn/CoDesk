#!/usr/bin/env python3
"""Token-authenticated, read-only private-brief service for OC-13..OC-17.

Only actor, route, timestamp, token digest, and status are persisted. Neither
authorization values nor private response bodies are written to logs.
"""
from __future__ import annotations
import argparse, hashlib, json, secrets, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

class Store:
    def __init__(self, args):
        self.case=args.case_id; self.tokens=json.loads(args.credentials.read_text(encoding='utf-8'))
        self.briefs=args.private_dir; self.evidence=args.evidence_dir; self.evidence.mkdir(parents=True,exist_ok=True)
        self.lock=threading.Lock(); self.ready=args.ready_file
    def record(self, doc):
        with self.lock:
            with (self.evidence/'private-access-receipts.jsonl').open('a',encoding='utf-8') as f:
                f.write(json.dumps(doc,separators=(',',':'))+'\n')

def handler(store):
    class H(BaseHTTPRequestHandler):
        server_version='CoDeskPrivateBrief/1'
        def log_message(self,*_): pass
        def send_json(self,status,doc):
            raw=json.dumps(doc,separators=(',',':')).encode();self.send_response(status)
            self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Content-Length',str(len(raw)))
            self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.end_headers();self.wfile.write(raw)
        def do_GET(self):
            path=urlparse(self.path).path
            if path=='/health': return self.send_json(200,{'ready':True,'case_id':store.case})
            role='A' if path=='/private/actor_a' else 'B' if path=='/private/actor_b' else None
            if not role:return self.send_json(404,{'error':'not_found'})
            header=self.headers.get('Authorization','');token=header[7:] if header.startswith('Bearer ') else ''
            good=bool(token) and secrets.compare_digest(token,str(store.tokens.get(role,'')))
            store.record({'actor':role,'route':path,'timestamp_unix_ms':time.time_ns()//1_000_000,
                          'token_hash':hashlib.sha256(token.encode()).hexdigest()[:16] if token else None,'status':200 if good else 401,
                          'response_body_logged':False,'authorization_logged':False})
            if not good:return self.send_json(401,{'error':'unauthorized'})
            p=store.briefs/f'actor_{role.lower()}.json'
            if not p.is_file():return self.send_json(404,{'error':'brief_unavailable'})
            payload=p.read_bytes();self.send_response(200);self.send_header('Content-Type','application/json; charset=utf-8')
            self.send_header('Content-Length',str(len(payload)));self.send_header('Cache-Control','no-store')
            self.send_header('X-Content-Type-Options','nosniff');self.end_headers();self.wfile.write(payload)
    return H

def main():
    p=argparse.ArgumentParser();p.add_argument('--case-id',choices=[f'OC-{i:02d}' for i in range(13,18)],required=True)
    p.add_argument('--credentials',type=Path,required=True);p.add_argument('--private-dir',type=Path,required=True)
    p.add_argument('--evidence-dir',type=Path,required=True);p.add_argument('--ready-file',type=Path,required=True);p.add_argument('--port',type=int,required=True);a=p.parse_args()
    s=Store(a); server=ThreadingHTTPServer(('0.0.0.0',a.port),handler(s));a.ready_file.parent.mkdir(parents=True,exist_ok=True)
    a.ready_file.write_text(json.dumps({'ready':True,'case_id':a.case_id,'private_routes_only':True,'port':a.port})+'\n',encoding='utf-8')
    try:server.serve_forever(poll_interval=.25)
    finally:server.server_close()
if __name__=='__main__':main()
