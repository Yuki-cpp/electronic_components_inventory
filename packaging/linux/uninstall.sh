#!/bin/sh
# Remove the program. The inventory itself is kept.
set -eu

share="${XDG_DATA_HOME:-$HOME/.local/share}"

rm -f "$HOME/.local/bin/component-inventory" \
    "$share/applications/component-inventory.desktop" \
    "$share/icons/hicolor/scalable/apps/component-inventory.svg"

echo "Removed. Your inventory is still in $share/component-inventory"
