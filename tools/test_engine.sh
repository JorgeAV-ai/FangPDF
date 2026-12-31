#!/bin/sh
# Runs the engine's tests with the Blood that build_engine.sh downloads. Arguments go to `blood test`.
set -eu

root=$(cd "$(dirname "$0")/.." && pwd)
. "$root/tools/blood.sh"
"$toolchain/blood" pkg fetch
"$toolchain/blood" test "$@"
