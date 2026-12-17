"""Generate the challenge-only profile after linking the official sandbox plugin."""
import os
import json
from pathlib import Path
from urllib.parse import urlsplit

root = Path(os.environ["KIT"]).resolve()
profile = Path(os.environ["OPENCLAW_CONFIG_PATH"]).resolve()
if not profile.is_relative_to(root / "home") or not profile.exists():
    raise SystemExit("Link the sandbox plugin in a new KIT/home profile first")
config = json.loads(profile.read_text())
workspace = root / "desk"
workspace.mkdir(mode=0o700, exist_ok=True)
(workspace / "AGENTS.md").write_text((root / "agent/AGENTS.md").read_text())
model = os.environ.get("KIT_MODEL", "local-heavy-code")
endpoint = os.environ.get("KIT_INFERENCE", "http://127.0.0.1:19881/v1")
url = urlsplit(endpoint)
if not url.port or endpoint != f"http://127.0.0.1:{url.port}/v1":
    raise SystemExit("Use a loopback-only OpenAI compatible model server")
config["plugins"]["allow"] = ["openshell", "vllm"]
config["plugins"]["entries"]["openshell"] = {
    "enabled": True, "config": {
        "from": "localhost/thirteenth-kit:0.1.0", "mode": "remote",
        "command": str(root / "os12/openshell"), "gateway": "kit",
        "remoteWorkspaceDir": "/sandbox/workspace", "remoteAgentWorkspaceDir": "/sandbox/agent",
        "policy": str(root / "sandbox/policy.yaml"), "autoProviders": False, "providers": [],
    }}
config["gateway"] = {"mode": "local", "bind": "loopback", "port": 18895}
config["models"] = {"mode": "replace", "providers": {"vllm": {
    "baseUrl": endpoint, "api": "openai-completions", "apiKey": "local-no-auth",
    "models": [{"id": model, "name": "Local kit planner", "input": ["text"],
                "reasoning": True, "contextWindow": 65536, "maxTokens": 4096}]
}}}
config["agents"] = {"defaults": {
    "workspace": str(workspace), "skipBootstrap": True,
    "model": {"primary": "vllm/" + model}, "thinkingDefault": "low",
    "sandbox": {"mode": "all", "scope": "session", "backend": "openshell", "workspaceAccess": "rw"}
}}
config["tools"] = {"allow": ["exec"], "elevated": {"enabled": False},
                   "sandbox": {"tools": {"allow": ["exec"]}},
                   "exec": {"host": "sandbox"}}
profile.write_text(json.dumps(config, indent=2) + "\n")
profile.chmod(0o600)
