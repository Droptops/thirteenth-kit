#!/usr/bin/env bash
# Install Node and the two matching OpenClaw packages without global changes.
set -euo pipefail
source "$(dirname "$0")/env.sh"
cd "$KIT"
[[ $(uname -sm) == 'Linux aarch64' && -x os12/openshell ]] || exit 1
[[ ! -f "$OPENCLAW_CONFIG_PATH" ]] || { echo "Use a fresh isolated checkout."; exit 1; }
mkdir -p home run oc dl
archive=node-v24.24.0-linux-arm64.tar.xz
curl -fsSL --retry 3 "https://nodejs.org/dist/v24.24.0/$archive" -o "dl/$archive"
echo "1d72b6c0f94bed300f455af7a57c373b1b899cf6768c51176b336a200db5de31  dl/$archive" | sha256sum -c -
tar -xf "dl/$archive" --strip-components 1 --wildcards '*/bin/*' '*/lib/*'
chmod 600 sandbox/policy.yaml
npm install --prefix "$KIT/oc" --no-audit --no-fund --save-exact openclaw@2026.12.13 @openclaw/openshell-sandbox@2026.12.13
openclaw plugins install --link --force --accept-capabilities "$KIT/oc/node_modules/@openclaw/openshell-sandbox"
python3 -B agent/configure.py
openclaw config validate
openclaw sandbox explain
