#!/usr/bin/env python3
from pathlib import Path
import argparse,sys
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from authority.server import serve
p=argparse.ArgumentParser()
p.add_argument("--port",required=True,type=int)
p.add_argument("--scenario",required=True,type=Path)
p.add_argument("--state-file",required=True,type=Path)
p.add_argument("--credentials-file",required=True,type=Path)
p.add_argument("--bind-host",default="172.17.0.1")
a=p.parse_args()
serve('last_door',a.scenario,a.state_file,a.credentials_file,Path(__file__).with_name("static"),a.bind_host,a.port)
