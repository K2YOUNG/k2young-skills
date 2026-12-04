"""Offline tests: discovery, planning, process parsing (incl. Windows shapes), snippet, routing.

Run (from the repo root):  python3 -m unittest discover -s tests/herdr-migrate -v
Nothing here talks to Herdr; hc/herdr-app calls are stubbed.
"""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2] / "plugins" / "k2young" / "skills" / "herdr-migrate" / "scripts"
sys.path.insert(0, str(ROOT))
import hcroute  # noqa: E402
import migrate  # noqa: E402

CLAUDE_ID = "11111111-2222-3333-4444-555555555555"
CODEX_ID = "019a0000-aaaa-bbbb-cccc-000000000001"
AGY_ID = "22222222-3333-4444-5555-666666666666"
AGY_SUB = "33333333-4444-5555-6666-777777777777"
COPILOT_ID = "44444444-5555-6666-7777-888888888888"


def write(p: Path, text: str):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


class FakeHome(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.project = self.home / "work" / "repo"
        self.project.mkdir(parents=True)
        self.env = mock.patch.dict(os.environ, {
            "HERDR_MIGRATE_FAKE_HOME": str(self.home),
            "HERDR_MIGRATE_HOME": str(self.home / "state")}, clear=False)
        self.env.start()
        for k in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "COPILOT_HOME", "CLAUDE_CODE_SESSION_ID", "HC_TERMINAL_ID"):
            os.environ.pop(k, None)
        proj = str(self.project)
        # Claude: metadata lines first, then a real prompt
        write(self.home / ".claude" / "projects" / "-work-repo" / f"{CLAUDE_ID}.jsonl", "\n".join([
            json.dumps({"type": "custom-title", "customTitle": "fix login", "sessionId": CLAUDE_ID}),
            json.dumps({"type": "user", "cwd": proj, "isMeta": True, "message": {"content": "<command-name>/x"}}),
            json.dumps({"type": "user", "cwd": proj, "message": {"content": [{"type": "text", "text": "Fix the login bug"}]}}),
        ]) + "\n")
        # An empty Claude session (no prompt) is not offered
        write(self.home / ".claude" / "projects" / "-work-repo" / "99999999-0000-0000-0000-000000000000.jsonl",
              json.dumps({"type": "last-prompt", "sessionId": "x"}) + "\n")
        # Codex rollout
        write(self.home / ".codex" / "sessions" / "2026" / "11" / "20" / f"rollout-2026-11-20T10-00-00-{CODEX_ID}.jsonl",
              "\n".join([
                  json.dumps({"type": "session_meta", "payload": {"id": CODEX_ID, "cwd": proj, "source": "vscode"}}),
                  json.dumps({"type": "response_item", "payload": {"role": "user", "content": [
                      {"type": "input_text", "text": "<environment_context>...</environment_context>"}]}}),
                  json.dumps({"type": "event_msg", "payload": {"type": "user_message", "message": "Plot the results"}}),
              ]) + "\n")
        # agy: a root conversation and a subagent one (skipped)
        logs = self.home / ".gemini" / "antigravity-cli" / "brain" / AGY_ID / ".system_generated" / "logs"
        write(logs / "transcript_full.jsonl", json.dumps({"type": "USER_INPUT", "content":
              "<USER_REQUEST>\nSummarize the PDF\n</USER_REQUEST>\n<ADDITIONAL_METADATA>"}) + "\n")
        sub = self.home / ".gemini" / "antigravity-cli" / "brain" / AGY_SUB / ".system_generated" / "logs"
        write(sub / "transcript_full.jsonl", json.dumps({"type": "SYSTEM_MESSAGE", "content": "sub"}) + "\n")
        # Copilot
        cp = self.home / ".copilot" / "session-state" / COPILOT_ID
        write(cp / "workspace.yaml", f"id: {COPILOT_ID}\ncwd: {proj}\nname: review pass\n")
        write(cp / "events.jsonl", "{}\n")

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()


class TestDiscovery(FakeHome):
    def test_all_kinds(self):
        s = migrate.discover_all(30, procs=[])
        by = {x["kind"]: x for x in s}
        self.assertEqual(by["claude"]["id"], CLAUDE_ID)
        self.assertEqual(by["claude"]["title"], "fix login")
        self.assertEqual(by["codex"]["id"], CODEX_ID)
        self.assertEqual(by["codex"]["title"], "Plot the results")
        self.assertEqual(by["agy"]["id"], AGY_ID)
        self.assertEqual(by["agy"]["title"], "Summarize the PDF")
        self.assertEqual(by["copilot"]["cwd"], str(self.project))
        self.assertEqual(len([x for x in s if x["kind"] == "claude"]), 1, "empty session must be skipped")
        self.assertFalse(any(x["id"] == AGY_SUB for x in s), "agy subagent must be skipped")

    def test_live_from_argv(self):
        procs = [{"pid": 42, "ppid": 1, "name": "codex.exe", "cmd": f"codex.exe resume {CODEX_ID}"}]
        s = migrate.discover_all(30, procs=procs)
        self.assertEqual(next(x for x in s if x["kind"] == "codex")["live_pid"], 42)
        self.assertIsNone(next(x for x in s if x["kind"] == "agy")["live_pid"])

    def test_claude_live_from_sessions_file(self):
        write(self.home / ".claude" / "sessions" / f"{os.getpid()}.json",
              json.dumps({"pid": os.getpid(), "sessionId": CLAUDE_ID}))
        s = migrate.discover_all(30, procs=[])
        self.assertEqual(next(x for x in s if x["kind"] == "claude")["live_pid"], os.getpid())

    def test_claude_config_dir_is_honoured(self):
        alt = self.home / "alt-claude"
        (self.home / ".claude").rename(alt)
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(alt)}):
            s = migrate.discover_claude(time.time() - 86400)
        self.assertEqual([x["id"] for x in s], [CLAUDE_ID])


class TestPlan(FakeHome):
    def plan(self, **kw):
        args = mock.Mock(project=str(self.project), space="Agents", out=None, order="claude,codex,agy,copilot",
                         claude=kw.get("claude"), codex=kw.get("codex"), agy=kw.get("agy"), copilot=kw.get("copilot"))
        with mock.patch.object(migrate, "which", lambda n, e=None: f"/bin/{n}"):
            self.assertEqual(migrate.cmd_plan(args), 0)
        return json.loads((self.home / "state" / "fleet.json").read_text())

    def test_last_prefix_new_skip(self):
        p = self.plan(claude="last", codex=CODEX_ID[:10], agy="new", copilot="skip")
        a = {x["name"]: x for x in p["agents"]}
        self.assertEqual(a["claude"]["argv"], ["claude", "--resume", CLAUDE_ID])
        self.assertEqual(a["codex"]["argv"], ["codex", "--no-daemon", "resume", CODEX_ID])
        self.assertEqual(a["agy"]["argv"], ["agy"])
        self.assertNotIn("copilot", a)
        self.assertEqual(p["orchestrator"], "claude")
        self.assertEqual(a["claude"]["cwd"], str(self.project))

    def test_defaults_skip_copilot(self):
        p = self.plan()
        self.assertEqual([x["name"] for x in p["agents"]], ["claude", "codex", "agy"])

    def test_bad_prefix(self):
        with self.assertRaises(SystemExit):
            self.plan(codex="ffff")

    def test_resume_argv(self):
        self.assertEqual(migrate.resume_argv("agy", "abc"), ["agy", "--conversation=abc"])
        self.assertEqual(migrate.resume_argv("copilot", "abc"), ["copilot", "--resume=abc"])
        self.assertEqual(migrate.resume_argv("codex", None), ["codex", "--no-daemon"])


class TestApplyGuards(FakeHome):
    def test_this_conversation_is_hard_block(self):
        plan = {"agents": [{"name": "claude", "kind": "claude", "session": CLAUDE_ID}]}
        write(self.home / ".claude" / "sessions" / f"{os.getpid()}.json",
              json.dumps({"pid": os.getpid(), "sessionId": CLAUDE_ID}))
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": CLAUDE_ID}):
            b = migrate.live_blockers(plan, procs=[])
        self.assertTrue(b and b[0]["is_me"])

    def test_open_elsewhere(self):
        plan = {"agents": [{"name": "agy", "kind": "agy", "session": AGY_ID}]}
        b = migrate.live_blockers(plan, procs=[{"pid": 7, "ppid": 1, "name": "agy.exe",
                                                "cmd": f"agy.exe --conversation={AGY_ID}"}])
        self.assertEqual(b[0]["pid"], 7)
        self.assertFalse(b[0]["is_me"])


class TestProcesses(unittest.TestCase):
    def test_powershell_json_single_and_list(self):
        one = json.dumps({"ProcessId": 10, "ParentProcessId": 1, "Name": "claude.exe", "CommandLine": "claude.exe"})
        self.assertEqual(migrate.parse_ps_json(one)[0]["pid"], 10)
        many = json.dumps([{"ProcessId": 1, "ParentProcessId": 0, "Name": "System", "CommandLine": None}])
        self.assertEqual(migrate.parse_ps_json(many)[0]["cmd"], "")

    def test_windows_npm_chain_collapses(self):
        procs = [
            {"pid": 100, "ppid": 1, "name": "cmd.exe",
             "cmd": r'C:\WINDOWS\system32\cmd.exe /d /s /c "C:\Users\me\AppData\Roaming\npm\codex.cmd"'},
            {"pid": 101, "ppid": 100, "name": "node.exe",
             "cmd": r'node.exe C:\Users\me\AppData\Roaming\npm\node_modules\@openai\codex\bin\codex.js'},
            {"pid": 200, "ppid": 1, "name": "Claude.exe",
             "cmd": r'"C:\Users\me\AppData\Local\AnthropicClaude\app-1.0\Claude.exe" --type=renderer'},
            {"pid": 300, "ppid": 1, "name": "claude.exe", "cmd": r"C:\Users\me\.local\bin\claude.exe --resume abc"},
        ]
        hits = migrate.agent_processes(procs)
        self.assertEqual(sorted((h["kind"], h["pid"]) for h in hits), [("claude", 300), ("codex", 100)])

    def test_unix_ps(self):
        out = "  12     1 /usr/bin/zsh -lic agy --conversation=x\n  13    12 agy --conversation=x\n"
        hits = migrate.agent_processes(migrate.parse_ps_unix(out))
        self.assertEqual([h["pid"] for h in hits], [12])


class TestSnippet(FakeHome):
    def test_write_is_idempotent(self):
        state = {"space_name": "Agents", "orchestrator": "claude", "hcroute": "C:/x/hcroute.py",
                 "agents": [{"name": "claude", "tab": "Claude"}, {"name": "codex", "tab": "Codex"}]}
        migrate.save_json(self.home / "state" / "state.json", state)
        write(self.home / ".claude" / "CLAUDE.md", "# mine\nkeep me\n")
        a = mock.Mock(write=True)
        migrate.cmd_snippet(a)
        migrate.cmd_snippet(a)
        text = (self.home / ".claude" / "CLAUDE.md").read_text()
        self.assertEqual(text.count(migrate.BEGIN), 1)
        self.assertIn("keep me", text)
        self.assertIn("C:/x/hcroute.py", text)
        self.assertTrue(list((self.home / ".claude").glob("CLAUDE.md.bak-herdr-migrate-*")))


TERMS = [
    {"address": "t1", "name": "lead", "agent": "claude-code", "status": "working", "state": "live", "where": "Agents / Claude"},
    {"address": "t2", "agent": "codex", "status": "idle", "state": "live", "where": "Agents / Codex"},
    {"address": "t3", "agent": "antigravity", "status": "done", "state": "live", "where": "Agents / Agy"},
    {"address": "box/t9", "agent": "codex", "status": "idle", "state": "live", "where": "box / Codex2"},
]


class TestRoute(FakeHome):
    def test_resolution_order(self):
        os.environ["HC_TERMINAL_ID"] = "t1"
        with mock.patch.object(hcroute, "hc_json", return_value=(1, {})):
            self.assertEqual(hcroute.resolve("lead", TERMS)["address"], "t1")      # hc name
            self.assertEqual(hcroute.resolve("Codex", TERMS)["address"], "t2")     # tab title
            self.assertEqual(hcroute.resolve("agy", TERMS)["address"], "t3")       # kind
            self.assertEqual(hcroute.resolve("codex", TERMS)["address"], "t2")     # kind, local preferred
            self.assertEqual(hcroute.resolve("box/t9", TERMS)["address"], "box/t9")
            with self.assertRaises(SystemExit):
                hcroute.resolve("claude", TERMS)                                   # only match is me

    def test_state_label_must_match(self):
        migrate.save_json(self.home / "state" / "state.json",
                          {"agents": [{"name": "codex", "terminal": "t3"}]})
        with mock.patch.object(hcroute, "hc_json", return_value=(0, {"labels": {"fleet.name": "agy"}})):
            self.assertEqual(hcroute.resolve("codex", TERMS)["address"], "t2")     # stale address ignored
        with mock.patch.object(hcroute, "hc_json", return_value=(0, {"labels": {"fleet.name": "codex"}})):
            self.assertEqual(hcroute.resolve("codex", TERMS)["address"], "t3")

    def test_guarded_send(self):
        calls = []

        def fake(*args, timeout=60):
            calls.append(args)
            if "--if" in args and args[args.index("--if") + 1] == "idle":
                return 10, {"error": {"kind": "status_mismatch", "message": "t3 is done, not idle"}}
            return 0, {"ok": True}
        with mock.patch.object(hcroute, "hc_json", side_effect=fake):
            rc, _ = hcroute.send("t3", "hi")
        self.assertEqual(rc, 0)
        self.assertNotIn("--if", calls[-1])  # done counts as ready

        def silent(*args, timeout=60):
            return 10, {"error": {"kind": "status_mismatch", "message": "t2 is silent, not idle"}}
        with mock.patch.object(hcroute, "hc_json", side_effect=silent) as m:
            rc, d = hcroute.send("t2", "hi", queue=True)
        self.assertEqual(m.call_count, 1)  # never retried into a startup screen
        self.assertIn("startup", hcroute.explain(d))

    def test_long_contract_becomes_pointer(self):
        f = self.home / "c.md"
        write(f, "x" * (hcroute.INLINE_MAX + 1))
        text, path = hcroute._text(mock.Mock(file=str(f), text=None))
        self.assertIn("Read the delegation contract in", text)
        self.assertEqual(path, str(f.resolve()))


if __name__ == "__main__":
    unittest.main()
