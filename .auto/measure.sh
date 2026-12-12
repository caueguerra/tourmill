#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="/opt/homebrew/opt/rustup/bin:$HOME/.cargo/bin:$PATH"
export CARGO_NET_OFFLINE=true CARGO_TARGET_DIR="$PWD/src/service/target"
cargo build --locked --release --quiet --manifest-path src/service/Cargo.toml
python3 -u bench/service/measure.py
