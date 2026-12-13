#!/bin/sh
# Renders every PNG / ICO icon from the SVG sources in public/img/icons.
# Needs ImageMagick 7 (magick). Run from frontend/: sh scripts/make-icons.sh
set -e
cd "$(dirname "$0")/../public/img/icons"
png() { magick -background none -density 800 "$1" -resize "$3x$3" "PNG32:$2"; }

for s in 192 512; do
  png lufihome.svg "android-chrome-${s}x${s}.png" $s
  png lufihome-maskable.svg "android-chrome-maskable-${s}x${s}.png" $s
done
for s in 60 76 120 152 180; do
  png lufihome-square.svg "apple-touch-icon-${s}x${s}.png" $s
done
png lufihome-square.svg apple-touch-icon.png 180
png lufihome-square.svg msapplication-icon-144x144.png 144
png lufihome-square.svg mstile-150x150.png 150
png lufihome.svg favicon-16x16.png 16
png lufihome.svg favicon-32x32.png 32
png badge.svg badge-96x96.png 96
magick -background none -density 800 lufihome.svg -define icon:auto-resize=48,32,16 ../../favicon.ico
