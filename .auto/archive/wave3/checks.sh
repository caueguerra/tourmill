#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="/opt/homebrew/opt/rustup/bin:$HOME/.cargo/bin:$PATH"
python3 bench/verify.py
cargo test --release --locked --quiet
cargo clippy --locked --all-targets -- -D warnings
if [[ -s target/fast/veto ]]; then
  printf 'Selection veto: %s\n' "$(<target/fast/veto)" >&2
  exit 1
fi
