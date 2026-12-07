#!/bin/sh
# Render the firmware's screens without a board and check the partial OLED updates.
#   ./build.sh                  English texts
#   ./build.sh -DUI_LANG_UK     Ukrainian texts
# Needs a C/C++ compiler, python3 and the U8g2 sources (run `pio run` in esp_display once).
# Output: preview/screens.png
set -e
cd "$(dirname "$0")"
CLIB=$(ls -d ../.pio/libdeps/*/U8g2/src/clib 2>/dev/null | head -1)
[ -n "$CLIB" ] || { echo "U8g2 not found: run 'pio run' in esp_display first"; exit 1; }
mkdir -p build
for c in "$CLIB"/u8g2_*.c "$CLIB"/u8x8_*.c "$CLIB"/u8log*.c; do
  o=build/$(basename "$c" .c).o
  [ -f "$o" ] || cc -O1 -c -I"$CLIB" "$c" -o "$o"
done
c++ -std=c++17 -O1 "$@" -I shim -I "$CLIB" preview.cpp build/*.o -o build/preview
cd build
rm -f s*.pbm
./preview
python3 ../tile.py ../screens.png s*.pbm
echo "wrote preview/screens.png"
