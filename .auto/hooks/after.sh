#!/bin/bash
set -euo pipefail
python3 -c 'import json,sys,subprocess as sp
from pathlib import Path
p=json.load(sys.stdin)
if p["session"]["goal"]=="tourmill-dynamic-wave5" and p["run_entry"]["run"]==250:
    with Path("target/dispatch/final.log").open("x") as log:
        sp.Popen([sys.executable,"-u","bench/dynamic/final.py"],stdin=sp.DEVNULL,stdout=log,stderr=sp.STDOUT,start_new_session=True)'
