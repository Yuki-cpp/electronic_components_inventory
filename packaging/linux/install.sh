#!/bin/sh
# Install Component Inventory for the current user. No administrator rights are needed.
set -eu

here=$(cd "$(dirname "$0")" && pwd)
bin="$HOME/.local/bin"
share="${XDG_DATA_HOME:-$HOME/.local/share}"

mkdir -p "$bin" "$share/applications" "$share/icons/hicolor/scalable/apps"
install -m 755 "$here/component-inventory" "$bin/component-inventory"
install -m 644 "$here/component-inventory.svg" "$share/icons/hicolor/scalable/apps/component-inventory.svg"
sed "s|@PROGRAM@|$bin/component-inventory|" "$here/component-inventory.desktop" \
    > "$share/applications/component-inventory.desktop"

echo "Installed. Open Component Inventory from your applications menu, or run:"
echo "  $bin/component-inventory"
