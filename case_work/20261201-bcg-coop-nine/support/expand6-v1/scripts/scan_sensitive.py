#!/usr/bin/env python3
"""Small fail-closed sensitive-text scan for this isolated batch."""
from __future__ import annotations
import json, re
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SKIP={"__pycache__",".git","node_modules","venv",".venv","payload"}
PATTERNS={
 "private_key":re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
 "bearer_literal":re.compile(r"(?i)\bBearer\s+(?!\{\{ACTOR_TOKEN\}\})[A-Za-z0-9._~+/=-]{24,}"),
 "github_token":re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})\b"),
 "cloud_token":re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
 "api_key_assignment":re.compile(r"(?i)(?:api[_-]?key|access[_-]?token|client[_-]?secret)\s*[:=]\s*['\"]?[A-Za-z0-9._~+/=-]{24,}"),
 "credential_url":re.compile(r"(?i)https?://[^\s/@:]+:[^\s/@]+@"),
}

def main():
    examined=0; findings=[]
    for path in ROOT.rglob("*"):
        if not path.is_file() or any(part in SKIP for part in path.parts): continue
        if path.stat().st_size > 12*1024*1024: continue
        try: text=path.read_text(encoding="utf-8")
        except (OSError,UnicodeDecodeError): continue
        examined+=1
        for name,pattern in PATTERNS.items():
            if pattern.search(text): findings.append({"path":path.relative_to(ROOT).as_posix(),"category":name})
    report={"schema":"bcg-new3-expand6-sensitive-scan/v1","files_scanned":examined,
            "finding_count":len(findings),"findings":findings,"values_printed":False}
    out=ROOT/"witnesses"/"sensitive-scan.json";out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,indent=2))
    return 1 if findings else 0
if __name__=="__main__": raise SystemExit(main())
