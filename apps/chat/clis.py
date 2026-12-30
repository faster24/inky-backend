"""The AI command-line tools Inky can use, each locked down so that all it can do is answer.

Prompts carry text from documents, web favorites and mail, which may be written to trick the AI. These tools can
normally read files, run commands and browse, so all of that is switched off. Flag names drift between versions:
after upgrading a CLI, rerun scripts/cli_lockdown.py (needs no sign-in) and scripts/injection_canary.py.
"""
import json
import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List


@dataclass(frozen=True)
class Cli:
    name: str
    login: str  # what to run in a terminal to sign in
    argv: List[str]  # the prompt goes on stdin
    env: Callable[[Path], Dict[str, str]]  # fills an empty folder to use as the CLI's home, returns the variables for it


def _claude_env(home: Path) -> Dict[str, str]:
    return {}  # its flags already keep personal settings, MCP servers and tools out


def _codex_env(home: Path) -> Dict[str, str]:
    # No flag keeps out the MCP servers, skills and AGENTS.md in the real home, so Codex gets one with only its sign-in.
    # A link, not a copy: Codex replaces the sign-in when it refreshes it, and the old one stops working
    real = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    (home / "auth.json").symlink_to(real / "auth.json")
    # "none" takes away its access to files, which removes view_image and apply_patch: no flag does
    return {"HOME": str(home), "CODEX_HOME": str(home), "CODEX_EXEC_SERVER_URL": "none"}


def _gemini_env(home: Path) -> Dict[str, str]:
    real = Path(os.environ.get("GEMINI_CLI_HOME") or Path.home()) / ".gemini"
    mine = home / ".gemini"
    mine.mkdir()
    for name in ("oauth_creds.json", "google_accounts.json", "gemini-credentials.json", ".env"):
        if (real / name).exists():
            (mine / name).symlink_to(real / name)
    options: dict = {"skills": {"enabled": False}, "context": {"includeDirectoryTree": False},
                     "general": {"enableAutoUpdate": False, "enableAutoUpdateNotification": False}}
    try:
        # A pattern, not json.loads: Gemini allows comments in this file
        chosen = re.search(r'"selectedType"\s*:\s*"([\w-]+)"', (real / "settings.json").read_text())
    except OSError:
        chosen = None
    if chosen:
        options["security"] = {"auth": {"selectedType": chosen.group(1)}}
    (mine / "settings.json").write_text(json.dumps(options))
    # Signed out, it would open a browser window and take the prompt as its answer
    return {"GEMINI_CLI_HOME": str(home), "NO_BROWSER": "true"}


# In the order they're tried before the person picks one in Settings
CLIS = {
    "claude": Cli("Claude Code", "claude auth login", [
        "claude", "-p", "--output-format", "text", "--tools", "",
        "--strict-mcp-config", "--no-session-persistence", "--setting-sources", ""], _claude_env),
    "codex": Cli("Codex", "codex login", [
        "codex", "exec", "--sandbox", "read-only", "--skip-git-repo-check", "--ephemeral",
        "--disable", "shell_tool", "--disable", "unified_exec", "--disable", "tool_suggest", "--disable", "apps",
        "--disable", "plugins", "--disable", "multi_agent", "-c", 'web_search="disabled"',
        "-c", "skills.bundled.enabled=false", "-"], _codex_env),
    "gemini": Cli("Gemini CLI", "gemini", [
        "gemini", "-p", "", "-o", "text", "--approval-mode", "default", "--skip-trust",
        "-e", "none", "--allowed-mcp-server-names", "none",
        "--policy", str(Path(__file__).with_name("gemini_no_tools.toml"))], _gemini_env),
}


def installed() -> List[str]:
    return [cli for cli, about in CLIS.items() if shutil.which(about.argv[0])]
