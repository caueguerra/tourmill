#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="/opt/homebrew/opt/rustup/bin:$HOME/.cargo/bin:$PATH"
export CARGO_NET_OFFLINE=true CARGO_TARGET_DIR="$PWD/src/economics/target"
cargo build --locked --release --quiet --manifest-path src/economics/Cargo.toml
python3 -u bench/economics/panel.py
