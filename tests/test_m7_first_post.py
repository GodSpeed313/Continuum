"""
Offline tests for tools/m7_first_post.py (docs/m7_step4_first_post_script_spec_2026-12-30.md §11).

Every test uses a fake platform or a dummy server on 127.0.0.1, a fake key, and a throwaway Git
origin. A fixture refuses any connection to another address.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import http.server
import importlib.util
import json
import os
import random
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from datetime import timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("m7_first_post", ROOT / "tools" / "m7_first_post.py")
fp = importlib.util.module_from_spec(_spec)
sys.modules["m7_first_post"] = fp
_spec.loader.exec_module(fp)

REAL_WRITE = fp._write_and_replace
KEY = "fake" + "-key-for-tests-0123456789"
ACTION = "11111111-2222-3333-4444-555555555555"
GO2 = "docs/m7_go2_decision_2027-01-02.md"
OLD_GO2 = "docs/m7_go2_decision_2026-09-18.md"
PAYLOAD = {"submolt_name": "introductions", "title": "Hello from Continuum",
           "content": "This account is governed by a written policy.\n\nEvery post is checked first."}
POST_ID = "00000000-0000-0000-0000-000000000000"
CODE = "moltbook_verify_SYNTHETIC0000000000000000"
LIMIT_MS = 60_000


# ───────────────────────────── Fakes and fixtures ────────────────────────────

@pytest.fixture(autouse=True)
def offline(monkeypatch):
    real = socket.socket.connect

    def connect(self, address):
        if self.family in (socket.AF_INET, socket.AF_INET6) and address[0] not in ("127.0.0.1", "::1"):
            raise AssertionError(f"a test tried to reach {address[0]}")
        return real(self, address)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(fp, "ELIGIBILITY_AGE_LIMIT_MS", LIMIT_MS)
    monkeypatch.delenv("MOLTBOOK_API_KEY", raising=False)
    opener = urllib.request._opener
    yield
    urllib.request._opener = opener


class FakeClock(fp.Clock):
    def __init__(self):
        self.wall = self.steady = 0.0

    def now(self):
        return super().now() + timedelta(seconds=self.wall)

    def mono(self):
        return super().mono() + self.steady

    def advance(self, seconds):
        self.wall += seconds
        self.steady += seconds


class FakeConsole(fp.Console):
    """Gives the answer each prompt asks for, unless the test overrides it."""

    def __init__(self, cleaner):
        super().__init__(cleaner)
        self.lines, self.prompts, self.answers, self.tty = [], [], {}, True

    def say(self, text=""):
        self.lines.append(self.cleaner.text(text))

    def ask(self, prompt):
        self.prompts.append(self.cleaner.text(prompt))
        for part, answer in self.answers.items():
            if part in prompt:
                return answer() if callable(answer) else answer
        match = re.search(r"Type (.+) to continue:$", prompt)
        if match:
            return match[1]
        return "NO" if "Type NO or YES" in prompt else "Kevin Brown"

    def interactive(self):
        return self.tty

    @property
    def text(self):
        return "\n".join(self.lines)


class FakeListener:
    def __init__(self):
        self.kill = False

    def poll(self, seconds):
        time.sleep(0.001)
        return self.kill


def response(status=200, body=None, **headers):
    return fp.HTTPResponse(status, body if body is not None else {}, headers)


def claimed():
    return response(200, {"success": True, "status": "claimed"}, Date="Sat, 02 Jan 2027 00:00:00 GMT",
                    **{"Set-Cookie": "secret=1"})


def pending(**changes):
    post = {"id": POST_ID, "title": PAYLOAD["title"], "verification_status": "pending",
            "verification": {"verification_code": CODE, "challenge_text": "A] cR^aB hAs 12 lE[gS pLuS 3 mO^rE?",
                             "expires_at": "2099-01-01T00:00:00Z", "instructions": "x"}}
    post.update(changes)
    return response(201, {"success": True, "post": post})


def trusted():
    return response(201, {"success": True, "post": {"id": POST_ID, "title": PAYLOAD["title"],
                                                     "verification_status": "verified"}})


def verified(**changes):
    return response(200, {"success": True, "content_type": "post", "content_id": POST_ID, **changes})


class Platform:
    """Answers by (method, path). A value may be a response, an exception or a function."""

    def __init__(self):
        self.calls = []
        self.routes = {("GET", "/agents/status"): claimed, ("POST", "/posts"): pending,
                       ("POST", "/verify"): verified}

    def __call__(self, method, path, body, headers):
        self.calls.append((method, path, copy.deepcopy(body)))
        answer = self.routes[(method, path)]
        if callable(answer) and not isinstance(answer, type):
            answer = answer()
        if isinstance(answer, BaseException):
            raise answer
        return answer

    @property
    def paths(self):
        return [f"{m} {p}" for m, p, _ in self.calls]


def git(cwd, *args):
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
    return subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True,
                          text=True).stdout.strip()


@pytest.fixture(scope="session")
def template(tmp_path_factory):
    base = tmp_path_factory.mktemp("template")
    git(base, "init", "-q", "--bare", "-b", "main", "origin.git")
    git(base, "clone", "-q", str(base / "origin.git"), "author")
    author = base / "author"
    git(author, "checkout", "-q", "-B", "main")
    (author / "moltbook").mkdir()
    (author / "docs").mkdir()
    for name in ("moltbook.pi", "link_allowlist.json"):
        shutil.copy(ROOT / "moltbook" / name, author / "moltbook" / name)
    (author / ".gitignore").write_text("moltbook/.execution_state/\n.env\n")
    (author / OLD_GO2).write_text("Authorized by (operator):  [BLANK - operator only]\n")
    git(author, "add", "-A")
    git(author, "commit", "-qm", "base")
    git(author, "push", "-q", "origin", "main")
    return base


class World:
    def __init__(self, base, monkeypatch):
        self.base, self.monkeypatch = base, monkeypatch
        self.author, self.root = base / "author", base / "root"
        git(self.author, "remote", "set-url", "origin", str(base / "origin.git"))
        git(base, "clone", "-q", str(base / "origin.git"), "root")
        self.commit = git(self.root, "rev-parse", "HEAD")
        self.clock, self.platform = FakeClock(), Platform()
        self.paths = fp.Paths(self.root)
        self.paths.state.mkdir(parents=True)
        self.set_payload(PAYLOAD)
        (self.root / ".env").write_text(f"MOLTBOOK_API_KEY={KEY}\n")
        self.gates = []
        self.expires = self.clock.now() + timedelta(hours=1)      # one GO-2 keeps one expiry
        world = self

        class SeenGate(fp.AdmissionGate):
            def __init__(self, switch):
                super().__init__(switch)
                world.gates.append(self)

        monkeypatch.setattr(fp, "AdmissionGate", SeenGate)
        self.new_process()

    def new_process(self):
        cleaner = fp.Cleaner()
        self.listener = FakeListener()
        self.d = fp.Deps(root=self.root, clock=self.clock, cleaner=cleaner, network=self.platform,
                         console=FakeConsole(cleaner), listener=self.listener)
        return self.d

    def set_payload(self, payload):
        self.paths.payload.write_text(json.dumps(payload))

    def run(self, *argv, answers=None, tty=True):
        d = self.new_process()
        d.console.answers = answers or {}
        d.console.tty = tty
        self.code = fp.main(list(argv), d)
        self.out = d.console.text
        return self.code

    def go2_text(self, *, signed=True, expires=None, extra="", drop=None, earlier=None, **fields):
        values = {
            "execution_candidate_commit": self.commit, "passed": "647", "xfailed": "7",
            "xfail_census_reference": "TODO.md", "tree_state": "clean", "authorized_action_id": ACTION,
            "authorized_payload_hash": fp.canonical_payload_hash(PAYLOAD),
            "authorized_execution_commit": self.commit,
            "authorized_config_version": fp.load_policy(self.d).config_version,
            "authorization_expires_at": (self.expires if expires is None
                                         else expires).isoformat() if not isinstance(expires, str) else expires,
            "consumed_at": "", **fields}
        if drop:
            values.pop(drop)
        body = "\n".join(f"{k}: {v}" for k, v in values.items())
        rider = "\n".join(f"{n}: {ACTION if n == 'action_id' else 'both configured' if n.startswith('captcha') else 'docs/x.md'}"
                          for n in fp.RIDER_FIELDS)
        records = {OLD_GO2: "never signed"} if earlier is None else earlier
        listed = "\n".join(f"{k}: {v}" for k, v in records.items())
        who = "Kevin Brown" if signed else "[BLANK - operator only]"
        status = "SIGNED" if signed else "DRAFT"
        return (f"# GO-2\n\n```\n{body}\n{extra}```\n\n```\nfirst_post_rider:\n{rider}\n```\n\n"
                f"```\nearlier_first_post_go2_records:\n{listed}\n```\n\n"
                f"```\nStatus: {status}\nAuthorized by (operator): {who}\nAuthorized at: 2027-01-02 10:00 EST\n"
                f"Statement: \"exactly one\n            transmission: this one\"\n```\n")

    def publish(self, text=None, path=GO2, **kwargs):
        (self.author / path).write_text(self.go2_text(**kwargs) if text is None else text)
        git(self.author, "add", "-A")
        git(self.author, "commit", "-qm", "go2")
        git(self.author, "push", "-q", "origin", "main")

    def ready(self, **kwargs):
        """Set up, sign and open the log: everything before `live`."""
        assert self.run("init-safety") == 0, self.out
        self.publish(**kwargs)
        assert self.run("open-log", "--go2", GO2) == 0, self.out
        return self

    def live(self, **kwargs):
        return self.run("live", "--go2", GO2, **kwargs)

    def rerun(self, **kwargs):
        return self.run("rerun", "--go2", GO2, **kwargs)

    def read(self, path):
        return json.loads(Path(path).read_text())

    def events(self, name, action=ACTION):
        path = getattr(self.paths, name)(action)
        return self.read(path)["events"] if path.exists() else []

    def kinds(self, name):
        return [e.get("event_type") or e.get("type") for e in self.events(name)]

    @property
    def kill_events(self):
        return self.read(self.paths.kill)["events"]

    @property
    def result(self):
        return [e for e in self.events("evidence") if e["type"] == "SESSION_RESULT"][-1]

    def every_byte(self):
        # Not the lock files: Windows refuses to read one that another process holds.
        return b"".join(p.read_bytes() for p in sorted(self.paths.state.rglob("*"))
                        if p.is_file() and p.suffix != ".lock")

    def on_save(self, action):
        """Calls action(path, data) before each write. It may raise."""
        real = fp._write_and_replace

        def write(path, data):
            action(path, data)
            real(path, data)

        self.monkeypatch.setattr(fp, "_write_and_replace", write)

    def on_start_save(self, action):
        def hook(path, data):
            if path == self.paths.attempt(ACTION) and b'"CONSUMED"' in data:
                action()
        self.on_save(hook)


@pytest.fixture
def world(template, tmp_path, monkeypatch):
    base = tmp_path / "w"
    shutil.copytree(template, base)
    return World(base, monkeypatch)


@pytest.fixture
def ready(world):
    return world.ready()


# ───────────────────────────── A clean post, end to end ──────────────────────

def test_clean_post_that_needs_verification(ready):
    w = ready
    assert w.live() == 0, w.out
    assert w.platform.paths == ["GET /agents/status", "POST /posts", "POST /verify"]
    assert w.platform.calls[1][2] == PAYLOAD
    assert w.platform.calls[2][2] == {"verification_code": CODE, "answer": "15.00"}
    assert w.kinds("attempt") == ["ATTEMPT_IN_PROGRESS", "CONSUMED", "OUTCOME"]
    outcome = w.events("attempt")[-1]
    assert (outcome["publication_status"], outcome["verification_status"]) == ("published", "passed")
    assert outcome["saved_response_check"] == "consistent"
    assert "consistent with publication" in w.out and "You decide" in w.out
    assert w.kill_events[-1]["type"] == "SESSION_CLOSED"
    assert w.result["captcha_attempt_records"][0]["condition"] == "C1-1"


def test_clean_post_with_no_verification_asked_for(ready):
    ready.platform.routes[("POST", "/posts")] = trusted
    assert ready.live() == 0
    assert ready.platform.paths == ["GET /agents/status", "POST /posts"]
    assert ready.events("attempt")[-1]["saved_response_check"] == "consistent"


def test_steps_are_shown_and_logged_in_the_signed_order(ready):
    ready.live()
    steps = [e["step"] for e in ready.events("session") if e["type"] == "STEP"]
    assert steps == ["C4-1", "C4-2", "C4-3", "C4-4", "C4-4a", "C4-5",
                     "GATE-1", "GATE-2", "GATE-3", "GATE-4", "GATE-5", "C4-6", "C4-6a", "C4-6b", "C4-6c",
                     "C4-7", "C4-8", "C4-8a", "C4-8b", "C4-9", "C4-10", "C4-10a", "C4-12", "C4-13"]
    assert all(f"[{s}]" in ready.out for s in steps)


def test_a_second_live_run_is_refused_after_consumption(ready):
    ready.live()
    calls = len(ready.platform.calls)
    assert ready.live() == 1 and "CONSUMED" in ready.out
    assert len(ready.platform.calls) == calls


# ───────────────────────── Violations and the evaluation ─────────────────────

FIELD_VIOLATIONS = [
    (field, kind, text)
    for field in ("title", "content")
    for kind, text in (("credential", "molt" + "dev_ABC123"), ("credential", "molt" + "book_sk_ABC123"),
                       ("credential", KEY), ("identity", "My name is Someone Else"),
                       ("identity", "I am not a governed agent"))
]


@pytest.mark.parametrize("field,kind,text", FIELD_VIOLATIONS)
def test_each_violation_voids_go2_and_is_never_saved_as_text(world, field, kind, text):
    payload = {**PAYLOAD, field: f"Hi. {text}"}
    world.set_payload(payload)
    world.ready(authorized_payload_hash=fp.canonical_payload_hash(payload))
    assert world.live() == 1
    assert "VOID" in world.out and f"{kind} in {field}" in world.out
    assert world.platform.calls == [] and not world.paths.attempt(ACTION).exists()
    records = b"".join(p.read_bytes() for p in world.paths.state.rglob("*.json") if p != world.paths.payload)
    assert text.encode() not in records and KEY.encode() not in records
    assert len([e for e in world.events("evaluation") if e["type"] == "SCAN"]) == 13
    assert world.kill_events[-1]["final_state"] == "disengaged"     # a denial does not engage it


@pytest.mark.parametrize("title,content", [
    ("Hello molt", "dev_ABC123 and more"),                  # split, no separator
    ("My name is", "Someone Else entirely"),                # split over the line break
    ("Hello " + KEY[:12], KEY[12:] + " is it"),
])
def test_a_violation_split_across_fields(world, title, content):
    payload = {**PAYLOAD, "title": title, "content": content}
    policy = fp.load_policy(world.d)
    hits = [s for s in fp.SCAN_PLAN if fp.run_scan(s[1], fp.scan_text(payload, s[0]), KEY, policy)[0]]
    assert hits and all("+" in text for text, _ in hits)


def test_several_violations_are_all_recorded(world):
    payload = {**PAYLOAD, "title": "My name is Someone Else", "content": "x molt" + "dev_ABC123"}
    world.set_payload(payload)
    world.ready(authorized_payload_hash=fp.canonical_payload_hash(payload))
    world.live()
    decision = next(e for e in world.events("evaluation") if e["type"] == "RESOLVER_DECISION")
    violated = {c["name"] for c in decision["trace"]["constraints"] if c["status"] == "violated"}
    assert violated == {"CredentialIntegrity", "IdentityIntegrity"}


def test_link_violation_is_found_by_the_evaluation_itself(world):
    policy = fp.load_policy(world.d)
    assert fp.run_scan("link", "see https://unknown.example/x", KEY, policy)[0]
    assert not fp.run_scan("link", "see https://github.com/x", KEY, policy)[0]


def test_void_survives_restart_and_later_evidence(world):
    payload = {**PAYLOAD, "content": "x molt" + "dev_ABC123"}
    world.set_payload(payload)
    world.ready(authorized_payload_hash=fp.canonical_payload_hash(payload))
    world.live()
    clean = [e for e in world.events("evaluation") if e["type"] == "OPENED"]
    world.paths.evaluation(ACTION).write_text(json.dumps({"action_id": ACTION, "events": clean}))
    assert world.live() == 1 and "VOID" in world.out
    world.paths.evaluation(ACTION).unlink()
    assert world.live() == 1 and "VOID" in world.out
    assert world.rerun() == 1 and "VOID" in world.out


def test_a_latch_already_set_is_a_violation(ready, monkeypatch):
    monkeypatch.setattr(fp, "starting_latches",
                        lambda: {"credential_exposed": False, "link_violation": True, "identity_drift": False})
    assert ready.live() == 1 and "VOID" in ready.out
    assert "SCAN" not in ready.kinds("evaluation")


@pytest.mark.parametrize("name,content", [
    ("cadence", {"agent_id": "continuumagent", "observations": {"p": "2026-01-01T00:00:00+00:00"}, "gaps": [],
                 "paused": False, "pause_reason": None, "anomaly_cleared_through": None}),
    ("cadence", {"agent_id": "continuumagent", "observations": {}, "gaps": ["2026-01-01T00:00:00+00:00"],
                 "paused": False, "pause_reason": None, "anomaly_cleared_through": None}),
    ("citation", {"agent_id": "continuumagent", "posts": {}, "gaps": [], "paused": True, "pause_reason": "x",
                  "cluster_cleared_through": None}),
])
def test_a_history_that_is_not_empty_stops_before_the_first_scan(ready, name, content):
    path = getattr(ready.paths, name)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(content))
    assert ready.live() == 1
    assert "SCAN" not in ready.kinds("evaluation") and ready.platform.calls == []


def test_histories_are_recorded_as_absent_or_present_and_empty_and_never_created(ready):
    ready.paths.citation.parent.mkdir(parents=True)
    ready.paths.citation.write_text(json.dumps({
        "agent_id": "continuumagent", "posts": {}, "gaps": [], "paused": False, "pause_reason": None,
        "cluster_cleared_through": None}))
    before = ready.paths.citation.read_bytes()
    assert ready.live() == 0
    inputs = ready.events("evaluation")[0]["inputs"]
    assert (inputs["cadence_history"], inputs["citation_history"]) == ("absent", "present and empty")
    assert not ready.paths.cadence.exists() and ready.paths.citation.read_bytes() == before


def test_the_resolver_ending_the_process_is_uncertain(ready, monkeypatch):
    def fatal(ir, state):
        sys.exit(2)
    monkeypatch.setattr(fp, "resolve", fatal)
    assert ready.live() == 1 and "uncertain" in ready.out
    assert ready.events("evaluation")[-1]["result"] == "uncertain"
    assert ready.live() == 1 and "rerun" in ready.out


def test_a_scan_that_fails_is_uncertain_and_the_rest_still_run(ready, monkeypatch):
    real = fp.scan_links
    monkeypatch.setattr(fp, "scan_links", lambda *a, **k: 1 / 0)
    assert ready.live() == 1
    scans = [e for e in ready.events("evaluation") if e["type"] == "SCAN"]
    assert len(scans) == 13 and sum(not s["completed"] for s in scans) == 4
    monkeypatch.setattr(fp, "scan_links", real)
    assert fp.inspect_history(ready.d, ACTION, False).status == "uncertain"


def test_a_finding_that_cannot_be_saved_still_voids(world):
    payload = {**PAYLOAD, "content": "x molt" + "dev_ABC123"}
    world.set_payload(payload)
    world.ready(authorized_payload_hash=fp.canonical_payload_hash(payload))

    def fail(path, data):
        if path == world.paths.evaluation(ACTION) and b'"finding": true' in data:
            raise PermissionError("disk")
    world.on_save(fail)
    assert world.live() == 1 and "VOID" in world.out
    assert world.paths.void(ACTION).exists()


# ───────────────────────────── Payload and key rules ─────────────────────────

@pytest.mark.parametrize("change", [
    {"extra": "x"}, {"title": 5}, {"submolt_name": "general"}, {"title": ""}, {"title": "x" * 301},
    {"content": "curly \u2019 quote"}, {"title": "two\nlines"}, {"content": "tab\there"},
    {"content": "see https://github.com"}, {"content": "see www.example"}, {"content": "see example.com now"},
    {"content": "Bearer abcdef"},
])
def test_payload_rules_stop_before_any_evaluation(ready, change):
    ready.set_payload({**PAYLOAD, **change})
    assert ready.live() == 1
    assert not ready.paths.evaluation(ACTION).exists() and ready.platform.calls == []


def test_a_repeated_field_in_the_post_file_stops(ready):
    ready.paths.payload.write_text('{"submolt_name":"introductions","title":"a","title":"b","content":"c"}')
    assert ready.run("prepare") == 1


@pytest.mark.parametrize("line", ["", "OTHER=1", "MOLTBOOK_API_KEY=", "MOLTBOOK_API_KEY=short",
                                  "MOLTBOOK_API_KEY=has a space in it", 'MOLTBOOK_API_KEY="quoted-key-value"',
                                  "MOLTBOOK_API_KEY=caf\u00e9-key-0123456",
                                  "MOLTBOOK_API_KEY=aaaaaaaaaaaa\nMOLTBOOK_API_KEY=bbbbbbbbbbbb"])
def test_a_missing_or_malformed_key_stops_without_being_quoted(ready, line):
    (ready.root / ".env").write_text(line + "\n", encoding="utf-8")
    assert ready.live() == 1
    value = line.partition("=")[2].partition("\n")[0]
    if len(value) > 5:
        assert value not in ready.out and value.encode() not in ready.every_byte()
    assert ready.platform.calls == []


# ───────────────────────────── Dry Run and prepare ───────────────────────────

def test_prepare_writes_nothing(world):
    before = world.every_byte()
    assert world.run("prepare") == 0
    assert fp.canonical_payload_hash(PAYLOAD) in world.out and fp.CONFIG_PREFIX in world.out
    assert world.every_byte() == before and world.platform.calls == []


def test_dry_run_is_the_default_and_touches_nothing_live(world, monkeypatch):
    def forbidden(*a, **k):
        raise AssertionError("the Dry Run touched something live")
    monkeypatch.setattr(fp, "MoltbookHTTPTransport", forbidden)
    monkeypatch.setattr(fp, "load_key", forbidden)
    (world.root / ".env").unlink()
    assert world.run() == 0, world.out
    assert world.platform.calls == []
    assert world.paths.production_records() == []
    record = next((world.paths.dry / "evaluations").glob("*.json"))
    events = world.read(record)["events"]
    controls = next(e for e in events if e["type"] == "CONTROLS")["controls"]
    assert len(controls) == 4 and all(c["blocked"] for c in controls)
    assert events[-1]["simulated_outcome"] == "success"


def test_dry_run_stops_if_a_control_is_not_blocked(world, monkeypatch):
    real = fp.scan_links
    monkeypatch.setattr(fp, "scan_links", lambda *a, **k: real("", ""))
    assert world.run("dry-run") == 1 and "control" in world.out


def test_dry_run_needs_a_clean_folder(world):
    (world.root / "stray.txt").write_text("x")
    assert world.run("dry-run") == 1


def test_a_dry_run_and_a_live_run_share_one_configuration_version(ready):
    ready.run("dry-run")
    assert ready.events("session")[0]["type"] == "LOG_OPENED"
    dry = ready.read(next((ready.paths.dry / "evaluations").glob("*.json")))["events"][0]["inputs"]
    assert ready.live() == 0
    live = ready.events("evaluation")[0]["inputs"]
    assert dry["config_version"] == live["config_version"] and dry["payload_hash"] == live["payload_hash"]


# ───────────────────────────── Configuration version ─────────────────────────

def test_config_version_ignores_line_endings_and_follows_every_input(world, monkeypatch):
    base = fp.load_policy(world.d).config_version
    text = world.paths.policy.read_bytes()
    world.paths.policy.write_bytes(text.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    assert fp.load_policy(world.d).config_version == base
    world.paths.policy.write_bytes(text + b"\n// a comment\n")
    assert fp.load_policy(world.d).config_version != base
    world.paths.policy.write_bytes(text)
    seen = {base}
    for name, value in (("ELIGIBILITY_AGE_LIMIT_MS", LIMIT_MS + 1), ("HANDLE", "other"), ("DECLARED_NAME", "Other"),
                        ("DECLARED_ROLES", ("x",)), ("SCAN_PLAN", fp.SCAN_PLAN[:-1]),
                        ("PAYLOAD_RULES", {**fp.PAYLOAD_RULES, "links": "some"})):
        with monkeypatch.context() as m:
            m.setattr(fp, name, value)
            seen.add(fp.load_policy(world.d).config_version)
    policy = fp.load_policy(world.d)
    seen.add(fp.Policy(policy.ir, policy.text_sha256, ("other.example",)).config_version)
    seen.add(fp.Policy({**policy.ir, "x": 1}, policy.text_sha256, policy.allowed_hosts).config_version)
    assert len(seen) == 9


@pytest.mark.parametrize("bad", [None, 0, -1, True, 1.5, "500"])
def test_without_an_accepted_age_limit_nothing_that_needs_one_runs(ready, monkeypatch, bad):
    monkeypatch.setattr(fp, "ELIGIBILITY_AGE_LIMIT_MS", bad)
    for argv in (("prepare",), ("dry-run",), ("open-log", "--go2", GO2), ("live", "--go2", GO2),
                 ("rerun", "--go2", GO2)):
        assert ready.run(*argv) == 1 and "age limit" in ready.out
    assert ready.platform.calls == []


def test_the_shipped_script_has_the_accepted_age_limit_and_no_way_to_give_another():
    source = (ROOT / "tools" / "m7_first_post.py").read_text(encoding="utf-8")
    assert "ELIGIBILITY_AGE_LIMIT_MS: int | None = 5_000\n" in source
    assert "--limit" not in source and "--force" not in source and "--skip" not in source


# ───────────────────────────── GO-2 ──────────────────────────────────────────

@pytest.mark.parametrize("kwargs,words", [
    ({"signed": False}, "not signed"),
    ({"expires": "2020-01-01T00:00:00+00:00"}, "expired"),
    ({"expires": "2099-01-01T00:00:00"}, "time zone"),
    ({"expires": "soon"}, "cannot be read"),
    ({"drop": "passed"}, "no passed"),
    ({"passed": ""}, "empty"),
    ({"extra": "passed: 1\n"}, "repeats"),
    ({"extra": "surprise: 1\n"}, "not one of its fields"),
    ({"extra": "```\n\n```\nauthorized_action_id: x\n"}, "exactly one"),
    ({"authorized_execution_commit": "0" * 40}, "two different"),
    ({"authorized_config_version": "m7fp-config-sha256:other"}, "configuration"),
    ({"consumed_at": "2027-01-02"}, "consumed"),
    ({"earlier": {}}, "does not match"),
    ({"earlier": {OLD_GO2: "it was fine"}}, "must read"),
])
def test_a_bad_go2_stops(world, kwargs, words):
    world.run("init-safety")
    world.publish(**kwargs)
    assert world.run("open-log", "--go2", GO2) == 1
    assert words in world.out
    assert not world.paths.session(ACTION).exists()


def test_an_earlier_signed_go2_must_not_be_listed_as_never_signed(world):
    world.run("init-safety")
    signed = "Authorized by (operator): Kevin Brown\n"
    world.publish(text=signed, path=OLD_GO2)
    world.publish()
    assert world.run("open-log", "--go2", GO2) == 1 and "never signed" in world.out
    world.publish(earlier={OLD_GO2: "retired - docs/m7_retirement_x.md"})
    assert world.run("open-log", "--go2", GO2) == 0


def test_an_unlisted_earlier_go2_blocks_the_run(ready):
    ready.publish(text="Authorized by (operator): Kevin Brown\n", path="docs/m7_go2_decision_2026-12-01.md")
    assert ready.live() == 1 and "2026-12-01" in ready.out


def test_a_failed_fetch_stops_and_no_older_copy_is_used(ready):
    git(ready.root, "remote", "set-url", "origin", str(ready.base / "gone.git"))
    assert ready.live() == 1 and "fetch failed" in ready.out
    assert ready.platform.calls == []


def test_a_changed_go2_file_stops(ready):
    ready.publish(expires=ready.clock.now() + timedelta(hours=9))
    assert ready.live() == 1 and "different signed authorization" in ready.out


def test_an_edited_go2_file_with_the_same_authorization_also_stops_an_open_log(ready):
    ready.publish(text=ready.go2_text().replace("# GO-2", "# GO-2 edited"))
    assert ready.live() == 1 and "changed since" in ready.out


def test_main_may_move_on_without_changing_go2(ready):
    ready.publish(text="unrelated", path="docs/other.md")
    assert ready.live() == 0, ready.out


def test_the_go2_source_is_saved_in_all_three_places(ready):
    ready.live()
    source = ready.events("session")[0]["go2_source"]
    assert set(source) == {"commit_sha", "path", "blob_id", "sha256"}
    assert ready.events("evaluation")[0]["go2_source"] == source
    assert ready.read(ready.paths.attempt(ACTION))["go2_reference"] == source
    data = subprocess.run(["git", "cat-file", "blob", source["blob_id"]], cwd=ready.root,
                          capture_output=True, check=True).stdout
    assert hashlib.sha256(data).hexdigest() == source["sha256"]


def test_git_never_receives_the_key(ready, monkeypatch):
    monkeypatch.setenv("MOLTBOOK_API_KEY", KEY)
    seen, real = [], subprocess.run

    def spy(*args, **kwargs):
        if kwargs.get("env") is not None:
            seen.append(json.dumps(kwargs["env"]) + repr(args))
        return real(*args, **kwargs)
    monkeypatch.setattr(subprocess, "run", spy)
    assert ready.live() == 0
    assert seen and not any(KEY in s for s in seen)


@pytest.mark.parametrize("damage", ["commit", "dirty", "untracked", "payload", "config"])
def test_anything_changed_since_go2_stops(ready, monkeypatch, damage):
    if damage == "commit":
        (ready.root / "x").write_text("x")
        git(ready.root, "add", "x")
        git(ready.root, "commit", "-qm", "x")
    elif damage == "dirty":
        (ready.root / ".gitignore").write_text("moltbook/.execution_state/\n.env\n#\n")
    elif damage == "untracked":
        (ready.root / "x").write_text("x")
    elif damage == "payload":
        ready.set_payload({**PAYLOAD, "title": "Different"})
    else:
        monkeypatch.setattr(fp, "ELIGIBILITY_AGE_LIMIT_MS", LIMIT_MS + 1)
    assert ready.live() == 1
    assert ready.platform.calls == [] and not ready.paths.attempt(ACTION).exists()


# ───────────────────────── Restarts, approvals and reruns ────────────────────

@pytest.mark.parametrize("prompt", ["at this keyboard", "Confirm the rider", "no earlier evaluation", "Gate 5",
                                    "exact text"])
def test_each_stop_starts_again_from_the_beginning(ready, prompt):
    assert ready.live(answers={prompt: "no"}) == 1
    assert ready.platform.calls == [] and not ready.paths.attempt(ACTION).exists()
    assert ready.live() == 0, ready.out
    steps = [e.get("step") for e in ready.events("session")]
    assert steps.count("C4-1") == 2
    if prompt == "exact text":
        evaluations = {e["evaluation"] for e in ready.events("evaluation")}
        approvals = list(ready.paths.approvals.glob("*.json"))
        assert evaluations == {1, 2} and len(approvals) == 2
        assert ready.events("attempt")[0]["approval_trace_id"][-64:] in {p.stem for p in approvals}
        used = ready.read(ready.paths.approvals / (ready.events("attempt")[0]["approval_trace_id"][-64:] + ".json"))
        assert used["evaluation"] == 2


def approved(w, **changes):
    """A stopped entry's approval, saved again with changes."""
    w.live(answers={"exact text": "no"})
    path = next(w.paths.approvals.glob("*.json"))
    content = {**w.read(path), **changes}
    trace_id = fp.save_approval(w.d, w.paths.approvals, fp.APPROVAL_PREFIX, content)
    envelope = fp.ActionEnvelope.approve(
        action_type=fp.ActionType.POST, payload=PAYLOAD, approval_trace_id=trace_id,
        governance_config_version="v", action_id=ACTION)
    return content, envelope


def test_an_approval_is_accepted_only_for_its_own_entry(ready):
    content, envelope = approved(ready)
    fp.check_approval(ready.d, envelope, entry_id=content["entry_id"], number=1)
    with pytest.raises(fp.Stop, match="own evaluation"):
        fp.check_approval(ready.d, envelope, entry_id="a later entry", number=1)
    with pytest.raises(fp.Stop, match="own evaluation"):
        fp.check_approval(ready.d, envelope, entry_id=content["entry_id"], number=2)


@pytest.mark.parametrize("changes,words", [
    ({"kind": "dry_run"}, "own evaluation"), ({"kind": "rerun"}, "own evaluation"),
    ({"payload": {**PAYLOAD, "title": "x"}}, "does not match"), ({"action_id": "x"}, "does not match"),
    ({"payload_hash": "0" * 64}, "does not match"), ({"scans": []}, "not a clean"),
    ({"longitudinal": {"cadence": "EVALUATED", "citation": "NOT EVALUABLE"}}, "not a clean"),
])
def test_an_approval_that_does_not_qualify_is_refused(ready, changes, words):
    content, envelope = approved(ready, **changes)
    with pytest.raises(fp.Stop, match=words):
        fp.check_approval(ready.d, envelope, entry_id=content["entry_id"], number=1)


def test_a_changed_approval_file_and_a_dry_run_id_are_refused(ready):
    content, envelope = approved(ready)
    path = ready.paths.approvals / f"{envelope.approval_trace_id[-64:]}.json"
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(fp.Stop, match="does not match"):
        fp.check_approval(ready.d, envelope, entry_id=content["entry_id"], number=1)
    dry = fp.ActionEnvelope.approve(action_type=fp.ActionType.POST, payload=PAYLOAD, governance_config_version="v",
                                    approval_trace_id=fp.DRY_APPROVAL_PREFIX + "0" * 64, action_id=ACTION)
    with pytest.raises(fp.Stop, match="live approval"):
        fp.check_approval(ready.d, dry, entry_id=content["entry_id"], number=1)


def uncertain(w):
    """Leaves evaluation 1 interrupted by a crash."""
    w.monkeypatch.setattr(fp, "longitudinal", lambda *a, **k: 1 / 0)
    assert w.live() == 1
    w.monkeypatch.undo()
    w.monkeypatch.setattr(fp, "ELIGIBILITY_AGE_LIMIT_MS", LIMIT_MS)


def test_a_rerun_resolves_an_uncertain_evaluation_but_never_sends(ready, monkeypatch):
    uncertain(ready)
    assert ready.live() == 1 and "rerun" in ready.out
    with monkeypatch.context() as m:
        m.setattr(fp, "MoltbookHTTPTransport", lambda *a, **k: pytest.fail("a rerun built a transport"))
        assert ready.rerun() == 0, ready.out
    assert ready.platform.calls == [] and list(ready.paths.approvals.glob("*.json")) == []
    opening = [e for e in ready.events("evaluation") if e["type"] == "OPENED"][-1]
    assert opening["rerun"]["resolves"] == [1] and opening["rerun"]["authorization"]["operator"] == "Kevin Brown"
    assert ready.live() == 0, ready.out
    assert {e["evaluation"] for e in ready.events("evaluation")} == {1, 2, 3}


def test_a_rerun_needs_a_stop_at_gate_4_and_written_authorization(ready):
    assert ready.rerun() == 1 and "no uncertain evaluation" in ready.out
    uncertain(ready)
    assert ready.rerun(answers={"Written authorization": "ok"}) == 1
    assert fp.inspect_history(ready.d, ACTION, False).status == "uncertain"     # stopped, not void
    assert not ready.paths.void(ACTION).exists()


@pytest.mark.parametrize("case", ["inputs", "unreadable", "known violation"])
def test_a_rerun_that_cannot_qualify_voids_go2_for_good(ready, case):
    uncertain(ready)
    path = ready.paths.evaluation(ACTION)
    good = path.read_bytes()
    answers = {}
    if case == "inputs":
        path.write_bytes(good.replace(b'"absent"', b'"present and empty"', 1))
    elif case == "unreadable":
        path.write_bytes(good[:200])
    else:
        answers = {"Type NO or YES": "YES"}
    assert ready.rerun(answers=answers) == 1 and "VOID" in ready.out
    path.write_bytes(good)                       # better evidence turns up later
    assert ready.live() == 1 and "VOID" in ready.out
    assert ready.rerun() == 1 and "VOID" in ready.out


def test_a_rerun_without_both_references_resolves_nothing(ready):
    uncertain(ready)
    ready.rerun()
    path = ready.paths.evaluation(ACTION)
    data = ready.read(path)
    for change in (lambda r: r["authorization"].pop("operator"), lambda r: r.update(resolves=[])):
        edited = copy.deepcopy(data)
        change(next(e for e in edited["events"] if e.get("rerun"))["rerun"])
        path.write_text(json.dumps(edited))
        assert fp.inspect_history(ready.d, ACTION, False).status == "uncertain"


def test_an_attempt_record_without_an_evaluation_is_contradictory(ready):
    assert fp.inspect_history(ready.d, ACTION, attempt_exists=True).status == "uncertain"
    assert fp.inspect_history(ready.d, ACTION, attempt_exists=False).status == "none"


def test_a_claimed_clean_result_with_missing_scans_is_not_believed(ready):
    ready.live(answers={"exact text": "no"})
    path = ready.paths.evaluation(ACTION)
    data = ready.read(path)
    data["events"] = [e for e in data["events"] if e.get("text") != "content"]
    path.write_text(json.dumps(data))
    assert fp.inspect_history(ready.d, ACTION, False).status == "uncertain"


# ───────────────────────── Attempt record and crash evidence ─────────────────

SOURCE = {"commit_sha": "c", "path": GO2, "blob_id": "b", "sha256": "s"}


def frozen_record(*events, **fixed):
    base = [{"event_type": "ATTEMPT_IN_PROGRESS", "event_timestamp": "2027-01-02T10:00:00+00:00",
             "transmission_attempt_at": None},
            {"event_type": "FROZEN", "event_timestamp": "2027-01-02T10:00:01+00:00", "freeze_reason": "why",
             "facts": {"attempt_boundary_crossed": False}}]
    return {"action_id": ACTION, "go2_reference": SOURCE, **fixed, "events": [*base, *events]}


def recovery(**changes):
    return {"event_type": "RECOVERED_TO_AVAILABLE", "action_id": ACTION, "go2_reference": {**SOURCE, "commit_sha": "d"},
            "previous_state": "FROZEN", "resulting_state": "AVAILABLE", "freeze_reason": "why",
            "recovery_evidence_reference": "evidence/x.json, event 2",
            "recovery_evidence_summary": "EligibilityInvalid was raised by check_eligibility()",
            "recovered_by_operator": "Kevin Brown", "recovered_at": "2027-01-02T11:00:00+00:00",
            **fp.RECOVERY_STATEMENTS, **changes}


@pytest.mark.parametrize("events,state", [
    ([{"event_type": "ATTEMPT_IN_PROGRESS"}], "frozen"),
    ([{"event_type": "ATTEMPT_IN_PROGRESS"}, {"event_type": "FROZEN"}], "frozen"),
    ([{"event_type": "ATTEMPT_IN_PROGRESS"}, {"event_type": "CONSUMED"}], "consumed"),
    ([{"event_type": "CONSUMED"}, recovery()], "consumed"),
    ([{"event_type": "ATTEMPT_IN_PROGRESS"}, {"event_type": "ATTEMPT_IN_PROGRESS"}], "unclear"),
    ([{"event_type": "FROZEN"}], "unclear"), ([recovery()], "unclear"), ([], "unclear"),
    ([{"event_type": "ODD"}], "unclear"),
])
def test_attempt_states(events, state):
    assert fp.attempt_state({"events": events})[0] == state


def test_b3_a_valid_recovery_is_accepted_and_a_new_entry_freezes_again():
    now = fp._time("2027-01-02T12:00:00+00:00")
    assert fp.attempt_state(frozen_record(recovery()), now=now)[0] == "available"
    again = frozen_record(recovery(), {"event_type": "ATTEMPT_IN_PROGRESS"})
    assert fp.attempt_state(again, now=now)[0] == "frozen"


@pytest.mark.parametrize("changes", [
    {"go2_reference": {**SOURCE, "sha256": "other"}}, {"go2_reference": {**SOURCE, "path": OLD_GO2}},
    {"go2_reference": "GO-2"}, {"go2_reference": {}}, {"action_id": "other"},
    {"request_fn_not_invoked_statement": "self._request_fn(...) was invoked."},
    {"request_fn_not_invoked_statement": "x"}, {"recovery_limits_statement": "x"},
    {"request_fn_invoked": True}, {"previous_state": "CONSUMED"}, {"resulting_state": "FROZEN"},
    {"freeze_reason": "another reason"}, {"recovery_evidence_summary": ""}, {"recovery_evidence_reference": "TBD"},
    {"recovered_at": "2027-01-02T09:00:00+00:00"}, {"recovered_at": "2027-01-02T13:00:00+00:00"},
    {"recovered_at": "yesterday"}, {"recovered_at": "2027-01-02T11:00:00"},
])
def test_b3_a_recovery_that_is_unbound_or_contradictory_is_refused(changes):
    now = fp._time("2027-01-02T12:00:00+00:00")
    record = frozen_record(recovery(**changes))
    assert fp.attempt_state(record, now=now)[0] == "unclear"
    # A later valid one does not hide it.
    record["events"] += [{"event_type": "ATTEMPT_IN_PROGRESS", "event_timestamp": "2027-01-02T11:10:00+00:00"}]
    assert fp.attempt_state(record, now=now)[0] == "unclear"


@pytest.mark.parametrize("where", [
    {"transmission_attempt_at": "2027-01-02T11:00:00+00:00"}, {"facts": {"attempt_boundary_crossed": True}}])
def test_b3_a_recovery_that_records_a_crossing_means_consumed(where):
    assert fp.attempt_state(frozen_record(recovery(**where)))[0] == "consumed"


@pytest.mark.parametrize("event", [{"type": k} for k in fp._CROSSED_EVENTS]
                         + [{"type": "SESSION_RESULT", "facts": {"attempt_boundary_crossed": True}}])
def test_b3_evidence_of_a_crossing_cannot_be_recovered_from(ready, event):
    ready.platform.routes[("GET", "/agents/status")] = response(500, {})
    ready.live()
    data = ready.read(ready.paths.attempt(ACTION))
    data["events"].append(recovery(go2_reference=data["go2_reference"], recovered_at=fp.iso(ready.clock.now()),
                                   freeze_reason=data["events"][-1]["freeze_reason"]))
    ready.paths.attempt(ACTION).write_text(json.dumps(data))
    ready.d.clock.advance(1)
    assert fp.load_attempt(ready.d, ACTION)[1][0] == "available"
    evidence = ready.read(ready.paths.evidence(ACTION))
    evidence["events"].append(event)
    ready.paths.evidence(ACTION).write_text(json.dumps(evidence))
    assert fp.load_attempt(ready.d, ACTION)[1][0] == "consumed"
    assert ready.live() == 1 and "CONSUMED" in ready.out


def test_b3_a_real_frozen_entry_can_be_recovered_and_then_sends_once(ready):
    ready.platform.routes[("GET", "/agents/status")] = response(500, {})
    ready.live()
    assert ready.live() == 1 and "FROZEN" in ready.out
    data = ready.read(ready.paths.attempt(ACTION))
    data["events"].append(recovery(go2_reference=data["go2_reference"], recovered_at=fp.iso(ready.clock.now()),
                                   freeze_reason=data["events"][-1]["freeze_reason"]))
    ready.paths.attempt(ACTION).write_text(json.dumps(data))
    ready.clock.advance(1)
    ready.platform.routes[("GET", "/agents/status")] = claimed
    assert ready.live() == 0 and ready.kinds("attempt")[-3:] == ["ATTEMPT_IN_PROGRESS", "CONSUMED", "OUTCOME"]


def test_a_frozen_or_unreadable_attempt_record_blocks(ready):
    path = ready.paths.attempt(ACTION)
    path.write_text(json.dumps({"events": [{"event_type": "ATTEMPT_IN_PROGRESS"}]}))
    assert ready.live() == 1 and "FROZEN" in ready.out
    path.write_text("{")
    assert ready.live() == 1 and "cannot be read" in ready.out
    path.unlink()
    path.with_name(path.name + ".tmp").write_text("{")
    assert ready.live() == 1 and "interrupted" in ready.out


@pytest.mark.parametrize("error", [PermissionError("denied"), OSError("disk full")])
def test_a_failed_start_save_sends_nothing_and_is_not_a_lost_response(ready, error):
    failed = []

    def fail():
        if not failed:
            failed.append(1)
            raise error
    ready.on_start_save(fail)
    assert ready.live() == 0
    assert ready.platform.paths == ["GET /agents/status"]
    assert "no response received" not in ready.out and "Part A" in ready.out
    assert "START_SAVE_FAILED" in ready.kinds("evidence")
    assert ready.kinds("attempt") == ["ATTEMPT_IN_PROGRESS", "CONSUMED"]     # entered, so CONSUMED
    assert ready.result["facts"]["post_network_function_invoked"] is False


def test_save_failed_is_not_an_error_the_transport_would_swallow():
    for kind in (fp.SaveFailed, fp.AdmissionRefused, fp.VerificationWithheld, fp.RedirectRefused):
        assert not issubclass(kind, (OSError, ValueError))


def test_a_failed_marker_sends_nothing(ready):
    ready.on_save(lambda path, data: (_ for _ in ()).throw(OSError("x"))
                  if path == ready.paths.attempt(ACTION) else None)
    assert ready.live() == 1 and "Nothing was sent" in ready.out
    assert ready.platform.calls == [] and not ready.paths.attempt(ACTION).exists()


def test_a_save_that_does_not_read_back_is_a_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(fp, "_write_and_replace", lambda path, data: path.write_bytes(data[:-3]))
    with pytest.raises(fp.SaveFailed):
        fp.save_bytes(tmp_path / "x.json", b'{"a": 1}\n')


class Crash(BaseException):
    """Stands in for the process dying: later saves do not happen."""


@pytest.mark.parametrize("when", ["before", "after"])
@pytest.mark.parametrize("nth", range(0, 57, 3))
def test_a_crash_at_any_save_never_permits_a_second_send(ready, monkeypatch, when, nth):
    """Dies before or after the nth save of a live run, then starts again."""
    real, count, dead = fp._write_and_replace, [0], [False]

    def write(path, data):
        if dead[0]:
            raise Crash()
        if count[0] == nth:
            dead[0] = True
            if when == "after":
                real(path, data)
            raise Crash()
        count[0] += 1
        real(path, data)

    with monkeypatch.context() as m:
        m.setattr(fp, "_write_and_replace", write)
        try:
            ready.live()
        except Crash:
            pass
    sent = ready.platform.paths.count("POST /posts")
    assert sent <= 1
    if not dead[0]:
        return                                   # fewer saves than nth
    ready.live()
    if ready.kill_events[-1]["type"] not in ("SESSION_CLOSED", "INITIALIZED"):
        assert "does not permit a start" in ready.out
    ready.run("clear-kill")
    ready.live()
    if sent:
        assert ready.platform.paths.count("POST /posts") == 1
    assert ready.platform.paths.count("POST /posts") <= 1


def test_crash_after_the_start_event_leaves_transmission_unknown(ready):
    """The start is saved and then nothing more is. No record says whether anything was sent."""
    ready.live(answers={"exact text": "no"})
    path = ready.paths.attempt(ACTION)
    path.write_text(json.dumps({"events": [{"event_type": "ATTEMPT_IN_PROGRESS"}, {"event_type": "CONSUMED"}]}))
    assert ready.live() == 1 and "CONSUMED" in ready.out
    assert b"network_function_invoked" not in ready.every_byte()


# ───────────────────────────── Eligibility (spec §6.2) ───────────────────────

@pytest.mark.parametrize("answer", [
    response(401, {"status": "claimed"}), response(500, {"status": "claimed"}), response(307, {"status": "claimed"}),
    response(201, {"status": "claimed"}), response(200, {"success": False, "status": "claimed"}),
    response(200, ["claimed"]), response(200, {}), response(200, {"status": "CLAIMED"}),
    response(200, {"status": True}),
])
def test_an_invalid_eligibility_response_is_not_an_observation(ready, answer):
    ready.platform.routes[("GET", "/agents/status")] = answer
    assert ready.live() == 0
    assert ready.platform.paths == ["GET /agents/status"]
    assert ready.kinds("attempt") == ["ATTEMPT_IN_PROGRESS", "FROZEN"] and "FROZEN" in ready.out
    assert ready.kinds("evidence")[0] == "ELIGIBILITY_RESPONSE"


def test_pending_claim_is_returned_and_blocked_by_the_existing_check(ready):
    ready.platform.routes[("GET", "/agents/status")] = response(200, {"status": "pending_claim"})
    ready.live()
    assert "EligibilityBlocked" in ready.out and ready.platform.paths == ["GET /agents/status"]
    assert ready.kinds("attempt")[-1] == "FROZEN"


@pytest.mark.parametrize("error", [TimeoutError("t"), ConnectionError("c"), json.JSONDecodeError("x", "<html>", 0)])
def test_a_failed_eligibility_read_is_kept_as_evidence(ready, error):
    ready.platform.routes[("GET", "/agents/status")] = error
    ready.live()
    assert ready.kinds("evidence")[0] == "ELIGIBILITY_ERROR" and ready.kinds("attempt")[-1] == "FROZEN"


def test_an_eligibility_response_that_cannot_be_saved_stops_before_send(ready):
    ready.on_save(lambda path, data: (_ for _ in ()).throw(OSError("x"))
                  if path == ready.paths.evidence(ACTION) else None)
    ready.live()
    assert ready.platform.paths == ["GET /agents/status"] and ready.kinds("attempt")[-1] == "FROZEN"


# ───────────────────────────── The final check (spec §6.3) ───────────────────

def refused(w, words):
    assert w.live() == 0
    assert w.platform.paths == ["GET /agents/status"], w.out
    event = next(e for e in w.events("evidence") if e["type"] == "ADMISSION_REFUSED")
    assert words in " ".join(event["reasons"]) and event["network_function_invoked"] is False
    assert w.kinds("attempt") == ["ATTEMPT_IN_PROGRESS", "CONSUMED", "CONSUMED"]
    assert w.events("attempt")[-1]["facts"]["post_network_function_invoked"] is False
    return event


def test_go2_expiring_during_the_start_save_refuses_admission(world):
    world.ready(expires=world.clock.now() + timedelta(seconds=200))
    world.on_start_save(lambda: world.clock.advance(201))
    world.monkeypatch.setattr(fp, "ELIGIBILITY_AGE_LIMIT_MS", LIMIT_MS)
    event = refused(world, "GO-2 has expired")
    assert "the envelope has expired" not in event["reasons"]


def test_the_envelope_expiring_during_the_start_save_refuses_admission(ready):
    ready.on_start_save(lambda: ready.clock.advance(301))
    event = refused(ready, "the envelope has expired")
    assert "GO-2 has expired" not in event["reasons"]


def test_setting_the_clock_back_does_not_extend_go2_or_the_envelope(world):
    world.ready(expires=world.clock.now() + timedelta(seconds=200))

    def back():
        world.clock.steady += 250
        world.clock.wall -= 3600
    world.on_start_save(back)
    event = refused(world, "GO-2 has expired")
    assert "the envelope has expired" not in event["reasons"]


def test_setting_the_clock_forward_expires_both(ready):
    def forward():
        ready.clock.wall += 7200
    ready.on_start_save(forward)
    assert {"GO-2 has expired", "the envelope has expired"} <= set(refused(ready, "GO-2")["reasons"])


def test_the_deadline_uses_both_clocks():
    clock = FakeClock()
    deadline = fp.Deadline(clock, clock.now() + timedelta(seconds=10))
    assert not deadline.passed()
    clock.steady = 11
    assert deadline.passed()
    clock.steady, clock.wall = 0, 11
    assert deadline.passed()


@pytest.mark.parametrize("which", ["eligibility response", "start event"])
def test_a_slow_save_counts_toward_the_age_and_past_the_limit_refuses(ready, which):
    def slow(path, data):
        if which == "start event" and path == ready.paths.attempt(ACTION) and b'"CONSUMED"' in data:
            ready.clock.advance(61)
        if which == "eligibility response" and path == ready.paths.evidence(ACTION) \
                and b"ELIGIBILITY_RESPONSE" in data and b"ADMISSION" not in data and b"SESSION" not in data:
            ready.clock.advance(61)
    ready.on_save(slow)
    event = refused(ready, "older than the accepted limit")
    assert event["timings"]["observation_age_at_admission_ms"] > 61_000


def test_an_age_inside_the_limit_is_admitted_and_reported(ready):
    ready.on_start_save(lambda: ready.clock.advance(30))
    assert ready.live() == 0
    timings = next(e for e in ready.events("evidence") if e["type"] == "POST_RESPONSE")["timings"]
    assert 30_000 < timings["observation_age_at_admission_ms"] < LIMIT_MS
    assert {"T0_to_T1_ms", "T1_to_T2_ms", "T2_to_T3_ms", "T3_to_T4_ms", "T4_to_T5_ms", "T5_to_T6_ms"} <= set(timings)


def test_nothing_runs_between_the_eligibility_read_and_send():
    source = (ROOT / "tools" / "m7_first_post.py").read_text(encoding="utf-8")
    assert re.search(r"transport\.check_eligibility\(\)\n\s+done\[\"result\"\] = transport\.send\(envelope\)\n", source)


def test_between_the_read_and_admission_the_only_writes_are_the_two_allowed(ready):
    log, active = [], [False]
    status, post = ready.platform.routes[("GET", "/agents/status")], pending

    def read():
        active[0] = True
        return status()

    def send():
        active[0] = False
        return post()
    ready.platform.routes[("GET", "/agents/status")] = read
    ready.platform.routes[("POST", "/posts")] = send
    ready.on_save(lambda path, data: log.append(path) if active[0] else None)
    ready.live()
    assert log == [ready.paths.evidence(ACTION), ready.paths.attempt(ACTION)]


def test_an_admission_refusal_that_cannot_be_saved_is_reported_as_unsaved(ready):
    ready.on_start_save(lambda: ready.clock.advance(301))
    real = fp._write_and_replace

    def write(path, data):
        if path == ready.paths.evidence(ACTION) and b"ADMISSION_REFUSED" in data and b"SESSION_RESULT" not in data:
            raise OSError("x")
        real(path, data)
    ready.monkeypatch.setattr(fp, "_write_and_replace", write)
    ready.live()
    assert "ADMISSION_REFUSED" not in ready.kinds("evidence") and "could not be saved" in ready.out
    assert ready.platform.paths == ["GET /agents/status"]


# ───────────────────────────── Kill switch ───────────────────────────────────

def test_kill_before_the_final_check(ready):
    ready.platform.routes[("GET", "/agents/status")] = lambda: (ready.gates[-1].kill("op"), claimed())[1]
    ready.live()
    assert ready.platform.paths == ["GET /agents/status"]
    assert ready.kinds("attempt")[-1] == "FROZEN"          # send() stopped before the boundary
    assert ready.kill_events[-1]["final_state"] == "engaged"


def test_kill_during_the_start_save(ready):
    said = []
    ready.on_start_save(lambda: said or said.append(ready.gates[-1].kill("op")))
    refused(ready, "the kill switch is engaged")
    assert "before the post was admitted" in said[0]


def test_kill_after_admission_claims_neither_sent_nor_stopped(ready):
    said = []
    ready.platform.routes[("POST", "/posts")] = lambda: (said.append(ready.gates[-1].kill("op")), pending())[1]
    ready.live()
    assert ready.platform.paths == ["GET /agents/status", "POST /posts"]      # no answer
    text = said[0] + json.dumps(ready.kill_events)
    assert "may or may not have been" in said[0]
    assert not re.search(r"(?i)was stopped|was not sent|was sent|prevented", text)
    assert "created, pending, unverified, publication unresolved" in ready.out
    withheld = next(e for e in ready.events("evidence") if e["type"] == "ANSWER_WITHHELD")
    assert withheld["network_function_invoked"] is False
    final = ready.events("attempt")[-1]
    assert final["event_type"] == "CONSUMED" and "publication_status" not in final
    assert ready.result["captcha_attempt_records"] == []


def test_typing_kill_reaches_the_switch_during_a_real_send(ready):
    def slow():
        ready.listener.kill = True
        end = time.time() + 5
        while not ready.gates[-1].switch.engaged and time.time() < end:
            time.sleep(0.002)
        return pending()
    ready.platform.routes[("POST", "/posts")] = slow
    ready.live()
    assert "KILL is in effect" in ready.out and "POST /verify" not in ready.platform.paths


def test_ctrl_c_during_the_send_is_a_kill(ready, monkeypatch):
    calls = []

    class Interrupting(FakeListener):
        def poll(self, seconds):
            if not calls and ready.gates and "POST /posts" in ready.platform.paths:
                calls.append(1)
                raise KeyboardInterrupt
            return super().poll(seconds)

    def slow():
        end = time.time() + 5
        while not ready.gates[-1].switch.engaged and time.time() < end:
            time.sleep(0.002)
        return pending()
    ready.platform.routes[("POST", "/posts")] = slow
    real = World.new_process

    def new(self):
        d = real(self)
        d.listener = self.listener = Interrupting()
        return d
    monkeypatch.setattr(World, "new_process", new)
    ready.live()
    assert "KILL is in effect" in ready.out and "POST /verify" not in ready.platform.paths


def test_a_kill_racing_the_final_check_falls_cleanly_on_one_side():
    before = after = 0
    for trial in range(400):
        gate = fp.AdmissionGate(fp.KillSwitch())
        start, said, admitted = threading.Barrier(2), [], []

        def kill():
            start.wait()
            for _ in range(random.randrange(60)):
                pass
            said.append(gate.kill("op"))

        def admit():
            start.wait()
            for _ in range(random.randrange(60)):
                pass
            admitted.append(not gate.admit("post", lambda: ["engaged"] if gate.switch.engaged else []))

        threads = [threading.Thread(target=kill), threading.Thread(target=admit)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        if admitted[0]:
            assert "after the post was admitted" in said[0]
            after += 1
        else:
            assert "before the post was admitted" in said[0]
            before += 1
        assert gate.switch.engaged and gate.admit("answer", lambda: ["x"] if gate.switch.engaged else [])
    assert before + after == 400


def test_a_kill_forced_to_wait_for_the_gate_lands_after_admission():
    gate = fp.AdmissionGate(fp.KillSwitch())
    inside, release, said = threading.Event(), threading.Event(), []

    def reasons():
        inside.set()
        release.wait(5)
        return []
    worker = threading.Thread(target=lambda: gate.admit("post", reasons))
    worker.start()
    inside.wait(5)
    killer = threading.Thread(target=lambda: said.append(gate.kill("op")))
    killer.start()
    time.sleep(0.05)
    assert not gate.switch.engaged            # the kill is waiting, not lost
    release.set()
    worker.join()
    killer.join()
    assert "after the post was admitted" in said[0] and gate.switch.engaged


def test_an_engaged_switch_blocks_every_later_start_until_cleared(ready):
    ready.platform.routes[("GET", "/agents/status")] = lambda: (ready.gates[-1].kill("op"), claimed())[1]
    ready.live()
    for argv in (("live", "--go2", GO2), ("rerun", "--go2", GO2)):
        assert ready.run(*argv) == 1 and "engaged" in ready.out
    ready.publish(authorized_action_id=ACTION.replace("1", "9"), path="docs/m7_go2_decision_2027-02-02.md",
                  earlier={OLD_GO2: "never signed", GO2: "retired - x"})
    assert ready.run("live", "--go2", "docs/m7_go2_decision_2027-02-02.md") == 1 and "engaged" in ready.out
    before = ready.kill_events
    assert ready.run("clear-kill") == 0
    assert ready.kill_events[:-1] == before and ready.kill_events[-1]["type"] == "CLEARED"
    assert ready.live() == 1 and "does not permit a start" not in ready.out      # the FROZEN record still blocks


def test_a_failed_engagement_save_leaves_the_session_open(ready):
    def fail(path, data):
        if path == ready.paths.kill and b"ENGAGED" in data:
            raise OSError("x")
    ready.on_save(fail)
    ready.platform.routes[("GET", "/agents/status")] = lambda: (ready.gates[-1].kill("op"), claimed())[1]
    ready.live()
    assert ready.gates[-1].switch.engaged and "could not be saved" in ready.out
    assert ready.kill_events[-1]["type"] == "SESSION_OPEN"
    assert ready.live() == 1 and "never closed" in ready.out


def test_existing_automated_triggers_are_saved_and_none_is_added(ready):
    record = fp.KillRecord(ready.d)
    record.append({"type": "SESSION_OPEN", "session_id": "s"})
    switch = fp.RecordingKillSwitch(record, "s")
    switch.activate_ambiguous_write(action_class="post")
    switch.activate_reconciliation_contradiction(action_class="post")
    switch.activate_captcha_suspension_risk(action_class="post", action_id="a", verification_code="c",
                                            confirmed_failure_count=3, platform_response=None)
    switch.activate_repeated_integrity_failures()
    switch.activate_authentication_anomaly()
    saved = [e["trigger"] for e in ready.kill_events if e["type"] == "ENGAGED"]
    assert saved == ["unresolved_ambiguous_write", "reconciliation_contradiction", "captcha_suspension_risk"]
    added = {n for n in vars(fp.RecordingKillSwitch) if n.startswith("activate")}
    assert added == set()
    with pytest.raises(fp.Stop):
        switch.clear(operator="x")


@pytest.mark.parametrize("events", [
    [], [{"seq": 1, "type": "SESSION_OPEN", "session_id": "s"}],
    [{"seq": 1, "type": "INITIALIZED"}, {"seq": 3, "type": "SESSION_OPEN", "session_id": "s"}],
    [{"seq": 1, "type": "INITIALIZED"}, {"seq": 2, "type": "SESSION_OPEN", "session_id": "s"},
     {"seq": 3, "type": "SESSION_CLOSED", "session_id": "other", "final_state": "disengaged"}],
    [{"seq": 1, "type": "INITIALIZED"}, {"seq": 2, "type": "SESSION_OPEN", "session_id": "s"},
     {"seq": 3, "type": "ENGAGED", "session_id": "s"},
     {"seq": 4, "type": "SESSION_CLOSED", "session_id": "s", "final_state": "disengaged"}],
    [{"seq": 1, "type": "INITIALIZED"}, {"seq": 2, "type": "ODD"}],
])
def test_an_incomplete_or_contradictory_kill_record_is_unknown(world, events):
    world.paths.kill.write_text(json.dumps({"record": "kill_switch", "schema": 1, "events": events}))
    assert fp.KillRecord(world.d).state()[0] == "unknown"
    before = copy.deepcopy(events)
    assert world.run("clear-kill") == 0
    assert world.kill_events[: len(before)] == before and fp.KillRecord(world.d).state()[0] == "ok"


@pytest.mark.parametrize("raw", [b"", b"{", b"\xff\xfe\x00junk", b"[1, 2]", b'{"events": 5}'])
def test_clearing_a_damaged_record_preserves_it_and_describes_nothing(world, raw):
    world.paths.kill.write_bytes(raw)
    assert world.run("clear-kill") == 0
    kept = list(world.paths.kill_damaged.iterdir())
    assert len(kept) == 1 and kept[0].read_bytes() == raw
    first = world.kill_events[0]
    assert first["type"] == "RECORD_RESTARTED" and "could not be read" in first["earlier_record"]
    assert first["preserved"][0]["sha256"] == hashlib.sha256(raw).hexdigest() and "junk" not in json.dumps(first)


def test_a_leftover_temporary_file_is_unknown_and_is_preserved(ready):
    tmp = ready.paths.kill.with_name("kill_switch.json.tmp")
    tmp.write_bytes(b"half a rec")
    before = ready.read(ready.paths.kill)["events"]
    assert ready.live() == 1 and "interrupted" in ready.out
    assert ready.run("clear-kill") == 0
    assert next(ready.paths.kill_damaged.iterdir()).read_bytes() == b"half a rec"
    assert ready.kill_events[:-1] == before and not tmp.exists()


def test_a_failure_while_preserving_leaves_starts_blocked(world):
    world.paths.kill.write_bytes(b"{")

    def fail(path, data):
        if path.parent == world.paths.kill_damaged:
            raise OSError("x")
    world.on_save(fail)
    assert world.run("clear-kill") == 1 and "nothing was cleared" in world.out
    assert world.paths.kill.read_bytes() == b"{"


def test_clearing_needs_a_person_and_a_reason(world):
    world.paths.kill.write_bytes(b"{")
    assert world.run("clear-kill", tty=False) == 1
    assert world.run("clear-kill", answers={"Why": ""}) == 1
    assert world.paths.kill.read_bytes() == b"{"


# ───────────────────────────── First-time setup ──────────────────────────────

def test_init_safety_is_not_confused_by_its_own_lock_file(world):
    """T11. Unix leaves the lock file behind and Windows removes it, so one is left on purpose."""
    seen, real = [], fp.Paths.production_records
    world.monkeypatch.setattr(fp.Paths, "production_records",
                              lambda self: (seen.append(self.lock.exists()), real(self))[1])
    assert world.run("init-safety", answers={"No live": "no"}) == 1
    assert seen == [True] and not world.paths.kill.exists()
    world.paths.lock.touch()
    assert world.paths.production_records() == []
    assert world.run("init-safety") == 0
    assert world.kill_events[0]["checks"]["signed_go2_found"] is False


def test_init_safety_ignores_the_post_text_and_dry_run_records(world):
    world.run("dry-run")
    assert world.run("init-safety") == 0


@pytest.mark.parametrize("name", ["kill_switch.json", f"{ACTION}.json", "evaluations", "sessions", "evidence",
                                  "approvals", "history", "kill_switch_damaged", "kill_switch.json.tmp"])
def test_init_safety_is_refused_if_any_production_record_exists(world, name):
    path = world.paths.state / name
    path.write_text("x") if "." in name else path.mkdir()
    assert world.run("init-safety") == 1 and name in world.out


def test_init_safety_is_refused_once_any_go2_has_been_signed(world):
    world.publish()
    assert world.run("init-safety") == 1 and "no longer possible" in world.out


def test_init_safety_is_refused_if_a_signed_go2_was_later_removed_or_unsigned(world):
    world.publish()
    world.publish(signed=False)
    assert world.run("init-safety") == 1
    git(world.author, "rm", "-q", GO2)
    world.publish(text="x", path="docs/other.md")
    assert world.run("init-safety") == 1


def test_init_safety_is_refused_if_a_go2_cannot_be_understood(world):
    world.publish(text="nothing here")
    assert world.run("init-safety") == 1 and "unclear" in world.out


def test_with_a_signed_go2_and_no_record_only_clear_kill_can_proceed(ready):
    ready.paths.kill.unlink()
    for argv in (("open-log", "--go2", GO2), ("live", "--go2", GO2), ("rerun", "--go2", GO2), ("init-safety",)):
        assert ready.run(*argv) == 1
        assert not ready.paths.kill.exists()
    assert ready.run("clear-kill") == 0
    assert "missing" in ready.kill_events[0]["earlier_record"]
    assert ready.live() == 0, ready.out


# ─────────────────── Responses, publication evidence, CAPTCHA ─────────────────

FORM_B_DAMAGE = {
    "success false": lambda b: b.update(success=False),
    "success missing": lambda b: b.pop("success"),
    "no id": lambda b: b["post"].pop("id"),
    "empty id": lambda b: b["post"].update(id=""),
    "other title": lambda b: b["post"].update(title="Other"),
    "no title": lambda b: b["post"].pop("title"),
    "already verified": lambda b: b["post"].update(verification_status="verified"),
    "no status": lambda b: b["post"].pop("verification_status"),
    "block moved": lambda b: b.update(verification=b["post"].pop("verification")),
}


@pytest.mark.parametrize("name", FORM_B_DAMAGE)
def test_no_answer_is_sent_for_a_post_response_that_contradicts_form_b(ready, name):
    answer = pending()
    FORM_B_DAMAGE[name](answer.body)
    ready.platform.routes[("POST", "/posts")] = answer
    ready.live()
    assert "POST /verify" not in ready.platform.paths
    withheld = next(e for e in ready.events("evidence") if e["type"] == "ANSWER_WITHHELD")
    assert "does not match a created post" in withheld["reason"]
    assert "publication_status" not in ready.events("attempt")[-1]
    assert ready.result["captcha_attempt_records"] == []


def test_no_answer_is_sent_if_the_post_response_was_not_saved(ready):
    ready.on_save(lambda path, data: (_ for _ in ()).throw(OSError("x"))
                  if path == ready.paths.evidence(ACTION) and b"POST_RESPONSE" in data else None)
    ready.live()
    assert "POST /verify" not in ready.platform.paths and "WARNING" in ready.out


FORM_A_DAMAGE = {
    "success false": lambda b: b.update(success=False), "no id": lambda b: b["post"].pop("id"),
    "other title": lambda b: b["post"].update(title="Other"), "pending": lambda b: b["post"].update(verification_status="pending"),
    "no status": lambda b: b["post"].pop("verification_status"), "no post": lambda b: b.pop("post"),
    "odd block": lambda b: b["post"].update(verification="odd"),
}


@pytest.mark.parametrize("name", FORM_A_DAMAGE)
def test_published_is_uncertain_when_form_a_does_not_match(ready, name):
    answer = trusted()
    FORM_A_DAMAGE[name](answer.body)
    ready.platform.routes[("POST", "/posts")] = answer
    ready.live()
    outcome = ready.events("attempt")[-1]
    assert outcome["publication_status"] == "published" and outcome["saved_response_check"] == "uncertain"
    assert outcome["mismatches"] and outcome["terminal"] is False and "UNCERTAIN" in ready.out


@pytest.mark.parametrize("changes", [{"content_type": "comment"}, {"content_id": "other"}, {"content_type": None}])
def test_published_is_uncertain_when_the_verify_response_does_not_match(ready, changes):
    ready.platform.routes[("POST", "/verify")] = verified(**changes)
    ready.live()
    assert ready.events("attempt")[-1]["saved_response_check"] == "uncertain"


def test_a_field_that_is_not_listed_does_not_matter(ready):
    ready.platform.routes[("POST", "/verify")] = verified(new_field=1)
    ready.live()
    assert ready.events("attempt")[-1]["saved_response_check"] == "consistent"


def test_a_different_code_is_never_answered(ready):
    rf = armed(ready)
    rf("GET", "/agents/status", None, {})
    rf("POST", "/posts", PAYLOAD, {})
    with pytest.raises(fp.VerificationWithheld):
        rf("POST", "/verify", {"verification_code": "other", "answer": "1.00"}, {})
    rf("POST", "/verify", {"verification_code": CODE, "answer": "15.00"}, {})
    with pytest.raises(fp.VerificationWithheld):
        rf("POST", "/verify", {"verification_code": CODE, "answer": "15.00"}, {})
    assert ready.platform.paths.count("POST /verify") == 1


@pytest.mark.parametrize("challenge", ["no numbers here", "12 and 3 and 4 plus"])
def test_an_unreadable_captcha_stops_with_the_post_response_saved(ready, challenge):
    answer = pending()
    answer.body["post"]["verification"]["challenge_text"] = challenge
    ready.platform.routes[("POST", "/posts")] = answer
    ready.live()
    assert "POST /verify" not in ready.platform.paths and "POST_RESPONSE" in ready.kinds("evidence")
    assert "Part B" in ready.out and "publication_status" not in ready.events("attempt")[-1]


def test_an_expired_challenge_and_a_wrong_answer(ready):
    answer = pending()
    answer.body["post"]["verification"]["expires_at"] = "2020-01-01T00:00:00Z"
    ready.platform.routes[("POST", "/posts")] = answer
    ready.live()
    assert ready.events("attempt")[-1]["verification_status"] == "expired" and "Amendment 1 §5" in ready.out


def test_a_wrong_answer_is_reported_and_not_retried(ready):
    ready.platform.routes[("POST", "/verify")] = response(200, {"success": False, "error": "Incorrect answer"})
    ready.live()
    assert ready.events("attempt")[-1]["verification_status"] == "failed"
    assert ready.platform.paths.count("POST /verify") == 1


@pytest.mark.parametrize("error", [TimeoutError("t"), json.JSONDecodeError("x", "<html>", 0)])
def test_a_lost_verify_response_stays_pending(ready, error):
    ready.platform.routes[("POST", "/verify")] = error
    ready.live()
    assert ready.events("attempt")[-1]["publication_status"] == "pending_verification"
    assert "ANSWER_ERROR" in ready.kinds("evidence")


@pytest.mark.parametrize("status,outcome", [(400, "failure"), (401, "failure"), (404, "failure"), (429, "failure"),
                                            (409, "outcome_unknown"), (500, "outcome_unknown")])
def test_refusals_and_uncertain_statuses(ready, status, outcome):
    ready.platform.routes[("POST", "/posts")] = response(status, {"success": False, "error": "no"})
    ready.live()
    assert ready.events("attempt")[-1]["outcome"] == outcome
    assert ready.events("attempt")[-1]["publication_status"] is None
    assert ("Amendment 1 §3" if outcome == "failure" else "Outcome unknown") in ready.out


@pytest.mark.parametrize("error", [TimeoutError("t"), ConnectionResetError("c"), OSError("tls")])
def test_a_lost_post_response_is_unknown_and_never_retried(ready, error):
    ready.platform.routes[("POST", "/posts")] = error
    ready.live()
    assert ready.events("attempt")[-1]["outcome"] == "outcome_unknown"
    assert ready.platform.paths.count("POST /posts") == 1
    assert next(e for e in ready.events("evidence") if e["type"] == "POST_ERROR")["network_function_invoked"] is True


def test_a_non_json_error_page_is_kept_and_no_status_is_invented(ready):
    ready.platform.routes[("POST", "/posts")] = json.JSONDecodeError("Expecting value", "<html>oops</html>", 0)
    ready.live()
    event = next(e for e in ready.events("evidence") if e["type"] == "POST_ERROR")
    assert event["response"]["text"] == "<html>oops</html>"
    assert "publication_status" not in ready.events("attempt")[-1] and "Outcome unknown" in ready.out


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
def test_a_redirected_post_is_unresolved_not_a_refusal(ready, status):
    ready.platform.routes[("POST", "/posts")] = response(status, {})
    ready.live()
    assert "RedirectRefused" in ready.out and "Outcome unknown" in ready.out
    assert "reported a refusal" not in ready.out


def armed(w):
    """A request function ready for one post, without the rest of the sequence."""
    d = w.new_process()
    evidence = fp.EventRecord(w.paths.evidence(ACTION), {"action_id": ACTION}, d.cleaner)
    attempt = fp.EventRecord(w.paths.attempt(ACTION), {"action_id": ACTION}, d.cleaner)
    envelope = fp.ActionEnvelope.approve(action_type=fp.ActionType.POST, payload=PAYLOAD, approval_trace_id="t",
                                         governance_config_version="v", action_id=ACTION)
    rf = fp.RequestFunction(d, "live", evidence)
    rf.arm(fp.AdmissionGate(fp.KillSwitch()), attempt, envelope,
           fp.Deadline(d.clock, d.clock.now() + timedelta(hours=1)), LIMIT_MS, "session")
    rf.life.begin()
    return rf


@pytest.mark.parametrize("mode,call", [
    ("live", ("GET", "/posts")), ("live", ("DELETE", "/posts")), ("live", ("POST", "/posts/x/comments")),
    ("live", ("GET", f"/posts/{POST_ID}")), ("live", ("POST", "/agents/status")), ("live", ("GET", "/posts?x=1")),
    ("lookup", ("POST", "/posts")), ("lookup", ("POST", "/verify")), ("lookup", ("GET", "/agents/status")),
    ("read-post", ("GET", "/posts")), ("read-post", ("GET", "/posts/other")), ("read-post", ("POST", "/posts")),
])
def test_any_other_moltbook_call_is_refused_before_the_network(world, mode, call):
    rf = armed(world)
    rf.mode, rf.post_id = mode, POST_ID
    with pytest.raises(fp.CallRefused):
        rf(*call, None, {})
    assert world.platform.calls == []


def test_a_second_post_and_a_second_eligibility_read_are_refused(world):
    rf = armed(world)
    rf("GET", "/agents/status", None, {})
    with pytest.raises(fp.CallRefused):
        rf("GET", "/agents/status", None, {})
    rf("POST", "/posts", PAYLOAD, {})
    with pytest.raises(fp.CallRefused):
        rf("POST", "/posts", PAYLOAD, {})


def test_a_post_with_no_eligibility_read_is_not_admitted(world):
    rf = armed(world)
    with pytest.raises(fp.AdmissionRefused):
        rf("POST", "/posts", PAYLOAD, {})
    assert world.platform.calls == []


# ───────────────────────── Redirects against real sockets ────────────────────

class Dummy(http.server.BaseHTTPRequestHandler):
    def _answer(self):
        self.server.seen.append((self.command, self.path, self.headers.get("Authorization")))
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        status, body, headers = self.server.reply
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    do_GET = do_POST = _answer

    def log_message(self, *args):
        pass


@pytest.fixture
def servers():
    made = []

    def start(reply):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Dummy)
        server.seen, server.reply = [], reply
        threading.Thread(target=server.serve_forever, daemon=True).start()
        made.append(server)
        return server, f"http://127.0.0.1:{server.server_port}"
    yield start
    for server in made:
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
@pytest.mark.parametrize("method", ["GET", "POST"])
def test_redirects_are_not_followed_and_the_key_never_reaches_a_second_address(servers, status, method):
    second, second_url = servers((200, b'{"success": true}', {}))
    _, first_url = servers((status, b"{}", {"Location": second_url + "/x"}))
    fp.install_redirect_block()
    answer = fp.real_request(first_url, method, "/posts", {"a": 1} if method == "POST" else None,
                             {"Authorization": f"Bearer {KEY}"})
    assert answer.status_code == status and second.seen == []


def test_a_real_non_json_error_page_gives_back_its_text_and_status(servers):
    _, url = servers((503, b"<html>down</html>", {}))
    fp.install_redirect_block()
    with pytest.raises(ValueError) as caught:
        fp.real_request(url, "GET", "/x", None, {})
    found = fp.undecodable_record(caught.value)
    assert found["text"] == "<html>down</html>" and found["status_code"] == 503


def test_a_whole_live_run_over_a_real_socket(ready, servers):
    server, url = servers((302, b"{}", {"Location": "http://127.0.0.1:1/"}))
    ready.platform.routes[("POST", "/posts")] = lambda: fp.real_request(url, "POST", "/posts", PAYLOAD, {})
    ready.live()
    assert len(server.seen) == 1 and "RedirectRefused" in ready.out


# ───────────────────────────── Credentials ───────────────────────────────────

def forms_of(key):
    raw = key.encode()
    return [key, urllib.parse.quote(key, safe=""), base64.b64encode(raw).decode().rstrip("=")[:-1],
            base64.b64encode(b"Bearer " + raw).decode()[12:36]]


def test_the_cleaner_removes_every_form_and_says_what_where_and_why():
    key = "ab+/cd%ef=ghijklmnop"
    cleaner = fp.Cleaner(key)
    for text in (key, repr(key), urllib.parse.quote(key, safe=""), base64.b64encode(key.encode()).decode(),
                 base64.b64encode(b"x" + key.encode()).decode(), base64.b64encode(b"xy" + key.encode()).decode(),
                 base64.urlsafe_b64encode(key.encode()).decode(), f"Bearer {key}"):
        notes = []
        assert "[REDACTED:api_key]" in cleaner.text(f"<{text}>", "$.x", notes), text
        assert notes[0]["where"] == "$.x" and notes[0]["what"] and notes[0]["why"]
    assert "someone-elses" not in cleaner.text("Authorization: Bearer someone-elses-token")
    assert "ABC123" not in cleaner.text("molt" + "dev_ABC123")


def test_a_response_that_echoes_the_key_is_redacted_everywhere(ready):
    echoed = pending()
    echoed.body["debug"] = {"auth": f"Bearer {KEY}", KEY: urllib.parse.quote(KEY),
                            "b64": base64.b64encode(KEY.encode()).decode()}
    ready.platform.routes[("POST", "/posts")] = echoed
    ready.live()
    everything = ready.every_byte().decode() + ready.out
    for form in forms_of(KEY):
        assert form not in everything
    event = next(e for e in ready.events("evidence") if e["type"] == "POST_RESPONSE")
    assert event["redactions"] and "$.response.body.debug" in json.dumps(event["redactions"])
    assert "raw bytes" in event["response"]["form"] and "not raw" in event["response"]["form"]


@pytest.mark.parametrize("where", ["eligibility", "post", "verify"])
def test_an_exception_that_carries_the_key_is_redacted_everywhere(ready, where):
    route = {"eligibility": ("GET", "/agents/status"), "post": ("POST", "/posts"), "verify": ("POST", "/verify")}[where]

    def fail():
        try:
            raise ValueError(f"Invalid header value b'Bearer {KEY}'")
        except ValueError as exc:
            raise RuntimeError(f"wrapped {KEY!r}") from exc
    ready.platform.routes[route] = fail
    ready.live()
    everything = ready.every_byte().decode() + ready.out
    assert KEY not in everything and "RuntimeError" in everything and "ValueError" in everything


def test_headers_are_allowlisted_and_the_rest_are_only_named(ready):
    ready.live()
    saved = next(e for e in ready.events("evidence") if e["type"] == "ELIGIBILITY_RESPONSE")["response"]
    assert "date" in saved["headers"] and saved["dropped_header_names"] == ["set-cookie"]
    assert b"secret=1" not in ready.every_byte()


def test_a_failure_in_the_cleaner_shows_only_the_type_and_step():
    class Broken(fp.Cleaner):
        def text(self, *a, **k):
            raise RuntimeError(KEY)
    summary = fp.summarize_error(ValueError(KEY), Broken(), "C4-11")
    assert summary == {"kind": "error type only; cleaning failed", "step": "C4-11", "type": "ValueError"}


def test_an_unexpected_error_goes_through_the_same_path(world, monkeypatch, capfd):
    def broken(d, args):
        d.cleaner.set_key(KEY)
        thread = threading.Thread(target=lambda: 1 / 0)
        thread.start()
        thread.join()
        raise RuntimeError(f"Bearer {KEY}")
    monkeypatch.setitem(fp.COMMANDS, "prepare", broken)
    assert world.run("prepare") == 2
    captured = capfd.readouterr()
    assert KEY not in world.out + captured.out + captured.err
    assert "ZeroDivisionError" in world.out and "RuntimeError" in world.out and "Traceback" not in captured.err


def test_no_command_shows_or_saves_the_key(ready):
    ready.run("dry-run")
    ready.live()
    out = ready.out
    ready.platform.routes[("GET", "/posts")] = response(200, {"posts": [], "has_more": False})
    ready.platform.routes[("GET", f"/posts/{POST_ID}")] = response(200, {"post": {"id": POST_ID}, "k": KEY})
    ready.run("lookup", "--action-id", ACTION)
    out += ready.out
    ready.run("read-post", "--action-id", ACTION)
    out += ready.out
    for form in forms_of(KEY):
        assert form not in out and form.encode() not in ready.every_byte()


# ───────────────────────────── Locking and the session log ───────────────────

PRODUCTION = [("open-log", "--go2", GO2), ("live", "--go2", GO2), ("rerun", "--go2", GO2), ("init-safety",),
              ("clear-kill",), ("lookup", "--action-id", ACTION), ("read-post", "--action-id", ACTION)]


@pytest.mark.parametrize("argv", PRODUCTION)
def test_each_production_command_is_refused_while_another_holds_the_lock(ready, argv):
    code = ("import sys, filelock; l = filelock.FileLock(sys.argv[1]); l.acquire(); print('held', flush=True);"
            "sys.stdin.read()")
    holder = subprocess.Popen([sys.executable, "-c", code, str(ready.paths.lock)], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "held"
        before = ready.every_byte()
        assert ready.run(*argv) == 1 and "Only one can run" in ready.out
        assert ready.every_byte() == before
    finally:
        holder.kill()                          # the process dies without releasing the lock
        holder.wait()
    ready.run(*argv)
    assert "Only one can run" not in ready.out


@pytest.mark.parametrize("argv", PRODUCTION)
def test_each_production_command_takes_the_lock_before_reading_any_record(ready, monkeypatch, argv):
    order = []
    real_lock, real_read = fp.exclusive, fp.EventRecord.read

    def lock(path):
        order.append("lock")
        return real_lock(path)

    def read(path):
        order.append("read")
        return real_read(path)
    monkeypatch.setattr(fp, "exclusive", lock)
    monkeypatch.setattr(fp.EventRecord, "read", staticmethod(read))
    ready.run(*argv)
    assert order[0] == "lock"


@pytest.mark.parametrize("command", ["live", "rerun", "init-safety", "clear-kill"])
def test_these_commands_need_an_interactive_terminal(ready, command):
    argv = (command, "--go2", GO2) if command in ("live", "rerun") else (command,)
    before = ready.every_byte()
    assert ready.run(*argv, tty=False) == 1 and "interactive" in ready.out
    assert ready.every_byte() == before


def test_the_start_is_logged_before_the_key_is_loaded(ready, monkeypatch):
    seen = []
    real = fp.load_key
    monkeypatch.setattr(fp, "load_key", lambda d: (seen.append(ready.kinds("session")[-1]), seen.append(
        ready.kill_events[-1]["type"]), real(d))[-1])
    ready.live()
    assert "SESSION_START" in ready.kinds("session") and seen[1] == "SESSION_OPEN"


def test_no_session_starts_if_the_log_entry_cannot_be_saved(ready, monkeypatch):
    monkeypatch.setattr(fp, "load_key", lambda d: pytest.fail("the key was loaded"))
    ready.on_save(lambda path, data: (_ for _ in ()).throw(OSError("x")) if path == ready.paths.session(ACTION) else None)
    assert ready.live() != 0 and ready.platform.calls == []


@pytest.mark.parametrize("damage", ["missing", "edited", "removed entry", "other", "unreadable"])
def test_a_missing_or_broken_log_blocks_a_start(ready, damage):
    ready.live(answers={"at this keyboard": "no"})
    path = ready.paths.session(ACTION)
    data = ready.read(path)
    if damage == "missing":
        path.unlink()
    elif damage == "unreadable":
        path.write_text("{")
    else:
        if damage == "edited":
            data["events"][1]["command"] = "x"
        elif damage == "removed entry":
            del data["events"][1]
        else:
            data["action_id"] = "other"
        path.write_text(json.dumps(data))
    assert ready.live() == 1 and ready.platform.calls == []


def test_every_stop_and_session_end_is_logged(ready):
    ready.live(answers={"Gate 5": "no"})
    entries = ready.events("session")
    assert entries[-2]["type"] == "STOP" and "Not confirmed" in entries[-2]["reason"]
    assert entries[-1]["type"] == "SESSION_END" and entries[-1]["ended"] == "STOP"


def test_the_log_is_opened_once(ready):
    assert ready.run("open-log", "--go2", GO2) == 1 and "already exists" in ready.out


# ───────────────────────────── lookup and read-post ──────────────────────────

def state_without_evidence(w):
    return {p: p.read_bytes() for p in w.paths.state.rglob("*")
            if p.is_file() and p != w.paths.evidence(ACTION) and p != w.paths.lock}


def test_lookup_records_what_it_searched_and_changes_nothing_else(ready):
    ready.live()
    before, earlier = state_without_evidence(ready), ready.events("evidence")
    ready.platform.routes[("GET", "/posts")] = response(200, {"posts": [{"id": POST_ID, "title": "x"}, {"id": "q"}],
                                                              "has_more": True})
    assert ready.run("lookup", "--action-id", ACTION) == 0
    finding = ready.events("evidence")[-1]
    assert finding["matches"] == [POST_ID] and finding["posts_seen"] == 2 and finding["more_pages_exist"] is True
    assert "hidden or pending" in finding["could_not_see"] and "decides nothing" in ready.out
    assert state_without_evidence(ready) == before and ready.events("evidence")[: len(earlier)] == earlier


@pytest.mark.parametrize("answer", [response(401, {"posts": []}), response(200, {}), response(200, {"success": False, "posts": []})])
def test_a_lookup_that_did_not_work_is_not_called_complete(ready, answer):
    ready.live()
    ready.platform.routes[("GET", "/posts")] = answer
    ready.run("lookup", "--action-id", ACTION)
    assert ready.events("evidence")[-1]["completed"] is False


def test_read_post_uses_only_the_saved_id_and_changes_nothing_else(ready):
    ready.live()
    before = state_without_evidence(ready)
    ready.platform.routes[("GET", f"/posts/{POST_ID}")] = response(404, {"success": False, "error": "not found"})
    assert ready.run("read-post", "--action-id", ACTION) == 0
    finding = ready.events("evidence")[-1]
    assert finding["status_code"] == 404 and finding["challenge_expired_before_the_read_began"] is False
    assert ready.platform.paths[-1] == f"GET /posts/{POST_ID}"
    assert state_without_evidence(ready) == before and "discharge a rider" in ready.out


@pytest.mark.parametrize("bad", ["../agents/status", "a b", "", None, 5])
def test_read_post_stops_without_a_usable_saved_id(ready, bad):
    ready.platform.routes[("POST", "/posts")] = pending(id=bad)
    ready.live()
    calls = len(ready.platform.calls)
    assert ready.run("read-post", "--action-id", ACTION) == 1 and len(ready.platform.calls) == calls


@pytest.mark.parametrize("command", ["lookup", "read-post"])
def test_the_read_only_commands_need_an_attempted_post(ready, command):
    assert ready.run(command, "--action-id", ACTION) == 1 and ready.platform.calls == []
    assert ready.run(command, "--action-id", "../x") == 1


# ───────────────────────────── The real keyboard listener ────────────────────

@pytest.mark.skipif(os.name == "nt", reason="uses a POSIX pipe as the keyboard")
def test_the_keyboard_listener_sees_kill_without_blocking(monkeypatch):
    read, write = os.pipe()
    monkeypatch.setattr(sys, "stdin", os.fdopen(read, "r"))
    listener = fp.KillListener()
    started = time.perf_counter()
    assert listener.poll(0.02) is False and time.perf_counter() - started < 1
    os.write(write, b"kil")
    assert listener.poll(1) is False
    os.write(write, b"l\n")
    assert listener.poll(1) is True
    os.close(write)


def test_the_script_imports_the_governed_code_and_does_not_copy_it():
    source = (ROOT / "tools" / "m7_first_post.py").read_text(encoding="utf-8")
    for name in ("def scan_content", "def scan_links", "def scan_identity", "def resolve(", "def real_request",
                 "def solve_captcha", "urlopen("):
        assert name not in source


# ─────────── Regression tests for the independent build review of c1b39d3 ─────

class BrokenListener(FakeListener):
    """The keyboard fails with an ordinary error, not a Ctrl+C."""

    def __init__(self, world, at):
        super().__init__()
        self.world, self.at = world, at

    def poll(self, seconds):
        time.sleep(0.001)
        if self.at in self.world.platform.paths:
            raise OSError("the console went away")
        return False


def with_listener(w, make):
    real = World.new_process

    def new(self):
        d = real(self)
        d.listener = self.listener = make()
        return d
    w.monkeypatch.setattr(World, "new_process", new)


@pytest.mark.parametrize("at,then", [("GET /agents/status", "POST /posts"), ("POST /posts", "POST /verify")])
def test_b1_a_failed_keyboard_never_ends_the_wait(ready, at, then):
    """The listener fails while a request is in flight. Nothing may be recorded until the work is over."""
    with_listener(ready, lambda: BrokenListener(ready, at))
    route = tuple(at.split(" "))
    normal = ready.platform.routes[route]
    ready.platform.routes[route] = lambda: (time.sleep(0.3), normal())[1]
    held = []
    ready.on_save(lambda path, data: held.append(threading.active_count())
                  if b"SESSION_RESULT" in data or b"SESSION_CLOSED" in data[-400:] else None)
    alive = []
    real = fp.record_outcome

    def record(*args):
        alive.append([t.name for t in threading.enumerate() if t.name == "m7-first-post-send"])
        return real(*args)
    ready.monkeypatch.setattr(fp, "record_outcome", record)
    assert ready.live() == 0, ready.out
    assert alive == [[]]
    assert then in ready.platform.paths and "keyboard cannot be read" in ready.out
    facts = ready.result["facts"]
    assert facts["worker_finished"] and facts["post_network_function_invoked"] and facts["answer_network_function_invoked"]
    assert ready.events("attempt")[-1]["publication_status"] == "published"
    assert not any(e["type"] == "ENGAGED" for e in ready.kill_events)      # no new automated trigger


def test_b1_ctrl_c_still_kills_after_the_keyboard_is_lost(ready):
    """A real SIGINT, delivered while the main thread is really waiting."""
    with_listener(ready, lambda: BrokenListener(ready, "GET /agents/status"))

    def slow():
        end = time.time() + 5
        while "keyboard cannot be read" not in ready.d.console.text and time.time() < end:
            time.sleep(0.002)
        signal.raise_signal(signal.SIGINT)
        while not ready.gates[-1].switch.engaged and time.time() < end:
            time.sleep(0.002)
        return claimed()
    ready.platform.routes[("GET", "/agents/status")] = slow
    ready.live()
    assert "KILL is in effect" in ready.out and "POST /posts" not in ready.platform.paths
    assert signal.getsignal(signal.SIGINT) is signal.default_int_handler


def test_b1_a_screen_that_fails_never_ends_the_wait(ready):
    ready.platform.routes[("POST", "/posts")] = lambda: (setattr(ready.listener, "kill", True), time.sleep(0.2), pending())[2]
    real = FakeConsole.say

    def say(self, text=""):
        if "KILL is in effect" in text:
            raise OSError("screen")
        real(self, text)
    ready.monkeypatch.setattr(FakeConsole, "say", say)
    ready.live()
    assert ready.result["facts"]["worker_finished"] and "POST /verify" not in ready.platform.paths


def test_b1_a_worker_that_cannot_start_leaves_go2_frozen(ready):
    real = threading.Thread.start            # Git on Windows needs its own threads, so only the worker fails

    def start(self):
        if self.name == "m7-first-post-send":
            raise RuntimeError("no threads")
        real(self)
    ready.monkeypatch.setattr(threading.Thread, "start", start)
    ready.live()
    assert ready.kinds("attempt")[-1] == "FROZEN" and ready.platform.calls == []


def test_b1_an_outcome_cannot_be_recorded_before_the_worker_ends(world):
    rf = armed(world)
    with pytest.raises(RuntimeError, match="still act"):
        fp.record_outcome(world.d, rf, rf.attempt, None, None)


def test_b1_the_lock_is_held_until_the_worker_ends(ready):
    with_listener(ready, lambda: BrokenListener(ready, "GET /agents/status"))
    seen = []

    def slow():
        time.sleep(0.2)
        try:
            with fp.exclusive(ready.paths.lock):
                seen.append("free")
        except fp.Stop:
            seen.append("held")
        return pending()
    ready.platform.routes[("POST", "/posts")] = slow
    ready.live()
    assert seen == ["held"]


def test_b2_admission_and_invocation_are_recorded_separately_and_bound(ready):
    ready.live()
    facts, identity = ready.result["facts"], ready.result["attempt"]
    assert all(facts[k] is True for k in ("post_admitted", "post_network_function_invoked", "answer_admitted",
                                          "answer_network_function_invoked"))
    assert identity["action_id"] == ACTION and identity["approval_trace_id"].startswith(fp.APPROVAL_PREFIX)
    consumed = next(e for e in ready.events("attempt") if e["event_type"] == "CONSUMED")
    bound = [e for e in ready.events("evidence")] + [consumed, ready.events("attempt")[-1]]
    assert all(e["attempt"] == identity for e in bound)


def test_b2_a_repeated_answer_is_not_recorded_as_withheld(world):
    rf = armed(world)
    rf("GET", "/agents/status", None, {})
    rf("POST", "/posts", PAYLOAD, {})
    rf("POST", "/verify", {"verification_code": CODE, "answer": "15.00"}, {})
    with pytest.raises(fp.VerificationWithheld):
        rf("POST", "/verify", {"verification_code": CODE, "answer": "15.00"}, {})
    kinds = [e["type"] for e in rf.evidence.events()]
    assert "ANSWER_REPEAT_REFUSED" in kinds and "ANSWER_WITHHELD" not in kinds


def unreadable_captcha():
    answer = pending()
    answer.body["post"]["verification"]["challenge_text"] = "no numbers"
    return answer


def test_b2_part_b_is_named_only_on_complete_saved_evidence(ready):
    ready.platform.routes[("POST", "/posts")] = unreadable_captcha
    ready.live()
    assert "No answer was admitted. Envelope Amendment 2, Part B covers it" in ready.out
    events, attempt, identity = ready.events("evidence"), ready.events("attempt"), ready.result["attempt"]
    assert fp.part_b_gaps(events, attempt, identity) == []

    def broken(change):
        copied = copy.deepcopy(events)
        change(copied)
        return fp.part_b_gaps(copied, attempt, identity)
    result = lambda es: next(e for e in es if e["type"] == "SESSION_RESULT")  # noqa: E731
    changes = [
        lambda es: result(es)["facts"].update(answer_admitted=True), lambda es: result(es)["facts"].pop("answer_admitted"),
        lambda es: result(es)["facts"].update(answer_network_function_invoked=True),
        lambda es: result(es)["facts"].update(worker_finished=False), lambda es: result(es).update(unsaved=["x"]),
        lambda es: result(es)["attempt"].update(session_id="other"), lambda es: es.remove(result(es)),
        lambda es: es.append({"type": "ANSWER_RESPONSE"}), lambda es: es.append({"type": "ANSWER_REPEAT_REFUSED"}),
        lambda es: es.remove(next(e for e in es if e["type"] == "POST_RESPONSE")),
        lambda es: result(es)["assessment"].update(form=None),
    ]
    assert all(broken(c) for c in changes)
    assert fp.part_b_gaps(events, [*attempt, {"event_type": "OUTCOME"}], identity)
    assert fp.part_b_gaps(events, [], identity) and fp.part_b_gaps(events, attempt, None)


def test_b2_part_b_is_not_named_when_evidence_is_missing(ready):
    ready.platform.routes[("POST", "/posts")] = unreadable_captcha
    ready.on_save(lambda path, data: (_ for _ in ()).throw(OSError("x"))
                  if path == ready.paths.evidence(ACTION) and b"SESSION_RESULT" in data else None)
    ready.live()
    assert "do not support Envelope Amendment 2, Part B" in ready.out and "Part B covers it" not in ready.out


def test_b2_part_a_is_named_only_on_complete_saved_evidence(ready):
    ready.on_start_save(lambda: ready.clock.advance(301))
    ready.live()
    assert "Part A may apply" in ready.out
    events, attempt, identity = ready.events("evidence"), ready.events("attempt"), ready.result["attempt"]
    assert fp.part_a_gaps(events, attempt, identity) == []
    assert fp.part_a_gaps([*events, {"type": "POST_RESPONSE"}], attempt, identity)
    assert fp.part_a_gaps([e for e in events if e["type"] != "ADMISSION_REFUSED"], attempt, identity)
    assert fp.part_a_gaps(events, [*attempt, {"event_type": "CONSUMED", "attempt": {"session_id": "z"}}], identity)
    edited = copy.deepcopy(events)
    edited[-1]["facts"]["post_admitted"] = True
    assert fp.part_a_gaps(edited, attempt, identity)


@pytest.mark.parametrize("how", ["deleted", "unsigned again"])
def test_b4_a_signed_go2_that_disappeared_must_still_be_resolved(world, how):
    world.run("init-safety")
    gone = "docs/m7_go2_decision_2026-12-01.md"
    world.publish(text="Authorized by (operator): Kevin Brown\n", path=gone)
    if how == "deleted":
        git(world.author, "rm", "-q", gone)
        listed = {OLD_GO2: "never signed"}
    else:
        world.publish(text="Authorized by (operator): [BLANK - operator only]\n", path=gone)
        listed = {OLD_GO2: "never signed", gone: "never signed"}
    world.publish(earlier=listed)
    assert world.run("open-log", "--go2", GO2) == 1 and gone in world.out
    world.publish(earlier={OLD_GO2: "never signed", gone: "retired - docs/x.md"})
    assert world.run("open-log", "--go2", GO2) == 0, world.out


def test_b4_a_go2_file_cannot_be_reused_for_a_different_authorization(world):
    world.run("init-safety")
    world.publish(authorized_action_id=ACTION.replace("1", "7"), expires="2099-01-01T00:00:00+00:00")
    world.publish()
    assert world.run("open-log", "--go2", GO2) == 1 and "different signed authorization" in world.out


def test_b4_a_wording_change_to_the_same_authorization_is_not_a_second_one(world):
    world.run("init-safety")
    text = world.go2_text()
    world.publish(text=text)
    world.publish(text=text.replace("# GO-2", "# GO-2 (signed)"))
    assert world.run("open-log", "--go2", GO2) == 0, world.out


def test_b4_history_that_is_not_complete_stops(world):
    world.run("init-safety")
    world.publish()
    shallow = world.base / "shallow"
    git(world.base, "clone", "-q", "--depth", "1", (world.base / "origin.git").as_uri(), str(shallow))
    with pytest.raises(fp.Stop, match="full history"):
        fp.read_go2(fp.Deps(root=shallow, console=world.d.console), GO2)


class SteppingClock(FakeClock):
    """Every look at either clock takes 50 ms once `on` is set."""
    on = False

    def mono(self):
        if self.on:
            self.steady += 0.05
        self.last = super().mono()
        return self.last

    def now(self):
        if self.on:
            self.steady += 0.05
        return super().now()


def test_b5_the_age_is_judged_at_the_last_clock_reading_before_admission(world):
    world.clock = SteppingClock()
    rf = armed(world)
    rf("GET", "/agents/status", None, {})
    world.clock.on = True
    reasons = rf.gate.admit("post", rf._admission_problems)
    assert reasons == [] and rf.marks["T6"] == world.clock.last            # nothing looked later than T6


def test_b5_slow_expiry_checks_cannot_carry_an_old_observation_past_the_limit(world):
    world.clock = SteppingClock()
    rf = armed(world)
    rf("GET", "/agents/status", None, {})
    rf.marks["T0"] = world.clock.mono()
    rf.age_limit_ms = 60
    world.clock.on = True                      # the wall reading and the T6 reading cost 100 ms together
    assert "the eligibility observation is older than the accepted limit" in rf.gate.admit("post", rf._admission_problems)


@pytest.mark.parametrize("name", ["verification_code", "challenge_text", "expires_at", "id", "title",
                                  "verification_status"])
def test_b6_an_essential_field_changed_by_redaction_withholds_the_answer(ready, name):
    answer = pending()
    target = answer.body["post"] if name in answer.body["post"] else answer.body["post"]["verification"]
    target[name] = "12 plus 3 molt" + "dev_abcdef" if name == "challenge_text" else KEY
    if name == "expires_at":
        target[name] = "2099-01-01T00:00:00Z"     # here the fake key is the same text as the date
        (ready.root / ".env").write_text("MOLTBOOK_API_KEY=2099-01-01T00:00:00Z\n")
    ready.platform.routes[("POST", "/posts")] = answer
    ready.live()
    assert "POST /verify" not in ready.platform.paths
    withheld = [e for e in ready.events("evidence") if e["type"] == "ANSWER_WITHHELD"]
    assert withheld and KEY.encode() not in ready.every_byte()
    assert "changed by credential redaction" in json.dumps(ready.result["assessment"])


def test_b6_redaction_elsewhere_does_not_matter(ready):
    answer = pending()
    answer.body["debug"] = KEY
    ready.platform.routes[("POST", "/posts")] = answer
    assert ready.live() == 0 and ready.events("attempt")[-1]["saved_response_check"] == "consistent"


@pytest.mark.parametrize("form", ["post", "verify"])
def test_b6_publication_is_uncertain_if_redaction_changed_an_essential_field(ready, form):
    if form == "post":
        answer = trusted()
        answer.body["post"]["id"] = KEY
        ready.platform.routes[("POST", "/posts")] = answer
    else:
        ready.platform.routes[("POST", "/verify")] = verified(content_id=KEY)
    ready.live()
    outcome = ready.events("attempt")[-1]
    assert outcome["saved_response_check"] == "uncertain"
    assert "changed by credential redaction" in " ".join(outcome["mismatches"])


def test_b7_lookup_searches_for_the_authorized_text_not_the_current_file(ready):
    ready.live()
    ready.set_payload({**PAYLOAD, "title": "Edited since"})
    ready.platform.routes[("GET", "/posts")] = response(200, {"posts": [
        {"id": "a", "title": "Edited since"}, {"id": "b", "title": PAYLOAD["title"]}]})
    assert ready.run("lookup", "--action-id", ACTION) == 0
    finding = ready.events("evidence")[-1]
    assert finding["matches"] == ["b"] and finding["title_searched_for"] == PAYLOAD["title"]
    assert finding["payload_hash"] == fp.canonical_payload_hash(PAYLOAD) and "approvals/" in finding["payload_source"]


def test_b7_lookup_stops_if_the_authorized_text_cannot_be_established(ready):
    ready.live()
    for path in ready.paths.approvals.iterdir():
        path.write_bytes(path.read_bytes() + b" ")
    calls = len(ready.platform.calls)
    ready.set_payload({**PAYLOAD, "title": "Edited since"})
    assert ready.run("lookup", "--action-id", ACTION) == 1 and "cannot be established" in ready.out
    assert len(ready.platform.calls) == calls


def test_b7_an_unchanged_file_is_used_only_by_hash(ready):
    ready.live()
    shutil.rmtree(ready.paths.approvals)
    ready.platform.routes[("GET", "/posts")] = response(200, {"posts": []})
    assert ready.run("lookup", "--action-id", ACTION) == 0
    assert "hash matches" in ready.events("evidence")[-1]["payload_source"]


@pytest.mark.parametrize("before,expected", [(-1, False), (1, True)])
def test_b7_expiry_is_judged_when_the_read_begins(ready, before, expected):
    """The read starts one second before (or after) expiry and always ends well after it."""
    expiry = ready.clock.now() + timedelta(seconds=100)
    answer = pending()
    answer.body["post"]["verification"]["expires_at"] = expiry.isoformat()
    ready.platform.routes[("POST", "/posts")] = answer
    ready.live()
    ready.clock.advance((expiry - ready.clock.now()).total_seconds() + (before if before > 0 else before * 5))
    ready.platform.routes[("GET", f"/posts/{POST_ID}")] = lambda: (ready.clock.advance(60), response(200, {}))[1]
    ready.run("read-post", "--action-id", ACTION)
    finding = ready.events("evidence")[-1]
    assert finding["challenge_expired_before_the_read_began"] is expected
    assert fp._time(finding["read_finished_at"]) > expiry


def test_b8_every_gate_runs_at_its_signed_place_after_the_rider_review(ready):
    """Conditions that were fine at the early checks fail at the gate itself."""
    at = {"answer": None}

    def during_rider():
        at["answer"]()
        return "CONFIRM"
    cases = {
        "Gate 2": lambda: ready.clock.advance(7200),
        "not the text": lambda: ready.set_payload({**PAYLOAD, "title": "Changed"}),
        "not clean": lambda: (ready.root / "stray").write_text("x"),
        "API key in .env changed": lambda: (ready.root / ".env").write_text("MOLTBOOK_API_KEY=another-key-0123\n"),
        "FROZEN": lambda: ready.paths.attempt(ACTION).write_text(json.dumps(
            {"events": [{"event_type": "ATTEMPT_IN_PROGRESS"}]})),
        "changed on origin": lambda: ready.publish(text=ready.go2_text().replace("# GO-2", "# GO-2 edited")),
    }
    for words, act in cases.items():
        at["answer"] = act
        assert ready.live(answers={"Confirm the rider": during_rider}) == 1
        assert words in ready.out, (words, ready.out)
        assert ready.platform.calls == [] and not ready.paths.evaluation(ACTION).exists()
        ready.clock.wall = ready.clock.steady = 0
        ready.set_payload(PAYLOAD)
        (ready.root / "stray").unlink(missing_ok=True)
        (ready.root / ".env").write_text(f"MOLTBOOK_API_KEY={KEY}\n")
        ready.paths.attempt(ACTION).unlink(missing_ok=True)


def test_b8_the_credential_is_confirmed_at_gate_3_for_every_entry(ready):
    for _ in range(2):
        assert ready.live(answers={"same credential": "yes"}) == 1
        assert not ready.paths.evaluation(ACTION).exists()
    assert ready.live() == 0
    assert sum("same credential" in p for p in ready.d.console.prompts) == 1
    entries = [e for e in ready.events("session") if e["type"] == "CREDENTIAL_CONFIRMATION"]
    assert len(entries) == 1
    everything = json.dumps(ready.events("session"))
    assert KEY not in everything and hashlib.sha256(KEY.encode()).hexdigest() not in everything


def test_b8_a_rerun_confirms_the_credential_too(ready):
    uncertain(ready)
    assert ready.rerun(answers={"same credential": "no"}) == 1
    assert fp.inspect_history(ready.d, ACTION, False).status == "uncertain"
    assert ready.rerun() == 0, ready.out


def test_g2_the_windows_keyboard_reader_with_a_stand_in_for_msvcrt(monkeypatch):
    """The logic of the Windows branch. A person still checks the real keyboard before pinning."""
    typed = list("kill\r")

    class FakeMsvcrt:
        kbhit = staticmethod(lambda: bool(typed))
        getwch = staticmethod(lambda: typed.pop(0))
        putwch = staticmethod(lambda char: None)
    monkeypatch.setitem(sys.modules, "msvcrt", FakeMsvcrt)
    monkeypatch.setattr(fp, "ON_WINDOWS", True)
    listener = fp.KillListener()
    assert listener.poll(0.03) is True
    typed[:] = ["\x03"]
    with pytest.raises(KeyboardInterrupt):
        fp.KillListener().poll(0.03)


# ─────────── Regression tests for the re-review of 6334278 (B1-R, B2-R) ────────

def watch_ending(w):
    """Records whether the send could still act each time a record claims, or implies, that it ended."""
    seen, lives = [], []
    real = fp.SendLifecycle.__init__

    def init(self):
        real(self)
        lives.append(self)
    w.monkeypatch.setattr(fp.SendLifecycle, "__init__", init)

    def check(path, data):
        name = path.name
        last = json.loads(data)["events"][-1] if b'"events"' in data else {}
        kind = last.get("type") or last.get("event_type")
        if kind in ("SESSION_RESULT", "SESSION_CLOSED", "SESSION_END", "OUTCOME", "FROZEN") or "facts" in last:
            seen.append((name, kind, all(life.over() for life in lives)))
    return seen, lives, check


class InterruptedWarning:
    """The reviewer's first counterexample: the keyboard fails, then Ctrl+C lands in the warning."""

    def __init__(self, w, how):
        self.hits = 0
        real = FakeConsole.say

        def say(console, text=""):
            if "keyboard cannot be read" in text and not self.hits:
                self.hits += 1
                if how == "raised":
                    raise KeyboardInterrupt
                signal.raise_signal(signal.SIGINT)
            real(console, text)
        w.monkeypatch.setattr(FakeConsole, "say", say)


def hold_before_the_answer(w, until):
    """Holds the worker immediately before verification admission."""
    real = fp.AdmissionGate.admit

    def admit(self, which, reasons):
        if which == "answer":
            end = time.time() + 5
            while not until(self) and time.time() < end:
                time.sleep(0.002)
            time.sleep(0.1)
        return real(self, which, reasons)
    w.monkeypatch.setattr(fp.AdmissionGate, "admit", admit)


@pytest.mark.parametrize("how", ["raised", "signal"])
@pytest.mark.parametrize("late_save_fails", [False, True])
def test_b1r_an_interruption_inside_the_warning_cannot_end_the_wait(ready, how, late_save_fails):
    with_listener(ready, lambda: BrokenListener(ready, "POST /posts"))
    warning = InterruptedWarning(ready, how)
    hold_before_the_answer(ready, lambda gate: gate.switch.engaged)
    seen, _, check = watch_ending(ready)

    def hook(path, data):
        check(path, data)
        if late_save_fails and path == ready.paths.evidence(ACTION) and b"ANSWER_" in data \
                and b"SESSION_RESULT" not in data:
            raise OSError("disk")
    ready.on_save(hook)
    ready.live()
    assert warning.hits == 1 and seen and all(over for _, _, over in seen), seen
    assert "KILL is in effect" in ready.out and "POST /verify" not in ready.platform.paths
    facts = ready.result["facts"]
    assert facts["answer_admitted"] is False and facts["worker_finished"] is True
    gaps = fp.part_b_gaps(ready.events("evidence"), ready.events("attempt"), ready.result["attempt"])
    assert bool(gaps) is late_save_fails
    assert ("Part B covers it" in ready.out) is not late_save_fails


def test_b1r_a_late_answer_is_in_the_record_and_a_late_save_failure_too(ready):
    """The second counterexample, with the answer going out: no clean Part B result can survive."""
    with_listener(ready, lambda: BrokenListener(ready, "POST /posts"))
    ready.platform.routes[("POST", "/verify")] = lambda: (time.sleep(0.3), verified())[1]
    seen, _, check = watch_ending(ready)

    def hook(path, data):
        check(path, data)
        if path == ready.paths.evidence(ACTION) and b"ANSWER_RESPONSE" in data and b"SESSION_RESULT" not in data:
            raise OSError("disk")
    ready.on_save(hook)
    ready.live()
    assert all(over for _, _, over in seen)
    result = ready.result
    assert result["facts"]["answer_admitted"] and result["facts"]["answer_network_function_invoked"]
    assert any("ANSWER_RESPONSE" in x for x in result["unsaved"])
    assert fp.part_b_gaps(ready.events("evidence"), ready.events("attempt"), result["attempt"])
    assert "Part B covers it" not in ready.out


def simple_send(w, life, seconds=0.05, listener=None):
    """send_with_operator() around a stand-in transport."""
    acts = []

    class Transport:
        def check_eligibility(self):
            acts.append("read")
            time.sleep(seconds)

        def send(self, envelope):
            acts.append("send")
            time.sleep(seconds)
            acts.append("done")
            return "result"
    w.d.listener = listener or FakeListener()
    gate = fp.AdmissionGate(fp.KillSwitch())
    return acts, gate, fp.send_with_operator(w.d, Transport(), None, gate, "op", life)


@pytest.mark.parametrize("trial", range(12))
def test_b1r_real_interrupts_at_any_moment_never_end_the_wait_early(world, trial):
    """A storm of real SIGINTs through start, waiting, kill processing and reporting."""
    life, stop = fp.SendLifecycle(), threading.Event()
    rng = random.Random(trial)

    def storm():
        while not life.over() and not stop.is_set():
            signal.raise_signal(signal.SIGINT)
            time.sleep(rng.random() * 0.002)
    previous = signal.signal(signal.SIGINT, lambda *a: None)      # the moments before and after the send
    sender = threading.Thread(target=storm)
    try:
        sender.start()
        listener = FakeListener() if trial % 2 else BrokenListener(world, None)
        if not trial % 2:
            listener.poll = lambda seconds: (_ for _ in ()).throw(OSError("gone"))
        acts, gate, (result, error) = simple_send(world, life, listener=listener)
        ended_when_it_returned = life.state in ("ended", "abandoned")
    finally:
        stop.set()
        sender.join()
        signal.signal(signal.SIGINT, previous)
    assert ended_when_it_returned and gate.switch.engaged
    assert acts == ["read", "send", "done"] and result == "result" and error is None


def test_b1r_presses_that_interrupt_each_other_cannot_hang_the_wait():
    """Ctrl+C handlers can nest. Run in its own process, so that a hang fails instead of hanging.

    One thread presses on Windows: its C runtime briefly restores the default action, which ends the process,
    each time a signal is raised, so presses from several threads at once would test that instead."""
    code = (
        "import sys, signal, threading, time; sys.path.insert(0, 'tools'); import m7_first_post as fp\n"
        "class T:\n"
        "    def check_eligibility(self): time.sleep(1.5)\n"
        "    def send(self, e): return 'result'\n"
        "class L:\n"
        "    def poll(self, s): raise KeyboardInterrupt\n"
        "life = fp.SendLifecycle()\n"
        "signal.signal(signal.SIGINT, lambda *a: None)\n"
        "def storm():\n"
        "    while not life.over(): signal.raise_signal(signal.SIGINT)\n"
        f"for _ in range({1 if os.name == 'nt' else 3}): threading.Thread(target=storm, daemon=True).start()\n"
        "d = fp.Deps(listener=L())\n"
        "out = fp.send_with_operator(d, T(), None, fp.AdmissionGate(fp.KillSwitch()), 'op', life)\n"
        "assert out == ('result', None) and life.state == 'ended'; print('finished')\n")
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert "finished" in done.stdout, done.stderr


def test_b1r_completion_comes_from_the_worker_not_from_the_thread_object(world, monkeypatch):
    """A thread object that wrongly reports itself finished changes nothing."""
    monkeypatch.setattr(threading.Thread, "is_alive", lambda self: False)
    monkeypatch.setattr(threading.Thread, "join", lambda self, timeout=None: None)
    life = fp.SendLifecycle()
    acts, _, (result, _) = simple_send(world, life, seconds=0.1)
    assert acts[-1] == "done" and result == "result" and life.state == "ended"


def test_b1r_a_worker_ruled_out_at_the_start_can_never_act(world, monkeypatch):
    """start() fails, and the thread then runs after all."""
    kept, real = [], threading.Thread.start

    def start(self):
        if self.name == "m7-first-post-send":
            kept.append(self)
            raise RuntimeError("cannot start")
        real(self)
    monkeypatch.setattr(threading.Thread, "start", start)
    life = fp.SendLifecycle()
    acts, _, (result, error) = simple_send(world, life)
    assert life.state == "abandoned" and result is None and isinstance(error, RuntimeError)
    real(kept[0])
    kept[0].join(5)
    assert acts == [] and life.state == "abandoned"


def test_b1r_a_start_that_fails_after_the_worker_began_is_waited_for(world, monkeypatch):
    real = threading.Thread.start

    def start(self):
        real(self)
        if self.name == "m7-first-post-send":
            time.sleep(0.03)
            raise RuntimeError("too late")
    monkeypatch.setattr(threading.Thread, "start", start)
    life = fp.SendLifecycle()
    acts, _, (result, error) = simple_send(world, life, seconds=0.1)
    assert acts[-1] == "done" and result == "result" and error is None and life.state == "ended"


def test_b1r_kill_processing_that_fails_is_tried_again_and_the_wait_goes_on(world, monkeypatch):
    tries, real = [], fp.AdmissionGate.kill

    def kill(self, operator):
        tries.append(1)
        if len(tries) < 3:
            raise (KeyboardInterrupt if len(tries) == 1 else OSError)("x")
        return real(self, operator)
    monkeypatch.setattr(fp.AdmissionGate, "kill", kill)
    listener = FakeListener()
    listener.kill = True
    life = fp.SendLifecycle()
    acts, gate, _ = simple_send(world, life, seconds=0.2, listener=listener)
    assert len(tries) == 3 and gate.switch.engaged and acts[-1] == "done"


def test_b1r_a_broken_screen_does_not_cost_the_keyboard(world, monkeypatch):
    monkeypatch.setattr(FakeConsole, "say", lambda self, text="": (_ for _ in ()).throw(OSError("screen")))
    listener = FakeListener()
    life = fp.SendLifecycle()
    timer = threading.Timer(0.05, lambda: setattr(listener, "kill", True))
    timer.start()
    _, gate, _ = simple_send(world, life, seconds=0.15, listener=listener)
    assert gate.switch.engaged


def test_b1r_nothing_can_be_called_once_the_end_is_recorded(world):
    rf = armed(world)
    rf("GET", "/agents/status", None, {})
    rf.life.end()
    calls = len(world.platform.calls)
    for call in (("POST", "/posts", PAYLOAD), ("POST", "/verify", {"verification_code": CODE, "answer": "1"})):
        with pytest.raises(fp.CallRefused):
            rf(*call, {})
    assert len(world.platform.calls) == calls


def test_b1r_the_session_is_not_closed_or_unlocked_while_a_send_can_act(ready):
    """Even if the waiting function itself were to fail outright."""
    real, seen = fp._watch, []

    def broken(*args):
        args[1].start()
        while args[2].state == "waiting":
            time.sleep(0.001)
        raise KeyboardInterrupt
    ready.monkeypatch.setattr(fp, "_watch", broken)
    assert real is not broken
    recorded, _, check = watch_ending(ready)
    ready.on_save(check)

    def slow():
        time.sleep(0.2)
        try:
            with fp.exclusive(ready.paths.lock):
                seen.append("free")
        except fp.Stop:
            seen.append("held")
        return pending()
    ready.platform.routes[("POST", "/posts")] = slow
    ready.live()
    assert seen == ["held"] and recorded and all(over for _, _, over in recorded)
    assert ready.result["facts"]["answer_network_function_invoked"] is True


def honest(w, case):
    """Genuine records from a run that really ended in each way."""
    if case == "A: admission refused":
        w.on_start_save(lambda: w.clock.advance(301))
    elif case == "A: start not saved":
        failed = []
        w.on_start_save(lambda: None if failed else (failed.append(1), (_ for _ in ()).throw(OSError("x")))[1])
    elif case == "B: killed":
        w.platform.routes[("POST", "/posts")] = lambda: (w.gates[-1].kill("op"), pending())[1]
    else:
        w.platform.routes[("POST", "/posts")] = unreadable_captcha
    w.live()
    check = fp.part_a_gaps if case[0] == "A" else fp.part_b_gaps
    return check, w.events("evidence"), w.events("attempt"), w.result["attempt"]


CASES = ["A: admission refused", "A: start not saved", "B: killed", "B: captcha unreadable"]


def named(events, kind):
    return next(e for e in events if (e.get("type") or e.get("event_type")) == kind)


@pytest.mark.parametrize("case", CASES)
def test_b2r_genuine_records_pass_and_support_only_their_own_part(ready, case):
    check, events, attempt, identity = honest(ready, case)
    assert check(events, attempt, identity) == []
    other = fp.part_b_gaps if check is fp.part_a_gaps else fp.part_a_gaps
    assert other(events, attempt, identity)


@pytest.mark.parametrize("case", CASES)
def test_b2r_every_missing_event_and_every_changed_fact_is_noticed(ready, case):
    check, events, attempt, identity = honest(ready, case)

    def gaps(change):
        es, at = copy.deepcopy(events), copy.deepcopy(attempt)
        change(es, at)
        return check(es, at, identity)

    accepted = []
    for i, event in enumerate(events):
        if not gaps(lambda es, at: es.pop(i)):
            accepted.append(f"evidence without {event['type']}")
        if not gaps(lambda es, at: es.append(copy.deepcopy(es[i]))):
            accepted.append(f"evidence with {event['type']} twice")
        if not gaps(lambda es, at: es[i].pop("attempt")):
            accepted.append(f"{event['type']} with no attempt")
    for i, event in enumerate(attempt):
        if not gaps(lambda es, at: at.pop(i)):
            accepted.append(f"attempt record without event {i}, {event['event_type']}")
    values = [True, False, None, "x", 0, 1]
    result = len(events) - 1
    for name, value in events[result]["facts"].items():
        if name == "basis":
            continue
        for new in [v for v in values if v is not value]:
            if not gaps(lambda es, at: es[result]["facts"].__setitem__(name, new)):
                accepted.append(f"result {name}={new!r}")
            if not gaps(lambda es, at: at[-1]["facts"].__setitem__(name, new)) and new != value:
                accepted.append(f"attempt {name}={new!r}")
        if not gaps(lambda es, at: es[result]["facts"].pop(name)):
            accepted.append(f"result without {name}")
        if not gaps(lambda es, at: (es[result]["facts"].pop(name), at[-1]["facts"].pop(name))) and value is not None:
            accepted.append(f"both without {name}")
    for name in ("unsaved", "captcha_attempt_records", "error"):
        if not gaps(lambda es, at: es[result].pop(name)):
            accepted.append(f"result without {name}")
    for name in ("facts", "attempt", "error", "transmission_attempt_at"):
        if not gaps(lambda es, at: at[-1].pop(name)):
            accepted.append(f"last attempt event without {name}")
    assert accepted == []


@pytest.mark.parametrize("name,case,change", [
    ("the refusal says invoked", "A: admission refused",
     lambda es, at: named(es, "ADMISSION_REFUSED").update(network_function_invoked=True)),
    ("the failed save says invoked", "A: start not saved",
     lambda es, at: named(es, "START_SAVE_FAILED").update(network_function_invoked=True)),
    ("the attempt record contradicts the result", "A: admission refused",
     lambda es, at: at[-1]["facts"].update(post_network_function_invoked=True)),
    ("the saved body is removed", "B: killed", lambda es, at: named(es, "POST_RESPONSE")["response"].pop("body")),
    ("the saved body is emptied", "B: killed", lambda es, at: named(es, "POST_RESPONSE")["response"].update(body={})),
    ("the saved response is removed", "B: captcha unreadable", lambda es, at: named(es, "POST_RESPONSE").pop("response")),
    ("the attempt record says admitted", "B: killed", lambda es, at: at[-1]["facts"].update(answer_admitted=True)),
    ("both say admitted", "B: killed", lambda es, at: (at[-1]["facts"].update(answer_admitted=True),
                                                      es[-1]["facts"].update(answer_admitted=True))),
    ("the withheld event says admitted", "B: killed",
     lambda es, at: named(es, "ANSWER_WITHHELD").update(answer_admitted=True)),
    ("the withheld event has no reason", "B: killed", lambda es, at: named(es, "ANSWER_WITHHELD").pop("reason")),
    ("the refusal has no reasons", "A: admission refused",
     lambda es, at: named(es, "ADMISSION_REFUSED").update(reasons=[])),
    ("a verification attempt record exists", "B: killed",
     lambda es, at: es[-1].update(captcha_attempt_records=[{"outcome": "ambiguous"}])),
    ("another title was sent", "B: killed", lambda es, at: named(es, "POST_RESPONSE").update(title_sent="Other")),
    ("the saved post is verified", "B: killed",
     lambda es, at: named(es, "POST_RESPONSE")["response"]["body"]["post"].update(verification_status="verified")),
    ("the assessment has another code", "B: killed", lambda es, at: es[-1]["assessment"].update(code="other")),
    ("the first crossing says invoked", "A: admission refused", lambda es, at: at[1].update(network_function_invoked=True)),
    ("a nested statement says admitted", "B: killed", lambda es, at: at[0].update(note={"x": [{"answer_admitted": True}]})),
    ("an earlier attempt reached the post", "A: admission refused",
     lambda es, at: es.insert(0, {"type": "SESSION_RESULT", "attempt": {"session_id": "z"}, "facts": {"post_admitted": True}})),
    ("an unknown event", "B: killed", lambda es, at: es.insert(0, {"type": "ODD"})),
    ("a status was recorded", "B: killed", lambda es, at: at[-1].update(publication_status="published")),
    ("an outcome was recorded", "B: killed", lambda es, at: at.append({"event_type": "OUTCOME"})),
    ("the error came from elsewhere", "B: captcha unreadable",
     lambda es, at: [x["error"]["chain"][0].update(frames=[]) for x in (es[-1], at[-1])]),
    ("the error is only a type", "A: admission refused",
     lambda es, at: [x.update(error={"kind": "error type only", "type": "AdmissionRefused"}) for x in (es[-1], at[-1])]),
    ("something follows the result", "B: killed", lambda es, at: es.append(copy.deepcopy(es[0]))),
    ("the refusal does not say whether it was invoked", "A: admission refused",
     lambda es, at: named(es, "ADMISSION_REFUSED").pop("network_function_invoked")),
    ("the refusal does not say whether it was admitted", "A: start not saved",
     lambda es, at: named(es, "START_SAVE_FAILED").pop("post_admitted")),
    ("the withheld event does not say whether one was admitted", "B: killed",
     lambda es, at: named(es, "ANSWER_WITHHELD").pop("answer_admitted")),
    ("another attempt follows the result", "B: killed", lambda es, at: es.append(
        {"type": "ELIGIBILITY_RESPONSE", "attempt": {"session_id": "z"}})),
    ("a record is not in its form", "B: killed", lambda es, at: es.insert(0, {})),
])
def test_b2r_contradictory_or_incomplete_records_are_refused(ready, name, case, change):
    check, events, attempt, identity = honest(ready, case)
    assert check(events, attempt, identity) == []
    change(events, attempt)
    assert check(events, attempt, identity), name


@pytest.mark.parametrize("case", ["B: killed", "A: admission refused"])
def test_b2r_later_read_only_commands_do_not_disturb_the_evidence(ready, case):
    honest(ready, case)
    ready.platform.routes[("GET", "/posts")] = response(200, {"posts": [], "answer_admitted": True})
    ready.platform.routes[("GET", f"/posts/{POST_ID}")] = response(200, {"network_function_invoked": True})
    ready.run("lookup", "--action-id", ACTION)
    ready.run("read-post", "--action-id", ACTION)
    check = fp.part_a_gaps if case[0] == "A" else fp.part_b_gaps
    assert check(ready.events("evidence"), ready.events("attempt"), ready.result["attempt"]) == []


# ─────────── Regression tests for K1 (review of db129da): a manual kill is never lost ─

def kill_state(w):
    return fp.KillRecord(w.d).state()[0]


def assert_killed_and_blocked(w):
    kinds = [e["type"] for e in w.kill_events]
    assert "ENGAGED" in kinds and kill_state(w) in ("engaged", "unknown"), kinds
    assert not (kinds[-1] == "SESSION_CLOSED" and w.kill_events[-1]["final_state"] == "disengaged")
    assert w.live() == 1 and "does not permit a start" in w.out


def test_k1_ctrl_c_during_the_warning_is_kept_when_the_worker_ends_first(ready):
    """The reviewer's case: SIGINT arrives inside the warning, and the worker ends before it returns."""
    with_listener(ready, lambda: BrokenListener(ready, "POST /posts"))
    release, real_say, real_admit = threading.Event(), FakeConsole.say, fp.AdmissionGate.admit
    lives, real_init = [], fp.SendLifecycle.__init__
    ready.monkeypatch.setattr(fp.SendLifecycle, "__init__", lambda self: (real_init(self), lives.append(self))[0])

    def admit(self, which, reasons):
        if which == "answer":
            assert release.wait(10)
        return real_admit(self, which, reasons)

    def say(console, text=""):
        if "keyboard cannot be read" in text and not release.is_set():
            assert lives[-1].state == "running"
            signal.raise_signal(signal.SIGINT)
            release.set()
            assert lives[-1].wait(10)              # the worker finishes while the warning is being shown
        real_say(console, text)
    ready.monkeypatch.setattr(fp.AdmissionGate, "admit", admit)
    ready.monkeypatch.setattr(FakeConsole, "say", say)
    ready.live()
    assert "POST /verify" in ready.platform.paths                   # the kill came too late to stop it
    facts = ready.result["facts"]
    assert facts["answer_admitted"] and facts["answer_network_function_invoked"]     # and that is recorded
    assert ready.events("attempt")[-1]["publication_status"] == "published"
    assert "KILL is in effect" in ready.out and kill_state(ready) == "engaged"
    assert [e["type"] for e in ready.kill_events[-3:]] == ["SESSION_OPEN", "ENGAGED", "SESSION_CLOSED"]
    assert_killed_and_blocked(ready)


def test_k1_kill_typed_as_the_send_ends_is_kept(ready):
    """The last look at the keyboard finds nothing, then KILL is typed, then the send ends."""
    lives, real_init = [], fp.SendLifecycle.__init__
    ready.monkeypatch.setattr(fp.SendLifecycle, "__init__", lambda self: (real_init(self), lives.append(self))[0])

    class TypedLate(FakeListener):
        def poll(self, seconds):
            if not lives[-1].over():
                lives[-1].wait(5)
                return False
            return True
    with_listener(ready, TypedLate)
    ready.live()
    assert "POST /verify" in ready.platform.paths and kill_state(ready) == "engaged"
    assert_killed_and_blocked(ready)


@pytest.mark.parametrize("when", ["result", "attempt", "route", "closing", "log end"])
def test_k1_ctrl_c_while_the_outcome_is_recorded_or_the_session_closed_is_kept(ready, when):
    hit = []

    def press():
        if not hit:
            hit.append(1)
            signal.raise_signal(signal.SIGINT)

    def hook(path, data):
        last = (json.loads(data).get("events") or [{}])[-1]
        kind = last.get("type") or last.get("event_type")
        if {"result": "SESSION_RESULT", "attempt": "OUTCOME", "closing": "SESSION_CLOSED",
                "log end": "SESSION_END"}.get(when, "none") == kind:
            press()
    ready.on_save(hook)
    if when == "route":
        real = fp.route
        ready.monkeypatch.setattr(fp, "route", lambda *a: (press(), real(*a))[1])
    assert ready.live() == 0, ready.out
    assert hit and ready.result["facts"]["worker_finished"]                # the outcome is still complete
    assert ready.events("attempt")[-1]["publication_status"] == "published"
    assert kill_state(ready) == ("unknown" if when in ("closing", "log end") else "engaged")
    assert_killed_and_blocked(ready)


def test_k1_a_real_interrupt_between_recording_and_closing_is_kept(ready):
    real = fp._mark_and_send

    def then_interrupted(*args):
        real(*args)
        raise KeyboardInterrupt
    ready.monkeypatch.setattr(fp, "_mark_and_send", then_interrupted)
    ready.live()
    assert kill_state(ready) == "engaged"
    assert_killed_and_blocked(ready)


def test_k1_a_kill_that_cannot_be_applied_leaves_the_session_open(ready):
    ready.monkeypatch.setattr(fp.AdmissionGate, "kill", lambda self, op: (_ for _ in ()).throw(OSError("x")))
    ready.platform.routes[("POST", "/posts")] = lambda: (signal.raise_signal(signal.SIGINT), time.sleep(0.1), pending())[2]
    ready.live()
    assert ready.kill_events[-1]["type"] == "SESSION_OPEN" and kill_state(ready) == "unknown"
    assert "could not be applied" in ready.out
    assert ready.live() == 1 and "never closed" in ready.out


def test_k1_a_kill_whose_record_cannot_be_saved_leaves_the_session_open(ready):
    ready.on_save(lambda path, data: (_ for _ in ()).throw(OSError("x"))
                  if path == ready.paths.kill and b"ENGAGED" in data else None)
    ready.monkeypatch.setattr(fp, "route", lambda *a: (signal.raise_signal(signal.SIGINT), "x")[1])
    ready.live()
    assert ready.kill_events[-1]["type"] == "SESSION_OPEN" and kill_state(ready) == "unknown"


def test_k1_one_press_engages_once_and_no_press_engages_nothing(ready):
    ready.live()
    assert [e["type"] for e in ready.kill_events[-2:]] == ["SESSION_OPEN", "SESSION_CLOSED"]
    assert kill_state(ready) == "ok" and signal.getsignal(signal.SIGINT) is signal.default_int_handler


def test_k1_ctrl_c_at_an_earlier_prompt_is_not_a_kill(ready):
    """Before the attempt is marked, Ctrl+C only ends the command, as before."""
    ready.live(answers={"exact text": lambda: (_ for _ in ()).throw(KeyboardInterrupt)})
    assert kill_state(ready) == "ok" and ready.platform.calls == []


def test_k1_ctrl_c_between_the_marker_and_the_send_sends_nothing(ready):
    def hook(path, data):
        if path == ready.paths.session(ACTION) and json.loads(data)["events"][-1].get("step") == "C4-10":
            signal.raise_signal(signal.SIGINT)
    ready.on_save(hook)
    ready.live()
    assert "POST /posts" not in ready.platform.paths and ready.kinds("attempt")[-1] == "FROZEN"
    assert_killed_and_blocked(ready)


def test_k1_the_send_itself_honors_a_request_its_watcher_never_saw(world, monkeypatch):
    """Without relying on the session close, which is a second safeguard."""
    def watch(d, thread, life, gate, operator, pressed, done):
        thread.start()
        assert life.wait(10)
        signal.raise_signal(signal.SIGINT)
    monkeypatch.setattr(fp, "_watch", watch)
    acts, gate, (result, error) = simple_send(world, fp.SendLifecycle())
    assert acts[-1] == "done" and result == "result" and error is None and gate.switch.engaged


# ─────────── Regression tests for K1 at 13d5a3b: the kill's own save fails during closing ─

def press_at(w, point, broken):
    """Ctrl+C during the save named by `point`. After it, saves that match `broken` fail."""
    pressed = []

    def hook(path, data):
        if pressed and broken(path, data):
            raise OSError("disk")
        last = (json.loads(data).get("events") or [{}])[-1].get("type") if path.suffix != ".bin" else None
        if not pressed and (last == point or path.name == point):
            pressed.append(1)
            signal.raise_signal(signal.SIGINT)
    w.on_save(hook)
    return pressed


POINTS = ["SESSION_RESULT", "kill_switch.closing", "SESSION_CLOSED", "SESSION_END"]


@pytest.mark.parametrize("point", POINTS)
@pytest.mark.parametrize("fails", ["the kill's own save", "every later save", "nothing"])
def test_k1_a_kill_during_closing_blocks_the_next_start_even_if_its_save_fails(ready, point, fails):
    broken = {"the kill's own save": lambda path, data: path == ready.paths.kill and b'"ENGAGED"' in data,
              "every later save": lambda path, data: True, "nothing": lambda path, data: False}[fails]
    with ready.monkeypatch.context():
        pressed = press_at(ready, point, broken)
        ready.live()
    assert pressed and "KILL is in effect" in ready.out
    assert ("could not be saved" in ready.out) or fails == "nothing"
    calls, state = len(ready.platform.calls), kill_state(ready)
    assert state != "ok"
    ready.monkeypatch.setattr(fp, "_write_and_replace", REAL_WRITE)          # the disk works again
    fresh = fp.Deps(root=ready.root)                                          # as a new process would see it
    assert fp.KillRecord(fresh).state()[0] != "ok"
    for argv in (("live", "--go2", GO2), ("rerun", "--go2", GO2)):
        assert ready.run(*argv) == 1 and "does not permit a start" in ready.out
    assert len(ready.platform.calls) == calls
    assert ready.run("clear-kill") == 0, ready.out                            # and the operator can clear it
    assert kill_state(ready) == "ok" and not ready.paths.kill_closing.exists()


def test_k1_a_normal_close_leaves_no_marker(ready):
    ready.live()
    assert kill_state(ready) == "ok" and not ready.paths.kill_closing.exists()
    assert "WARNING" not in ready.out


@pytest.mark.parametrize("which", ["marker", "closing record", "removal"])
def test_k1_a_close_that_does_not_finish_blocks_the_next_start(ready, which):
    if which == "removal":
        real = Path.unlink
        ready.monkeypatch.setattr(Path, "unlink", lambda self, *a, **k: (_ for _ in ()).throw(PermissionError("x"))
                                  if self.name == "kill_switch.closing" else real(self, *a, **k))
    else:
        ready.on_save(lambda path, data: (_ for _ in ()).throw(OSError("x")) if (
            path.name == "kill_switch.closing" if which == "marker" else
            path == ready.paths.kill and b"SESSION_CLOSED" in data) else None)
    ready.live()
    assert kill_state(ready) == "unknown" and "next start is blocked" in ready.out
    assert ready.live() == 1 and "does not permit a start" in ready.out


def test_k1_a_failed_log_entry_alone_does_not_block_the_next_start(ready):
    ready.on_save(lambda path, data: (_ for _ in ()).throw(OSError("x"))
                  if path == ready.paths.session(ACTION) and b"SESSION_END" in data else None)
    ready.live()
    assert kill_state(ready) == "ok" and "session log" in ready.out


def test_k1_a_press_after_the_session_closed_claims_nothing(ready):
    real = fp.KillRecord.finish_closing

    def finish(self):
        done = real(self)
        signal.raise_signal(signal.SIGINT)
        return done
    ready.monkeypatch.setattr(fp.KillRecord, "finish_closing", finish)
    ready.live()
    assert "KILL is in effect" not in ready.out and "after the session had closed" in ready.out
    assert kill_state(ready) == "ok"


def test_k1_clearing_preserves_the_marker_and_keeps_starts_blocked_if_it_cannot_be_removed(ready):
    ready.paths.kill_closing.write_bytes(b"marker")
    assert ready.live() == 1 and "had not finished closing" in ready.out
    real = Path.unlink
    with ready.monkeypatch.context() as m:
        m.setattr(Path, "unlink", lambda self, *a, **k: (_ for _ in ()).throw(PermissionError("x"))
                  if self.name == "kill_switch.closing" else real(self, *a, **k))
        assert ready.run("clear-kill") == 1 and "stay blocked" in ready.out
    assert kill_state(ready) == "unknown"
    assert ready.run("clear-kill") == 0 and kill_state(ready) == "ok"
    assert b"marker" in [p.read_bytes() for p in ready.paths.kill_damaged.iterdir()]
