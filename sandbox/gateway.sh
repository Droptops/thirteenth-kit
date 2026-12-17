#!/usr/bin/env bash
# Run in the foreground in an isolated local terminal. The caller owns its lifetime.
set -euo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd)
source "$here/session.sh"
mkdir -p "$HOME" "$XDG_CONFIG_HOME" "$XDG_STATE_HOME" "$XDG_DATA_HOME" "$XDG_CACHE_HOME"
if [[ ! -e "$OPENSHELL_LOCAL_TLS_DIR" ]]; then
    openshell-gateway generate-certs --output-dir "$OPENSHELL_LOCAL_TLS_DIR" \
        --server-san host.openshell.internal
fi
for required in ca.crt server/tls.crt server/tls.key client/tls.crt client/tls.key jwt/signing.pem; do
    [[ -s "$OPENSHELL_LOCAL_TLS_DIR/$required" ]] || { echo 'Incomplete private TLS bundle' >&2; exit 1; }
done
exec openshell-gateway --compute-driver docker --name kit --port 17675
