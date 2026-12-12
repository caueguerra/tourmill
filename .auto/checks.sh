#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="/opt/homebrew/opt/rustup/bin:$HOME/.cargo/bin:$PATH"
python3 bench/verify.py
python3 bench/tw_checks.py
cargo test --release --locked --quiet
cargo clippy --locked --all-targets -- -D warnings
if [[ -s target/tw/veto ]]; then
  printf 'Trial rejected: %s\n' "$(<target/tw/veto)" >&2
  exit 1
fi
