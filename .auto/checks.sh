#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="/opt/homebrew/opt/rustup/bin:$HOME/.cargo/bin:$PATH"
export CARGO_NET_OFFLINE=true CARGO_TARGET_DIR="$PWD/src/service/target"
python3 bench/service/checks.py
cargo test --release --locked --quiet --manifest-path src/service/Cargo.toml
cargo clippy --locked --manifest-path src/service/Cargo.toml --all-targets -- -D warnings
python3 bench/service/measure.py check
