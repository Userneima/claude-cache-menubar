#!/usr/bin/env bash
# Build the menu bar app into ~/Applications and start it at login through a LaunchAgent.
# Menu language: English by default; run `CACHE_COUNTDOWN_LANG=zh ./install.sh` for Chinese.
# Uninstall: ./install.sh --uninstall
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ID="io.github.userneima.claude-cache-menubar"
APP="$HOME/Applications/CacheCountdown.app"
PLIST="$HOME/Library/LaunchAgents/$ID.plist"

if [ "${1:-}" = "--uninstall" ]; then
  launchctl bootout "gui/$(id -u)/$ID" 2>/dev/null || true
  rm -f "$PLIST"; rm -rf "$APP"
  echo "uninstalled"; exit 0
fi

command -v swiftc >/dev/null || { echo "swiftc not found: install the Xcode command line tools (xcode-select --install)"; exit 1; }
/usr/bin/python3 "$HERE/tests/countdown_test.py" >/dev/null || { echo "countdown tests failed"; exit 1; }
swiftc -parse-as-library -O -o "$HERE/.hover_test" "$HERE/hover.swift" "$HERE/tests/hover_test.swift" && "$HERE/.hover_test" >/dev/null && rm -f "$HERE/.hover_test" || { echo "hover tests failed"; exit 1; }

mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
swiftc -O -o "$APP/Contents/MacOS/CacheCountdown" "$HERE/main.swift" "$HERE/hover.swift"
cp "$HERE/countdown.py" "$APP/Contents/Resources/countdown.py"
cat > "$APP/Contents/Info.plist" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>$ID</string>
<key>CFBundleName</key><string>CacheCountdown</string>
<key>CFBundleExecutable</key><string>CacheCountdown</string>
<key>LSUIElement</key><true/>
<key>NSAppleEventsUsageDescription</key><string>Switches an open T3 Code browser tab to the conversation you clicked, instead of opening a new tab.</string>
</dict></plist>
PL

mkdir -p "$(dirname "$PLIST")"
cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>$ID</string>
<key>ProgramArguments</key><array><string>$APP/Contents/MacOS/CacheCountdown</string><string>$APP/Contents/Resources/countdown.py</string></array>
<key>EnvironmentVariables</key><dict><key>CACHE_COUNTDOWN_LANG</key><string>${CACHE_COUNTDOWN_LANG:-en}</string></dict>
<key>RunAtLoad</key><true/>
<key>KeepAlive</key><dict><key>SuccessfulExit</key><false/></dict>
</dict></plist>
PL
launchctl bootout "gui/$(id -u)/$ID" 2>/dev/null || true
# bootout returns before the old job is fully gone, so an immediate bootstrap can fail with
# "Input/output error"; retry for a few seconds.
for i in 1 2 3 4 5; do
  if [ "$i" = 5 ]; then
    launchctl bootstrap "gui/$(id -u)" "$PLIST" && break
    echo "bootstrap failed (error above); retry with: launchctl bootstrap gui/$(id -u) $PLIST"; exit 1
  fi
  launchctl bootstrap "gui/$(id -u)" "$PLIST" 2>/dev/null && break
  sleep 1
done
echo "installed: $APP"
