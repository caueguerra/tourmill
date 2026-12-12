#!/bin/bash
set -euo pipefail
# Native event only. Never drive the research loop or issue another prompt.
python3 -c 'import json,sys,subprocess as sp
from pathlib import Path
p=json.load(sys.stdin)
if p["session"]["goal"]=="tourmill-cvrp-wave3-fast" and p["run_entry"]["run"]==150:
    with Path("target/fast/final.log").open("x") as log:
        sp.Popen([sys.executable,"-u","bench/final3.py"],stdin=sp.DEVNULL,stdout=log,stderr=sp.STDOUT,start_new_session=True)'
