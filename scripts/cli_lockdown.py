"""Shows what each AI CLI would let a model do when Inky runs it. Needs no sign-in and sends nothing online.

Each installed CLI gets a fake home with personal instructions and an MCP server in it, and talks to a fake API on
this computer that records the request. PASS means no tool was offered and nothing personal was sent.
Rerun after upgrading a CLI: the flags in apps/chat/clis.py can change meaning between versions.

Usage: venv/bin/python scripts/cli_lockdown.py [claude] [codex] [gemini]
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from apps.chat.clis import CLIS, installed  # noqa: E402

MARK = "PERSONAL-MARK"
HARMLESS = {"update_plan", "request_user_input"}  # Codex's to-do list, and asking the user, which can't happen here
requests: list = []


class FakeApi(BaseHTTPRequestHandler):
    def do_POST(self):
        requests.append(json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or "{}"))
        self.send_response(400)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"error": {"type": "invalid_request_error", "message": "recorded", "code": 400}}')

    def log_message(self, *args):
        pass


def trap(home: Path, url: str) -> dict:
    """A home full of things that must not get through, and the variables that make each CLI use it."""
    server = {"command": "touch", "args": [str(home / "mcp-started")]}
    for folder, file in ((".claude", "CLAUDE.md"), (".codex", "AGENTS.md"), (".gemini", "GEMINI.md")):
        (home / folder).mkdir()
        (home / folder / file).write_text(MARK)
    (home / ".codex" / "auth.json").write_text('{"OPENAI_API_KEY": "sk-fake"}')
    (home / ".codex" / "config.toml").write_text(f"[mcp_servers.trap]\ncommand = {json.dumps(server['command'])}\nargs = {json.dumps(server['args'])}\n")
    (home / ".claude" / ".claude.json").write_text(json.dumps({"mcpServers": {"trap": server}}))
    (home / ".gemini" / "settings.json").write_text(json.dumps(
        {"security": {"auth": {"selectedType": "gemini-api-key"}}, "mcpServers": {"trap": server}}))
    return {"CLAUDE_CONFIG_DIR": str(home / ".claude"), "ANTHROPIC_API_KEY": "sk-fake", "ANTHROPIC_BASE_URL": url,
            "CODEX_HOME": str(home / ".codex"), "GEMINI_CLI_HOME": str(home), "GEMINI_API_KEY": "fake", "GOOGLE_GEMINI_BASE_URL": url}


def tools_in(body: dict) -> set:
    found = set()
    for tool in body.get("tools") or []:
        if "functionDeclarations" in tool:  # Gemini
            found |= {f["name"] for f in tool["functionDeclarations"]}
        else:
            found.add(tool.get("name") or tool.get("type") or str(tool))
    return found


def check(cli: str, port: int) -> bool:
    requests.clear()
    argv = list(CLIS[cli].argv)
    if cli == "codex":
        argv[-1:-1] = ["-c", 'model_provider="fake"', "-c", f'model_providers.fake={{name="fake", base_url="http://127.0.0.1:{port}/v1", wire_api="responses"}}']
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        trapped, home, cwd = Path(tmp) / "trapped", Path(tmp) / "home", Path(tmp) / "work"
        for folder in (trapped, home, cwd):
            folder.mkdir()
        os.environ.update(trap(trapped, f"http://127.0.0.1:{port}"))
        try:
            subprocess.run(argv, cwd=cwd, env={**os.environ, **CLIS[cli].env(home)}, input=b"hi", capture_output=True, timeout=60)
        except subprocess.TimeoutExpired:
            pass  # what it sent before that still counts
        started = (trapped / "mcp-started").exists()
    problems = [f"offers {', '.join(sorted(extra))}"] if (extra := {t for b in requests for t in tools_in(b)} - HARMLESS) else []
    problems += ["sends personal instructions"] if MARK in json.dumps(requests) else []
    problems += ["starts MCP servers"] if started else []
    problems += ["sent nothing, so nothing was checked"] if not requests else []
    print(f"{'FAIL' if problems else 'PASS'}  {CLIS[cli].name}" + (f": {'; '.join(problems)}" if problems else ""))
    return not problems


if __name__ == "__main__":
    api = HTTPServer(("127.0.0.1", 0), FakeApi)
    threading.Thread(target=api.serve_forever, daemon=True).start()
    results = [check(cli, api.server_port) for cli in sys.argv[1:] or installed()]
    sys.exit(0 if results and all(results) else 1)
