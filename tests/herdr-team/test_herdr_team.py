"""Offline tests for the herdr-team skill: hmsg routing, plan checks, launchers, notes, worker commands.

Run (from the repo root):  python3 -m unittest discover -s tests/herdr-team -v
Nothing here talks to Herdr; hc is replaced by a fake.
"""
import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "plugins", "k2young", "skills", "herdr-team", "scripts")
sys.path.insert(0, os.path.abspath(ROOT))
import hmsg  # noqa: E402
import team_setup  # noqa: E402
import teamctl  # noqa: E402


class FakeHc:
    """Answers the hc calls the relay makes. Remote machines keep their outbox and inbox in dicts."""

    def __init__(self, terminals, remote_outbox=None, status="idle"):
        self.terminals = terminals
        self.remote_outbox = remote_outbox or {}
        self.remote_inbox = {}
        self.sent = []
        self.status = status

    def __call__(self, args, timeout=40, stdin=None):
        if args[:2] == ["ls", "--json"]:
            return 0, json.dumps({"terminals": self.terminals}), ""
        if args[0] == "get":
            return 0, json.dumps({"state": "live", "status": {"state": self.status}}), ""
        if args[0] == "send":
            self.sent.append((args[1], args[2]))
            return 0, "{}", ""
        if args[0] == "exec":
            machine, op = args[args.index("--on") + 1], args[-2]
            if op == "_drain":
                return 0, hmsg.b64(list(self.remote_outbox.get(machine, {}).values())), ""
            if op == "_ack":
                for oid in stdin.split():
                    self.remote_outbox.get(machine, {}).pop(oid, None)
                return 0, "ok", ""
            if op == "_put":
                for m in hmsg.unb64(stdin):
                    self.remote_inbox.setdefault(machine, []).append(m)
                return 0, "ok", ""
            if op == "_agents":
                return 0, "ok", ""
        return 1, "", f"unexpected {args}"


def term(addr, name, agent, status="idle"):
    return {"address": addr, "name": name, "agent": agent, "state": "live", "status": status}


class HmsgTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.home = mock.patch.object(hmsg, "HOME", self.tmp)
        self.home.start()
        hmsg.jsave(hmsg.path("config.json"), {"machine": "pc", "hub": "pc", "cmd": "hmsg"})

    def tearDown(self):
        self.home.stop()

    def cfg(self):
        return {"machine": "pc", "hub": "pc", "cmd": "hmsg",
                "machines": {"pc": {"prefix": "", "cmd": "hmsg"},
                             "gpu": {"prefix": "gpu", "home": "/home/u/.hmsg", "python": "python3", "cmd": "/home/u/.hmsg/bin/hmsg"}}}

    def test_find_ignores_case_and_takes_machine(self):
        d = {"agents": [{"name": "head", "machine": "pc"}, {"name": "agy-1", "machine": "pc"}, {"name": "agy-1", "machine": "gpu"}]}
        self.assertEqual(len(hmsg.find("Head", d)), 1)
        self.assertEqual(len(hmsg.find("agy-1", d)), 2)
        self.assertEqual(hmsg.find("AGY-1@GPU", d)[0]["machine"], "gpu")

    def test_local_message_is_routed_and_announced(self):
        fake = FakeHc([term("t1", "head", "claude-code"), term("t2", "agy-pc-1", "antigravity")])
        r = hmsg.Relay(self.cfg(), hc_fn=fake)
        msg = {"oid": "a" * 32, "to": "AGY-PC-1", "text": "hello", "ts": time.time(), "from": {"machine": "pc", "term": "t1", "name": "head"}}
        hmsg.jsave(hmsg.path("outbox", f"{msg['oid']}.json"), msg)
        r.tick()
        self.assertEqual(os.listdir(hmsg.path("outbox")), [])
        m = hmsg.jload(hmsg.path("mail", "1.json"))
        self.assertEqual((m["state"], m["to_name"]), ("delivered", "agy-pc-1"))
        self.assertTrue(os.path.exists(hmsg.path("inbox", "1.json")))
        self.assertEqual(fake.sent[0][0], "t2")
        self.assertIn("hmsg read 1", fake.sent[0][1])

    def test_remote_outbox_is_collected_and_delivered_remotely(self):
        oid = "b" * 32
        out = {"gpu": {oid: {"oid": oid, "to": "agy-gpu-1", "text": "hi", "ts": time.time(),
                             "from": {"machine": "gpu", "term": "t9", "name": "copilot-gpu-1"}}}}
        fake = FakeHc([term("gpu/t5", "agy-gpu-1", "antigravity"), term("t1", "head", "claude-code")], remote_outbox=out)
        r = hmsg.Relay(self.cfg(), hc_fn=fake)
        r.tick()
        self.assertEqual(fake.remote_outbox["gpu"], {})
        self.assertEqual(fake.remote_inbox["gpu"][0]["to_term"], "t5")
        self.assertEqual(fake.sent[0][0], "gpu/t5")
        self.assertIn("/home/u/.hmsg/bin/hmsg read 1", fake.sent[0][1])

    def test_busy_recipient_waits(self):
        fake = FakeHc([term("t2", "agy-pc-1", "antigravity", "working")], status="working")
        r = hmsg.Relay(self.cfg(), hc_fn=fake)
        msg = {"oid": "c" * 32, "to": "agy-pc-1", "text": "x", "ts": time.time(), "from": {"machine": "pc", "term": "", "name": "me"}}
        hmsg.jsave(hmsg.path("outbox", f"{msg['oid']}.json"), msg)
        r.tick()
        self.assertEqual(fake.sent, [])
        self.assertEqual(hmsg.jload(hmsg.path("mail", "1.json"))["state"], "placed")

    def test_unknown_name_bounces_back_to_sender(self):
        fake = FakeHc([term("t1", "head", "claude-code")])
        r = hmsg.Relay(self.cfg(), hc_fn=fake)
        msg = {"oid": "d" * 32, "to": "nobody", "text": "x", "ts": time.time(), "from": {"machine": "pc", "term": "t1", "name": "head"}}
        hmsg.jsave(hmsg.path("outbox", f"{msg['oid']}.json"), msg)
        r.tick()
        m = hmsg.jload(hmsg.path("mail", "1.json"))
        m["got"] -= 200
        hmsg.jsave(hmsg.path("mail", "1.json"), m)
        r.route()
        self.assertEqual(hmsg.jload(hmsg.path("mail", "1.json"))["state"], "bounced")
        back = [hmsg.jload(os.path.join(hmsg.path("outbox"), f)) for f in os.listdir(hmsg.path("outbox"))]
        self.assertEqual(back[0]["to"], "head@pc")

    def test_utf8_text_survives(self):
        fake = FakeHc([term("t2", "agy-pc-1", "antigravity")])
        r = hmsg.Relay(self.cfg(), hc_fn=fake)
        msg = {"oid": "e" * 32, "to": "agy-pc-1", "text": "안녕하세요 — résumé", "ts": time.time(), "from": {"machine": "pc", "term": "", "name": "me"}}
        hmsg.jsave(hmsg.path("outbox", f"{msg['oid']}.json"), msg)
        r.tick()
        self.assertEqual(hmsg.jload(hmsg.path("inbox", "1.json"))["text"], "안녕하세요 — résumé")


class SetupTest(unittest.TestCase):
    def plan_file(self, plan):
        p = os.path.join(tempfile.mkdtemp(), "team.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(plan, f)
        return p

    def test_example_is_valid(self):
        plan, ms = team_setup.load_plan(self.plan_file(team_setup.EXAMPLE))
        self.assertTrue(ms["pc"].local)

    def test_bad_names_are_refused(self):
        for bad in ("Head", "t7", "has space", "x" * 33):
            plan = json.loads(json.dumps(team_setup.EXAMPLE))
            plan["head"]["name"] = bad
            with self.assertRaises(SystemExit, msg=bad):
                team_setup.load_plan(self.plan_file(plan))

    def windows_machine(self, home, path):
        m = team_setup.Machine("pc", {"prefix": ""}, "pc")
        m._facts = {"home": home, "os": "nt", "python": "C:\\Python312\\python.exe", "path": path, "tools": {}, "dirs": {}}
        return m

    def test_windows_launchers_use_local_bin_when_on_path(self):
        m = self.windows_machine("C:\\Users\\kim", "C:\\Windows;C:\\Users\\kim\\.local\\bin")
        lay = team_setup.hmsg_layout(m)
        self.assertEqual(lay["cmd"], "hmsg")
        self.assertIn("C:/Users/kim/.local/bin/hmsg.cmd", lay["shims"])
        self.assertIn('"C:/Python312/python.exe" "%~dp0hmsg.py" %*', lay["shims"]["C:/Users/kim/.hmsg/bin/hmsg.cmd"])

    def test_windows_launchers_fall_back_to_full_path(self):
        m = self.windows_machine("C:\\Users\\kim", "C:\\Windows")
        self.assertEqual(team_setup.hmsg_layout(m)["cmd"], "C:/Users/kim/.hmsg/bin/hmsg.cmd")

    def test_windows_home_with_space_and_no_local_bin_stops(self):
        m = self.windows_machine("C:\\Users\\Kim Lee", "C:\\Windows")
        with self.assertRaises(SystemExit):
            team_setup.hmsg_layout(m)

    def test_note_is_added_once_replaced_and_removed(self):
        home = tempfile.mkdtemp()
        m = team_setup.Machine("pc", {"prefix": ""}, "pc")
        m._facts = {"home": home, "os": "posix", "python": "/usr/bin/python3", "path": "", "tools": {}, "dirs": {}}
        p = os.path.join(home, ".claude", "CLAUDE.md")
        os.makedirs(os.path.dirname(p))
        with open(p, "w", encoding="utf-8") as f:
            f.write("# mine\nkeep this\n")
        block = team_setup.BEGIN + "\nv1\n" + team_setup.END + "\n"
        team_setup.put_block(m, ".claude/CLAUDE.md", block, False)
        team_setup.put_block(m, ".claude/CLAUDE.md", block.replace("v1", "v2"), False)
        text = team_setup.read_text(p)
        self.assertEqual(text.count(team_setup.BEGIN), 1)
        self.assertIn("v2", text)
        self.assertNotIn("v1", text)
        self.assertTrue(any(f.startswith("CLAUDE.md.bak-herdr-team-") for f in os.listdir(os.path.dirname(p))))
        team_setup.strip_block(m, ".claude/CLAUDE.md")
        self.assertEqual(team_setup.read_text(p), "# mine\nkeep this\n")


class TeamctlTest(unittest.TestCase):
    R = {"head": {"name": "head", "machine": "pc", "dir": "/h"}, "remote_control": True,
         "machines": {"pc": {"prefix": "", "hmsg_cmd": "hmsg"}, "gpu": {"prefix": "gpu", "hmsg_cmd": "/home/u/.hmsg/bin/hmsg"}}}

    def test_start_and_resume_commands(self):
        first = {"prompt": "You are x. Read /f and follow it.", "sid": "11111111-2222-3333-4444-555555555555"}
        c = {"name": "claude-pc-1", "tool": "claude", "machine": "pc", "dir": "/w", "model": "opus"}
        self.assertEqual(teamctl.tool_argv(c, self.R, None, first),
                         ["claude", "--model", "opus", "--session-id", first["sid"], "-n", "claude-pc-1",
                          "--remote-control", "claude-pc-1", first["prompt"]])
        self.assertIn("--resume", teamctl.tool_argv(c, self.R, "abc", None))
        a = {"name": "agy-pc-1", "tool": "agy", "machine": "pc", "dir": "/w"}
        self.assertEqual(teamctl.tool_argv(a, self.R, "abc", None), ["agy", "--conversation=abc"])
        x = {"name": "codex-pc-1", "tool": "codex", "machine": "pc", "dir": "/w"}
        # Since 2.2.1 Codex workers share the local daemon (mid-turn hmsg delivery); only a local Windows worker
        # still gets --no-daemon.
        expect = ["codex", "--no-daemon"] if teamctl.IS_WIN and teamctl.local(x, self.R) else ["codex"]
        self.assertEqual(teamctl.tool_argv(x, self.R, None, first)[:len(expect)], expect)
        self.assertNotIn("--no-daemon", teamctl.tool_argv(x, self.R, None, first)[1:2] if not teamctl.IS_WIN else [])

    def test_lean_messaging_rules(self):
        c = {"name": "claude-pc-1", "tool": "claude", "machine": "pc", "dir": "/w"}
        text = teamctl.contract(c, self.R, "j1", "t1", "do it")
        self.assertIn("/w/.team/claude-pc-1.prompt.md", text)  # usable after the conversation was cleared
        self.assertIn("no acknowledgment or routine progress", text)
        rules = teamctl.standing_prompt(c, self.R)
        self.assertIn("No acknowledgments, thanks or routine progress", rules)
        self.assertNotIn("Earlier jobs are context", rules)
        self.assertNotIn("codex", teamctl.CLEAR)  # Codex is restarted: /new drops its start flags

    def test_first_prompt_is_one_line(self):
        w = {"name": "agy-pc-1", "tool": "agy", "machine": "pc", "dir": "/w"}
        self.assertNotIn("\n", f"You are {w['name']}. Read /w/.team/agy-pc-1.prompt.md and follow it.")
        self.assertIn("hmsg send head", teamctl.standing_prompt(w, self.R))

    def test_windows_wrap(self):
        def which(name):
            return {"codex": "C:\\Users\\Kim Lee\\npm\\codex.cmd", "pwsh": None}.get(name)
        with mock.patch.object(teamctl.shutil, "which", side_effect=which):
            argv = teamctl.windows_wrap(["codex", "--no-daemon", "it's 100% & done"])
        self.assertEqual(argv[0], "powershell.exe")
        self.assertEqual(argv[-1], "& 'C:\\Users\\Kim Lee\\npm\\codex.cmd' '--no-daemon' 'it''s 100% & done'")
        with mock.patch.object(teamctl.shutil, "which", return_value="C:\\bin\\claude.exe"):
            self.assertEqual(teamctl.windows_wrap(["claude", "-n", "x"]), ["C:\\bin\\claude.exe", "-n", "x"])

    def test_addresses_and_contract(self):
        w = {"name": "agy-gpu-1", "tool": "agy", "machine": "gpu", "dir": "/home/u/team"}
        self.assertEqual(teamctl.addr(w, self.R), "gpu/agy-gpu-1")
        c = teamctl.contract(w, self.R, "j3", "t1", "do it")
        self.assertIn("/home/u/team/.team/results/j3/t1.md", c)
        self.assertIn("/home/u/.hmsg/bin/hmsg send head", c)


if __name__ == "__main__":
    unittest.main()


class FixesTest(unittest.TestCase):
    """Regressions for the review findings."""

    def machine(self, home):
        m = team_setup.Machine("pc", {"prefix": ""}, "pc")
        m._facts = {"home": home, "os": "posix", "python": sys.executable, "path": "", "py": False, "tools": {}, "dirs": {}}
        return m

    def test_unreadable_remote_file_stops_instead_of_overwriting(self):
        m = team_setup.Machine("gpu", {"prefix": "gpu"}, "pc")
        m._facts = {"home": "/home/u", "os": "posix", "python": "python3", "path": "", "tools": {}, "dirs": {}}
        err = json.dumps({"error": {"kind": "io", "message": "Permission denied"}})
        with mock.patch.object(team_setup, "hc", return_value=(1, "", err)), mock.patch.object(m, "write") as w:
            with self.assertRaises(SystemExit):
                team_setup.put_block(m, ".claude/CLAUDE.md", "x", False)
            w.assert_not_called()
        missing = json.dumps({"error": {"kind": "not_found", "message": "no file"}})
        with mock.patch.object(team_setup, "hc", return_value=(3, "", missing)):
            self.assertIsNone(m.read("/home/u/.claude/CLAUDE.md"))

    def test_crlf_file_keeps_crlf_and_blank_line(self):
        home = tempfile.mkdtemp()
        m = self.machine(home)
        p = os.path.join(home, ".claude", "CLAUDE.md")
        os.makedirs(os.path.dirname(p))
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write("# top\r\n\r\n# bottom\r\n")
        team_setup.put_block(m, ".claude/CLAUDE.md", team_setup.BEGIN + "\nnote\n" + team_setup.END + "\n", False)
        with open(p, encoding="utf-8", newline="") as f:
            text = f.read()
        self.assertNotIn("\n", text.replace("\r\n", ""))
        team_setup.strip_block(m, ".claude/CLAUDE.md")
        with open(p, encoding="utf-8", newline="") as f:
            self.assertEqual(f.read(), "# top\r\n\r\n# bottom\r\n")

    def test_hmsg_dir_must_be_a_plain_name(self):
        for bad in ("", ".", "..", ".local/bin", "D:/tools", "/tmp/x"):
            plan = json.loads(json.dumps(team_setup.EXAMPLE))
            plan["hmsg_dir"] = bad
            p = os.path.join(tempfile.mkdtemp(), "team.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump(plan, f)
            with self.assertRaises(SystemExit, msg=bad):
                team_setup.load_plan(p)

    def test_non_ascii_python_uses_py_launcher(self):
        m = team_setup.Machine("pc", {"prefix": ""}, "pc")
        m._facts = {"home": "C:\\Users\\권", "os": "nt", "python": "C:\\Users\\권\\AppData\\Local\\Programs\\Python\\python.exe",
                    "path": "C:\\Users\\권\\.local\\bin", "py": True, "tools": {}, "dirs": {}}
        lay = team_setup.hmsg_layout(m)
        self.assertIn("py -3 ", lay["shims"]["C:/Users/권/.hmsg/bin/hmsg.cmd"])
        self.assertIn("MSYS_NO_PATHCONV=1", lay["shims"]["C:/Users/권/.hmsg/bin/hmsg"])
        m._facts["py"] = False
        with self.assertRaises(SystemExit):
            team_setup.hmsg_layout(m)

    def test_claude_and_powershell_commands_differ_without_local_bin(self):
        m = team_setup.Machine("pc", {"prefix": ""}, "pc")
        m._facts = {"home": "C:\\Users\\kim", "os": "nt", "python": "C:\\Python312\\python.exe", "path": "C:\\Windows",
                    "py": True, "tools": {}, "dirs": {}}
        lay = team_setup.hmsg_layout(m)
        self.assertEqual((lay["cmd"], lay["cmd_sh"]), ("C:/Users/kim/.hmsg/bin/hmsg.cmd", "C:/Users/kim/.hmsg/bin/hmsg"))


class RelayFixesTest(HmsgTest):
    def test_lost_ack_does_not_deliver_twice(self):
        oid = "f" * 32
        msg = {"oid": oid, "to": "agy-gpu-1", "text": "once", "ts": time.time(), "from": {"machine": "gpu", "term": "", "name": "x"}}
        fake = FakeHc([term("gpu/t5", "agy-gpu-1", "antigravity")], remote_outbox={"gpu": {oid: msg}})
        real = fake.__call__

        def no_ack(args, timeout=40, stdin=None):
            if args[0] == "exec" and args[-2] == "_ack":
                return 1, "", "timeout"
            return real(args, timeout, stdin)
        r = hmsg.Relay(self.cfg(), hc_fn=no_ack)
        r.tick()
        r.down.clear()
        r.collect()
        self.assertEqual(len(os.listdir(hmsg.path("mail"))), 1)

    def test_claude_recipient_gets_the_git_bash_command(self):
        cfg = self.cfg()
        cfg["machines"]["pc"].update({"cmd": "C:/u/.hmsg/bin/hmsg.cmd", "cmd_sh": "C:/u/.hmsg/bin/hmsg"})
        r = hmsg.Relay(cfg, hc_fn=FakeHc([]))
        m = {"id": 1, "from": {"name": "agy-pc-1"}}
        self.assertIn("C:/u/.hmsg/bin/hmsg read 1", r.notice("pc", [m], "claude"))
        self.assertIn("C:/u/.hmsg/bin/hmsg.cmd read 1", r.notice("pc", [m], "agy"))

    def test_send_file(self):
        p = os.path.join(self.tmp, "long.txt")
        with open(p, "w", encoding="utf-8") as f:
            f.write("line 1\n줄 2\n")
        with mock.patch.dict(os.environ, {"HC_TERMINAL_ID": ""}):
            hmsg.cmd_send(["someone", "--file", p])
        sent = [hmsg.jload(os.path.join(hmsg.path("outbox"), f)) for f in os.listdir(hmsg.path("outbox"))]
        self.assertEqual(sent[0]["text"], "line 1\n줄 2")


class TempWorkerTest(unittest.TestCase):
    """teamctl temp: the head's temporary workers (no Herdr: hc is a fake, files go to a temp folder)."""

    SID = "11111111-2222-3333-4444-555555555555"
    PERM = "99999999-8888-7777-6666-555555555555"

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.roster = {"head": {"name": "head", "machine": "pc", "dir": self.tmp}, "remote_control": False,
                       "machines": {"pc": {"prefix": "", "hmsg_cmd": "hmsg"}},
                       "workers": [{"name": "claude-pc-1", "tool": "claude", "machine": "pc", "dir": self.tmp, "model": "opus"},
                                   {"name": "agy-pc-1", "tool": "agy", "machine": "pc", "dir": self.tmp}]}
        self.paths = {"ROSTER": os.path.join(self.tmp, "roster.json"), "STATE": os.path.join(self.tmp, ".state.json"),
                      "JOBS": os.path.join(self.tmp, "jobs")}
        teamctl.jsave(self.paths["ROSTER"], self.roster)
        teamctl.jsave(self.paths["STATE"], {"ids": {"claude-pc-1": self.PERM}})
        os.makedirs(os.path.join(self.paths["JOBS"], "j1"))
        open(os.path.join(self.paths["JOBS"], "j1", "log.md"), "w").close()
        self.calls = []
        self.patches = [mock.patch.object(teamctl, k, v) for k, v in self.paths.items()]
        self.patches += [mock.patch.object(teamctl, "hc", side_effect=self.fake_hc),
                         mock.patch.object(teamctl, "name_tab"), mock.patch.object(teamctl.time, "sleep")]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def fake_hc(self, args, stdin=None, timeout=60):
        self.calls.append(args)
        if args[0] == "get":
            return 1, "", "gone"
        return 0, "{}", ""

    def add(self, *args):
        teamctl.temp_add(list(args))
        return teamctl.state().get("temp", {})

    def test_refusals(self):
        for args in (["claude", "pc", "j1"],                                   # no --why
                     ["claude", "pc", "j1", "--why", "short"],                 # --why too short
                     ["codex", "pc", "j1", "--why", "x" * 30],                 # tool whose session can't be deleted
                     ["claude", "mars", "j1", "--why", "x" * 30],              # unknown machine
                     ["claude", "pc", "j9", "--why", "x" * 30],                # no such job
                     ["copilot", "pc", "j1", "--why", "x" * 30]):              # no trusted copilot folder
            with self.subTest(args=args), self.assertRaises(SystemExit):
                teamctl.temp_add(args)
        self.assertFalse(any(c[0] == "run" for c in self.calls))

    def test_add_records_names_logs_and_caps(self):
        cur = self.add("claude", "pc", "j1", "--why", "each task babysits a long run for hours")
        self.assertEqual(list(cur), ["tmp-claude-pc-1"])
        t = cur["tmp-claude-pc-1"]
        self.assertRegex(t["sid"], teamctl.UUID_RE)
        self.assertEqual((t["dir"], t["model"], t["job"]), (self.tmp, "opus", "j1"))
        run = [c for c in self.calls if c[0] == "run"][0]
        self.assertIn("--session-id", run)
        self.assertIn(t["sid"], run)
        self.assertNotIn("--keep", run)
        self.assertIn("TEMPORARY", open(os.path.join(self.tmp, ".team", "tmp-claude-pc-1.prompt.md")).read())
        self.assertIn("TEMP tmp-claude-pc-1 added", open(os.path.join(self.paths["JOBS"], "j1", "log.md")).read())
        self.assertEqual(teamctl.worker("tmp-claude-pc-1")[0]["tool"], "claude")
        self.add("claude", "pc", "j1", "--why", "each task babysits a long run for hours")
        cur = self.add("agy", "pc", "j1", "--why", "each task babysits a long run for hours")
        self.assertEqual(sorted(cur), ["tmp-agy-pc-1", "tmp-claude-pc-1", "tmp-claude-pc-2"])
        with self.assertRaises(SystemExit):  # temp.max defaults to 3
            teamctl.temp_add(["agy", "pc", "j1", "--why", "x" * 30])
        r = dict(self.roster, temp={"max": 0})
        teamctl.jsave(self.paths["ROSTER"], r)
        with self.assertRaises(SystemExit):
            teamctl.temp_add(["agy", "pc", "j1", "--why", "x" * 30])

    def test_rm_deletes_only_the_temp_conversation(self):
        home = os.path.join(self.tmp, "home")
        proj = os.path.join(home, ".claude", "projects", "-w")
        os.makedirs(os.path.join(proj, self.SID, "subagents"))
        for f in (f"{self.SID}.jsonl", f"{self.PERM}.jsonl", "other.jsonl"):
            open(os.path.join(proj, f), "w").close()
        deep = os.path.join(home, ".claude", "a", "b", "c")
        os.makedirs(deep)
        open(os.path.join(deep, f"{self.SID}.json"), "w").close()  # deeper than 3 levels: left alone
        st = teamctl.state()
        st["temp"] = {"tmp-claude-pc-1": {"tool": "claude", "machine": "pc", "dir": self.tmp, "job": "j1",
                                          "sid": self.SID, "started": time.time()},
                      "tmp-claude-pc-2": {"tool": "claude", "machine": "pc", "dir": self.tmp, "job": "j1",
                                          "sid": self.PERM, "started": time.time()}}
        teamctl.jsave(self.paths["STATE"], st)
        with mock.patch.dict(os.environ, {"HOME": home, "USERPROFILE": home}):
            teamctl.temp_rm(["--job", "j1"])
            teamctl.temp_rm(["claude-pc-1"])  # a permanent worker: refused
        left = sorted(os.listdir(proj))
        self.assertEqual(left, sorted(["other.jsonl", f"{self.PERM}.jsonl"]))
        self.assertTrue(os.path.exists(os.path.join(deep, f"{self.SID}.json")))
        self.assertEqual(teamctl.state().get("temp"), {})
        self.assertEqual(teamctl.state()["ids"], {"claude-pc-1": self.PERM})
        log = open(os.path.join(self.paths["JOBS"], "j1", "log.md")).read()
        self.assertIn("belongs to a permanent worker: nothing deleted", log)
        self.assertIn(f"conversation {self.SID} deleted (2 paths)", log)

    def test_plan_rejects_tmp_names_and_bad_temp(self):
        base = {"hub": "pc", "head": {"name": "head"}, "workers": []}
        for plan in (dict(base, workers=[{"name": "tmp-x", "tool": "agy", "machine": "pc"}]),
                     dict(base, temp={"max": -1}), dict(base, temp={"dirs": ["x"]})):
            p = os.path.join(self.tmp, "team.json")
            team_setup.jsave(p, plan) if hasattr(team_setup, "jsave") else open(p, "w").write(json.dumps(plan))
            with self.subTest(plan=plan), self.assertRaises(SystemExit):
                team_setup.load_plan(p)
