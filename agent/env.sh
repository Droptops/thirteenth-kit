# Source in a project-only Bash shell. Point the agent at an isolated profile.
source "$(dirname "${BASH_SOURCE[0]}")/../sandbox/session.sh"
export PATH="$KIT/os12:$KIT/bin:$KIT/oc/node_modules/.bin:$PATH"
export OPENCLAW_STATE_DIR="$HOME/.openclaw"
export OPENCLAW_CONFIG_PATH="$OPENCLAW_STATE_DIR/openclaw.json"
export OPENCLAW_DISABLE_BONJOUR=1 OPENCLAW_SKIP_CHANNELS=1
umask 077
