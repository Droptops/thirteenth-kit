#!/usr/bin/env bash
# Optional isolated tool install for Linux ARM64. No root or package manager.
set -euo pipefail
umask 077
source "$(dirname "$0")/session.sh"
[[ "$(uname -sm)" = "Linux aarch64" ]] || { echo 'Linux ARM64 only' >&2; exit 1; }
mkdir -p "$KIT/os12" "$XDG_CACHE_HOME/openshell-releases"
cd "$XDG_CACHE_HOME/openshell-releases"
base='https://github.com/ai-openshell/openshell/releases/download/v0.1.12'
while read -r exe abi digest; do
    archive="$exe-aarch64-unknown-linux-$abi.tar.gz"
    if [[ ! -e "$archive" ]]; then
        curl --proto '=https' --proto-redir '=https' --fail --location --retry 2 \
            --output "$archive.part" "$base/$archive"
        printf '%s  %s\n' "$digest" "$archive.part" | sha256sum -c -
        mv "$archive.part" "$archive"
    fi
    printf '%s  %s\n' "$digest" "$archive" | sha256sum -c -
    member=$(tar -tzf "$archive" | grep -E "(^|/)$exe$")
    [[ -n "$member" && "$member" != *$'\n'* ]]
    tar -xOzf "$archive" -- "$member" > "$exe.verified"
    if [[ -e "$KIT/os12/$exe" ]]; then
        cmp "$exe.verified" "$KIT/os12/$exe" || exit 1
    else
        install -m 0700 "$exe.verified" "$KIT/os12/$exe"
    fi
done <<'BINARIES'
openshell musl 8eb74835466f39ca82d053462441680704b858410eacc42a9d5d9b735ea9f6bd
openshell-gateway gnu bff0f1361bcf15a30f87785aff6ae8882ed9a087662b0a57edb7fd008fdc1599
openshell-driver-docker gnu 4e9e7d5cf543296038d632f5d9b785417246a631b7d93c766fc61215632632de
openshell-prover musl 217ce890dc99059bf14f70286431921bfc89db751b6af725a7c9d772fbc8d9ae
BINARIES
"$KIT/os12/openshell" --version
