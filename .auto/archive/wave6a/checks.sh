#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="/opt/homebrew/opt/rustup/bin:$HOME/.cargo/bin:$PATH"
# Root regression binaries are isolated in this worktree. No earlier holdout runs.
export CARGO_TARGET_DIR="$PWD/target"
cargo build --quiet --locked --release
python3 bench/tw_checks.py
python3 bench/dynamic/checks.py
python3 bench/road/checks.py
cargo test --release --locked --quiet
cargo clippy --locked --all-targets -- -D warnings
export CARGO_TARGET_DIR="$PWD/target/road/build"
cargo test --release --locked --quiet --manifest-path src/road/Cargo.toml
cargo clippy --locked --manifest-path src/road/Cargo.toml --all-targets -- -D warnings
if [[ -s target/road/veto ]]; then printf 'Selection veto: %s\n' "$(<target/road/veto)" >&2; exit 1; fi
