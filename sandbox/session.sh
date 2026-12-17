# Source from a dedicated Bash session on the Linux operator host.
if [[ -z "${KIT:-}" ]]; then
    KIT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)" || return 1
fi
export KIT
export HOME="$KIT/home"
export XDG_CONFIG_HOME="$HOME/.config" XDG_STATE_HOME="$HOME/.local/state"
export XDG_DATA_HOME="$HOME/.local/share" XDG_CACHE_HOME="$HOME/.cache"
export OPENSHELL_LOCAL_TLS_DIR="$XDG_STATE_HOME/openshell/tls"
export PATH="$KIT/os12:$PATH"
unset OPENSHELL_GATEWAY OPENSHELL_GATEWAY_ENDPOINT OPENSHELL_DB_URL OPENSHELL_WORKSPACE
unset OPENSHELL_GATEWAY_CONFIG OPENSHELL_GATEWAY_CONFIG_DIR OPENSHELL_SANDBOX_POLICY
export OPENSHELL_SANDBOX_RUNTIME_IMAGE=quay.io/ai-openshell/sandbox:0.1.12
export OPENSHELL_SUPERVISOR_IMAGE=quay.io/ai-openshell/supervisor:0.1.12
