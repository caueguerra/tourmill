#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="/opt/homebrew/opt/rustup/bin:$HOME/.cargo/bin:$PATH"
mkdir -p target/dispatch
cargo build --release --locked --quiet
python3 -u bench/dynamic/run.py
