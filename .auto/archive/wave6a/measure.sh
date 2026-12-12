#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="/opt/homebrew/opt/rustup/bin:$HOME/.cargo/bin:$PATH"
export CARGO_TARGET_DIR="$PWD/target/road/build"
mkdir -p target/{road,dispatch}
cargo build --release --locked --quiet --manifest-path src/road/Cargo.toml
python3 -u bench/road/measure.py
