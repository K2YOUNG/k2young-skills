#!/usr/bin/env python3
"""team_setup: build a permanent team of coding agents in the Herdr app (a head plus workers), with hmsg for
messages between Claude, agy, Copilot and Codex. Runs on the hub: the always-on machine where the Herdr app's
core runs and where the head will live. Standard library only, Python 3.8+, macOS, Linux and Windows.

  team_setup.py doctor                 what is installed here and on the machines Herdr reaches
  team_setup.py example                print an example team plan (team.json)
  team_setup.py apply team.json        install hmsg, the notes and hooks for each agent, the relay and the head
                                       [--dry-run] [--no-notes] [--no-hooks]
  team_setup.py status [team.json]     relay, directory and team status
  team_setup.py start-head team.json   start (or resume) the head again in its Team space
  team_setup.py uninstall team.json    remove hmsg, the notes and the relay [--keep-hmsg]; the head's folder stays
"""
import datetime
import hashlib
import json
import re
import shlex
import os
import shutil
import subprocess
import sys
import time
import uuid

IS_WIN = os.name == "nt"
HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
NO_WINDOW = 0x08000000 if IS_WIN else 0
TOOLS = ("claude", "agy", "copilot", "codex")
NOTE_FILES = {"claude": ".claude/CLAUDE.md", "agy": ".gemini/GEMINI.md",
              "copilot": ".copilot/copilot-instructions.md", "codex": ".codex/AGENTS.md"}
BEGIN, END = "<!-- BEGIN herdr-team hmsg -->", "<!-- END herdr-team hmsg -->"
# Hooks that let Claude Code, agy and Copilot see "[hmsg] #N" inside a running turn instead of a typed notice.
HOOK_FILES = {"claude": ".claude/settings.json", "agy": ".gemini/config/hooks.json"}
STAMP = datetime.date.today().strftime("%Y%m%d")
START_TASK = ("Start your team: run ./teamctl status, then ./teamctl up if any worker is gone, and tell me in two lines "
              "who is on the team and whether any worker is waiting for me (for example at a folder-trust question).")

EXAMPLE = {
    "hub": "pc",
    "remote_control": False,
    "head": {"name": "head", "dir": "~/team-head", "model": "opus"},
    "machines": {"pc": {"prefix": ""}},
    "workers": [
        {"name": "claude-pc-1", "tool": "claude", "machine": "pc", "dir": "~/team", "model": "opus", "good_at": "code, careful reasoning, reviews"},
        {"name": "claude-pc-2", "tool": "claude", "machine": "pc", "dir": "~/team", "model": "opus", "good_at": "code, careful reasoning, reviews"},
        {"name": "agy-pc-1", "tool": "agy", "machine": "pc", "dir": "~/team", "good_at": "reading, research, long documents, bulk work"},
    ],
}


def say(*a):
    print(*a, flush=True)


def die(msg):
    print(msg, file=sys.stderr)
    sys.exit(1)


def run(argv, stdin=None, timeout=90):
    try:
        r = subprocess.run(argv, input=None if stdin is None else stdin.encode("utf-8"), capture_output=True,
                           timeout=timeout, creationflags=NO_WINDOW)
        return r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"
    except OSError as e:
        return 127, "", str(e)


def which(name):
    p = shutil.which(name)
    if not p and IS_WIN:
        la = os.environ.get("LOCALAPPDATA", "")
        for c in (os.path.join(la, "Programs", "Herdr", f"{name}.exe"), os.path.join(la, "Programs", "Herdr", "bin", f"{name}.exe")):
            if os.path.exists(c):
                return c
    return p


def hc(args, stdin=None, timeout=90):
    return run([which("hc") or "hc"] + args, stdin=stdin, timeout=timeout)


def app_do(cmd, **kw):
    app = which("herdr-app") or die("herdr-app not found: run this on the machine where the Herdr app is installed.")
    argv = [app, "do", cmd]
    for k, v in kw.items():
        if v is None:
            continue
        v = ("true" if v else "false") if isinstance(v, bool) else (json.dumps(v) if isinstance(v, (list, dict)) else str(v))
        argv += [f"--{k}", v]
    code, out, err = run(argv)
    try:
        data = json.loads(out) if out.strip() else {}
    except ValueError:
        data = {}
    if code != 0 or (isinstance(data, dict) and data.get("error")):
        die(f"herdr-app do {cmd} failed: {(out or err).strip()[:400]}")
    return data


def fwd(p):
    return p.replace("\\", "/")


def jload(p, default=None):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def jdump(obj):
    return json.dumps(obj, indent=2, ensure_ascii=False) + "\n"


def read_text(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


# ---------------------------------------------------------------- machines

class Machine:
    """One machine of the team, seen from the hub: this computer (prefix '') or one Herdr reaches (hc machine)."""

    def __init__(self, name, spec, hub):
        self.name, self.spec = name, spec
        self.prefix = spec.get("prefix", "" if name == hub else name)
        self.local = self.prefix == ""
        self._facts = None

    def on(self):
        return [] if self.local else ["--on", self.prefix]

    def facts(self):
        """home, os, python and which agent tools and config folders exist there."""
        if self._facts:
            return self._facts
        probe = ("import json,os,shutil,sys;h=os.path.expanduser('~');"
                 "print(json.dumps({'home':h,'os':os.name,'python':sys.executable,'path':os.environ.get('PATH',''),"
                 "'py':bool(shutil.which('py')),'tools':{t:bool(shutil.which(t)) for t in %r},"
                 "'dirs':{t:os.path.isdir(os.path.join(h,d.split('/')[0])) for t,d in %r.items()}}))" % (TOOLS, NOTE_FILES))
        if self.local:
            code, out, err = hc(["exec", "--", sys.executable, "-c", probe])  # the core's environment (PATH agents see)
            if code != 0:
                code, out, err = run([sys.executable, "-c", probe])
        else:
            code, out, err = hc(["exec"] + self.on() + ["--", self.spec.get("python", "python3"), "-c", probe])
        if code != 0:
            die(f"Cannot reach {self.name} through Herdr ({(err or out).strip()[:200]}). Check `hc machine ls`.")
        self._facts = json.loads(out.strip().splitlines()[-1])
        if not self.local and self.spec.get("python"):
            self._facts["python"] = self.spec["python"]
        return self._facts

    @property
    def windows(self):
        return self.facts()["os"] == "nt"

    def home(self, *rel):
        return fwd(os.path.join(self.facts()["home"], *rel)) if self.windows else "/".join([self.facts()["home"]] + list(rel))

    def expand(self, p):
        if p.startswith(("~/", "~\\")):
            return self.home(fwd(p[2:]))
        return self.facts()["home"] if p == "~" else fwd(p)

    def read(self, p):
        """The file's text, or None if it does not exist. Any other failure stops: never treat it as empty."""
        if self.local:
            try:
                with open(p, encoding="utf-8", newline="") as f:
                    return f.read()
            except FileNotFoundError:
                return None
            except UnicodeDecodeError:
                die(f"{p} is not UTF-8 text (saved as UTF-16 by PowerShell?). Save it as UTF-8 and run again.")
            except OSError as e:
                die(f"Cannot read {p}: {e}")
        code, out, err = hc(["file", "read"] + self.on() + [p])
        if code == 0:
            return out
        try:
            kind = json.loads(err or out).get("error", {}).get("kind")
        except Exception:
            kind = None
        if kind == "not_found":
            return None
        die(f"Cannot read {p} on {self.name}: {(err or out).strip()[:200]}")

    def isdir(self, p):
        code, out, _ = self.exec([self.facts()["python"], "-c", "import os,sys;print(os.path.isdir(sys.argv[1]))", p])
        return out.strip() == "True"

    def write(self, p, text, dry=False):
        if dry:
            say(f"    would write {p} on {self.name} ({len(text)} chars)")
            return
        if self.local:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8", newline="") as f:
                f.write(text)
            return
        code, _, err = hc(["file", "write"] + self.on() + [p], stdin=text)
        if code != 0:
            die(f"Could not write {p} on {self.name}: {err.strip()[:200]}")

    def exec(self, argv):
        if self.local:
            return run(argv)
        return hc(["exec"] + self.on() + ["--"] + argv)

    def chmod_x(self, p):
        if not self.windows:
            if self.local:
                os.chmod(p, 0o755)
            else:
                self.exec(["chmod", "+x", p])


def machines_of(plan):
    hub = plan["hub"]
    specs = dict(plan.get("machines") or {})
    specs.setdefault(hub, {"prefix": ""})
    return {n: Machine(n, s, hub) for n, s in specs.items()}


def load_plan(p):
    plan = jload(p) or die(f"No team plan at {p}. Write one (see `team_setup.py example`).")
    for k in ("hub", "head", "workers"):
        if k not in plan:
            die(f"team.json needs '{k}'.")
    names = [plan["head"]["name"]] + [w["name"] for w in plan["workers"]]
    for n in names:
        if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,31}", n) or re.fullmatch(r"t[0-9a-z]{1,3}", n):
            die(f"Name {n!r}: use 1-32 of a-z 0-9 - _ . starting with a letter or digit (Herdr's rule), not shaped like t7.")
    if len(set(names)) != len(names):
        die("Names must be unique.")
    if any(n.startswith("tmp-") for n in names):
        die("Names starting with tmp- are kept for the head's temporary workers.")
    temp = plan.get("temp") or {}
    if not isinstance(temp, dict) or not isinstance(temp.get("max", 3), int) or temp.get("max", 3) < 0 \
            or not isinstance(temp.get("dirs", {}), dict):
        die('temp must look like {"max": 3, "max_hours": 12, "dirs": {"machine/tool": "folder"}} (max 0 turns temporary workers off).')
    if not re.fullmatch(r"\.?[A-Za-z0-9][A-Za-z0-9_-]*", plan.get("hmsg_dir", ".hmsg")):
        die("hmsg_dir must be a plain folder name in the home folder, like .hmsg")
    ms = machines_of(plan)
    for w in plan["workers"]:
        if w["machine"] not in ms:
            die(f"{w['name']}: machine {w['machine']} is not in 'machines'.")
        if w["tool"] not in TOOLS:
            die(f"{w['name']}: tool must be one of {', '.join(TOOLS)}.")
    return plan, ms


# ---------------------------------------------------------------- doctor

def cmd_doctor(args):
    say(f"This computer: {sys.platform}, Python {sys.version.split()[0]} ({sys.executable})")
    for t in ("hc", "herdr-app") + TOOLS:
        say(f"  {t:10} {which(t) or '-- not found'}")
    if not which("hc"):
        say("\nInstall the Herdr app first (it brings hc). See references/windows.md on Windows.")
        return
    code, out, _ = hc(["machine", "ls"])
    try:
        ms = json.loads(out).get("machines", []) if code == 0 else []
    except Exception:
        ms = []
    say("\nMachines this Herdr core reaches: " + (", ".join(f"{m['name']} ({m.get('state')})" for m in ms) or "none (one-machine team)"))
    for m in ms:
        if m.get("state") != "connected":
            continue
        mm = Machine(m["name"], {"prefix": m["name"]}, hub="")
        code, out, err = hc(["exec", "--on", m["name"], "--", "python3", "-c", "import sys;print(sys.version.split()[0])"])
        say(f"  {m['name']}: python3 {'ok ' + out.strip() if code == 0 else 'NOT FOUND (needed there)'}")
        if code == 0:
            f = mm.facts()
            say(f"    tools: {', '.join(t for t, ok in f['tools'].items() if ok) or 'none on PATH'}")


# ---------------------------------------------------------------- apply

def hmsg_layout(m, folder=".hmsg"):
    """Where hmsg lives on a machine and the command its agents run."""
    base = m.home(folder)
    py = fwd(m.facts()["python"]) if m.windows else m.facts()["python"]
    script = f"{base}/bin/hmsg.py"
    if not m.windows:
        sh = f'#!/bin/sh\n# herdr-team\nexec "{py}" "{script}" "$@"\n'
        return {"base": base, "script": script, "python": py, "cmd": f"{base}/bin/hmsg", "cmd_sh": f"{base}/bin/hmsg",
                "shims": {f"{base}/bin/hmsg": sh}}
    # cmd.exe reads .cmd files in the OEM code page: a python path with Korean letters would break, so use `py -3`.
    if py.isascii():
        cmd_py = f'"{py}"'
    elif m.facts().get("py"):
        cmd_py = "py -3"
    else:
        die(f"{m.name}: Python's path has non-ASCII letters and the `py` launcher is missing. Install Python from "
            "python.org with the py launcher, and run apply again.")
    # Git Bash: keep arguments like /tmp/x as they are (no MSYS path conversion) when calling Windows python.
    sh_head = "#!/bin/sh\n# herdr-team\nexport MSYS_NO_PATHCONV=1 MSYS2_ARG_CONV_EXCL='*'\n"
    shims = {f"{base}/bin/hmsg.cmd": f'@echo off\r\nrem herdr-team\r\n{cmd_py} "%~dp0hmsg.py" %*\r\n',
             f"{base}/bin/hmsg": sh_head + f'exec "{py}" "$(dirname "$0")/hmsg.py" "$@"\n'}
    local_bin = m.home(".local", "bin")
    on_path = folder == ".hmsg" and any(fwd(p).rstrip("/").lower() == local_bin.lower() for p in m.facts()["path"].split(";"))
    if on_path:  # Claude Code's own folder, already on PATH: plain `hmsg` works in PowerShell and Git Bash
        shims.update({f"{local_bin}/hmsg.cmd": f'@echo off\r\nrem herdr-team\r\n{cmd_py} "{script}" %*\r\n',
                      f"{local_bin}/hmsg": sh_head + f'exec "{py}" "{script}" "$@"\n'})
        cmd = cmd_sh = "hmsg"
    elif " " not in base:
        cmd, cmd_sh = f"{base}/bin/hmsg.cmd", f"{base}/bin/hmsg"  # PowerShell/cmd agents, and Claude in Git Bash
    else:
        die(f"{m.name}: the home folder has a space and {local_bin} is not on PATH. Add {local_bin} to PATH "
            "(Windows Settings > Environment Variables), restart the Herdr app, and run apply again.")
    return {"base": base, "script": script, "python": py, "cmd": cmd, "cmd_sh": cmd_sh, "shims": shims}


def put_block(m, rel, block, dry):
    p = m.home(rel)
    old = m.read(p)
    text = old or ""
    nl = "\r\n" if "\r\n" in text else "\n"
    block = block.replace("\r\n", "\n").strip("\n").replace("\n", nl)
    if BEGIN in text and END in text:
        a, rest = text.split(BEGIN, 1)
        new = a + block + rest.split(END, 1)[1]
    else:
        new = (text.rstrip("\r\n") + nl + nl if text.strip() else "") + block + nl
    if new == old:
        return
    if old is not None and not dry and m.read(p + f".bak-herdr-team-{STAMP}") is None:
        m.write(p + f".bak-herdr-team-{STAMP}", old)
    m.write(p, new, dry)
    say(f"    note added to {p}")


def hook_tag(base):
    """A name per hmsg folder, so two installs (hmsg_dir) never touch each other's agy group or Copilot file."""
    folder = os.path.basename(base.rstrip("/")) or ".hmsg"
    if folder == ".hmsg":
        return "herdr-team-hmsg"
    slug = re.sub(r"[^a-z0-9]+", "-", folder.lower()).strip("-") or "x"
    return f"herdr-team-hmsg-{slug}-{hashlib.sha1(folder.encode('utf-8')).hexdigest()[:8]}"  # distinct per exact name


def hook_commands(m, L):
    """The exact hook commands for this install: found again by equality on uninstall or the next apply."""
    if m.windows:  # Claude Code and agy hooks run in Git Bash there; Copilot also gets a PowerShell form
        q = lambda x: f'"{x}"' if " " in x else x
    else:
        q = shlex.quote
    sh = lambda tool: f"{q(L['cmd_sh'])} hook {tool}"
    ps = "& '" + L["cmd"].replace("'", "''") + "' hook copilot"
    return {"claude": sh("claude"), "agy": sh("agy") if not m.windows else f"{q(L['cmd'])} hook agy",
            "copilot_bash": sh("copilot"), "copilot_ps": ps}


def edit_json(m, rel, change, dry):
    """Read a JSON file on machine m, apply change(obj) -> obj or None (delete), back it up once, write it."""
    p = m.home(rel)
    old = m.read(p)
    try:
        obj = json.loads(old) if old and old.strip() else {}
    except ValueError:
        say(f"    {p} is not plain JSON; hooks not changed there (add them by hand, see SKILL.md)")
        return
    before = json.loads(json.dumps(obj))  # change() edits in place: keep a copy to see whether anything changed
    new = change(obj)
    if (new is None and old is None) or new == before and old is not None:
        return
    text = None if new is None else json.dumps(new, indent=2) + "\n"
    if new is not None and old is not None and not dry and m.read(p + f".bak-herdr-team-{STAMP}") is None:
        m.write(p + f".bak-herdr-team-{STAMP}", old)  # deleting a file of our own needs no backup
    if new is None:
        if not dry:
            m.exec([m.facts()["python"], "-c", "import os,sys;os.remove(sys.argv[1])", p])
        say(f"    hook removed: {p}")
    else:
        m.write(p, text, dry)
        say(f"    hook {'set in' if old is not None else 'added:'} {p}")


def put_hooks(m, L, dry, remove=False):
    """Add (or remove) the hmsg hook for each agent tool on m. Only our own entry is touched: a sibling hook in
    the same Claude group, other agy groups and other Copilot files stay as they are."""
    f = m.facts()
    present = lambda t: f["tools"].get(t) or f["dirs"].get(t)
    cmds, tag = hook_commands(m, L), hook_tag(L["base"])
    if (remove or present("claude")) and (not remove or m.read(m.home(HOOK_FILES["claude"])) is not None):
        def claude(obj):
            hooks = obj.setdefault("hooks", {})
            for ev in ("PostToolUse", "UserPromptSubmit"):
                groups = []
                for g in hooks.get(ev, []):
                    kept = [h for h in g.get("hooks", []) if h.get("command") != cmds["claude"]]
                    if kept or not g.get("hooks"):
                        groups.append(dict(g, hooks=kept) if kept != g.get("hooks") else g)
                if not remove:
                    groups.append({"hooks": [{"type": "command", "command": cmds["claude"], "timeout": 10}]})
                if groups:
                    hooks[ev] = groups
                else:
                    hooks.pop(ev, None)
            if not hooks:
                obj.pop("hooks", None)
            return obj
        edit_json(m, HOOK_FILES["claude"], claude, dry)
    if (remove or present("agy")) and (not remove or m.read(m.home(HOOK_FILES["agy"])) is not None):
        def agy(obj):
            owned = lambda g: g == {"PreInvocation": [{"command": cmds["agy"], "timeout": 10, "type": "command"}]}
            if tag in obj and not owned(obj[tag]):
                say(f"    {HOOK_FILES['agy']}: group {tag} holds another command; left alone")
                return obj
            obj.pop(tag, None)
            if not remove:
                obj[tag] = {"PreInvocation": [{"command": cmds["agy"], "timeout": 10, "type": "command"}]}
            return obj
        edit_json(m, HOOK_FILES["agy"], agy, dry)
    rel = f".copilot/hooks/{tag}.json"
    if (remove or present("copilot")) and (not remove or m.read(m.home(rel)) is not None):
        # Copilot discards userPromptSubmitted output, so only postToolUse can add context.
        spec = {"type": "command", "bash": cmds["copilot_bash"], "powershell": cmds["copilot_ps"], "timeoutSec": 10}
        doc = {"version": 1, "hooks": {"postToolUse": [spec]}}
        def copilot(obj):
            if obj and obj != doc:  # the file must be exactly what we write, or it is not ours
                say(f"    {rel} is not the file herdr-team wrote; left alone")
                return obj
            return None if remove else doc
        edit_json(m, rel, copilot, dry)


def strip_block(m, rel):
    p = m.home(rel)
    text = m.read(p)
    if not text or BEGIN not in text or END not in text:
        return
    nl = "\r\n" if "\r\n" in text else "\n"
    a, rest = text.split(BEGIN, 1)
    before, after = a.rstrip("\r\n"), rest.split(END, 1)[1].lstrip("\r\n")
    new = before + (nl + nl if before and after else "") + after
    new = new.rstrip("\r\n") + nl if new.strip() else ""
    m.write(p, new)
    say(f"    note removed from {p}")


def head_argv(plan, sid, resume):
    h = plan["head"]
    model = ["--model", h["model"]] if h.get("model") else []
    rc = ["--remote-control", h["name"]] if plan.get("remote_control") else []
    if resume:
        return ["claude"] + model + ["--resume", sid, "-n", h["name"]] + rc
    return ["claude"] + model + ["--session-id", sid, "-n", h["name"]] + rc


def cmd_apply(args):
    if not args:
        die("Usage: team_setup.py apply team.json [--dry-run] [--no-notes] [--no-hooks]")
    dry, no_notes, no_hooks = "--dry-run" in args, "--no-notes" in args, "--no-hooks" in args
    plan, ms = load_plan(args[0])
    hub = ms[plan["hub"]]
    if not hub.local:
        die("Run apply on the hub (the machine whose 'prefix' is empty).")
    if not which("hc"):
        die("hc not found. Install the Herdr app first.")
    say(f"Team plan: head {plan['head']['name']} on {hub.name}; workers: "
        + ", ".join(f"{w['name']} ({w['tool']}@{w['machine']})" for w in plan["workers"]))
    used = {hub.name} | {w["machine"] for w in plan["workers"]}

    # 0. every machine first: reachable, supported, and no foreign folder where hmsg would go
    lay = {}
    for n in sorted(used):
        m = ms[n]
        if not m.local and m.windows:
            die(f"{n} is a Windows machine reached through Herdr: not supported yet. Put its workers on the hub "
                "or on a macOS/Linux machine.")
        lay[n] = L = hmsg_layout(m, plan.get("hmsg_dir", ".hmsg"))
        if m.isdir(L["base"]) and m.read(f"{L['base']}/.herdr-team") is None:
            die(f"{n}: {L['base']} already exists and was not made by herdr-team. Set \"hmsg_dir\" in team.json "
                "to another folder name (for example .hmsg-team), or move that folder away.")

    # 1. hmsg on every machine of the team
    for n in sorted(used):
        m, L = ms[n], lay[n]
        say(f"  {n}: hmsg in {L['base']} (agents there run: {L['cmd']}" + ("" if L["cmd_sh"] == L["cmd"] else f"; Claude: {L['cmd_sh']}") + ")")
        m.write(f"{L['base']}/.herdr-team", "made by herdr-team; uninstall removes this folder\n", dry)
        m.write(L["script"], read_text(os.path.join(HERE, "hmsg.py")), dry)
        m.write(f"{L['base']}/bin/hmsg_codex.py", read_text(os.path.join(HERE, "hmsg_codex.py")), dry)
        for p, text in L["shims"].items():
            m.write(p, text, dry)
            if not dry:
                m.chmod_x(p)
        cfg = {"machine": n, "hub": hub.name, "cmd": L["cmd"], "cmd_sh": L["cmd_sh"]}
        m.write(f"{L['base']}/config.json", jdump(cfg), dry)
    hub_cfg = {"machine": hub.name, "hub": hub.name, "cmd": lay[hub.name]["cmd"], "cmd_sh": lay[hub.name]["cmd_sh"],
               "machines": {n: {"prefix": ms[n].prefix, "home": lay[n]["base"], "python": lay[n]["python"],
                                "cmd": lay[n]["cmd"], "cmd_sh": lay[n]["cmd_sh"]} for n in sorted(used)},
               "installed_shims": {n: sorted(lay[n]["shims"]) for n in sorted(used)}}
    hub.write(f"{lay[hub.name]['base']}/config.json", jdump(hub_cfg), dry)

    # 2. the messaging note in each agent tool's own instructions file
    if not no_notes:
        for n in sorted(used):
            m = ms[n]
            f = m.facts()
            for tool, rel in NOTE_FILES.items():
                if not (f["tools"].get(tool) or f["dirs"].get(tool)):
                    continue
                tpl = "block-claude.md" if tool == "claude" else "block-agent.md"
                cmd = lay[n]["cmd_sh"] if tool == "claude" else lay[n]["cmd"]  # Claude runs Git Bash on Windows
                put_block(m, rel, read_text(os.path.join(SKILL, "templates", tpl)).replace("{hmsg}", cmd), dry)

    # 2b. the hook that shows "[hmsg] #N" inside a running Claude, agy or Copilot turn
    if not no_hooks:
        for n in sorted(used):
            put_hooks(ms[n], lay[n], dry)

    # 3. the relay, hidden, on the hub
    relay = plan.get("relay_name", "hmsg-relay")
    relay_argv = [lay[hub.name]["python"], lay[hub.name]["script"], "relay"]
    if dry:
        say(f"  would start the relay: {' '.join(relay_argv)}")
    else:
        hc(["kill", relay])
        hc(["rm", relay])
        code, _, err = hc(["run", "--bg", "--keep", "--no-parent", "--no-notify", "--name", relay, "--"] + relay_argv)
        say(f"  relay started (hidden terminal {relay})" if code == 0 else f"  relay FAILED to start: {err.strip()[:200]}")

    # 4. the head's folder
    h = plan["head"]
    hdir = hub.expand(h.get("dir", "~/team-head"))
    say(f"  head folder: {hdir}")
    state_p = f"{hdir}/.state.json"
    old_state = jload(state_p, {}) if not dry else {}
    head_sid = (old_state or {}).get("head") or str(uuid.uuid4())
    spaces = (old_state or {}).get("spaces", {})
    workers = []
    for w in plan["workers"]:
        m = ms[w["machine"]]
        workers.append({**{k: v for k, v in w.items() if k != "good_at"}, "dir": m.expand(w.get("dir", "~/team"))})
    roster = {"head": {"name": h["name"], "machine": hub.name, "dir": hdir},
              "remote_control": bool(plan.get("remote_control")),
              "hmsg_py": lay[hub.name]["script"],
              "relay": {"name": relay, "argv": relay_argv},
              "machines": {n: {"prefix": ms[n].prefix, "python": lay[n]["python"], "hmsg_cmd": lay[n]["cmd"], "hmsg_cmd_sh": lay[n]["cmd_sh"],
                               "space": spaces.get(n)} for n in sorted(used)},
              "temp": {**(plan.get("temp") or {}), "dirs": {k: ms[k.split("/")[0]].expand(v) if k.split("/")[0] in ms else v
                                                            for k, v in ((plan.get("temp") or {}).get("dirs") or {}).items()}},
              "workers": workers}
    table = "\n".join(f"| {w['name']} | {w['tool']} | {w['machine']} | {w.get('good_at', '')} |" for w in plan["workers"])
    notes = ""
    if any(m != hub.name for m in used):
        notes = " Machines other than " + hub.name + " are reached through Herdr; heavy work belongs where the person says."
    rc_note = " and over Remote Control" if plan.get("remote_control") else ""
    head_md = (read_text(os.path.join(SKILL, "templates", "head-CLAUDE.md"))
               .replace("{head}", h["name"]).replace("{head_machine}", hub.name).replace("{head_dir}", hdir)
               .replace("{rc_note}", rc_note).replace("{team_table}", table).replace("{machine_notes}", notes)
               .replace("{hmsg}", lay[hub.name]["cmd_sh"]))
    hub.write(f"{hdir}/CLAUDE.md", head_md, dry)
    hub.write(f"{hdir}/teamctl.py", read_text(os.path.join(HERE, "teamctl.py")), dry)
    py = lay[hub.name]["python"]
    hub.write(f"{hdir}/teamctl", "#!/bin/sh\nexport MSYS_NO_PATHCONV=1 MSYS2_ARG_CONV_EXCL='*'\n"
              f'exec "{py}" "$(dirname "$0")/teamctl.py" "$@"\n', dry)
    if hub.windows:
        hub.write(f"{hdir}/teamctl.cmd", f'@echo off\r\n"{py}" "%~dp0teamctl.py" %*\r\n', dry)
    if not dry:
        hub.chmod_x(f"{hdir}/teamctl")
    for w in workers:
        m = ms[w["machine"]]
        m.write(f"{w['dir']}/.team/results/.keep", "", dry)

    if dry:
        say("\nDry run: nothing was changed. Run again without --dry-run.")
        return

    # 5. a Team space on each machine, the head as the hub space's first tab
    if not spaces.get(hub.name):
        r = app_do("space.new", name="Team", folder=hdir, tab=h["name"], argv=head_argv(plan, head_sid, False), focus=True,
                   task=START_TASK)
        spaces[hub.name] = r.get("space")
        say(f"  Team space created on {hub.name}; the head is starting in it")
    else:
        say(f"  Team space on {hub.name} already exists ({spaces[hub.name]}); start the head with start-head if it is not running")
    for n in sorted(used - {hub.name}):
        if not spaces.get(n):
            r = app_do("space.new", name="Team", folder=ms[n].expand("~"), machine=ms[n].prefix, focus=False)
            spaces[n] = r.get("space")
            say(f"  Team space created on {n}")
    for n in roster["machines"]:
        roster["machines"][n]["space"] = spaces.get(n)
    hub.write(f"{hdir}/roster.json", jdump(roster))
    st = jload(state_p, {}) or {}
    st.update({"head": head_sid, "spaces": spaces})
    st.setdefault("ids", {})
    hub.write(state_p, jdump(st))
    say(f"\nDone. In the Herdr app, open the Team space: the head ({h['name']}) asks to trust {hdir} the first time;"
        f" answer it there. The head then runs `./teamctl up`, which starts the workers as its children."
        f" Workers may ask to trust their folder too: answer each in its tab.")


def cmd_start_head(args):
    plan, ms = load_plan(args[0] if args else die("Usage: team_setup.py start-head team.json"))
    hub = ms[plan["hub"]]
    hdir = hub.expand(plan["head"].get("dir", "~/team-head"))
    st = jload(f"{hdir}/.state.json", {}) or die("No .state.json in the head folder: run apply first.")
    space = st.get("spaces", {}).get(hub.name) or die("No Team space recorded: run apply first.")
    r = app_do("tab.new", space=space, name=plan["head"]["name"], folder=hdir,
               argv=head_argv(plan, st["head"], True), focus=True, task=START_TASK)
    say(f"Head resumed in a new tab of the Team space ({r.get('terminal')}). If the old head tab is still open, close it.")


def cmd_status(args):
    plan = load_plan(args[0])[0] if args else {}
    folder, relay = plan.get("hmsg_dir", ".hmsg"), plan.get("relay_name", "hmsg-relay")
    code, out, _ = hc(["get", relay, "--json"])
    try:
        live = code == 0 and json.loads(out).get("state") == "live"
    except Exception:
        live = False
    say(f"relay terminal: {'running' if live else 'NOT running (run apply again, or start-head and ask the head)'}")
    cfg = jload(os.path.join(os.path.expanduser("~"), folder, "config.json"))
    if cfg:
        code, out, err = run([sys.executable, os.path.join(os.path.expanduser("~"), folder, "bin", "hmsg.py"), "status"])
        say(out.strip() or err.strip())
    if args:
        plan, ms = load_plan(args[0])
        hdir = ms[plan["hub"]].expand(plan["head"].get("dir", "~/team-head"))
        code, out, err = run([sys.executable, f"{hdir}/teamctl.py", "status"])
        say(out.strip() or err.strip())


def cmd_uninstall(args):
    if not args:
        die("Usage: team_setup.py uninstall team.json [--keep-hmsg]")
    plan, ms = load_plan(args[0])
    hub = ms[plan["hub"]]
    used = {hub.name} | {w["machine"] for w in plan["workers"]}
    folder, relay = plan.get("hmsg_dir", ".hmsg"), plan.get("relay_name", "hmsg-relay")
    hc(["kill", relay])
    hc(["rm", relay])
    say("  relay stopped")
    hub_cfg = jload(hub.home(folder, "config.json"), {}) or {}
    for n in sorted(used):
        m = ms[n]
        for rel in NOTE_FILES.values():
            strip_block(m, rel)
        base = m.home(folder)
        spec = (hub_cfg.get("machines") or {}).get(n, {})
        lay_n = {"base": base, "cmd": spec.get("cmd", f"{base}/bin/hmsg"), "cmd_sh": spec.get("cmd_sh", f"{base}/bin/hmsg")}
        put_hooks(m, lay_n, False, remove=True)
        if "--keep-hmsg" in args:
            continue
        for p in (hub_cfg.get("installed_shims") or {}).get(n, []):
            if f"/{folder}/" in p:
                continue
            # a launcher outside the hmsg folder (e.g. ~/.local/bin/hmsg): only if it is still ours
            text = m.read(p)
            if text is not None and "herdr-team" in text:
                m.exec([m.facts()["python"], "-c", "import os,sys;os.remove(sys.argv[1])", p])
        base = m.home(folder)
        if m.read(f"{base}/.herdr-team") is None:
            say(f"  {n}: {base} has no herdr-team mark; left alone")
            continue
        code, _, err = m.exec([m.facts()["python"], "-c", "import shutil,sys;shutil.rmtree(sys.argv[1])", base])
        say(f"  {n}: hmsg removed ({base})" if code == 0 else f"  {n}: could not remove {base}: {err.strip()[:200]}")
    say("The head's folder, the workers' folders, the Team spaces and every conversation are left as they are."
        " Close the Team spaces in the Herdr app if you no longer want them.")


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help", "help"):
        print(__doc__)
        return
    cmd, args = sys.argv[1], sys.argv[2:]
    if cmd == "example":
        print(jdump(EXAMPLE), end="")
        return
    fn = {"doctor": cmd_doctor, "apply": cmd_apply, "status": cmd_status, "start-head": cmd_start_head,
          "uninstall": cmd_uninstall}.get(cmd) or die(f"Unknown command {cmd}. team_setup.py --help")
    fn(args)


if __name__ == "__main__":
    main()
