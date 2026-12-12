#!/usr/bin/env bash
# From any directory. A new environment and wheel directory for every run.
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
export CARGO_TARGET_DIR="$root/sdk/target"
mkdir -p "$CARGO_TARGET_DIR"
run=$(mktemp -d "$CARGO_TARGET_DIR/install.XXXXXX")
python=${PYTHON:-python3}
"$python" -m venv "$run/build"
"$python" -m venv "$run/clean"
export PYO3_PYTHON="$run/build/bin/python"
"$PYO3_PYTHON" -m pip install --disable-pip-version-check 'maturin==1.9.6'
"$run/build/bin/maturin" build --release --locked --manifest-path "$root/bindings/python/Cargo.toml" -i "$PYO3_PYTHON" -o "$run/wheels"
py="$run/clean/bin/python"
outside=$(mktemp -d /tmp/tourmill-smoke.XXXXXX)
trap 'rmdir "$outside"' EXIT
cd "$outside"
"$py" -I -c 'import importlib.util; assert importlib.util.find_spec("tourmill") is None'
"$py" -I -m pip install --no-index --no-deps "$run"/wheels/*.whl
"$py" -I - <<'PY'
import sys
from pathlib import Path
import tourmill as tm
path = Path(tm.__file__).resolve()
assert path.is_relative_to(Path(sys.prefix)) and (path.parent / 'py.typed').exists()
assert (path.parent / '_native.pyi').exists()
assert tm.solve(tm.Capacity((0,0), 1, [tm.Customer(73, (3,4), 1)]), moves=5).distance == 10
print('Installed:', path)
PY
"$py" -IB -m unittest discover -s "$root/bindings/python/tests" -v
for example in "$root"/bindings/python/examples/*.py; do "$py" -I "$example"; done
printf 'Installed Python: %s\nWheel: %s\n' "$py" "$run"/wheels/*.whl
