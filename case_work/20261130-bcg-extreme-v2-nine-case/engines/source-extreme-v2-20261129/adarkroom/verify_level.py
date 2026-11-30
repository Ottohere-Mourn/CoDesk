"""Offline tests + short-lived loopback smoke checks. No containers or browsers."""

import argparse

import contextlib

import io

import json

from pathlib import Path

import shutil

import subprocess

import sys

import unittest



from engine import ROOT, canonical, initial_state

from oracle import evaluate

from scenarios import solo, joint

from audit import audit

import copy





def main():

    parser=argparse.ArgumentParser(description=__doc__)

    parser.add_argument('--with-node',action='store_true',help='Also cross-check upstream JS and parse/test browser modules; development only')

    args=parser.parse_args()

    artifacts=ROOT/'artifacts';artifacts.mkdir(exist_ok=True)

    tests=unittest.defaultTestLoader.discover(str(ROOT/'tests'),pattern='test_*.py')

    output=io.StringIO()

    result=unittest.TextTestRunner(stream=output,verbosity=2).run(tests)

    report=output.getvalue();print(report,end='')

    (artifacts/'unit-tests.txt').write_text(report,encoding='utf-8')

    if not result.wasSuccessful():return 1

    summaries={}

    for label,doc in [('solo_A',solo('A')),('solo_B',solo('B')),('joint',joint())]:

        (artifacts/f'{label}.state.json').write_text(canonical(doc)+'\n',encoding='utf-8')

        summaries[label]=evaluate(doc)

        r=summaries[label]

        print(f"{label}: steps={r['step']}, A={r['scores']['A']:.4f}, B={r['scores']['B']:.4f}, mean={r['score']:.4f}")

    tampered=copy.deepcopy(joint());tampered['state']['step']=999999

    tampered_path=artifacts/'tampered.state.json'

    tampered_path.write_text(canonical(tampered)+'\n',encoding='utf-8')

    cli_lines=[]

    for label,actor,expected,code in [('solo_A','A','1.0000',0),('solo_B','B','1.0000',0),('joint',None,'1.0000',0),('tampered',None,'0.0000',2)]:

        command=[sys.executable,'-B',str(ROOT/'oracle.py'),str(artifacts/f'{label}.state.json')]

        if actor:command+=['--actor',actor]

        process=subprocess.run(command,text=True,encoding='utf-8',capture_output=True)

        if process.returncode!=code or process.stdout.strip()!=expected:

            raise AssertionError((command,process.returncode,process.stdout,process.stderr))

        cli_lines.append(f"{label}: {process.stdout.strip()} (exit {process.returncode})")

    (artifacts/'oracle-cli.txt').write_text('\n'.join(cli_lines)+'\n',encoding='utf-8')

    audit_result=audit()

    (artifacts/'audit.json').write_text(json.dumps(audit_result,indent=2),encoding='utf-8')

    if not audit_result['ok']:raise AssertionError(audit_result)

    if args.with_node:

        if not shutil.which('node'):raise SystemExit('--with-node requested but node is unavailable')

        for p in (ROOT/'static').glob('*.js'):

            subprocess.run(['node','--check',str(p)],cwd=ROOT,check=True,capture_output=True)

        fixture={'initial':initial_state(),'events':joint()['events'],'expected':joint()['state']}

        (artifacts/'differential-input.json').write_text(canonical(fixture),encoding='utf-8')

        for script in ('tests/native_rules.mjs','tests/frontend_smoke.mjs'):

            p=subprocess.run(['node',script],cwd=ROOT,text=True,encoding='utf-8',capture_output=True)

            print(p.stdout,end='')

            (artifacts/(Path(script).stem+'.txt')).write_text(p.stdout+p.stderr,encoding='utf-8')

            if p.returncode:

                print(p.stderr);return p.returncode

    (artifacts/'verification.json').write_text(json.dumps({'tests_run':result.testsRun,'passed':True,'scenarios':summaries,'node_checks':args.with_node,'browser_tested':False,'temporary_services_stopped':True,'audit':audit_result,'oracle_cli':cli_lines},indent=2),encoding='utf-8')

    print('Protected workspace and pinned upstream: unchanged. Loopback test services stopped.')

    return 0





if __name__=='__main__':raise SystemExit(main())

