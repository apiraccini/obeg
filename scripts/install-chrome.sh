#!/usr/bin/env bash
# Install the pinned Chrome for Testing headless shell, used to screenshot websites.
# Skips the download when that version is already installed.
# Usage: scripts/install-chrome.sh [install-dir]   (default: backend/.chrome)
set -euo pipefail

VERSION=158.0.8127.88
DIR="${1:-$(dirname "$0")/../backend/.chrome}"
TARGET="$DIR/$VERSION"
BINARY="$TARGET/chrome-headless-shell-linux64/chrome-headless-shell"

if [[ -x "$BINARY" ]]; then
  echo "Chrome headless shell $VERSION already installed: $BINARY"
  exit 0
fi

URL="https://storage.googleapis.com/chrome-for-testing-public/$VERSION/linux64/chrome-headless-shell-linux64.zip"
mkdir -p "$TARGET"
curl -fsSL "$URL" -o "$TARGET/chrome.zip"
unzip -q "$TARGET/chrome.zip" -d "$TARGET"
rm "$TARGET/chrome.zip"
echo "Installed Chrome headless shell $VERSION: $BINARY"
