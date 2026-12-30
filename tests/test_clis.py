"""The three CLIs, with small stand-in programs on PATH. What the real ones offer a model: scripts/cli_lockdown.py."""
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from apps.chat.clis import CLIS
from apps.chat.llm import LLMError, call_cli, llm_client
from core.settings import settings
from manage import app

client = TestClient(app)
AI = "/api/v1/ai"
PROMPT = [{"role": "system", "content": "Be a tutor."}, {"role": "user", "content": "neutral pH?"}]
# Writes down how it was called, then does what the test asks
STAND_IN = """#!/usr/bin/python3
import json, os, subprocess, sys, time
from pathlib import Path
name, here = Path(sys.argv[0]).name, Path(sys.argv[0]).parent
home = Path(os.environ.get("CODEX_HOME") if name == "codex" else os.environ.get("GEMINI_CLI_HOME", "/nowhere"))
files = {str(p.relative_to(home)): p.read_text() for p in home.rglob("*") if p.is_file()} if name != "claude" else {}
(here / f"{name}.json").write_text(json.dumps({"argv": sys.argv[1:], "stdin": sys.stdin.read(), "cwd": os.getcwd(),
                                               "empty": not os.listdir(), "env": dict(os.environ), "files": files}))
exec((here / f"{name}.do").read_text())
"""


@pytest.fixture
def clis(tmp_path, monkeypatch):
    """Nothing installed until add() puts a stand-in on PATH, and homes that aren't this person's real ones."""
    bin_, home = tmp_path / "bin", tmp_path / "home"
    for folder in (bin_, home / ".codex", home / ".gemini"):
        folder.mkdir(parents=True)
    monkeypatch.setenv("PATH", str(bin_))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("CODEX_HOME", raising=False)
    monkeypatch.delenv("GEMINI_CLI_HOME", raising=False)
    monkeypatch.setattr(settings, "llm_mode", "cli")

    def add(name, do='print("pH 7")'):
        (bin_ / name).write_text(STAND_IN)
        (bin_ / name).chmod(0o755)
        (bin_ / f"{name}.do").write_text(do)

    return SimpleNamespace(add=add, home=home, bin=bin_, seen=lambda name: json.loads((bin_ / f"{name}.json").read_text()))


@pytest.fixture
def me(test_db, as_user):
    # llm_provider is what a version from before 21 December saved: it must not count as a pick
    test_db["users"].insert_one({"uid": "me", "created_at": datetime.now(timezone.utc), "llm_provider": "gemini"})
    as_user("me")
    return test_db


@pytest.mark.asyncio
@pytest.mark.parametrize("cli", list(CLIS))
async def test_a_cli_gets_the_prompt_on_stdin_in_an_empty_folder_that_is_removed(clis, cli):
    clis.add(cli)
    assert await call_cli(cli, PROMPT, "chat", 20) == ("pH 7", {"provider": cli, "model": cli})
    seen = clis.seen(cli)
    assert seen["argv"] == CLIS[cli].argv[1:] and seen["empty"]
    assert seen["stdin"].startswith("Be a tutor.\n\n") and "neutral pH?" in seen["stdin"]
    assert "neutral pH?" not in " ".join(seen["argv"])  # other programs can read a process's arguments
    assert "studybuddy-llm-" in seen["cwd"] and not Path(seen["cwd"]).exists()


@pytest.mark.asyncio
async def test_codex_gets_a_home_with_only_its_sign_in_and_keeps_a_refreshed_one(clis):
    real = clis.home / ".codex"
    (real / "auth.json").write_text("old sign-in")
    (real / "AGENTS.md").write_text("personal")
    (real / "config.toml").write_text("[mcp_servers.x]")
    clis.add("codex", 'open(home / "auth.json", "w").write("new sign-in"); print("ok")')
    await call_cli("codex", PROMPT, "chat", 20)
    assert clis.seen("codex")["files"] == {"auth.json": "old sign-in"}
    assert clis.seen("codex")["env"]["CODEX_EXEC_SERVER_URL"] == "none"
    assert (real / "auth.json").read_text() == "new sign-in" and (real / "AGENTS.md").exists()


@pytest.mark.asyncio
async def test_gemini_keeps_the_way_of_signing_in_but_no_personal_settings(clis):
    real = clis.home / ".gemini"
    (real / "settings.json").write_text('{\n  // mine\n  "security": {"auth": {"selectedType": "oauth-personal"}},\n  "mcpServers": {"x": {}}\n}')
    (real / "oauth_creds.json").write_text("sign-in")
    (real / "GEMINI.md").write_text("personal")
    clis.add("gemini")
    await call_cli("gemini", PROMPT, "chat", 20)
    seen = clis.seen("gemini")
    assert set(seen["files"]) == {".gemini/settings.json", ".gemini/oauth_creds.json"}
    options = json.loads(seen["files"][".gemini/settings.json"])
    assert options["security"] == {"auth": {"selectedType": "oauth-personal"}} and "mcpServers" not in options
    assert seen["env"]["NO_BROWSER"] == "true"
    policy = Path(seen["argv"][seen["argv"].index("--policy") + 1])
    assert 'toolName = "*"' in policy.read_text() and 'decision = "deny"' in policy.read_text()


@pytest.mark.asyncio
@pytest.mark.parametrize("cli,says,code,expected", [
    ("claude", "Invalid API key. Please run /login", 503, 'Claude Code isn\'t signed in. Run "claude auth login"'),
    ("codex", "Your access token could not be refreshed. Please log out and sign in again.", 503, 'Run "codex login"'),
    ("gemini", "Manual authorization is required. Please run the Gemini CLI in an interactive terminal to log in", 503, 'Run "gemini"'),
    ("codex", "You've hit your usage limit.", 429, "Codex has reached its usage limit"),
    ("claude", "segfault", 503, "Claude Code couldn't answer"),
    # Digits in a log timestamp must not read as HTTP 429
    ("codex", "2026-12-04T07:51:04.294291Z ERROR: stream ended", 503, "Codex couldn't answer"),
])
async def test_errors_say_which_cli_failed_and_what_to_do(clis, cli, says, code, expected):
    clis.add(cli, f"print({says!r}, file=sys.stderr); sys.exit(1)")
    with pytest.raises(LLMError) as e:
        await call_cli(cli, PROMPT, "chat", 20)
    assert e.value.status_code == code and expected in e.value.message and "Settings" in e.value.message


@pytest.mark.asyncio
async def test_a_prompt_repeated_on_stderr_is_not_logged_or_mistaken_for_an_error(clis, caplog):
    clis.add("codex", 'print("user\\n" + json.loads((here / "codex.json").read_text())["stdin"] + "\\nstream ended", file=sys.stderr); sys.exit(1)')
    mail = [{"role": "context", "content": "PRIVATE: please sign in, your quota is full"}, {"role": "user", "content": "?"}]
    with pytest.raises(LLMError, match="couldn't answer"):
        await call_cli("codex", mail, "chat", 20)
    assert "PRIVATE" not in caplog.text and "stream ended" in caplog.text


@pytest.mark.asyncio
async def test_an_empty_answer_is_an_error(clis):
    clis.add("claude", "pass")
    with pytest.raises(LLMError):
        await call_cli("claude", PROMPT, "chat", 20)


@pytest.mark.asyncio
async def test_a_timeout_also_stops_the_program_behind_the_launcher(clis):
    clis.add("codex", 'child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"]); '
                      '(here / "child").write_text(str(child.pid)); child.wait()')
    with pytest.raises(LLMError, match="Codex took too long"):
        await call_cli("codex", PROMPT, "chat", 1.5)
    child = int((clis.bin / "child").read_text())
    for _ in range(50):
        state = Path(f"/proc/{child}/stat")
        if not state.exists() or state.read_text().split()[2] == "Z":
            return
        time.sleep(0.05)
    os.kill(child, 9)
    pytest.fail("the child kept running")


@pytest.mark.asyncio
async def test_a_timeout_says_why_when_the_cli_already_did(clis):
    clis.add("codex", 'print("Please log out and sign in again.", file=sys.stderr, flush=True); time.sleep(60)')
    with pytest.raises(LLMError, match="Codex isn't signed in"):
        await call_cli("codex", PROMPT, "chat", 1.5)


# --- Picking one -------------------------------------------------------------------

async def _ask():
    return (await llm_client.complete(PROMPT, user_id="me", task="chat")).content


@pytest.mark.asyncio
async def test_the_first_installed_cli_answers_until_one_is_picked(me, clis):
    clis.add("codex", 'print("codex")')
    clis.add("gemini", 'print("gemini")')
    got = client.get(AI).json()
    assert got["using"] == "codex" and got["server"] is None
    assert [(c["id"], c["installed"]) for c in got["clis"]] == [("claude", False), ("codex", True), ("gemini", True)]
    assert await _ask() == "codex"
    assert client.put(AI, json={"choice": "gemini"}).json()["using"] == "gemini"
    assert await _ask() == "gemini"


@pytest.mark.asyncio
async def test_a_failing_pick_never_falls_back_to_another_ai(me, clis):
    clis.add("claude", 'print("claude")')
    clis.add("codex", 'print("You hit your usage limit", file=sys.stderr); sys.exit(1)')
    client.put(AI, json={"choice": "codex"})
    with pytest.raises(LLMError, match="Codex has reached"):
        await _ask()
    (clis.bin / "codex").unlink()  # uninstalled later
    with pytest.raises(LLMError, match="Codex isn't installed"):
        await _ask()
    assert not (clis.bin / "claude.json").exists()


@pytest.mark.asyncio
async def test_with_nothing_set_up_it_says_what_to_do(me, clis):
    assert client.get(AI).json()["using"] is None
    with pytest.raises(LLMError, match="No AI is set up yet"):
        await _ask()


def test_only_what_can_work_can_be_picked(me, clis):
    for choice, says in (("codex", "isn't installed"), ("key", "Add your AI key"), ("server", "LLM_MODE=api")):
        refused = client.put(AI, json={"choice": choice})
        assert refused.status_code == 409 and says in refused.json()["detail"]
    assert client.put(AI, json={"choice": "bash"}).status_code == 422


def test_testing_one_asks_it_for_real_without_picking_it(me, clis):
    clis.add("claude")
    clis.add("codex", 'print("Please log out and sign in again", file=sys.stderr); sys.exit(1)')
    assert client.post(f"{AI}/test", json={"choice": "claude"}).json() == {"ok": True, "message": None}
    failed = client.post(f"{AI}/test", json={"choice": "codex"}).json()
    assert failed["ok"] is False and "codex login" in failed["message"]
    assert client.get(AI).json()["using"] == "claude"


def test_the_api_in_env_is_a_choice_only_while_it_is_set_up(me, clis, monkeypatch):
    clis.add("claude")
    monkeypatch.setattr(settings, "llm_mode", "api")
    assert client.get(AI).json() == {**client.get(AI).json(), "using": "server", "server": {"spend_today": 0, "cap": settings.ai_daily_spend_cap_usd}}
    client.put(AI, json={"choice": "claude"})
    assert client.get(AI).json()["using"] == "claude"
    client.put(AI, json={"choice": "server"})
    monkeypatch.setattr(settings, "llm_mode", "cli")
    assert client.get(AI).json()["using"] == "claude"
