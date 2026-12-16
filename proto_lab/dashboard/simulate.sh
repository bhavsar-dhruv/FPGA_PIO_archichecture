#!/bin/bash
set -e
export PATH="$HOME/ttsetup/bin:$PATH"
tmp=$(mktemp -d)
trap 'rm -f "$tmp/commands" "$tmp/bench"; rmdir "$tmp"' EXIT
cat > "$tmp/commands"
iverilog -g2012 -s bench -o "$tmp/bench" bench.v ../../basys3_pio/rtl/*.v
cd "$tmp"
vvp ./bench
