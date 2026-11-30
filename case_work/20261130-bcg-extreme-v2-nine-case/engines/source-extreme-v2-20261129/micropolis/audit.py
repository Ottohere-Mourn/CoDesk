"""Offline SHA256/source/dependency audit. No network and no simulation services."""
import hashlib
import json
from pathlib import Path
import re

ROOT=Path(__file__).resolve().parent


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def audit():
    provenance=json.loads((ROOT/'UPSTREAM.json').read_text(encoding='utf-8'))
    expected=provenance['files']
    actual={p.relative_to(ROOT/'upstream').as_posix():sha(p) for p in (ROOT/'upstream').rglob('*') if p.is_file()}
    errors=[]
    if actual!=expected:errors.append('Pinned upstream tree differs from acquisition manifest')
    runtime=json.loads((ROOT/'RUNTIME_MANIFEST.json').read_text(encoding='utf-8'))
    for name,value in runtime.items():
        path=ROOT/name
        if not path.is_file() or sha(path)!=value:errors.append('Runtime hash mismatch: '+name)
    static_actual={p.relative_to(ROOT).as_posix() for p in (ROOT/'static').rglob('*') if p.is_file()}
    if static_actual!={p for p in runtime if p.startswith('static/')}:
        errors.append('Unexpected/missing served file')
    refs=[]
    for p in (ROOT/'static').rglob('*'):
        if p.suffix not in ('.html','.js','.css','.svg'):continue
        text=p.read_text(encoding='utf-8')
        for url in re.findall(r'https?://[^\s"\'<>]+',text):
            if url not in ('http://www.w3.org/2000/svg','http://www.w3.org/1999/xlink'):
                errors.append('Remote URL in '+p.name+': '+url)
        if re.search(r'\b(?:WebSocket|XMLHttpRequest|EventSource)\s*\(|sendBeacon\(|serviceWorker|localStorage',text):
            errors.append('Unapproved browser persistence/network primitive: '+p.name)
        dependencies=re.findall(r'(?:src|href)\s*=\s*["\']([^"\']+)',text)
        dependencies+=re.findall(r'\bfrom\s+["\']([^"\']+)',text)
        dependencies+=re.findall(r'url\(\s*["\']?([^\s)"\']+)',text)
        for target in dependencies:
            resolved=(ROOT/'static'/target.lstrip('/')) if target.startswith('/') else p.parent/target
            if not resolved.resolve().is_relative_to((ROOT/'static').resolve()) or not resolved.is_file():
                errors.append('Unresolved/nonlocal dependency: '+p.name+' -> '+target)
            refs.append([p.name,target])
        for url in re.findall(r'fetch\(\s*["\']([^"\']+)',text):
            if url not in ('/api/action','/api/state','/api/scenario','/catalog.json'):
                errors.append('Unapproved fetch: '+url)
    protected=json.loads((ROOT/'PROTECTED_BEFORE.json').read_text(encoding='utf-8'))
    for name,value in protected.items():
        path=ROOT.parents[3]/name
        if not path.is_file() or sha(path)!=value:errors.append('Protected workspace changed: '+name)
    return {'ok':not errors,'errors':errors,'upstream_files':len(actual),
            'upstream_commit':provenance['commit'],'runtime_files':len(runtime),
            'protected_files':len(protected),'static_dependencies':refs,
            'browser_network_capture':False}


if __name__=='__main__':
    result=audit();print(json.dumps(result,indent=2));raise SystemExit(0 if result['ok'] else 1)
