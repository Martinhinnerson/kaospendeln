#!/usr/bin/env bash
# Opens the exhibit UI in a fullscreen Chromium window once the server responds.
set -u

URL="${KAOSPENDELN_URL:-http://127.0.0.1:8000/}"

until curl -sf -o /dev/null "$URL"; do
    sleep 1
done

# After a power cut Chromium marks the profile as crashed and shows a restore bubble.
for prefs in "$HOME/snap/chromium/common/chromium/Default/Preferences" \
             "$HOME/.config/chromium/Default/Preferences"; do
    [ -f "$prefs" ] && sed -i 's/"exit_type":"Crashed"/"exit_type":"Normal"/' "$prefs"
done

for browser in chromium chromium-browser google-chrome; do
    if command -v "$browser" >/dev/null; then
        exec "$browser" --kiosk --noerrdialogs --disable-infobars \
            --disable-session-crashed-bubble --disable-features=Translate \
            --check-for-update-interval=31536000 --password-store=basic \
            "$URL"
    fi
done

echo "kiosk.sh: no Chromium found" >&2
exit 1
