#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="/opt/homebrew/opt/rustup/bin:$HOME/.cargo/bin:$PATH"
export CARGO_NET_OFFLINE=true CARGO_TARGET_DIR="$PWD/src/economics/target"
python3 bench/economics/checks.py
cargo test --release --locked --quiet --manifest-path src/economics/Cargo.toml
cargo clippy --locked --manifest-path src/economics/Cargo.toml --all-targets -- -D warnings
if [[ -s src/economics/target/veto ]]; then printf 'Selection veto: %s\n' "$(<src/economics/target/veto)" >&2; exit 1; fi
