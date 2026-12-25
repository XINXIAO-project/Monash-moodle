#!/bin/bash
# Double-click me. The work is done by scripts/install.sh
cd "$(dirname "$0")" || exit 1
[ -f scripts/install.sh ] && exec bash scripts/install.sh uninstall
echo "Please unzip the whole folder first, then open this file again."
read -r _
