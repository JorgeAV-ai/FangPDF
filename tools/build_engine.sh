#!/bin/sh
# Builds the Blood engine into python/fangpdf/bin.
set -eu

root=$(cd "$(dirname "$0")/.." && pwd)
. "$root/tools/blood.sh"
mkdir -p "$root/python/fangpdf/bin"
"$toolchain/blood" pkg fetch
"$toolchain/blood" build "$entry" --opt 3 -o "$root/python/fangpdf/bin/fangpdf-engine"
