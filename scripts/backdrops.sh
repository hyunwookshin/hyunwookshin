#!/bin/bash
# Renders the hero backdrops: PER_SEASON BeautifulHash landscapes for each
# season (Alpine, Temperate and Tundra only, no Desert), rasterized to WebP.
#
#   scripts/backdrops.sh [path/to/beautifulhash]
#
# Needs the beautifulhash native renderer (make -C <beautifulhash> build/render),
# Google Chrome for rasterizing the SVG, and cwebp.
#
# Writes public/backdrops/<season>/NN.webp and src/backdrops.json, which lists
# each image's hash so the hero can link back to it on beautifulhash.com.
set -euo pipefail

BH=${1:-$HOME/wses/beautifulhash}
PER_SEASON=${PER_SEASON:-30}
CHROME=${CHROME:-"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"}
ROOT=$(git rev-parse --show-toplevel)
FRONTEND=$ROOT/src/frontend/bootstrapvue
OUT=$FRONTEND/public/backdrops
SEASONS=(winter spring summer fall)

make -C "$BH" build/render >/dev/null
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

rm -rf "$OUT"
mkdir -p "${SEASONS[@]/#/$OUT/}"
declare -a count=(0 0 0 0) hashes=("" "" "" "")

# Candidate hashes are SHA-256 of "hyunwookshin.com/N", so the set is
# reproducible. The Global namespace is the first byte, most significant bit
# first: daylight (2 bits), theme (2 bits: alpine, temperate, tundra, desert),
# season (2 bits: winter, spring, summer, fall).
n=0
while :; do
    done=1
    for c in "${count[@]}"; do (( c < PER_SEASON )) && done=0; done
    (( done )) && break

    hex=$(printf 'hyunwookshin.com/%d' "$n" | shasum -a 256 | cut -c1-64)
    n=$((n + 1))
    byte=$((16#${hex:0:2}))
    theme=$(( (byte >> 4) & 3 ))
    season=$(( (byte >> 2) & 3 ))
    (( theme == 3 )) && continue
    (( count[season] >= PER_SEASON )) && continue

    name=${SEASONS[season]}
    idx=$(printf '%02d' "${count[season]}")
    "$BH/build/render" "$hex" > "$TMP/scene.svg"
    "$CHROME" --headless --disable-gpu --hide-scrollbars --no-first-run \
        --user-data-dir="$TMP/chrome" --window-size=1024,768 \
        --force-device-scale-factor=1.5 --virtual-time-budget=3000 \
        --screenshot="$TMP/scene.png" "file://$TMP/scene.svg" >/dev/null 2>&1
    cwebp -quiet -q 72 "$TMP/scene.png" -o "$OUT/$name/$idx.webp"

    hashes[season]+="${hashes[season]:+, }\"$hex\""
    count[season]=$((count[season] + 1))
    echo "$name/$idx.webp  $hex"
done

{
    echo "{"
    for i in 0 1 2 3; do
        sep=$([ $i -lt 3 ] && echo "," || true)
        echo "  \"${SEASONS[i]}\": [${hashes[i]}]$sep"
    done
    echo "}"
} > "$FRONTEND/src/backdrops.json"
