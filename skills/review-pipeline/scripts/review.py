#!/usr/bin/env python3
"""Review pipeline: hand a project to several AI reviewers at once and collect their reports.

Commands
  intake <folder | file.zip | file.plugin | GitHub link> [--name NAME]
      Make a run folder (~/ReviewRuns/<name>-<time>), find or fetch the source, and take the
      round-1 snapshot that reviewers get. Secret-looking files never go into a snapshot.
  run <run-folder> --lenses bugs,structure[,security,simulation] | --lenses verify --findings FILE
      [--reviewers auto|openbot|direct|all|NAME,NAME] [--scope TEXT] [--context TEXT] [--round N]
      Send each lens to each reviewer in parallel and wait for all of them. Reviewers only ever
      get a copy. Rounds after the first snapshot the source as it is now and add
      REVIEW-FIX.diff (every change since round 1).
  reviewers               Which reviewers can be reached right now.
  status <run-folder>     What has run so far.
  package <run-folder>    Zip the fixed source next to the run (for .zip and .plugin inputs).
"""

import argparse
import concurrent.futures as cf
import datetime as dt
import difflib
import fnmatch
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
LENS_DIR = SKILL_DIR / "lenses"

def _merge(base, extra):
    for key, value in extra.items():
        base[key] = _merge(dict(base.get(key) or {}), value) if isinstance(value, dict) else value
    return base


# Defaults ship with the skill; your own settings (OpenBot agent names, a reviewer host) go in a
# file outside it, so updating the skill never overwrites them.
USER_CONFIG = Path(os.environ.get("REVIEW_PIPELINE_CONFIG")
                   or Path.home() / ".config" / "second-opinion" / "review-pipeline.json")
CONFIG = json.loads((SKILL_DIR / "reviewers.json").read_text())
if USER_CONFIG.exists():
    CONFIG = _merge(CONFIG, json.loads(USER_CONFIG.read_text()))

DIRECT_LABELS = {
    "codex": "Codex (OpenAI, direct)",
    "gemini": "Gemini (Google, direct)",
    "claude": "Claude (Anthropic, separate CLI)",
}

# What a reviewer never needs to see.
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".next", ".turbo", ".cache",
             "coverage", ".pytest_cache", ".mypy_cache", "dist", "build", "target", "__MACOSX"}
SKIP_FILES = {".DS_Store", "Thumbs.db"}
SKIP_SUFFIXES = {".pyc", ".pyo"}
# Secret-looking files stay home: they are left out of every snapshot, by name.
SECRET_PATTERNS = [".env", ".env.*", "*.pem", "*.key", "*.p12", "*.pfx", "*.keystore", "id_rsa*",
                   "id_ed25519*", "id_ecdsa*", ".npmrc", ".pypirc", ".netrc", "credentials*.json",
                   "*service-account*.json", "*serviceaccount*.json", "oauth_creds.json", "auth.json",
                   "token.json", "secrets.json", "secrets.yaml", "secrets.yml", "secrets.toml"]
SECRET_OK = {".env.example", ".env.sample", ".env.template"}
MAX_FILE_BYTES = 5 * 1024 * 1024


def expand(path):
    return Path(os.path.expanduser(str(path)))


RUNS = expand(CONFIG["runs_folder"])


def die(message, code=2):
    print(message, file=sys.stderr)
    sys.exit(code)


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "project"


def now():
    return dt.datetime.now().isoformat(timespec="seconds")


# ---------------------------------------------------------------- files, snapshots, diffs

def is_secret(name):
    return name not in SECRET_OK and any(fnmatch.fnmatch(name, p) for p in SECRET_PATTERNS)


def walk(root, keep_secrets=False):
    """Files a reviewer should see, plus what was held back (secrets) or skipped (too large)."""
    files, held, large = [], [], []
    root = Path(root)
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames
                             if d not in SKIP_DIRS and not os.path.islink(os.path.join(dirpath, d)))
        for name in sorted(filenames):
            full = Path(dirpath) / name
            rel = full.relative_to(root)
            if name in SKIP_FILES or full.suffix in SKIP_SUFFIXES or full.is_symlink():
                continue
            if not keep_secrets and is_secret(name):
                held.append(str(rel))
                continue
            try:
                size = full.stat().st_size
            except OSError:
                continue
            if size > MAX_FILE_BYTES:
                large.append(str(rel))
                continue
            files.append((rel, full))
    return files, held, large


def make_snapshot(root, zip_path, extra=None, keep_secrets=False):
    files, held, large = walk(root, keep_secrets)
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for rel, full in files:
            z.write(full, str(rel))
        for name, text in (extra or {}).items():
            z.writestr(name, text)
    return {"files": len(files), "held_back_secrets": held, "skipped_large": large,
            "bytes": zip_path.stat().st_size}


def safe_extract(zip_path, dest):
    """Unzip without letting any entry land outside dest (no absolute paths, no ../, no symlinks)."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    base = dest.resolve()
    with zipfile.ZipFile(zip_path) as z:
        for member in z.infolist():
            if member.filename.startswith("__MACOSX/"):
                continue
            if ((member.external_attr >> 16) & 0o170000) == 0o120000:
                continue
            target = (dest / member.filename).resolve()
            if target != base and base not in target.parents:
                continue
            if member.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(member) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out)


def read_lines(path):
    if path is None:
        return []
    data = path.read_bytes()
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    lines = text.splitlines(True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    return lines


def tree_diff(old_root, new_root):
    old = {str(r): f for r, f in walk(old_root)[0]}
    new = {str(r): f for r, f in walk(new_root)[0]}
    out = []
    for rel in sorted(set(old) | set(new)):
        a, b = old.get(rel), new.get(rel)
        if a and b and a.read_bytes() == b.read_bytes():
            continue
        la, lb = read_lines(a), read_lines(b)
        if la is None or lb is None:
            out.append(f"Binary file changed: {rel}\n")
            continue
        out.extend(difflib.unified_diff(la, lb, f"a/{rel}" if a else "/dev/null",
                                        f"b/{rel}" if b else "/dev/null"))
    return "".join(out)


# ---------------------------------------------------------------- run record

def load_run(run_dir):
    path = Path(run_dir) / "run.json"
    if not path.exists():
        die(f"No run here: {run_dir} (start one with: review.py intake <source>)")
    return json.loads(path.read_text())


def save_run(run_dir, run):
    tmp = Path(run_dir) / "run.json.tmp"
    tmp.write_text(json.dumps(run, indent=2))
    tmp.replace(Path(run_dir) / "run.json")


def git_info(source):
    def git(*args):
        r = subprocess.run(["git", "-C", str(source), *args], capture_output=True, text=True)
        return r.stdout.strip() if r.returncode == 0 else None
    head = git("rev-parse", "HEAD")
    if head is None:
        return None
    dirty = git("status", "--porcelain")
    return {"head": head, "branch": git("rev-parse", "--abbrev-ref", "HEAD"),
            "uncommitted_files": len(dirty.splitlines()) if dirty else 0}


# ---------------------------------------------------------------- intake

def cmd_intake(a):
    src = a.source.strip()
    gh = (re.match(r"^(?:https?://)?(?:www\.)?github\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?(?:[/#?].*)?$", src)
          or re.match(r"^git@github\.com:([\w.-]+)/([\w.-]+?)(?:\.git)?$", src))
    path = None
    if gh:
        kind, name = "github", a.name or gh.group(2)
    else:
        path = expand(src).resolve()
        if path.is_dir():
            kind, name = "folder", a.name or path.name
        elif path.is_file() and zipfile.is_zipfile(path):
            kind, name = "zip", a.name or path.stem
        else:
            die(f"Not a folder, a .zip/.plugin file, or a GitHub link: {src}")

    run_dir = RUNS / f"{slug(name)}-{dt.datetime.now().strftime('%Y%m%d-%H%M')}"
    if run_dir.exists():
        run_dir = run_dir.with_name(f"{run_dir.name}-{os.getpid()}")
    run_dir.mkdir(parents=True)

    if kind == "github":
        source = run_dir / "source"
        r = subprocess.run(["gh", "repo", "clone", f"{gh.group(1)}/{gh.group(2)}", str(source)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            shutil.rmtree(run_dir, ignore_errors=True)
            die(f"Couldn't clone {src}: {r.stderr.strip()}")
    elif kind == "zip":
        source = run_dir / "source"
        safe_extract(path, source)
    else:
        source = path

    snap = make_snapshot(source, run_dir / "snapshots" / "round-1.zip")
    safe_extract(run_dir / "snapshots" / "round-1.zip", run_dir / "baseline")
    run = {"name": name, "kind": kind, "origin": src if gh else str(path), "source": str(source),
           "extension": path.suffix if kind == "zip" else None, "created": now(),
           "git": git_info(source), "snapshot": snap, "rounds": {}}
    save_run(run_dir, run)

    print(f"run folder: {run_dir}")
    print(f"source ({kind}): {source}")
    print(f"snapshot: {snap['files']} files, {snap['bytes'] // 1024} KB")
    if run["git"]:
        g = run["git"]
        print(f"git: branch {g['branch']}, {g['uncommitted_files']} uncommitted file(s)")
    if snap["held_back_secrets"]:
        print("held back (secret-looking, never sent): " + ", ".join(snap["held_back_secrets"]))
    if snap["skipped_large"]:
        print("skipped (over 5 MB): " + ", ".join(snap["skipped_large"]))


# ---------------------------------------------------------------- reviewers

# The reviewer agents live on one computer (the host in reviewers.json). OpenBot only lets scripts on
# that computer reach them, so another Mac runs OpenBot's tool there over SSH.
HOST = CONFIG["openbot"].get("host") or {}
_where = {}  # filled by openbot_agents(): {"ssh": alias, "home": remote home} when going through the host


def on_host():
    if not HOST.get("computer"):
        return True
    r = subprocess.run(["scutil", "--get", "LocalHostName"], capture_output=True, text=True)
    return r.stdout.strip().lower() == HOST["computer"].lower()


def openbot(args, timeout, input=None):
    """Run OpenBot's command-line tool here, or on the host over SSH when this Mac isn't the host."""
    cli = CONFIG["openbot"]["cli"]
    if not _where.get("ssh"):
        return subprocess.run(["node", str(expand(cli)), *args], input=input, capture_output=True,
                              text=True, timeout=timeout)
    remote = f"PATH={shlex.quote(HOST.get('path', '/usr/local/bin:/usr/bin:/bin'))} " + shlex.join(["node", cli, *args])
    return subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", _where["ssh"], remote],
                          input=input, capture_output=True, text=True, timeout=timeout)


def openbot_agents():
    """Names of OpenBot agents reachable now (Local scripts on), or None and the reason."""
    _where.clear()
    if not CONFIG["openbot"].get("agents"):
        return None, f"no OpenBot reviewer agents are set up (see {USER_CONFIG})"
    if on_host():
        if not expand(CONFIG["openbot"]["cli"]).exists():
            return None, "OpenBot's command-line tool isn't installed"
        if not shutil.which("node"):
            return None, "Node isn't installed, and OpenBot's tool needs it"
    else:
        r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", HOST["ssh"], "echo $HOME"],
                           capture_output=True, text=True, timeout=30)
        if r.returncode != 0 or not r.stdout.strip():
            return None, (f"the reviewer agents live on {HOST['computer']}, and SSH to it "
                          f"('{HOST['ssh']}') failed: {(r.stderr.strip().splitlines() or ['no answer'])[-1]}")
        _where.update(ssh=HOST["ssh"], home=r.stdout.strip())
    try:
        r = openbot(["list", "--json"], timeout=40)
        data = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        return None, "OpenBot didn't answer" + (f" on {HOST['computer']}" if _where else "")
    if not data.get("ok"):
        return None, data.get("error") or "OpenBot can't be reached"
    return {agent["name"].strip().lower(): agent["name"] for agent in data.get("agents", [])}, None


def direct_problem(name):
    tool = {"codex": "codex", "gemini": "agy", "claude": "claude"}[name]
    if not shutil.which(tool):
        return f"{tool} isn't installed"
    if name == "codex":
        r = subprocess.run(["codex", "login", "status"], capture_output=True, text=True)
        if r.returncode != 0:
            return "Codex isn't signed in (run: codex login)"
    return None


def resolve_reviewers(spec):
    """List of (via, name) plus notes about anyone who couldn't be reached."""
    notes, picks = [], []
    wanted = CONFIG["openbot"]["agents"]
    direct = CONFIG["direct"]["reviewers"]
    reachable, why = openbot_agents()

    def from_openbot(names):
        found = []
        for n in names:
            if reachable and n.strip().lower() in reachable:
                found.append(("openbot", reachable[n.strip().lower()]))
            else:
                notes.append(f"OpenBot agent '{n}' isn't reachable"
                              f" ({why or 'is Local scripts on for it?'}).")
        return found

    if spec == "auto":
        picks = from_openbot(wanted) if reachable else []
        if not picks:
            notes.clear()
            notes.append(f"OpenBot not used ({why or 'no reviewer agent has Local scripts on'}); "
                         "using the direct tools instead.")
            picks = [("direct", d) for d in direct]
    elif spec == "openbot":
        picks = from_openbot(wanted)
    elif spec == "direct":
        picks = [("direct", d) for d in direct]
    elif spec == "all":
        picks = from_openbot(wanted) + [("direct", d) for d in direct]
    else:
        for item in (x.strip() for x in spec.split(",")):
            if not item:
                continue
            if item.lower() in DIRECT_LABELS:
                picks.append(("direct", item.lower()))
            else:
                picks += from_openbot([item])
    usable = []
    for via, name in picks:
        problem = direct_problem(name) if via == "direct" else None
        if problem:
            notes.append(f"{DIRECT_LABELS[name]} skipped: {problem}.")
        else:
            usable.append((via, name))
    return usable, notes


def label(via, name):
    return DIRECT_LABELS[name] if via == "direct" else f"{name} (OpenBot)"


def cmd_reviewers(_a):
    reachable, why = openbot_agents()
    if not CONFIG["openbot"].get("agents"):
        print("OpenBot: not set up (optional; see the README).")
    elif reachable is None:
        print(f"OpenBot: not reachable ({why}).")
    else:
        wanted = CONFIG["openbot"]["agents"]
        where = f" (on {HOST['computer']}, over SSH)" if _where else ""
        print(f"OpenBot agents with Local scripts on{where}: " + (", ".join(reachable.values()) or "none"))
        missing = [n for n in wanted if n.lower() not in reachable]
        if missing:
            print("Reviewer agents not reachable (turn on Local scripts): " + ", ".join(missing))
    for name in CONFIG["direct"]["reviewers"]:
        problem = direct_problem(name)
        print(f"{DIRECT_LABELS[name]}: {'ready' if not problem else problem}")
    key_env = CONFIG["direct"].get("claude_api_key_env")
    if key_env:
        print(f"Separate Claude bills to: {'API credits (' + key_env + ' is set)' if os.environ.get(key_env) else 'your Claude subscription (' + key_env + ' not set)'}")


# ---------------------------------------------------------------- running one review

def tail(path, n=25):
    try:
        return "".join(Path(path).read_text(errors="replace").splitlines(True)[-n:])
    except OSError:
        return ""


def run_direct(job):
    work = job["work"]
    shutil.rmtree(work, ignore_errors=True)
    safe_extract(job["snapshot"], work)
    brief = job["brief"].read_text()
    report, log = job["report"], job["log"]
    minutes = CONFIG["direct"]["timeout_minutes"]
    env = os.environ.copy()
    env.pop("CLAUDECODE", None)  # lets a separate Claude start inside this one
    name = job["name"]
    with open(log, "w") as logf:
        if name == "codex":
            cmd = ["codex", "exec", "-s", "workspace-write", "--skip-git-repo-check", "-C", str(work),
                   "-o", str(report), "-"]
            r = subprocess.run(cmd, input=brief, stdout=logf, stderr=subprocess.STDOUT, text=True,
                               timeout=minutes * 60, env=env)
        elif name == "gemini":
            # Auto mode inside a throwaway copy: edits stay in the copy, commands run in agy's sandbox.
            cmd = ["agy", "--disable-slash-commands", "--print-timeout", f"{minutes}m", "--mode", "auto",
                   "-p", brief]
            with open(report, "w") as out:
                r = subprocess.run(cmd, cwd=work, stdin=subprocess.DEVNULL, stdout=out, stderr=logf,
                                   timeout=minutes * 60 + 60, env=env)
        else:  # claude: read and search only
            cmd = ["claude", "-p", "--no-session-persistence", "--permission-mode", "dontAsk",
                   "--allowedTools", "Read Grep Glob Bash(git diff:*) Bash(git log:*) Bash(git show:*) Bash(ls:*)",
                   "--output-format", "text"]
            key_env = CONFIG["direct"].get("claude_api_key_env")
            if key_env and os.environ.get(key_env):
                env["ANTHROPIC_API_KEY"] = os.environ[key_env]
                cmd.insert(2, "--bare")
            with open(report, "w") as out:
                r = subprocess.run(cmd, cwd=work, input=brief, stdout=out, stderr=logf, text=True,
                                   timeout=minutes * 60, env=env)
    if r.returncode == 0 and report.exists() and report.read_text().strip():
        return "done", ""
    note = tail(log, 8).strip() or f"exit code {r.returncode}, no answer"
    if "authentication" in note.lower() and name == "gemini":
        note = "Gemini isn't signed in (run agy in a terminal and sign in with Google). " + note
    return "failed", note


def run_openbot(job):
    agent = job["name"]
    timeout = CONFIG["openbot"]["timeout"]
    minutes = int(re.sub(r"\D", "", timeout) or 45) * (60 if timeout.endswith("h") else 1)
    with open(job["log"], "w") as logf:
        if CONFIG["openbot"].get("new_chat_per_lens", True):
            r = openbot(["agent", "new-chat", agent, "--json"], timeout=60)
            logf.write(f"new-chat: {r.stdout.strip()} {r.stderr.strip()}\n")
        r = openbot(["run", agent, "-", "--wait", "--timeout", timeout, "--json", "--id", job["id"]],
                    input=job["brief"].read_text(), timeout=minutes * 60 + 180)
        logf.write(r.stderr)
        try:
            data = json.loads(r.stdout.strip().splitlines()[-1])
        except Exception:
            data = {"exitCode": r.returncode, "error": r.stdout.strip()[-500:] or "no answer"}
        logf.write(json.dumps({k: v for k, v in data.items() if k != "answer"}, indent=2))
    code, answer, delivery = data.get("exitCode", r.returncode), data.get("answer"), data.get("deliveryId")
    if answer:
        job["report"].write_text(answer)
    if code == 0 and answer:
        return "done", ""
    fetch = shlex.join(["node", str(expand(CONFIG["openbot"]["cli"])), "status", agent, str(delivery), "--json"])
    if _where:
        fetch = shlex.join(["ssh", _where["ssh"], f"PATH={HOST.get('path', '')} "
                            + shlex.join(["node", CONFIG["openbot"]["cli"], "status", agent, str(delivery), "--json"])])
    if code == 3:
        return "needs-person", (f"{agent} is waiting for you in OpenBot. Answer there; its result can then "
                                f"be fetched with: {fetch}")
    if code == 4:
        return "timed-out", f"{agent} is still working (delivery {delivery}). Fetch it later with: {fetch}"
    return "failed", data.get("error") or f"exit code {code}"


def run_jobs_in_order(jobs):
    results = []
    for job in jobs:
        start = time.time()
        try:
            state, note = (run_direct if job["via"] == "direct" else run_openbot)(job)
        except subprocess.TimeoutExpired:
            state, note = "timed-out", "no answer before the time limit"
        except Exception as error:  # keep the other reviewers going
            state, note = "failed", f"{type(error).__name__}: {error}"
        if state == "done" and job["via"] == "direct":
            shutil.rmtree(job["work"], ignore_errors=True)
        results.append({"lens": job["lens"], "reviewer": job["label"], "via": job["via"], "state": state,
                        "note": note, "seconds": round(time.time() - start),
                        "report": str(job["report"].relative_to(job["run_dir"])),
                        "brief": str(job["brief"].relative_to(job["run_dir"]))})
        print(f"  {state:<12} {job['lens']:<10} {job['label']} ({results[-1]['seconds']}s)", flush=True)
    return results


# ---------------------------------------------------------------- run a round

def cmd_run(a):
    run_dir = expand(a.run_dir).resolve()
    run = load_run(run_dir)
    lenses = [x.strip() for x in a.lenses.split(",") if x.strip()]
    for lens in lenses:
        if lens.startswith("_") or not (LENS_DIR / f"{lens}.md").exists():
            die(f"Unknown lens: {lens}. Known: "
                + ", ".join(p.stem for p in LENS_DIR.glob("*.md") if not p.stem.startswith("_")))
    findings = ""
    if "verify" in lenses:
        if not a.findings:
            die("The verify lens needs --findings FILE (the approved findings to check).")
        findings = expand(a.findings).read_text()

    n = a.round or (max((int(k) for k in run["rounds"]), default=0) + 1)
    round_dir = run_dir / f"round-{n}"
    snap_path = run_dir / "snapshots" / f"round-{n}.zip"
    if not snap_path.exists():
        diff = tree_diff(run_dir / "baseline", Path(run["source"]))
        (run_dir / "snapshots" / f"round-{n}.diff").write_text(diff)
        make_snapshot(Path(run["source"]), snap_path,
                      {"REVIEW-FIX.diff": diff or "(no changes since the first round)\n"})
        print(f"snapshot for round {n}: {snap_path} ({diff.count(chr(10) + '+++ ')} file(s) changed since round 1)")

    reviewers, notes = resolve_reviewers(a.reviewers)
    for note in notes:
        print("note: " + note)
    if not reviewers:
        die("No reviewer can be reached. Run: review.py reviewers", 3)

    shared_zip = None
    if any(via == "openbot" for via, _ in reviewers):
        rel = Path(run_dir.name) / f"round-{n}.zip"
        if _where:  # the agents read the zip on the host, so copy it there
            folder = CONFIG["openbot"]["shared_folder"].replace("~", _where["home"], 1)
            shared_zip = Path(folder) / rel
            r = subprocess.run(["ssh", "-o", "BatchMode=yes", _where["ssh"],
                                shlex.join(["mkdir", "-p", str(shared_zip.parent)])], capture_output=True, text=True)
            r = r if r.returncode else subprocess.run(
                ["scp", "-q", "-o", "BatchMode=yes", str(snap_path), f"{_where['ssh']}:{shared_zip}"],
                capture_output=True, text=True)
            if r.returncode:
                die(f"Couldn't copy the snapshot to {HOST['computer']}: {r.stderr.strip()}", 3)
        else:
            shared_zip = expand(CONFIG["openbot"]["shared_folder"]) / rel
            shared_zip.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(snap_path, shared_zip)

    frame = (LENS_DIR / "_frame.md").read_text()
    stamp = int(time.time())
    queues = {}  # one queue per reviewer: an OpenBot agent takes its lenses one after another
    for lens in lenses:
        lens_text = (LENS_DIR / f"{lens}.md").read_text().replace("{{findings}}", findings)
        for via, name in reviewers:
            key = f"{lens}.{slug(name)}"
            if via == "direct":
                location = ("Your current working folder is a copy of the project made only for this review. "
                            "Nothing you do there affects the real project, so you may run the code and its "
                            "tests there if your tools allow.")
            else:
                location = (f"The project is in this zip file: {shared_zip}\n"
                            "Unzip it into a new, empty folder of your own and work only in that copy. You may "
                            "run the code and its tests there. Don't change anything outside that folder.")
            brief = (frame.replace("{{project}}", run["name"])
                     .replace("{{context}}", a.context or "(not given: work it out from the README and the code)")
                     .replace("{{scope}}", a.scope or "the whole project")
                     .replace("{{location}}", location)
                     .replace("{{lens}}", lens_text))
            for sub in ("briefs", "logs", lens):
                (round_dir / sub).mkdir(parents=True, exist_ok=True)
            brief_path = round_dir / "briefs" / f"{key}.md"
            brief_path.write_text(brief)
            job = {"run_dir": run_dir, "lens": lens, "via": via, "name": name, "label": label(via, name),
                   "brief": brief_path, "report": round_dir / lens / f"{slug(name)}.md",
                   "log": round_dir / "logs" / f"{key}.log", "work": round_dir / "work" / key,
                   "snapshot": snap_path, "id": f"review-{run_dir.name}-r{n}-{key}-{stamp}"}
            queue_key = f"openbot:{name}" if via == "openbot" else f"direct:{key}"
            queues.setdefault(queue_key, []).append(job)

    started = time.time()
    print(f"round {n}: {', '.join(lenses)} with {len(reviewers)} reviewer(s), "
          f"{sum(len(q) for q in queues.values())} review(s) in parallel. This usually takes 2 to 15 minutes.",
          flush=True)
    results = []
    with cf.ThreadPoolExecutor(max_workers=min(12, len(queues))) as pool:
        for batch in pool.map(run_jobs_in_order, queues.values()):
            results.extend(batch)
    results.sort(key=lambda r: (lenses.index(r["lens"]), r["reviewer"]))

    # One file with every report, for merging.
    parts = [f"# All reports: {run['name']}, round {n}\n\nLenses: {', '.join(lenses)}. "
             f"Scope: {a.scope or 'the whole project'}.\n"]
    for res in results:
        parts.append(f"\n\n---\n\n## [{res['lens']}] {res['reviewer']}: {res['state']}\n\n")
        report = run_dir / res["report"]
        if report.exists() and report.read_text().strip():
            parts.append(report.read_text().strip() + "\n")
        else:
            parts.append(f"(no report: {res['note']})\n")
    (round_dir / "ALL-REPORTS.md").write_text("".join(parts))

    entry = run["rounds"].get(str(n), {"started": now(), "jobs": []})
    entry["jobs"] = [j for j in entry["jobs"] if j["lens"] not in lenses] + results
    entry.update({"finished": now(), "scope": a.scope, "snapshot": str(snap_path.relative_to(run_dir))})
    run["rounds"][str(n)] = entry
    save_run(run_dir, run)

    done = sum(r["state"] == "done" for r in results)
    print(f"\nround {n} finished in {round((time.time() - started) / 60, 1)} min: {done} of {len(results)} reviews came back.")
    for res in results:
        if res["state"] != "done":
            print(f"  {res['state']}: [{res['lens']}] {res['reviewer']}: {res['note']}")
    print(f"all reports in one file: {round_dir / 'ALL-REPORTS.md'}")
    sys.exit(0 if done else 1)


# ---------------------------------------------------------------- status and packaging

def cmd_status(a):
    run_dir = expand(a.run_dir).resolve()
    run = load_run(run_dir)
    print(f"{run['name']} ({run['kind']}), started {run['created']}")
    print(f"source: {run['source']}")
    for n, entry in sorted(run["rounds"].items(), key=lambda kv: int(kv[0])):
        done = sum(j["state"] == "done" for j in entry["jobs"])
        print(f"round {n}: {done} of {len(entry['jobs'])} reviews back, finished {entry.get('finished')}")
        for j in entry["jobs"]:
            print(f"  {j['state']:<12} {j['lens']:<10} {j['reviewer']}" + (f": {j['note']}" if j["note"] else ""))
    for name in ("MERGED.md", "DECISIONS.md", "FINAL.md"):
        hits = sorted(run_dir.glob(f"**/{name}"))
        for h in hits:
            print(f"{name}: {h}")


def cmd_package(a):
    run_dir = expand(a.run_dir).resolve()
    run = load_run(run_dir)
    if run["kind"] != "zip":
        print(f"Nothing to package: the fixes are already in place in {run['source']}")
        return
    out = run_dir / f"{slug(run['name'])}-reviewed{run.get('extension') or '.zip'}"
    info = make_snapshot(Path(run["source"]), out, keep_secrets=True)
    print(f"packaged {info['files']} files: {out}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("intake")
    s.add_argument("source")
    s.add_argument("--name")
    s = sub.add_parser("run")
    s.add_argument("run_dir")
    s.add_argument("--lenses", required=True)
    s.add_argument("--reviewers", default="auto")
    s.add_argument("--scope")
    s.add_argument("--context")
    s.add_argument("--findings")
    s.add_argument("--round", type=int)
    sub.add_parser("reviewers")
    s = sub.add_parser("status")
    s.add_argument("run_dir")
    s = sub.add_parser("package")
    s.add_argument("run_dir")
    a = p.parse_args()
    {"intake": cmd_intake, "run": cmd_run, "reviewers": cmd_reviewers, "status": cmd_status,
     "package": cmd_package}[a.command](a)


if __name__ == "__main__":
    main()
