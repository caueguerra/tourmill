#!/bin/sh
set -eu
root=$(cd "$(dirname "$0")/.." && pwd)
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 NUMEXPR_NUM_THREADS=1
export MPLCONFIGDIR="$root/target/mpl"
exec "$root/target/pyvrp/bin/python" "$root/bench/external.py" "$@"
