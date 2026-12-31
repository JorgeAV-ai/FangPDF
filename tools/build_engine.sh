#!/bin/sh
# Builds the Blood engine into python/fangpdf/bin. Blood changes without backward
# compatibility, so its version is pinned and kept in engine/.toolchain.
set -eu

version=0.0.21
case "$(uname -sm)" in
"Darwin arm64")
    platform=macos-arm64
    entry=render.main
    sha256=6e9ab48ee402bbec2d22ac5fcf414ab01d2fe5faec5a52c6204df1d299245f5a
    ;;
"Linux aarch64")
    platform=linux-arm64
    entry=portable.main
    sha256=6b64e1616218c160e4d42788cf559bff881f454b457e60e7df96f60ffa298870
    ;;
"Linux x86_64")
    platform=linux-x86_64
    entry=portable.main
    sha256=d04da5052614a835d88a8b8f8e6a49d1a0351bdb8d20b0428f71d397247ab53c
    ;;
*)
    echo "Blood does not support this system: $(uname -sm)" >&2
    exit 1
    ;;
esac

root=$(cd "$(dirname "$0")/.." && pwd)
toolchain="$root/engine/.toolchain/$version-$platform"

if [ ! -x "$toolchain/blood" ]; then
    archive="blood-$version-$platform.tar.gz"
    mkdir -p "$toolchain"
    cd "$toolchain"
    curl -fsSLO "https://github.com/anomalyco/blood/releases/download/v$version/$archive"
    if command -v sha256sum >/dev/null; then check=sha256sum; else check="shasum -a 256"; fi
    echo "$sha256  $archive" | $check -c -
    tar -xzf "$archive"
    rm "$archive"
fi

mkdir -p "$toolchain/home" "$root/python/fangpdf/bin"
cd "$root/engine"
export HOME="$toolchain/home" BLOOD_TOOLCHAIN=local
"$toolchain/blood" pkg fetch
"$toolchain/blood" build "$entry" --opt 3 -o "$root/python/fangpdf/bin/fangpdf-engine"
