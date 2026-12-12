#!/bin/bash
set -euo pipefail
python3 -c 'import json,sys,subprocess as sp
from pathlib import Path
p=json.load(sys.stdin)
if p["session"]["goal"]=="tourmill-vrptw-wave4" and p["run_entry"]["run"]==200:
    with Path("target/tw/final.log").open("x") as log:
        sp.Popen([sys.executable,"-u","bench/tw_final.py"],stdin=sp.DEVNULL,stdout=log,stderr=sp.STDOUT,start_new_session=True)'
