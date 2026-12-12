#!/bin/bash
set -euo pipefail
python3 -c 'import json,sys,subprocess as sp
from pathlib import Path
p=json.load(sys.stdin)
if p["session"]["goal"]=="tourmill-economic-wave6b" and p["run_entry"]["run"]==350:
    with Path("src/economics/target/final.log").open("x") as log:
        sp.Popen([sys.executable,"-u","bench/economics/final.py"],stdin=sp.DEVNULL,stdout=log,stderr=sp.STDOUT,start_new_session=True)'
