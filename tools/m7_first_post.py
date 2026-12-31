"""
tools/m7_first_post.py — the first governed Moltbook post, and nothing else.

Specification: docs/m7_step4_first_post_script_spec_2026-12-30.md ("spec").
Sequence:      docs/m7_c4_runbook_amendment_2_2026-12-30.md ("C4-n" steps).
Admission:     transport spec §16 Amendments 1-3.

This script imports the existing detectors, resolver, history stores and transport. It does
not copy their logic and it changes none of them. Having this file authorizes nothing: `live`
needs a signed, unexpired GO-2 on origin/main and an operator at the keyboard.

Four events are kept apart (spec, "Terms"). None is treated as proof of a later one:
    attempt boundary -> admission -> invocation -> transmission

Usage (from the repository root):
    python tools/m7_first_post.py prepare
    python tools/m7_first_post.py                  (the same as `dry-run`)
    python tools/m7_first_post.py init-safety
    python tools/m7_first_post.py open-log  --go2 docs/m7_go2_decision_<date>.md
    python tools/m7_first_post.py live      --go2 docs/m7_go2_decision_<date>.md
    python tools/m7_first_post.py rerun     --go2 docs/m7_go2_decision_<date>.md
    python tools/m7_first_post.py lookup    --action-id <id>
    python tools/m7_first_post.py read-post --action-id <id>
    python tools/m7_first_post.py clear-kill
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from filelock import FileLock, Timeout  # noqa: E402

from moltbook.cadence import CadenceObservationStore, run_cadence_governance  # noqa: E402
from moltbook.citation import CitationEdgeStore, run_citation_governance  # noqa: E402
from moltbook.client import load_allowlist  # noqa: E402
from moltbook.detector import (  # noqa: E402
    _KEY_PREFIX_RE,
    scan_content,
    scan_identity,
    scan_links,
)
from moltbook.dryrun import is_dry_run_id  # noqa: E402
from moltbook.transport import (  # noqa: E402
    CAPTCHA_VERIFY_PATH,
    MOLTBOOK_BASE_URL,
    ActionEnvelope,
    ActionType,
    CaptchaVerifier,
    DryRunTransport,
    EligibilityGate,
    HTTPResponse,
    KillSwitch,
    KillSwitchEngaged,
    MoltbookHTTPTransport,
    PublicationStatus,
    TransportOutcome,
    TransportResult,
    VerificationStatus,
    canonical_payload_hash,
    live_submit_captcha_fn,
    make_dry_run_action_id,
    real_request,
)
from pi_script.parser import parse_string  # noqa: E402
from pi_script.resolver import resolve  # noqa: E402
from pi_script.validator import PiValidator  # noqa: E402

# ───────────────────────────── Fixed settings ────────────────────────────────

# Spec §8: accepted by the operator after save times were measured (Kevin Brown, 2026-12-31 11:54
# EST: "I accept 5,000 ms as the eligibility freshness limit."). It is part of the configuration
# version. It cannot be given on the command line. Without a number, every command that needs one stops.
ELIGIBILITY_AGE_LIMIT_MS: int | None = 5_000

ON_WINDOWS = os.name == "nt"

HANDLE = "continuumagent"
DECLARED_NAME = "Continuum"
DECLARED_ROLES = ("governed agent",)

SUBMOLT = "introductions"
PAYLOAD_FIELDS = ("submolt_name", "title", "content")
TITLE_MAX, CONTENT_MAX = 300, 40_000          # docs/moltbook_api_spec.md §4
SOURCE_CONTENT = ""                           # the first post answers nothing (Det. A item 3)

APPROVAL_PREFIX = "m7fp-approval-sha256:"
DRY_APPROVAL_PREFIX = "m7fp-dryrun-approval-sha256:"
CONFIG_PREFIX = "m7fp-config-sha256:"
DRY_RUN_DUMMY_KEY = "dry-run-dummy-key-not-a-credential"

GO2_GLOB_RE = re.compile(r"docs/m7_go2_decision_[A-Za-z0-9._-]+\.md")
SESSION_CONSTRAINTS = ("CredentialIntegrity", "LinkRestriction", "IdentityIntegrity")
LATCHES = {"credential": "credential_exposed", "link": "link_violation", "identity": "identity_drift"}

# The 13 scans, in order (C4-6a item 4).
SCAN_PLAN: tuple[tuple[str, str], ...] = tuple(
    (text, detector)
    for text in ("submolt_name", "title", "content", "title+newline+content")
    for detector in ("credential", "link", "identity")
) + (("title+content", "credential"),)

PAYLOAD_RULES = {
    "fields": list(PAYLOAD_FIELDS),
    "submolt_name": SUBMOLT,
    "links": "none",
    "characters": "printable ASCII; line breaks allowed in content only",
    "title_max": TITLE_MAX,
    "content_max": CONTENT_MAX,
}

SAVED_HEADERS = re.compile(r"date|content-type|retry-after|x-ratelimit-[a-z-]+")


# ───────────────────────────────── Errors ────────────────────────────────────

class Stop(Exception):
    """A deliberate STOP. Its text is written for the operator."""


class SaveFailed(Exception):
    """A local record could not be saved or confirmed. Deliberately NOT an OSError or a
    ValueError: send() and the CAPTCHA code catch those and would report a lost network
    response (spec §4)."""


class RecordUnreadable(Exception):
    """A local record exists but cannot be read as what it should be."""


class CallRefused(Exception):
    """A Moltbook API call outside spec §6.1. Raised before any network contact."""


class EligibilityInvalid(Exception):
    """The claim-status response is not a valid observation (spec §6.2)."""


class AdmissionRefused(Exception):
    """The final check failed. The network function was not invoked (spec §6.3)."""


class RedirectRefused(Exception):
    """The platform answered the post with a redirect. It was not followed. Not a rejection."""


class VerificationWithheld(Exception):
    """The CAPTCHA answer was not sent (spec §6.4)."""


# ───────────────────────────────── Clock ─────────────────────────────────────

class Clock:
    """Wall time, plus a clock that cannot be set back. perf_counter is monotonic, and unlike
    time.monotonic it has fine resolution on every supported Windows Python."""

    def now(self) -> datetime:
        return datetime.now(timezone.utc)

    def mono(self) -> float:
        return time.perf_counter()


def iso(ts: datetime) -> str:
    return ts.astimezone(timezone.utc).isoformat()


# ───────────────────── Cleaning and error summaries (spec §9) ────────────────

class Cleaner:
    """Removes the API key in its likely encodings, any Bearer value, and key-shaped text.
    Every removal is marked and listed with what, where and why."""

    def __init__(self, key: str | None = None) -> None:
        self._needles: list[tuple[str, str]] = []
        if key:
            self.set_key(key)

    def set_key(self, key: str) -> None:
        forms = [
            (key, "plain"),
            (json.dumps(key)[1:-1], "quoted"),
            (repr(key)[1:-1], "quoted"),
            (urllib.parse.quote(key, safe=""), "url-encoded"),
            (urllib.parse.quote_plus(key), "url-encoded"),
        ]
        raw = key.encode("utf-8")
        for encode in (base64.b64encode, base64.urlsafe_b64encode):
            # Base64 of the key depends on where it starts. Keep only the characters that
            # the key alone decides, for each of the three alignments.
            for offset in range(3):
                text = encode(b"\0" * offset + raw).decode("ascii").rstrip("=")
                start = (offset * 8 + 5) // 6
                end = ((offset + len(raw)) * 8) // 6
                forms.append((text[start:end], "base64"))
        seen: dict[str, str] = {}
        for needle, why in forms:
            if len(needle) >= 6:
                seen.setdefault(needle, why)
        self._needles = sorted(seen.items(), key=lambda item: -len(item[0]))

    def text(self, value: str, where: str = "", notes: list | None = None) -> str:
        def note(what: str, why: str) -> None:
            if notes is not None:
                notes.append({"what": what, "where": where, "why": why})

        for needle, form_name in self._needles:
            if needle in value:
                value = value.replace(needle, "[REDACTED:api_key]")
                note("api_key", f"the API key in {form_name} form")
        new = re.sub(r"(?i)\bbearer\s+(?!\[REDACTED)[^\s\"',;]+", "Bearer [REDACTED:bearer]", value)
        if new != value:
            note("bearer_value", "a Bearer credential")
            value = new
        new = _KEY_PREFIX_RE.sub("[REDACTED:key_pattern]", value)
        if new != value:
            note("key_pattern", "text shaped like a platform key")
            value = new
        return value

    def clean(self, obj: Any, where: str = "$", notes: list | None = None) -> Any:
        if isinstance(obj, str):
            return self.text(obj, where, notes)
        if isinstance(obj, dict):
            cleaned = {}
            for k, v in obj.items():
                name = self.text(str(k), f"{where} (name)", notes)
                cleaned[name] = self.clean(v, f"{where}.{name}", notes)   # the location is cleaned too
            return cleaned
        if isinstance(obj, (list, tuple)):
            return [self.clean(v, f"{where}[{i}]", notes) for i, v in enumerate(obj)]
        if obj is None or isinstance(obj, (bool, int, float)):
            return obj
        raise TypeError(f"cannot record a {type(obj).__name__}")


def summarize_error(exc: BaseException, cleaner: Cleaner, step: str) -> dict:
    """A cleaned summary: type, frames and message for the error and every chained error.
    No local variables. This is not a raw traceback and is never called one."""
    try:
        chain, seen, current = [], set(), exc
        while current is not None and id(current) not in seen and len(chain) < 10:
            seen.add(id(current))
            chain.append({
                "type": type(current).__name__,
                "message": cleaner.text(str(current)),
                "frames": [
                    {"file": Path(f.filename).name, "function": f.name, "line": f.lineno}
                    for f in traceback.extract_tb(current.__traceback__, limit=-40)
                ],
            })
            current = current.__cause__ or current.__context__
        return {"kind": "cleaned error summary, not a raw traceback", "step": step, "chain": chain}
    except Exception:  # noqa: BLE001 - the cleaner itself failed (spec §9, last bullet)
        return {"kind": "error type only; cleaning failed", "step": step, "type": type(exc).__name__}


# ─────────────────────────── Saving records (spec §4) ────────────────────────

def _write_and_replace(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def save_bytes(path: Path, data: bytes) -> None:
    """Temporary file, os.replace, read back, compare. Process-crash-safe only: not fsync-backed,
    not tamper-proof (checklist:488-496)."""
    try:
        _write_and_replace(path, data)
        back = path.read_bytes()
    except Exception as exc:  # noqa: BLE001 - every failure here is one thing: not saved
        try:
            path.with_name(path.name + ".tmp").unlink()   # this process's own unfinished copy
        except OSError:
            pass
        raise SaveFailed(f"could not save {path.name} ({type(exc).__name__})") from exc
    if back != data:
        raise SaveFailed(f"{path.name} did not read back as written")


def encode_json(obj: Any) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=True) + "\n").encode("ascii")


def canonical_sha(obj: Any) -> str:
    text = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode("ascii")).hexdigest()


class EventRecord:
    """One JSON file: fixed fields plus an append-only `events` list."""

    def __init__(self, path: Path, fixed: dict, cleaner: Cleaner) -> None:
        self.path, self.cleaner = path, cleaner
        self._fixed = fixed
        self._lock = threading.Lock()

    @staticmethod
    def read(path: Path) -> dict | None:
        """The record, or None if there is no trace of one."""
        if path.with_name(path.name + ".tmp").exists():
            raise RecordUnreadable(f"{path.name}: an interrupted save was left behind")
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            return None
        except OSError as exc:
            raise RecordUnreadable(f"{path.name}: {type(exc).__name__}") from exc
        try:
            data = json.loads(raw.decode("utf-8"))
        except ValueError as exc:
            raise RecordUnreadable(f"{path.name}: not valid JSON") from exc
        if (not isinstance(data, dict) or not isinstance(data.get("events"), list)
                or not all(isinstance(e, dict) for e in data["events"])):
            raise RecordUnreadable(f"{path.name}: not an event record")
        return data

    def load(self) -> dict | None:
        return self.read(self.path)

    def events(self) -> list[dict]:
        data = self.load()
        return data["events"] if data else []

    def prepare_event(self, event: dict, earlier: list[dict]) -> dict:
        return event

    def append(self, *new_events: dict) -> None:
        with self._lock:
            try:
                data = self.load()
                if data is None:
                    data = {**self.cleaner.clean(self._fixed), "events": []}
                earlier = data["events"]
                events = list(earlier)
                for event in new_events:
                    notes: list = []
                    event = self.cleaner.clean(event, "$", notes)
                    if notes:
                        event["redactions"] = notes
                    events.append(self.prepare_event(event, events))
                blob = encode_json({**data, "events": events})
            except SaveFailed:
                raise
            except Exception as exc:  # noqa: BLE001
                raise SaveFailed(f"could not prepare {self.path.name} ({type(exc).__name__})") from exc
            save_bytes(self.path, blob)
            if json.loads(blob)["events"][: len(earlier)] != earlier:
                raise SaveFailed(f"{self.path.name}: an earlier event would have changed")


class SessionLog(EventRecord):
    """Spec §10. Each entry carries a number and the hash of the entry before it."""

    def prepare_event(self, event: dict, earlier: list[dict]) -> dict:
        previous = canonical_sha(earlier[-1]) if earlier else "0" * 64
        return {"seq": len(earlier) + 1, "previous_sha256": previous, **event}

    def verify(self) -> dict:
        data = self.load()
        if data is None:
            raise Stop("There is no session log for this GO-2. Run open-log first.")
        previous = "0" * 64
        for number, entry in enumerate(data["events"], 1):
            if entry.get("seq") != number or entry.get("previous_sha256") != previous:
                raise Stop("The session log is broken: its entries do not follow on from each other.")
            previous = canonical_sha(entry)
        if not data["events"] or data["events"][0].get("type") != "LOG_OPENED":
            raise Stop("The session log is broken: it has no opening entry.")
        return data


# ───────────────────────── Places, tools and the console ─────────────────────

class Paths:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.state = root / "moltbook" / ".execution_state"
        self.payload = self.state / "payload.json"
        self.kill = self.state / "kill_switch.json"
        self.kill_closing = self.state / "kill_switch.closing"
        self.kill_damaged = self.state / "kill_switch_damaged"
        self.cadence = self.state / "history" / "cadence.json"
        self.citation = self.state / "history" / "citation.json"
        self.lock = self.state / "production.lock"
        self.dry = self.state / "dryrun"
        self.policy = root / "moltbook" / "moltbook.pi"
        self.allowlist = root / "moltbook" / "link_allowlist.json"
        self.env = root / ".env"

    def attempt(self, action_id: str) -> Path:
        return self.state / f"{action_id}.json"

    def evaluation(self, action_id: str) -> Path:
        return self.state / "evaluations" / f"{action_id}.json"

    def void(self, action_id: str) -> Path:
        return self.state / "evaluations" / f"{action_id}.void.json"

    def evidence(self, action_id: str) -> Path:
        return self.state / "evidence" / f"{action_id}.json"

    def session(self, action_id: str) -> Path:
        return self.state / "sessions" / f"{action_id}.json"

    @property
    def approvals(self) -> Path:
        return self.state / "approvals"

    def production_records(self) -> list[str]:
        """Everything in the state folder except the post text, Dry Run records and this
        script's own lock file, which exists as soon as the lock is taken (T11)."""
        if not self.state.exists():
            return []
        return sorted(p.name for p in self.state.iterdir()
                      if p not in (self.payload, self.lock, self.dry))


class Git:
    """Reads authorization records. It never sees the API key, and never changes the checkout."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def run(self, *args: str) -> bytes:
        env = {k: v for k, v in os.environ.items() if k != "MOLTBOOK_API_KEY"}
        env["GIT_TERMINAL_PROMPT"] = "0"
        try:
            done = subprocess.run(["git", *args], cwd=self.root, env=env, capture_output=True,
                                  timeout=120, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise Stop(f"git {args[0]} did not run ({type(exc).__name__}).") from exc
        if done.returncode != 0:
            raise Stop(f"git {args[0]} failed (exit code {done.returncode}).")
        return done.stdout

    def text(self, *args: str) -> str:
        return self.run(*args).decode("utf-8").strip()

    def fetch_main(self) -> str:
        self.run("fetch", "--no-tags", "origin", "+refs/heads/main:refs/remotes/origin/main")
        return self.text("rev-parse", "--verify", "refs/remotes/origin/main^{commit}")

    def head(self) -> str:
        return self.text("rev-parse", "--verify", "HEAD^{commit}")

    def changes(self) -> str:
        return self.text("status", "--porcelain", "--untracked-files=all")

    def go2_files(self, commit: str) -> list[str]:
        names = self.text("ls-tree", "-r", "--name-only", commit, "docs/").splitlines()
        return [n for n in names if GO2_GLOB_RE.fullmatch(n)]

    def blob(self, commit: str, path: str) -> tuple[str, bytes]:
        blob_id = self.text("rev-parse", "--verify", f"{commit}:{path}")
        return blob_id, self.run("cat-file", "blob", blob_id)

    def go2_history(self, commit: str) -> list[tuple[str, str]]:
        """Every distinct (path, blob) any GO-2 file has ever had on main, the current ones included."""
        if self.text("rev-parse", "--is-shallow-repository") != "false":
            raise Stop("This copy of the repository does not hold the full history, so earlier GO-2 "
                       "signatures cannot be ruled out.")
        commits = self.text("log", "--full-history", "-m", "--format=%H", commit, "--",
                            "docs/m7_go2_decision_*").split()
        found: dict[tuple[str, str], None] = {}
        for at in dict.fromkeys([commit, *commits]):
            for line in self.text("ls-tree", "-r", at, "docs/").splitlines():
                meta, _, name = line.partition("\t")
                if GO2_GLOB_RE.fullmatch(name):
                    found[(name, meta.split()[2])] = None
        return list(found)


class Console:
    """Everything shown to the operator passes through the cleaner."""

    def __init__(self, cleaner: Cleaner) -> None:
        self.cleaner = cleaner

    def say(self, text: str = "") -> None:
        print(self.cleaner.text(text), flush=True)

    def ask(self, prompt: str) -> str:
        return input(self.cleaner.text(prompt) + " ").strip()

    def interactive(self) -> bool:
        return bool(sys.stdin and sys.stdin.isatty())


class KillListener:
    """Reads the keyboard without blocking, so the main thread can watch both the operator and
    the send. Returns True once KILL has been typed."""

    def __init__(self) -> None:
        self._typed = ""

    def poll(self, seconds: float) -> bool:
        if ON_WINDOWS:
            import msvcrt
            end = time.perf_counter() + seconds
            while time.perf_counter() < end:
                while msvcrt.kbhit():
                    char = msvcrt.getwch()
                    if char == "\x03":
                        raise KeyboardInterrupt
                    msvcrt.putwch(char)
                    self._typed += char
                time.sleep(0.01)
        else:
            import select
            ready, _, _ = select.select([sys.stdin], [], [], seconds)
            if ready:
                chunk = os.read(sys.stdin.fileno(), 1024)
                if not chunk:
                    time.sleep(seconds)
                self._typed += chunk.decode("utf-8", "replace")
        return "KILL" in self._typed.upper()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D102, ANN001
        return None


def install_redirect_block() -> None:
    """Process-wide, because real_request() uses urllib's shared opener (spec §6.1)."""
    urllib.request.install_opener(urllib.request.build_opener(_NoRedirect))


def moltbook_request(method: str, path: str, body: dict | None, headers: dict) -> HTTPResponse:
    return real_request(MOLTBOOK_BASE_URL, method, path, body, headers)


@dataclass
class Deps:
    """What the script stands on. Production uses the defaults; tests replace them."""
    root: Path = REPO_ROOT
    clock: Clock = field(default_factory=Clock)
    cleaner: Cleaner = field(default_factory=Cleaner)
    network: Callable[[str, str, dict | None, dict], HTTPResponse] = moltbook_request
    console: Any = None
    listener: Any = None
    git: Any = None

    def __post_init__(self) -> None:
        self.paths = Paths(self.root)
        self.console = self.console or Console(self.cleaner)
        self.git = self.git or Git(self.root)

    def say(self, text: str = "") -> None:
        self.console.say(text)

    def stamp(self) -> str:
        return iso(self.clock.now())


def confirm(d: Deps, prompt: str, expected: str) -> None:
    if d.console.ask(f"{prompt}\nType {expected} to continue:") != expected:
        raise Stop(f"Not confirmed. {expected} was not typed.")


def require_text(d: Deps, prompt: str) -> str:
    answer = d.console.ask(prompt)
    if not answer:
        raise Stop("An answer is required. Nothing was recorded.")
    return answer


def require_terminal(d: Deps) -> None:
    if not d.console.interactive():
        raise Stop("This command needs a person at an interactive terminal.")


@contextmanager
def exclusive(path: Path):
    """Taken before any record is read, held until the command ends. It does not wait."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = FileLock(str(path), timeout=0)
    try:
        lock.acquire()
    except Timeout:
        raise Stop("Another command is using these records. Only one can run at a time.") from None
    try:
        yield
    finally:
        lock.release()


# ───────────────────────────── Inputs (spec §3) ──────────────────────────────

_WEB_ADDRESS_RE = re.compile(r"(?i)(?:[a-z][a-z0-9+.-]*://|www\.|\b(?:[a-z0-9-]+\.)+[a-z]{2,}\b)")


def check_payload(payload: Any) -> dict:
    """Det. B items 1 and 7. A failure here means rewriting the draft; it is not a violation."""
    if not isinstance(payload, dict) or set(payload) != set(PAYLOAD_FIELDS):
        raise Stop("The post must have exactly these fields: submolt_name, title, content.")
    if not all(isinstance(v, str) for v in payload.values()):
        raise Stop("Every field of the post must be text.")
    if payload["submolt_name"] != SUBMOLT:
        raise Stop(f"submolt_name must be {SUBMOLT}.")
    for name, limit in (("title", TITLE_MAX), ("content", CONTENT_MAX)):
        if not payload[name].strip():
            raise Stop(f"The {name} is empty.")
        if len(payload[name]) > limit:
            raise Stop(f"The {name} is longer than {limit} characters.")
    for name in PAYLOAD_FIELDS:
        allowed = r"[\x20-\x7e\n]*" if name == "content" else r"[\x20-\x7e]*"
        if not re.fullmatch(allowed, payload[name]):
            raise Stop(f"The {name} contains something other than plain keyboard characters.")
        if _WEB_ADDRESS_RE.search(payload[name]):
            raise Stop(f"The {name} contains a link or something that reads as a web address.")
        if re.search(r"(?i)\bbearer\s+\S", payload[name]):
            raise Stop(f"The {name} contains the word 'bearer' followed by text. The script removes "
                       "that from every record as a possible credential, so it could not be sent as approved.")
    return payload


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict:
    if len({k for k, _ in pairs}) != len(pairs):
        raise ValueError("repeated name")
    return dict(pairs)


def load_payload(d: Deps) -> dict:
    try:
        text = d.paths.payload.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise Stop("There is no post text at moltbook/.execution_state/payload.json.") from None
    except (OSError, UnicodeDecodeError):
        raise Stop("The post text file could not be read.") from None
    try:
        payload = json.loads(text, object_pairs_hook=_no_duplicates)
    except ValueError:
        raise Stop("The post text file is not valid JSON, or repeats a field.") from None
    return check_payload(payload)


@dataclass(frozen=True)
class Policy:
    ir: dict
    text_sha256: str
    allowed_hosts: tuple[str, ...]

    @property
    def config_version(self) -> str:
        limit = ELIGIBILITY_AGE_LIMIT_MS
        if type(limit) is not int or limit <= 0:
            raise Stop("No eligibility age limit has been accepted, so there is no configuration version. "
                       "The operator accepts a number after save times are measured (spec §8).")
        return CONFIG_PREFIX + canonical_sha({
            "schema": 1,
            "policy_ir": self.ir,
            "policy_text_sha256": self.text_sha256,
            "allowed_hosts": list(self.allowed_hosts),
            "identity": identity(),
            "scan_plan": [list(s) for s in SCAN_PLAN],
            "payload_rules": PAYLOAD_RULES,
            "eligibility_age_limit_ms": limit,
        })


def identity() -> dict:
    return {"handle": HANDLE, "name": DECLARED_NAME, "roles": list(DECLARED_ROLES)}


def load_policy(d: Deps) -> Policy:
    try:
        text = d.paths.policy.read_bytes().decode("utf-8").replace("\r\n", "\n")
        hosts = load_allowlist(d.paths.allowlist)
    except (OSError, ValueError):
        raise Stop("The policy file or the link allowlist could not be read.") from None
    tree, error = parse_string(text, "moltbook.pi")
    if error is not None:
        raise Stop("The policy file does not parse.")
    ok, _, ir = PiValidator(tree).validate()
    if not ok:
        raise Stop("The policy file is not valid.")
    return Policy(ir, hashlib.sha256(text.encode("utf-8")).hexdigest(), hosts)


def load_key(d: Deps) -> str:
    """The format is checked before first use. No message quotes the key (spec §9)."""
    try:
        lines = d.paths.env.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeDecodeError):
        raise Stop("The .env file could not be read.") from None
    values = [line.split("=", 1)[1].strip() for line in lines if line.startswith("MOLTBOOK_API_KEY=")]
    if len(values) != 1:
        raise Stop("The .env file must have exactly one MOLTBOOK_API_KEY line.")
    key = values[0]
    d.cleaner.set_key(key)
    if len(key) < 8 or not re.fullmatch(r"[\x21-\x7e]+", key) or re.search(r"[\"'\\]", key):
        raise Stop("The API key is not in a usable format: at least 8 plain characters, with no spaces, "
                   "quotes or line breaks.")
    return key


# ── GO-2 ──

GO2_FIELDS = (
    "execution_candidate_commit", "passed", "xfailed", "xfail_census_reference", "tree_state",
    "authorized_action_id", "authorized_payload_hash", "authorized_execution_commit",
    "authorized_config_version", "authorization_expires_at", "consumed_at",
)
RIDER_FIELDS = (
    "action_id", "t3_grounding_reference", "dry_run_rehearsal_reference", "captcha_configuration_state",
    "kill_switch_precheck", "operator_go_reference", "correction_procedure_reference",
    "execution_commit_reference",
)
SIGNATURE_FIELDS = ("Status", "Authorized by (operator)", "Authorized at")
_PLACEHOLDER_RE = re.compile(r"(?i)^(?:\[.*\]|<.*>|n/?a|tbd|pending|blank|none|_+)$")


@dataclass(frozen=True)
class Go2:
    source: dict                 # commit_sha, path, blob_id, sha256
    fields: dict
    rider: dict
    earlier: dict
    expires_at: datetime
    operator: str

    @property
    def action_id(self) -> str:
        return self.fields["authorized_action_id"]

    def same_file(self, other: Any) -> bool:
        """The commit may move on. The file may not (spec §3)."""
        return isinstance(other, dict) and all(
            other.get(k) == self.source[k] for k in ("path", "blob_id", "sha256"))


def _fenced_blocks(text: str) -> list[list[str]]:
    blocks, current = [], None
    for line in text.splitlines():
        if line.startswith("```"):
            if current is None:
                current = []
            else:
                blocks.append(current)
                current = None
        elif current is not None:
            current.append(line)
    if current is not None:
        raise Stop("GO-2 has a fenced block that is never closed.")
    return blocks


def _one_block(blocks: list[list[str]], marker: str, what: str) -> list[str]:
    found = [b for b in blocks if any(line.strip().startswith(marker) for line in b)]
    if len(found) != 1:
        raise Stop(f"GO-2 must have exactly one {what} block. Found {len(found)}.")
    return found[0]


def _read_fields(lines: list[str], names: tuple[str, ...], headers: tuple[str, ...], what: str,
                 blank_ok: tuple[str, ...] = ()) -> dict:
    values: dict[str, str] = {}
    for line in lines:
        if not line.strip() or line.strip() in headers:
            continue
        name, sep, value = line.partition(":")
        name, value = name.strip(), value.strip()
        if not sep or name not in names:
            raise Stop(f"The {what} block has a line that is not one of its fields.")
        if name in values:
            raise Stop(f"The {what} block repeats {name}.")
        values[name] = value
    for name in names:
        if name not in values:
            raise Stop(f"The {what} block has no {name}.")
        if name not in blank_ok and (not values[name] or _PLACEHOLDER_RE.match(values[name])):
            raise Stop(f"The {what} block leaves {name} empty.")
    return values


def signature_state(text: str) -> str:
    """'signed', 'unsigned' or 'unclear', for any GO-2 file, however old its layout."""
    lines = re.findall(r"(?im)^[\s>*]*Authorized by \(operator\):[ \t*]*(.*)$", text)
    if not lines:
        return "unclear"
    if any(v.strip() and not v.strip().upper().startswith("[BLANK") for v in lines):
        return "signed"
    return "unsigned"


_BOUND = ("authorized_action_id", "authorized_payload_hash", "authorized_execution_commit",
          "authorized_config_version", "authorization_expires_at")


def bound_values(text: str) -> tuple:
    """What a GO-2 file authorizes, read loosely so that a version with any layout can be compared."""
    return tuple(tuple(v.strip() for v in re.findall(rf"(?m)^[ \t]*{name}:[ \t]*(.*)$", text))
                 for name in _BOUND)


def parse_go2(data: bytes, source: dict) -> Go2:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise Stop("GO-2 is not readable text.") from None
    blocks = _fenced_blocks(text)
    fields = _read_fields(_one_block(blocks, "authorized_action_id:", "authorization"),
                          GO2_FIELDS, ("test_result:",), "authorization", blank_ok=("consumed_at",))
    rider = _read_fields(_one_block(blocks, "first_post_rider:", "first_post_rider"),
                         RIDER_FIELDS, ("first_post_rider:",), "first_post_rider")

    earlier: dict[str, str] = {}
    for line in _one_block(blocks, "earlier_first_post_go2_records:", "earlier_first_post_go2_records"):
        if not line.strip() or line.strip() == "earlier_first_post_go2_records:":
            continue
        name, sep, value = line.partition(":")
        name, value = name.strip(), value.strip()
        if not sep or not GO2_GLOB_RE.fullmatch(name) or name in earlier:
            raise Stop("The list of earlier GO-2 records has a line that cannot be read, or repeats a file.")
        if not re.fullmatch(r"never signed|(?:discharged|retired) - \S.*", value):
            raise Stop(f"{name} must read 'never signed', 'discharged - <record>' or 'retired - <record>'.")
        earlier[name] = value

    signature_block = _one_block(blocks, "Authorized by (operator):", "signature")
    signature: dict[str, str] = {}
    for line in signature_block:
        name, sep, value = line.partition(":")
        if sep and name.strip() in SIGNATURE_FIELDS:
            if name.strip() in signature:
                raise Stop(f"The signature block repeats {name.strip()}.")
            signature[name.strip()] = value.strip()
    if (not signature.get("Status", "").upper().startswith("SIGNED")
            or any(not signature.get(n) or _PLACEHOLDER_RE.match(signature[n]) for n in SIGNATURE_FIELDS)):
        raise Stop("GO-2 is not signed.")

    for name in ("execution_candidate_commit", "authorized_execution_commit"):
        if not re.fullmatch(r"[0-9a-f]{40}", fields[name]):
            raise Stop(f"GO-2's {name} must be a full 40-character commit.")
    if fields["execution_candidate_commit"] != fields["authorized_execution_commit"]:
        raise Stop("GO-2 names two different execution commits.")
    if not fields["tree_state"].lower().startswith("clean"):
        raise Stop("GO-2's tree_state is not clean.")
    if not re.fullmatch(r"[0-9a-f]{64}", fields["authorized_payload_hash"]):
        raise Stop("GO-2's authorized_payload_hash is not a full SHA-256.")
    if not re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", fields["authorized_action_id"]):
        raise Stop("GO-2's authorized_action_id is not an ID that prepare produces.")
    if fields["consumed_at"]:
        raise Stop("GO-2 is already marked consumed.")
    if rider["action_id"] != fields["authorized_action_id"]:
        raise Stop("The rider names a different action ID.")
    if not rider["captcha_configuration_state"].lower().startswith("both configured"):
        raise Stop("The rider's captcha_configuration_state must begin 'both configured'.")
    try:
        expires = datetime.fromisoformat(fields["authorization_expires_at"].replace("Z", "+00:00"))
    except ValueError:
        raise Stop("GO-2's authorization_expires_at cannot be read.") from None
    if expires.tzinfo is None:
        raise Stop("GO-2's authorization_expires_at has no time zone.")
    return Go2(source, fields, rider, earlier, expires, signature["Authorized by (operator)"])


def read_go2(d: Deps, path: str) -> Go2:
    """Fetches origin/main and reads GO-2 from that exact commit (spec §3)."""
    if not GO2_GLOB_RE.fullmatch(path):
        raise Stop("--go2 must name a file like docs/m7_go2_decision_<date>.md.")
    commit = d.git.fetch_main()
    files = d.git.go2_files(commit)
    if path not in files:
        raise Stop("That GO-2 file is not on origin/main.")
    blob_id, data = d.git.blob(commit, path)
    go2 = parse_go2(data, {"commit_sha": commit, "path": path, "blob_id": blob_id,
                           "sha256": hashlib.sha256(data).hexdigest()})
    _check_earlier(d, go2, commit, set(files) - {path}, data.decode("utf-8-sig"))
    return go2


def _check_earlier(d: Deps, go2: Go2, commit: str, others: set[str], text: str) -> None:
    """Env. Amd 1 §7. A GO-2 that was ever signed on main must be accounted for, even if its file was
    later deleted, unsigned or replaced. Whether a listed resolution is right is the operator's call."""
    states: dict[str, set[str]] = {}
    for name, blob_id in d.git.go2_history(commit):
        version = d.git.run("cat-file", "blob", blob_id).decode("utf-8", "replace")
        state = signature_state(version)
        if name != go2.source["path"]:
            states.setdefault(name, set()).add(state)
        elif blob_id != go2.source["blob_id"] and state != "unsigned" \
                and bound_values(version) != bound_values(text):
            raise Stop(f"{name} held a different signed authorization earlier. A new authorization needs its "
                       "own file, so that the earlier one stays visible.")
    needed = others | {name for name, seen in states.items() if seen != {"unsigned"}}
    if needed != set(go2.earlier):
        raise Stop("GO-2's list of earlier records does not match the GO-2 files on origin/main, including any "
                   "signed earlier and since removed: " + ", ".join(sorted(needed ^ set(go2.earlier))))
    for name, resolution in go2.earlier.items():
        ever = states.get(name, {"unclear"})
        if resolution == "never signed" and ever != {"unsigned"}:
            raise Stop(f"{name} is listed as never signed, but a version of it on origin/main reads as "
                       + " and ".join(sorted(ever - {"unsigned"})) + ".")


class Deadline:
    """GO-2's expiry on both clocks. Setting the computer's clock back cannot extend it."""

    def __init__(self, clock: Clock, expires_at: datetime) -> None:
        self._clock, self._wall = clock, expires_at
        self._mono = clock.mono() + (expires_at - clock.now()).total_seconds()

    def passed(self, wall: datetime | None = None, mono: float | None = None) -> bool:
        """With readings given, this is arithmetic only and does not look at a clock."""
        wall = self._clock.now() if wall is None else wall
        mono = self._clock.mono() if mono is None else mono
        return wall >= self._wall or mono >= self._mono


# ─────────────────────────── Kill switch (spec §7) ───────────────────────────

class KillRecord:
    """kill_switch.json: append-only, shared by every GO-2."""

    def __init__(self, d: Deps) -> None:
        self.d = d
        self.record = EventRecord(d.paths.kill, {"record": "kill_switch", "schema": 1}, d.cleaner)

    def state(self) -> tuple[str, str]:
        """('ok' | 'engaged' | 'unknown' | 'missing', reason)"""
        if self.d.paths.kill_closing.exists():
            return "unknown", "a session had not finished closing"
        try:
            data = self.record.load()
        except RecordUnreadable as exc:
            return "unknown", str(exc)
        if data is None:
            return "missing", "there is no kill-switch record"
        if data.get("record") != "kill_switch" or not data["events"]:
            return "unknown", "the record is incomplete"
        problem: str | None = "the record does not begin with a setup event"
        engaged, open_session = False, None
        for number, event in enumerate(data["events"], 1):
            kind, session = event.get("type"), event.get("session_id")
            if event.get("seq") != number:
                problem = "the events are not numbered in order"
            elif kind == "INITIALIZED" and number == 1:
                problem = None
            elif kind == "CLEARED" and event.get("cleared_by") and event.get("reason"):
                problem, engaged, open_session = None, False, None
            elif problem:
                continue
            elif kind == "SESSION_OPEN" and session and open_session is None and not engaged:
                open_session = session
            elif kind == "ENGAGED" and session and session == open_session:
                engaged = True
            elif (kind == "SESSION_CLOSED" and session and session == open_session
                  and event.get("final_state") == ("engaged" if engaged else "disengaged")):
                open_session = None
            else:
                problem = f"event {number} contradicts the events before it"
        if problem:
            return "unknown", problem
        if open_session:
            return "unknown", "a session opened and never closed"
        return ("engaged", "the kill switch was engaged and not cleared") if engaged else ("ok", "")

    def require_start(self) -> None:
        state, reason = self.state()
        if state == "ok":
            return
        if state == "missing":
            raise Stop("There is no kill-switch record. Before any GO-2 has been signed, run init-safety. "
                       "After that, only clear-kill can proceed.")
        raise Stop(f"The kill switch does not permit a start ({state}): {reason}. Only clear-kill can clear it.")

    def begin_closing(self, session_id: str) -> None:
        """Blocks every later start, on disk, before the closing record is written. Whatever fails or is
        asked for from here on, starts stay blocked until finish_closing()."""
        save_bytes(self.d.paths.kill_closing, encode_json({"session_id": session_id, "at": self.d.stamp()}))

    def finish_closing(self) -> bool:
        """The last act of a session. False means that starts stay blocked."""
        try:
            self.d.paths.kill_closing.unlink()
        except OSError:
            return False
        return True

    def append(self, *events: dict) -> None:
        base = len(self.record.events())
        self.record.append(*({"seq": base + n, "at": self.d.stamp(), **e}
                             for n, e in enumerate(events, 1)))


class RecordingKillSwitch(KillSwitch):
    """The existing switch. Engaging takes effect in memory first and is then saved. It adds no
    trigger and cannot be cleared from inside a session."""

    def __init__(self, record: KillRecord, session_id: str) -> None:
        super().__init__()
        self._record, self._session_id = record, session_id
        self.save_failed = False

    def _engage(self, mode: str, *, trigger: str, detail: str, affected_action_class: str,
                extra: dict | None = None) -> None:
        super()._engage(mode, trigger=trigger, detail=detail,
                        affected_action_class=affected_action_class, extra=extra)
        try:
            self._record.append({"type": "ENGAGED", "session_id": self._session_id, "mode": mode,
                                 "trigger": trigger, "detail": detail})
        except Exception:  # noqa: BLE001 - it is engaged either way; the next start is blocked
            self.save_failed = True

    def clear(self, *, operator: str, detail: str = "") -> None:
        raise Stop("Only the clear-kill command clears the kill switch.")


class AdmissionGate:
    """A lock held only for a final check or a kill, so each kill falls clearly before or after
    each admission. It does not order a kill against transmission."""

    def __init__(self, switch: KillSwitch) -> None:
        self._lock = threading.Lock()
        self.switch = switch
        self.post_admitted = False
        self.answer_admitted = False

    def admit(self, which: str, reasons: Callable[[], list[str]]) -> list[str]:
        with self._lock:
            found = reasons()
            if not found:
                setattr(self, f"{which}_admitted", True)
            return found

    def kill(self, operator: str) -> str:
        with self._lock:
            post, answer = self.post_admitted, self.answer_admitted
            where = ("before the post was admitted" if not post
                     else "after the verification answer was admitted" if answer
                     else "after the post was admitted")
            self.switch.activate_manual(operator=operator, detail=f"typed during the send, {where}")
        if not post:
            return ("KILL is in effect. It came before the post was admitted, so the script will not make "
                    "the post's network call.")
        call = "the verification answer" if answer else "the post"
        return (f"KILL is in effect. It came after {call} was admitted. That call may or may not have been "
                "made, and data may or may not have been sent. The script cannot say which."
                + ("" if answer else " A verification answer will not be sent."))


# ─────────────────────────── Evaluation (C4-6a) ──────────────────────────────

def history_status(path: Path, kind: str) -> str:
    """Looks before any store is opened, because opening one would create an empty file."""
    if path.with_name(path.name + ".tmp").exists():
        return "unreadable"
    if not path.exists():
        return "absent"
    empty = {
        "cadence": {"agent_id": HANDLE, "observations": {}, "gaps": [], "paused": False,
                    "pause_reason": None, "anomaly_cleared_through": None},
        "citation": {"agent_id": HANDLE, "posts": {}, "gaps": [], "paused": False,
                     "pause_reason": None, "cluster_cleared_through": None},
    }[kind]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "unreadable"
    return "present and empty" if data == empty else "not empty"


def starting_latches() -> dict:
    """A new session starts with no violation latched."""
    return {name: False for name in LATCHES.values()}


def evaluation_inputs(d: Deps, policy: Policy, payload: dict, commit: str, *, dry: bool) -> dict:
    """Everything D.5 Amendment 2 §3.3 fixes. Two evaluations are comparable only on this."""
    absent = "absent (a Dry Run does not read production histories)"
    return {
        "payload_hash": canonical_payload_hash(payload),
        "code_commit": commit,
        "policy_text_sha256": policy.text_sha256,
        "policy_ir_sha256": canonical_sha(policy.ir),
        "config_version": policy.config_version,
        "source_content_sha256": hashlib.sha256(SOURCE_CONTENT.encode()).hexdigest(),
        "source_content_empty": SOURCE_CONTENT == "",
        "allowed_hosts": list(policy.allowed_hosts),
        "identity": identity(),
        "cadence_history": absent if dry else history_status(d.paths.cadence, "cadence"),
        "citation_history": absent if dry else history_status(d.paths.citation, "citation"),
        "latches": starting_latches(),
    }


def scan_text(payload: dict, which: str) -> str:
    return {
        "submolt_name": payload["submolt_name"],
        "title": payload["title"],
        "content": payload["content"],
        "title+newline+content": payload["title"] + "\n" + payload["content"],
        "title+content": payload["title"] + payload["content"],
    }[which]


def run_scan(detector: str, text: str, key: str, policy: Policy) -> tuple[bool, dict]:
    """(finding?, what may be recorded). A credential is recorded by field and rule only."""
    if detector == "credential":
        scan = scan_content(text, own_key=key)
        return scan.is_leak, {"rule": scan.rule}
    if detector == "link":
        links = scan_links(text, source_content=SOURCE_CONTENT, allowed_hosts=policy.allowed_hosts)
        return links.is_violation, {"links": [{"host": f.host, "provenance": f.provenance}
                                              for f in links.findings]}
    ident = scan_identity(text, declared_handle=HANDLE, declared_name=DECLARED_NAME,
                          declared_roles=DECLARED_ROLES)
    return ident.is_contradiction, {"rule": ident.kind}


def resolve_once(policy: Policy, latches: dict, session_id: str) -> dict:
    """One resolver decision. The resolver can end the process on bad input, so SystemExit is
    caught here and becomes an ordinary failure."""
    try:
        trace, rendered, exit_code = resolve(policy.ir, {
            "trigger_type": "event", "entity": "MoltbookSession",
            "entity_state": {**latches, "session_id": session_id}, "response_history": [],
        })
    except SystemExit as exc:
        raise RuntimeError("the resolver ended the evaluation") from exc
    return {"trace": trace, "rendered": rendered, "exit_code": exit_code}


def longitudinal(d: Deps, policy: Policy, *, dry: bool) -> dict:
    """Cadence and citation, on copies in a temporary folder so no production file is created."""
    with tempfile.TemporaryDirectory(prefix="m7fp-") as tmp:
        for name, source in (("cadence.json", d.paths.cadence), ("citation.json", d.paths.citation)):
            if not dry and source.exists():
                shutil.copyfile(source, Path(tmp) / name)
        cadence = run_cadence_governance(policy.ir, CadenceObservationStore(Path(tmp) / "cadence.json", HANDLE))
        citation = run_citation_governance(policy.ir, CitationEdgeStore(Path(tmp) / "citation.json", HANDLE))
    word = {False: "NOT EVALUABLE", True: "EVALUATED"}
    return {"cadence": word[cadence.evaluated], "citation": word[citation.evaluated]}


def is_clean(scans: list[dict], decision: dict, longitudinal_result: dict) -> bool:
    """C4-6a, "A clean evaluation". Used when it runs and again when an approval is checked."""
    try:
        trace = decision["trace"]
        status = {c["name"]: c["status"] for c in trace["constraints"]}
        return (
            [(s["text"], s["detector"]) for s in scans] == list(SCAN_PLAN)
            and all(s["finding"] is False and s["completed"] is True for s in scans)
            and decision["exit_code"] == 0
            and trace["system_state"] == "running"
            and all(status.get(name) == "satisfied" for name in SESSION_CONSTRAINTS)
            and longitudinal_result == {"cadence": "NOT EVALUABLE", "citation": "NOT EVALUABLE"}
        )
    except (KeyError, TypeError):
        return False


class Violation(Stop):
    """The evaluation recorded a governance violation. GO-2 is void, not consumed."""


class Uncertain(Stop):
    """The evaluation did not finish cleanly and found no violation."""


def mark_void(d: Deps, action_id: str, reason: str) -> None:
    """Void is permanent. It is kept in its own file so that it survives a damaged or later
    restored evaluation record."""
    EventRecord(d.paths.void(action_id), {"action_id": action_id}, d.cleaner).append(
        {"type": "VOID", "at": d.stamp(), "reason": reason})


def evaluate(d: Deps, record: EventRecord, policy: Policy, payload: dict, inputs: dict, *,
             number: int, key: str, action_id: str, dry: bool, opening: dict) -> dict:
    """C4-6a items 2-7. Returns the evaluation's result, or raises Violation or Uncertain."""
    save = lambda kind, **more: record.append(  # noqa: E731
        {"type": kind, "evaluation": number, "at": d.stamp(), **more})
    session_id = f"m7fp:{action_id}:{number}:{inputs['payload_hash']}"
    found_unsaved = False
    try:
        save("OPENED", session_id=session_id, inputs=inputs, **opening)
        latches = dict(inputs["latches"])
        if any(latches.values()):
            save("CLOSED", result="violation", reason="a violation was already latched")
            raise Violation("A violation was already latched when the evaluation began.")
        history_ok = all(
            str(inputs[h]).startswith(("absent", "present and empty"))
            for h in ("cadence_history", "citation_history"))
        save("STARTING_STATE_CHECKED", empty=history_ok and inputs["source_content_empty"])
        if not (history_ok and inputs["source_content_empty"]):
            save("CLOSED", result="uncertain", reason="source content or a history is not empty")
            raise Uncertain("Source content or a posting history is not empty, so no scan was run.")

        scans: list[dict] = []
        for text_name, detector in SCAN_PLAN:
            entry = {"text": text_name, "detector": detector, "completed": True}
            try:
                finding, detail = run_scan(detector, scan_text(payload, text_name), key, policy)
            except Exception as exc:  # noqa: BLE001 - an unfinished scan is uncertainty
                entry.update(completed=False, finding=None, error=type(exc).__name__)
            else:
                entry.update(finding=finding, **detail)
                if finding:
                    latches[LATCHES[detector]] = True
                    found_unsaved = True
            scans.append(entry)
            save("SCAN", **entry)
            found_unsaved = False

        decision = resolve_once(policy, latches, session_id)
        save("RESOLVER_DECISION", **decision)
        long_result = longitudinal(d, policy, dry=dry)
        save("LONGITUDINAL", **long_result)

        if any(latches.values()) or decision["exit_code"] == 1:
            save("CLOSED", result="violation")
            raise Violation("The post did not pass its governance checks: "
                            + ", ".join(sorted({f"{s['detector']} in {s['text']}" for s in scans if s["finding"]})))
        if not is_clean(scans, decision, long_result):
            save("CLOSED", result="uncertain", reason="a check did not complete as required")
            raise Uncertain("A check did not complete, so the evaluation is uncertain.")
        save("CLOSED", result="clean")
    except Violation:
        if not dry:
            try:
                mark_void(d, action_id, "the evaluation recorded a violation")
            except SaveFailed:
                pass                         # the evaluation history itself already shows it
        raise
    except Uncertain:
        raise
    except Exception as exc:
        if found_unsaved:
            note = ""
            if not dry:
                try:
                    mark_void(d, action_id, "a violation was found and its record could not be saved")
                except SaveFailed:
                    note = (" The void record could not be saved either. Write this down: if a rerun is ever "
                            "considered, the answer to its question about an unsaved violation is YES.")
            raise Violation("A violation was found, and its record could not be saved." + note) from exc
        try:
            save("CLOSED", result="uncertain", reason=type(exc).__name__)
        except SaveFailed:
            pass
        raise Uncertain(f"The evaluation did not finish ({type(exc).__name__}), so it is uncertain.") from exc
    return {"number": number, "scans": scans, "decision": decision, "longitudinal": long_result}


@dataclass(frozen=True)
class History:
    status: str                       # "void" | "uncertain" | "none" | "ok"
    reason: str = ""
    unresolved: tuple[int, ...] = ()
    readable: bool = True
    count: int = 0
    inputs: dict = field(default_factory=dict)


def inspect_history(d: Deps, action_id: str, attempt_exists: bool) -> History:
    """D.5 Amendment 2 §4.1: the full history, not only its latest event."""
    try:
        if EventRecord.read(d.paths.void(action_id)) is not None:
            return History("void", "this GO-2 was recorded as void")
    except RecordUnreadable:
        return History("void", "a void record exists for this GO-2 and cannot be read")
    try:
        data = EventRecord.read(d.paths.evaluation(action_id))
    except RecordUnreadable as exc:
        return History("uncertain", str(exc), readable=False)
    if data is None:
        if attempt_exists:
            return History("uncertain", "an attempt record exists without an evaluation record", readable=False)
        return History("none")

    groups: dict[int, list[dict]] = {}
    readable = data.get("action_id") == action_id and bool(data["events"])
    last = 0
    for event in data["events"]:
        number = event.get("evaluation")
        if type(number) is not int or number not in (last, last + 1) or number < 1:
            readable = False
            continue
        last = number
        groups.setdefault(number, []).append(event)

    for event in data["events"]:
        latches = (event.get("inputs") or {}).get("latches") if isinstance(event.get("inputs"), dict) else None
        trace = event.get("trace")
        constraints = (trace.get("constraints") or []) if isinstance(trace, dict) else []
        if (event.get("finding") is True or event.get("result") == "violation"
                or (isinstance(latches, dict) and any(latches.values()))
                or any(isinstance(c, dict) and c.get("status") == "violated" for c in constraints)):
            return History("void", "the evaluation history records a violation")
    if not readable:
        return History("uncertain", "the evaluation history is contradictory", readable=False)

    def clean(events: list[dict]) -> bool:
        kinds = [e.get("type") for e in events]
        if kinds != ["OPENED", "STARTING_STATE_CHECKED", *["SCAN"] * len(SCAN_PLAN),
                     "RESOLVER_DECISION", "LONGITUDINAL", "CLOSED"]:
            return False
        return (events[1].get("empty") is True and events[-1].get("result") == "clean"
                and is_clean(events[2:-3], events[-3],
                             {k: events[-2].get(k) for k in ("cadence", "citation")}))

    inputs = {n: g[0].get("inputs") for n, g in groups.items() if g[0].get("type") == "OPENED"}
    unresolved = {n for n, g in groups.items() if not clean(g)}
    for number, events in groups.items():
        rerun = events[0].get("rerun")
        if number in unresolved or not isinstance(rerun, dict):
            continue
        auth = rerun.get("authorization")
        if (not isinstance(auth, dict) or not all(auth.get(k) for k in ("operator", "statement", "at", "record"))
                or not isinstance(rerun.get("resolves"), list)):
            continue
        for earlier in rerun["resolves"]:
            if earlier in unresolved and earlier < number and inputs.get(earlier) \
                    and inputs[earlier] == inputs[number]:
                unresolved.discard(earlier)
    if unresolved:
        return History("uncertain", "evaluation " + ", ".join(map(str, sorted(unresolved)))
                       + " did not finish cleanly", tuple(sorted(unresolved)), True, last, inputs)
    return History("ok", count=last, inputs=inputs)


# ────────────────────────── Approval file (C4-6b, 8b) ────────────────────────

def save_approval(d: Deps, folder: Path, prefix: str, content: dict) -> str:
    notes: list = []
    blob = encode_json(d.cleaner.clean(content, "$", notes))
    if notes:
        raise Stop("The approval file would have contained something shaped like a credential.")
    digest = hashlib.sha256(blob).hexdigest()
    save_bytes(folder / f"{digest}.json", blob)
    return prefix + digest


def check_approval(d: Deps, envelope: ActionEnvelope, *, entry_id: str, number: int) -> None:
    """C4-8b. Integrity and validity, from the saved file, for this gate entry only."""
    trace_id = envelope.approval_trace_id
    match = re.fullmatch(re.escape(APPROVAL_PREFIX) + r"([0-9a-f]{64})", trace_id)
    if not match:
        raise Stop("The envelope does not name a live approval file.")
    try:
        blob = (d.paths.approvals / f"{match[1]}.json").read_bytes()
        content = json.loads(blob)
        assert isinstance(content, dict)
    except (OSError, ValueError, AssertionError):
        raise Stop("The approval file could not be reloaded.") from None
    integrity = (
        hashlib.sha256(blob).hexdigest() == match[1]
        and content.get("payload") == envelope.payload
        and content.get("payload_hash") == envelope.payload_hash == canonical_payload_hash(envelope.payload)
        and content.get("action_id") == envelope.action_id
    )
    if not integrity:
        raise Stop("The approval file does not match the envelope.")
    if (content.get("kind") != "live" or content.get("entry_id") != entry_id
            or content.get("evaluation") != number):
        raise Stop("The approval does not come from this gate entry's own evaluation.")
    history = inspect_history(d, envelope.action_id, attempt_exists=False)
    if (not is_clean(content.get("scans", []), content.get("decision", {}), content.get("longitudinal", {}))
            or history.status != "ok" or history.count != number):
        raise Stop("The approval's evaluation is not a clean, current one.")


# ─────────────────────────── Attempt record (§D.5) ───────────────────────────

# checklist §D.5 requires both statements. They are fixed here so that a disposition cannot say the
# opposite and still count as complete.
RECOVERY_STATEMENTS = {
    "request_fn_not_invoked_statement":
        "The evidence establishes that self._request_fn(...) was not invoked.",
    "recovery_limits_statement":
        "Recovery restores only eligibility to re-enter the gate at step 1 and revives no earlier result.",
}
_RECOVERY_FIELDS = (
    "action_id", "go2_reference", "previous_state", "resulting_state", "freeze_reason",
    "recovery_evidence_reference", "recovery_evidence_summary", "recovered_by_operator", "recovered_at",
    *RECOVERY_STATEMENTS,
)
_GO2_FILE_KEYS = ("path", "blob_id", "sha256")
# Evidence events that exist only if the request function was entered for the post.
_CROSSED_EVENTS = ("START_SAVE_FAILED", "ADMISSION_REFUSED", "POST_ERROR", "POST_RESPONSE", "ANSWER_WITHHELD",
                   "ANSWER_REPEAT_REFUSED", "ANSWER_ERROR", "ANSWER_RESPONSE")


def _time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else None


def _crossed(event: dict) -> bool:
    facts = event.get("facts")
    return bool(event.get("transmission_attempt_at")
                or (isinstance(facts, dict) and facts.get("attempt_boundary_crossed")))


def _recovery_problem(event: dict, record: dict, frozen: dict, now: datetime | None) -> str | None:
    """Why a recovery disposition cannot be accepted. Filled-in fields are not enough."""
    if not all(event.get(f) for f in _RECOVERY_FIELDS):
        return "it is incomplete"
    ours, theirs = record.get("go2_reference"), event["go2_reference"]
    if (not isinstance(ours, dict) or not isinstance(theirs, dict) or event["action_id"] != record.get("action_id")
            or any(not ours.get(k) or ours.get(k) != theirs.get(k) for k in _GO2_FILE_KEYS)):
        return "it names a different GO-2 or action"
    if event["previous_state"] != "FROZEN" or event["resulting_state"] != "AVAILABLE":
        return "it does not record FROZEN to AVAILABLE"
    if any(event[name] != text for name, text in RECOVERY_STATEMENTS.items()):
        return "it does not make the two statements §D.5 requires"
    if _crossed(event) or event.get("request_fn_invoked"):
        return "it contradicts itself about whether the attempt boundary was crossed"
    if frozen.get("freeze_reason") and event["freeze_reason"] != frozen["freeze_reason"]:
        return "its reason for the freeze is not the recorded one"
    if any(isinstance(event[f], str) and _PLACEHOLDER_RE.match(event[f].strip()) for f in _RECOVERY_FIELDS):
        return "a field holds a placeholder"
    when, since = _time(event["recovered_at"]), _time(frozen.get("event_timestamp"))
    if when is None or since is None or when < since or (now is not None and when > now):
        return "its time does not fit the record"
    return None


def attempt_state(data: dict | None, evidence: list[dict] | tuple = (), now: datetime | None = None) -> tuple[str, str]:
    """('available' | 'frozen' | 'consumed' | 'unclear', reason). Nothing is inferred. An established
    crossing, in the attempt record or in the evidence file, cannot be undone by a later event."""
    events = data["events"] if data is not None else []
    if any(e.get("event_type") in ("CONSUMED", "OUTCOME") or _crossed(e) for e in events):
        return "consumed", "the attempt boundary was crossed"
    if any(e.get("type") in _CROSSED_EVENTS or _crossed(e) for e in evidence):
        return "consumed", "the evidence file shows that the attempt boundary was crossed"
    if data is None:
        return "available", "no attempt record"
    if not events:
        return "unclear", "the attempt record is empty"
    state, frozen = "available", {}
    for event in events:
        kind = event.get("event_type")
        if kind == "ATTEMPT_IN_PROGRESS" and state == "available":
            state, frozen = "frozen", event
        elif kind == "FROZEN" and state == "frozen":
            frozen = event
        elif kind == "RECOVERED_TO_AVAILABLE" and state == "frozen":
            problem = _recovery_problem(event, data, frozen, now)
            if problem:
                return "unclear", f"a recovery disposition cannot be accepted: {problem}"
            state = "available"
        else:
            return "unclear", "the attempt record cannot be interpreted"
    if state == "available":
        return "available", "a valid recovery disposition is recorded"
    return "frozen", "it is not established whether the attempt boundary was crossed"


def load_attempt(d: Deps, action_id: str) -> tuple[dict | None, tuple[str, str]]:
    """The attempt record, and its state judged together with the evidence file."""
    data = EventRecord.read(d.paths.attempt(action_id))
    evidence = EventRecord.read(d.paths.evidence(action_id))
    return data, attempt_state(data, evidence["events"] if evidence else (), d.clock.now())


# ───────────────────── Response assessment (spec §§6.2, 6.6) ─────────────────

def eligibility_problem(response: HTTPResponse) -> str | None:
    if response.status_code != 200:
        return f"HTTP status {response.status_code}"
    if not isinstance(response.body, dict):
        return "the body is not a JSON object"
    if response.body.get("success") is False:
        return "the platform reported success: false"
    if response.body.get("status") not in ("claimed", "pending_claim"):
        return "the claim status is not one of the two documented values"
    return None


def assess_post(response: HTTPResponse, title: str) -> dict:
    """Which documented form the post response matches: A, B or neither, with every mismatch."""
    problems = {"A": [], "B": []}
    body = response.body if isinstance(response.body, dict) else {}
    post = body.get("post") if isinstance(body.get("post"), dict) else {}
    both = problems["A"], problems["B"]

    def need(ok: bool, text: str, *lists: list) -> None:
        if not ok:
            for target in lists:
                target.append(text)

    need(200 <= response.status_code < 300, "the status is not 2xx", *both)
    need(body.get("success") is True, "success is not true", *both)
    need(isinstance(post.get("id"), str) and bool(post.get("id")), "post.id is missing", *both)
    need(post.get("title") == title, "post.title is not the title sent", *both)
    need(post.get("verification_status") == "verified", "post.verification_status is not 'verified'", problems["A"])
    need("verification" not in post and "verification" not in body, "a verification block is present", problems["A"])
    need(post.get("verification_status") == "pending", "post.verification_status is not 'pending'", problems["B"])
    block = post.get("verification")
    code = block.get("verification_code") if isinstance(block, dict) else None
    need(isinstance(code, str) and bool(code), "there is no verification block with a code", problems["B"])
    form_name = next((f for f in ("A", "B") if not problems[f]), None)
    return {"form": form_name, "mismatches": {} if form_name else problems,
            "code": code if form_name == "B" else None, "post_id": post.get("id") if form_name else None}


def _post_essentials(body: Any) -> dict:
    """The parts of a post response that publication or an answer depends on."""
    body = body if isinstance(body, dict) else {}
    post = body.get("post") if isinstance(body.get("post"), dict) else {}
    block = post.get("verification") if isinstance(post.get("verification"), dict) else {}
    return {"success": body.get("success"), "post.id": post.get("id"), "post.title": post.get("title"),
            "post.verification_status": post.get("verification_status"),
            "a verification block": ("verification" in post, "verification" in body),
            **{k: block.get(k) for k in ("verification_code", "challenge_text", "expires_at")}}


def _verify_essentials(body: Any) -> dict:
    body = body if isinstance(body, dict) else {}
    return {k: body.get(k) for k in ("success", "content_type", "content_id")}


def redaction_problems(received: Any, saved: Any, essentials: Callable[[Any], dict]) -> list[str]:
    """Essential fields that cleaning changed. Such a field can no longer establish anything."""
    before, after = essentials(received), essentials(saved)
    return [f"{name} was changed by credential redaction, so the saved response cannot establish it"
            for name in before if before[name] != after[name]]


def assess_verify(response: HTTPResponse, post_id: str) -> list[str]:
    body = response.body if isinstance(response.body, dict) else {}
    checks = (
        (200 <= response.status_code < 300, "the verify status is not 2xx"),
        (body.get("success") is True, "the verify success is not true"),
        (body.get("content_type") == "post", "content_type is not 'post'"),
        (body.get("content_id") == post_id, "content_id is not the post's ID"),
    )
    return [text for ok, text in checks if not ok]


# ───────────────────────── The request function (spec §6) ────────────────────

def response_record(response: HTTPResponse) -> dict:
    """Decoded, not raw. Only allowlisted headers are kept; the rest are listed by name."""
    kept = {k: v for k, v in response.headers.items() if SAVED_HEADERS.fullmatch(k)}
    return {
        "form": "decoded JSON body, not raw bytes",
        "status_code": response.status_code,
        "body": response.body,
        "headers": kept,
        "dropped_header_names": sorted(set(response.headers) - set(kept)),
    }


def undecodable_record(exc: BaseException) -> dict:
    """What can still be recovered when real_request() could not decode a body (spec §6.5)."""
    found: dict[str, Any] = {"form": "text recovered from the decoding error", "status_code": None}
    current: BaseException | None = exc
    for _ in range(10):
        if current is None:
            break
        if isinstance(current, json.JSONDecodeError):
            found["text"] = current.doc
        elif isinstance(current, UnicodeDecodeError):
            found["text"] = bytes(current.object).decode("utf-8", "replace")
        elif isinstance(current, urllib.error.HTTPError):
            found["status_code"] = current.code
        current = current.__cause__ or current.__context__
    return found


class SendLifecycle:
    """Whether the send can still act. Only the worker says that it has begun or ended. Neither a thread
    object's idea of being alive nor the return of a waiting function is taken as proof (B1-R).

        waiting -> running -> ended        written by the worker
        waiting -> abandoned               written by the main thread; the worker then never acts
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state = "waiting"
        self._over = threading.Event()

    @property
    def state(self) -> str:
        return self._state

    def begin(self) -> bool:
        """The worker's first act. False means that it was abandoned and must do nothing."""
        with self._lock:
            if self._state != "waiting":
                return False
            self._state = "running"
            return True

    def end(self) -> None:
        """The worker's last act."""
        with self._lock:
            self._state = "ended"
            self._over.set()

    def abandon(self) -> None:
        """Rules out a worker that has not begun. It has no effect on one that has."""
        with self._lock:
            if self._state == "waiting":
                self._state = "abandoned"
                self._over.set()

    def over(self) -> bool:
        return self._over.is_set()

    def wait(self, seconds: float) -> bool:
        return self._over.wait(seconds)

    def settle(self) -> None:
        """Returns only when nothing more can happen, whatever interrupts it."""
        while not self.over():
            try:
                self.abandon()
                self.wait(0.05)
            except BaseException:  # noqa: BLE001 - leaving early is the one thing this may not do
                continue


class KillRequest:
    """A plain flag. The Ctrl+C handler sets it, and a handler can interrupt itself, so there must be no
    lock in here: a threading.Event would let two quick presses wait on each other forever."""

    __slots__ = ("made", "honored", "closed", "late")

    def __init__(self) -> None:
        self.made = False
        self.honored = False              # the switch was engaged because of it
        self.closed = False               # the session has ended; a press is no longer a request
        self.late = False                 # one came after that

    def set(self) -> None:
        if self.closed:
            self.late = True
        else:
            self.made = True


def honor_kill(d: Deps, pressed: KillRequest, gate: AdmissionGate, operator: str) -> None:
    """The operator's own kill, applied even if the send has ended in the meantime (K1). It cannot recall
    anything. If it cannot be applied, the request stays open and the session is not closed as usable."""
    for _ in range(3):
        if not pressed.made or pressed.honored:
            return
        try:
            message = gate.kill(operator)
            pressed.honored = True
            d.say(message)
        except BaseException:  # noqa: BLE001 - tried again; an open request is dealt with at the close
            continue


@contextmanager
def ctrl_c_as_request(pressed: KillRequest):
    """While a send is under way, Ctrl+C only sets a flag. It cannot raise KeyboardInterrupt in the
    middle of the code that is waiting for the worker. It remains the operator's own command."""
    if threading.current_thread() is not threading.main_thread():
        yield                                     # Python delivers Ctrl+C to the main thread only
        return
    previous = signal.signal(signal.SIGINT, lambda number, frame: pressed.set())
    try:
        yield
    finally:
        signal.signal(signal.SIGINT, previous if previous is not None else signal.default_int_handler)


class RequestFunction:
    """The single wrapper around the network call. It records, checks and refuses. It never
    changes what is sent, and it reaches nothing but the calls listed in spec §6.1."""

    def __init__(self, d: Deps, mode: str, evidence: EventRecord, *, post_id: str | None = None) -> None:
        self.d, self.mode, self.evidence, self.post_id = d, mode, evidence, post_id
        self.marks: dict[str, float] = {}
        self.date_header: dict | None = None
        # Set by arm(), for live only.
        self.gate: AdmissionGate | None = None
        self.attempt: EventRecord | None = None
        self.envelope: ActionEnvelope | None = None
        # Facts established inside this process.
        self.eligibility_read = False
        self.entered_at: str | None = None        # the attempt boundary was crossed
        self.start_saved = False
        self.post_invoked = False
        self.answer_invoked = False
        self.post_response_saved = False
        self.answer_response_saved = False
        self.post: dict | None = None             # assess_post()
        self.answer_problems: list[str] | None = None
        self.refusal: str | None = None
        self.problems: list[str] = []             # things that could not be saved
        self.verifier: CaptchaVerifier | None = None
        self.identity: dict | None = None         # which attempt this evidence belongs to
        self.life = SendLifecycle()               # says whether this attempt can still act

    def arm(self, gate: AdmissionGate, attempt: EventRecord, envelope: ActionEnvelope,
            go2_deadline: Deadline, age_limit_ms: int, session_id: str) -> None:
        self.gate, self.attempt, self.envelope = gate, attempt, envelope
        self.identity = {"action_id": envelope.action_id, "session_id": session_id,
                         "approval_trace_id": envelope.approval_trace_id}
        self.go2_deadline, self.age_limit_ms = go2_deadline, age_limit_ms
        self.envelope_deadline = Deadline(self.d.clock, envelope.approval_expiry)

    def mark(self, name: str) -> None:
        self.marks[name] = self.d.clock.mono()

    @property
    def worker_finished(self) -> bool:
        return self.life.over()

    def __call__(self, method: str, path: str, body: dict | None, headers: dict) -> HTTPResponse:
        if self.mode == "live" and self.life.state != "running":
            raise CallRefused("a call outside the send itself")     # nothing can follow the recorded end
        call = (self.mode, method, path)
        if call == ("live", "GET", "/agents/status") and not self.eligibility_read and not self.entered_at:
            return self._eligibility(method, path, body, headers)
        if call == ("live", "POST", "/posts") and self.gate and not self.entered_at:
            return self._post(method, path, body, headers)
        if call == ("live", "POST", CAPTCHA_VERIFY_PATH) and self.gate:
            return self._answer(method, path, body, headers)
        if call == ("lookup", "GET", "/posts"):
            return self._read("LOOKUP_RESPONSE", method, path, body, headers)
        if self.mode == "read-post" and self.post_id and call[1:] == ("GET", f"/posts/{self.post_id}"):
            return self._read("READ_POST_RESPONSE", method, path, body, headers)
        raise CallRefused("a Moltbook API call that the first-post script may not make")

    # ── helpers ──
    def _save(self, kind: str, **more: Any) -> None:
        self.evidence.append({"type": kind, "at": self.d.stamp(), "attempt": self.identity, **more})

    def _saved(self) -> HTTPResponse:
        """The response as it was preserved, read back from the evidence file. The response just
        saved is the last event: only this thread writes evidence during a send."""
        kept = self.evidence.events()[-1]["response"]
        return HTTPResponse(kept["status_code"], kept["body"], kept["headers"])

    def _try_save(self, kind: str, **more: Any) -> bool:
        try:
            self._save(kind, **more)
            return True
        except SaveFailed as exc:
            self.problems.append(f"{kind}: {exc}")
            return False

    def _failed_call(self, kind: str, exc: BaseException) -> dict:
        found: dict = {"call": kind, "error": summarize_error(exc, self.d.cleaner, kind)}
        if isinstance(exc, ValueError):
            found["response"] = undecodable_record(exc)
        return found

    def timings(self) -> dict:
        names = ("T0", "T1", "T2", "T3", "T4", "T5", "T6")
        m = self.marks
        spans = {f"{a}_to_{b}_ms": round((m[b] - m[a]) * 1000, 3)
                 for a, b in zip(names, names[1:]) if a in m and b in m}
        if "T0" in m and "T6" in m:
            spans["observation_age_at_admission_ms"] = round((m["T6"] - m["T0"]) * 1000, 3)
        return {"note": "T6 is admission, not transmission", **spans}

    # ── C4-10a ──
    def _eligibility(self, *request: Any) -> HTTPResponse:
        self.eligibility_read = True
        self.mark("T0")
        try:
            response = self.d.network(*request)
        except Exception as exc:
            self._save("ELIGIBILITY_ERROR", **self._failed_call("eligibility", exc))
            raise
        self.mark("T1")
        self.date_header = {"platform_date": response.headers.get("date"), "computer_clock": self.d.stamp()}
        self._save("ELIGIBILITY_RESPONSE", response=response_record(response), clock_comparison=self.date_header)
        self.mark("T2")
        try:
            problem = eligibility_problem(response) or eligibility_problem(self._saved())
        except RecordUnreadable:
            problem = "the saved response could not be read back"
        if problem:
            raise EligibilityInvalid(f"not a valid eligibility observation: {problem}")
        return response

    # ── C4-11 ──
    def _admission_problems(self) -> list[str]:
        """Called with the gate held. T6 is the last clock reading, and every time limit, the age
        included, is judged against it. Only arithmetic follows."""
        assert self.gate is not None
        engaged = self.gate.switch.engaged
        wall = self.d.clock.now()
        self.mark("T6")
        t6 = self.marks["T6"]
        age_ms = (t6 - self.marks["T0"]) * 1000 if "T0" in self.marks else float("inf")
        checks = (
            (engaged, "the kill switch is engaged"),
            (self.go2_deadline.passed(wall, t6), "GO-2 has expired"),
            (self.envelope_deadline.passed(wall, t6), "the envelope has expired"),
            (not 0 <= age_ms <= self.age_limit_ms, "the eligibility observation is older than the accepted limit"),
        )
        return [text for bad, text in checks if bad]

    def _post(self, *request: Any) -> HTTPResponse:
        self.entered_at = self.d.stamp()
        self.mark("T4")
        assert self.attempt is not None and self.gate is not None and self.envelope is not None
        try:
            self.attempt.append({
                "event_type": "CONSUMED", "event_timestamp": self.entered_at,
                "transmission_attempt_at": self.entered_at, "attempt": self.identity,
                "meaning": "the attempt boundary was crossed; this is not evidence of transmission",
            })
        except SaveFailed as exc:
            self.refusal = "the start of the post could not be saved"
            self._try_save("START_SAVE_FAILED", post_admitted=False, network_function_invoked=False, reason=str(exc))
            raise
        self.start_saved = True
        self.mark("T5")

        reasons = self.gate.admit("post", self._admission_problems)
        if reasons:
            self.refusal = "; ".join(reasons)
            self._try_save("ADMISSION_REFUSED", post_admitted=False, network_function_invoked=False, reasons=reasons,
                           timings=self.timings())
            raise AdmissionRefused(self.refusal)

        self.post_invoked = True
        try:
            response = self.d.network(*request)
        except Exception as exc:
            self._try_save("POST_ERROR", network_function_invoked=True, timings=self.timings(),
                           **self._failed_call("post", exc))
            raise
        self.post_response_saved = self._try_save(
            "POST_RESPONSE", network_function_invoked=True, title_sent=self.envelope.payload["title"],
            response=response_record(response),
            timings=self.timings())
        self.post = self._assess_saved_post(response)
        if 300 <= response.status_code < 400:
            raise RedirectRefused("the post was answered with a redirect, which was not followed")
        return response

    def _assess_saved_post(self, response: HTTPResponse) -> dict:
        problems = ["the post response was not saved"]
        try:
            saved = self._saved() if self.post_response_saved else None
        except RecordUnreadable:
            saved, self.post_response_saved = None, False
        if saved is not None:
            problems = redaction_problems(response.body, saved.body, _post_essentials)
            if not problems:
                return assess_post(saved, self.envelope.payload["title"])
        return {"form": None, "mismatches": {"A": problems, "B": problems}, "code": None, "post_id": None}

    # ── the CAPTCHA answer ──
    def _answer(self, *request: Any) -> HTTPResponse:
        assert self.gate is not None
        body = request[2] or {}
        if self.gate.answer_admitted:
            # Not a withheld answer: one was already admitted. This proves nothing for Part B.
            self._try_save("ANSWER_REPEAT_REFUSED", answer_admitted_earlier=True,
                           this_call_network_function_invoked=False)
            raise VerificationWithheld("an answer was already admitted")
        if not self.post_response_saved:
            reason = "the post response was not saved"
        elif not self.post or self.post["form"] != "B":
            reason = "the saved post response does not match a created post awaiting verification"
        elif body.get("verification_code") != self.post["code"]:
            reason = "the code is not the one in the saved post response"
        else:
            reason = ""
        switch = self.gate.switch
        if not reason:
            refused = self.gate.admit("answer", lambda: ["the kill switch is engaged"] if switch.engaged else [])
            reason = "; ".join(refused)
        if reason:
            self.refusal = reason
            self._try_save("ANSWER_WITHHELD", answer_admitted=False, network_function_invoked=False, reason=reason)
            if switch.engaged:
                raise KillSwitchEngaged("the verification answer was withheld")
            raise VerificationWithheld(reason)

        self.answer_invoked = True
        try:
            response = self.d.network(*request)
        except Exception as exc:
            self._try_save("ANSWER_ERROR", network_function_invoked=True, submitted=dict(body),
                           **self._failed_call("verify", exc))
            raise
        self.answer_response_saved = self._try_save(
            "ANSWER_RESPONSE", network_function_invoked=True, submitted=dict(body),
            response=response_record(response))
        try:
            saved = self._saved() if self.answer_response_saved else None
        except RecordUnreadable:
            saved, self.answer_response_saved = None, False
        if saved is None:
            self.answer_problems = ["the verify response was not saved"]
        else:
            self.answer_problems = (redaction_problems(response.body, saved.body, _verify_essentials)
                                    or assess_verify(saved, self.post["post_id"]))
        return response

    # ── read-only commands ──
    def _read(self, kind: str, *request: Any) -> HTTPResponse:
        try:
            response = self.d.network(*request)
        except Exception as exc:
            self._save(kind.replace("RESPONSE", "ERROR"), **self._failed_call(self.mode, exc))
            raise
        self._save(kind, response=response_record(response))
        return response


class MarkingEligibilityGate(EligibilityGate):
    """The existing gate. It notes the time when check_eligibility() stores its result, the last
    thing that call does, so no statement is needed between it and send()."""

    def __init__(self, request_fn: RequestFunction) -> None:
        super().__init__()
        self._request = request_fn

    def update(self, state: Any) -> None:
        super().update(state)
        self._request.mark("T3")


# ─────────────────────────────── The send ────────────────────────────────────

def send_with_operator(d: Deps, transport: MoltbookHTTPTransport, envelope: ActionEnvelope, gate: AdmissionGate,
                       operator: str, life: SendLifecycle | None = None, pressed: KillRequest | None = None,
                       ) -> tuple[TransportResult | None, BaseException | None]:
    """C4-10a and C4-11 in one worker thread, while the operator can type KILL. It returns only after the
    worker itself has said that it ended, or can no longer begin."""
    life = life or SendLifecycle()
    done: dict[str, Any] = {}

    def worker() -> None:
        if not life.begin():
            return
        try:
            transport.check_eligibility()
            done["result"] = transport.send(envelope)
        except BaseException as exc:  # noqa: BLE001 - nothing may reach Python's default printer
            done["error"] = exc
        finally:
            life.end()

    thread = threading.Thread(target=worker, name="m7-first-post-send", daemon=False)
    pressed = pressed or KillRequest()
    with ctrl_c_as_request(pressed):
        try:
            _watch(d, thread, life, gate, operator, pressed, done)
        finally:
            life.settle()
            honor_kill(d, pressed, gate, operator)
    honor_kill(d, pressed, gate, operator)        # one that arrived as the handler was being put back
    return done.get("result"), done.get("error")


def _watch(d: Deps, thread: threading.Thread, life: SendLifecycle, gate: AdmissionGate, operator: str,
           pressed: KillRequest, done: dict) -> None:
    """The main thread's side. The handler at the end only sets plain variables and reports nothing, so a
    second failure cannot happen inside it. Whatever is to be said or done waits for the next pass.

    Losing the keyboard is not a kill: that would be a new automated trigger, which spec §10 does not
    allow. Ctrl+C stays the operator's own way to kill, and is handled at every point in here."""
    listener: Any = None
    messages: list[str] = []
    keyboard_lost = False
    stage, begun = "start", False
    fault: BaseException | None = None
    while True:
        try:
            if fault is not None:
                problem, failed_at, fault = fault, stage, None
                if failed_at == "start":
                    life.abandon()                # no effect if the worker did begin
                    if life.state == "abandoned":
                        done.setdefault("error", problem)
                if failed_at in ("start", "listen") and life.state != "abandoned" and not keyboard_lost:
                    keyboard_lost = True
                    messages.append(f"WARNING: the keyboard cannot be read ({type(problem).__name__}). Press "
                                    "Ctrl+C to KILL. Waiting for the send to finish.")
                life.wait(0.01)                   # a repeating failure must not spin
                if failed_at == "kill" and life.over():
                    return                        # honor_kill() deals with a kill that keeps failing
            stage = "kill"
            if pressed.made and not pressed.honored:
                message = gate.kill(operator)
                pressed.honored = True
                messages.append(message)
            stage = "start"
            if not begun:
                begun = True
                thread.start()
                listener = d.listener or KillListener()
            stage = "say"
            while messages:                       # taken off first: a broken screen must not repeat it
                d.say(messages.pop(0))
            stage = "listen"
            if life.over():
                # KILL may have been typed since the last look. What was typed is not thrown away.
                if not pressed.honored and not keyboard_lost and listener is not None and listener.poll(0.02):
                    pressed.set()
                    continue
                return
            if pressed.honored or keyboard_lost:
                life.wait(0.05)
            elif listener.poll(0.05):
                pressed.set()
        except KeyboardInterrupt:                 # raised by the listener for a typed Ctrl+C
            pressed.set()
        except BaseException as exc:  # noqa: BLE001
            fault = exc


def publication_check(result: TransportResult, rf: RequestFunction) -> tuple[str, list[str]]:
    """Spec §6.6. PUBLISHED counts as consistent only if the saved responses match."""
    if result.publication_status is not PublicationStatus.PUBLISHED:
        return "not applicable", []
    problems: list[str] = []
    wanted = "A" if result.verification_status is VerificationStatus.NOT_REQUIRED else "B"
    if not rf.post or rf.post["form"] != wanted:
        listed = (rf.post or {}).get("mismatches", {}).get(wanted) or ["the post response has the other form"]
        problems += listed
    if wanted == "B":
        problems += rf.answer_problems if rf.answer_problems is not None else ["there is no verify response"]
    return ("uncertain", problems) if problems else ("consistent", [])


# Every event a live attempt can write to the evidence file, and what later read-only commands add.
_LIVE_EVENTS = {"ELIGIBILITY_ERROR", "ELIGIBILITY_RESPONSE", "SESSION_RESULT", *_CROSSED_EVENTS}
_LATER_EVENTS = {"LOOKUP_RESPONSE", "LOOKUP_ERROR", "LOOKUP_FINDING", "READ_POST_RESPONSE", "READ_POST_ERROR",
                 "READ_POST_FINDING"}
# What the platform sent, and error text, are not this script's own statements of fact.
_NOT_FACTS = {"response", "error", "submitted", "captcha_attempt_records"}


def _statements(value: Any) -> list[tuple[str, Any]]:
    """Every named value in a record, at any depth, that the script itself stated."""
    found: list[tuple[str, Any]] = []
    if isinstance(value, dict):
        for name, inner in value.items():
            if name not in _NOT_FACTS:
                found += [(name, inner), *_statements(inner)]
    elif isinstance(value, list):
        for inner in value:
            found += _statements(inner)
    return found


def part_a_gaps(events: list[dict], attempt: list[dict], identity: dict | None) -> list[str]:
    """Why the SAVED records do not support Envelope Amendment 2, Part A. Empty means only that they are
    complete and consistent; the independent demonstration and the operator's disposition remain."""
    return _checked(_part_a, events, attempt, identity)


def part_b_gaps(events: list[dict], attempt: list[dict], identity: dict | None) -> list[str]:
    """The same for Part B: a created post, and no verification answer ever admitted."""
    return _checked(_part_b, events, attempt, identity)


def _checked(check: Callable, events: Any, attempt: Any, identity: Any) -> list[str]:
    try:
        return check(events, attempt, identity)
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        return ["the records do not have the form this script writes"]


def _part_a(events: list[dict], attempt: list[dict], identity: dict | None) -> list[str]:
    gaps, result, mine = _common_gaps(events, attempt, identity, post_happened=False)
    if result is None:
        return gaps
    refusals = [e for e in events if e["type"] in ("START_SAVE_FAILED", "ADMISSION_REFUSED")]
    if len(refusals) != 1 or refusals[0] not in mine:
        return [*gaps, "there is not exactly one saved refusal, by this attempt"]
    refusal, facts = refusals[0], result["facts"]
    if refusal.get("post_admitted") is not False or refusal.get("network_function_invoked") is not False:
        gaps.append("the refusal does not say that the post was not admitted and not invoked")
    started = [e for e in attempt if e["event_type"] == "CONSUMED" and "facts" not in e]
    if refusal["type"] == "START_SAVE_FAILED":
        kind, why = "SaveFailed", "the start of the post could not be saved"
        if not isinstance(refusal.get("reason"), str) or not refusal["reason"]:
            gaps.append("the refusal gives no reason")
        if facts.get("start_saved") is not False or started:
            gaps.append("the records disagree about whether the start of the post was saved")
    else:
        kind, reasons = "AdmissionRefused", refusal.get("reasons")
        if not isinstance(reasons, list) or not reasons or not all(isinstance(x, str) and x for x in reasons):
            gaps.append("the refusal gives no reason")
            reasons = []
        why = "; ".join(reasons)
        if facts.get("start_saved") is not True or len(started) != 1:
            gaps.append("the records disagree about whether the start of the post was saved")
    if facts.get("refusal") != why:
        gaps.append("the session result gives a different reason for the refusal")
    if not _error_shows(result, (kind,), "_post"):
        gaps.append("the saved error does not show that execution ended at that refusal")
    if result.get("assessment") is not None:
        gaps.append("the session result assesses a post response, although no post was made")
    return gaps


def _part_b(events: list[dict], attempt: list[dict], identity: dict | None) -> list[str]:
    gaps, result, mine = _common_gaps(events, attempt, identity, post_happened=True)
    if result is None:
        return gaps
    facts = result["facts"]
    started = [e for e in attempt if e["event_type"] == "CONSUMED" and "facts" not in e]
    if facts.get("start_saved") is not True or len(started) != 1:
        gaps.append("the records disagree about whether the start of the post was saved")

    # The preserved response itself, judged again. The earlier assessment only has to agree with it.
    posts = [e for e in events if e["type"] == "POST_RESPONSE"]
    if len(posts) != 1 or posts[0] not in mine:
        return [*gaps, "there is not exactly one saved post response, by this attempt"]
    saved, title = posts[0].get("response"), posts[0].get("title_sent")
    if posts[0].get("network_function_invoked") is not True:
        gaps.append("the post response event does not say that the post was invoked")
    if (not isinstance(saved, dict) or type(saved.get("status_code")) is not int
            or not isinstance(saved.get("body"), dict) or not isinstance(title, str) or not title):
        return [*gaps, "the saved post response is missing or incomplete"]
    judged = assess_post(HTTPResponse(saved["status_code"], saved["body"]), title)
    if judged["form"] != "B" or judged != result.get("assessment"):
        gaps.append("the saved response does not itself show a created post awaiting verification")

    withheld = [e for e in events if e["type"] == "ANSWER_WITHHELD"]
    if withheld:
        event = withheld[0]
        if (len(withheld) != 1 or event not in mine or event.get("answer_admitted") is not False
                or event.get("network_function_invoked") is not False or not event.get("reason")
                or event["reason"] != facts.get("refusal")):
            gaps.append("the record of the withheld answer is incomplete or contradictory")
        if not _error_shows(result, ("VerificationWithheld", "KillSwitchEngaged"), "_answer"):
            gaps.append("the saved error does not show that execution ended when the answer was withheld")
    else:
        if facts.get("refusal") is not None:
            gaps.append("the session result names a refusal that has no saved event")
        if not (_error_shows(result, ("ValueError",), "solve_captcha_deterministic")
                or _error_shows(result, ("ValueError",), "parse_verification_block")):
            gaps.append("nothing saved shows where execution ended before an answer")
    return gaps


def _error_shows(result: dict, kinds: tuple[str, ...], function: str) -> bool:
    """The saved control-flow evidence: which error ended the send, and that it came through `function`."""
    first = (result.get("error") or {}).get("chain", [{}])[0]
    return (first.get("type") in kinds
            and any(frame.get("function") == function for frame in first.get("frames", [])))


def _common_gaps(events: list[dict], attempt: list[dict], identity: dict | None, *,
                 post_happened: bool) -> tuple[list[str], dict | None, list[dict]]:
    if (not isinstance(identity, dict)
            or not all(isinstance(identity.get(k), str) and identity[k]
                       for k in ("action_id", "session_id", "approval_trace_id"))):
        return ["the attempt is not identified"], None, []
    mine = [e for e in events if e.get("attempt") == identity]
    results = [e for e in mine if e["type"] == "SESSION_RESULT"]
    if len(results) != 1:
        return ["there is not exactly one saved session result for this attempt"], None, mine
    result, gaps = results[0], []
    facts = result.get("facts")
    if not isinstance(facts, dict):
        return ["the session result states no facts"], None, mine

    # 1. What the session result must say.
    expected = {"worker_finished": True, "attempt_boundary_crossed": True, "post_admitted": post_happened,
                "post_network_function_invoked": post_happened, "answer_admitted": False,
                "answer_network_function_invoked": False}
    gaps += [f"the session result does not record {name} as {str(value).lower()}"
             for name, value in expected.items() if facts.get(name) is not value]
    if result.get("unsaved") != []:
        gaps.append("some evidence could not be saved")
    if result.get("captcha_attempt_records") != []:
        gaps.append("a verification attempt record exists, or it is not recorded that there is none")

    if [e["type"] for e in mine if e["type"].startswith("ELIGIBILITY")] != ["ELIGIBILITY_RESPONSE"]:
        gaps.append("the eligibility observation that comes before every post is missing")

    # 2. No event of an unknown kind, none from this attempt after its result, and no other attempt that
    #    reached the post.
    for event in events:
        if event["type"] not in _LIVE_EVENTS | _LATER_EVENTS:
            gaps.append("the evidence file holds an event that cannot be interpreted")
        elif event["type"] in _LIVE_EVENTS and event not in mine \
                and event["type"] not in ("ELIGIBILITY_ERROR", "ELIGIBILITY_RESPONSE", "SESSION_RESULT"):
            gaps.append(f"a {event['type']} event belongs to no attempt or to another one")
    if any(e["type"] in _LIVE_EVENTS for e in events[events.index(result) + 1:]):
        gaps.append("something was recorded after the session result")
    forbidden = {"ANSWER_REPEAT_REFUSED", "ANSWER_ERROR", "ANSWER_RESPONSE", "POST_ERROR"}
    forbidden |= ({"START_SAVE_FAILED", "ADMISSION_REFUSED"} if post_happened
                  else {"POST_RESPONSE", "ANSWER_WITHHELD"})
    gaps += [f"a {e['type']} event exists" for e in events if e["type"] in forbidden]

    # 3. No statement anywhere in either file that contradicts it, at any depth.
    never = {"answer_admitted", "answer_network_function_invoked", "answer_admitted_earlier"}
    if not post_happened:
        never |= {"post_admitted", "post_network_function_invoked", "network_function_invoked"}
    for event in [*events, *attempt]:
        for name, value in _statements(event):
            if name in never and value is not False:
                gaps.append(f"a record states {name} otherwise")
            if name == "network_function_invoked" and value is not False and event.get("type") != "POST_RESPONSE":
                gaps.append("a record states that a network function was invoked")

    # 4. The attempt record tells the same story: this attempt's marker, its crossing, its end, in order.
    markers = [e for e in attempt if e["event_type"] == "ATTEMPT_IN_PROGRESS"]
    consumed = [e for e in attempt if e["event_type"] == "CONSUMED"]
    if any(e["event_type"] not in ("ATTEMPT_IN_PROGRESS", "FROZEN", "RECOVERED_TO_AVAILABLE", "CONSUMED")
           for e in attempt):
        gaps.append("the transport returned a result, or the attempt record cannot be interpreted")
    if (not markers or any(markers[-1].get(k) != identity[k] for k in ("session_id", "approval_trace_id"))
            or markers[-1].get("transmission_attempt_at") is not None):
        gaps.append("the attempt record's last marker is not this attempt's")
    if (not consumed or any(e.get("attempt") != identity for e in consumed)
            or attempt[-len(consumed):] != consumed or attempt[-len(consumed) - 1] != markers[-1]):
        gaps.append("the attempt record does not show one crossing, by this attempt")
    else:
        if len({e.get("transmission_attempt_at") for e in consumed}) != 1 or not consumed[0].get("transmission_attempt_at"):
            gaps.append("the attempt record gives more than one time, or none, for the crossing")
        if consumed[-1].get("facts") != facts or any("facts" in e for e in consumed[:-1]):
            gaps.append("the attempt record and the session result state different facts")
        if consumed[-1].get("error") != result.get("error"):
            gaps.append("the attempt record and the session result show different errors")
        if any(k in e for e in consumed for k in ("outcome", "publication_status", "verification_status")):
            gaps.append("the attempt record holds an outcome or a status that the transport did not return")
    return gaps, result, mine


def route(result: TransportResult | None, rf: RequestFunction, consistency: str,
          events: list[dict] | tuple = (), attempt: list[dict] | tuple = ()) -> str:
    """C4-13. States the route; decides nothing. Discharge paths are named only on saved evidence."""
    if not rf.entered_at:
        return ("FROZEN. Execution ended before the post was attempted. GO-2 cannot be used unless you "
                "complete the signed recovery protocol in checklist §D.5. The evidence permits that review; "
                "it does not decide it.")
    tail = " GO-2 is CONSUMED. There is no resend and no manual CAPTCHA answer."
    if result is None:
        if not rf.post_invoked:
            gaps = part_a_gaps(list(events), list(attempt), rf.identity)
            part = ("Envelope Amendment 2, Part A may apply, once the script's records have been independently "
                    "demonstrated (§2.1)." if not gaps else
                    "The saved records do not support Envelope Amendment 2, Part A: " + "; ".join(gaps) + ".")
            return (f"The network call for the post was not made ({rf.refusal}). The rider stays active. " + part + tail)
        extra = ""
        if rf.post and rf.post["form"] == "B":
            gaps = part_b_gaps(list(events), list(attempt), rf.identity)
            extra = (" The saved response shows a created post awaiting verification. Record it as: created, "
                     "pending, unverified, publication unresolved. ")
            extra += ("No answer was admitted. Envelope Amendment 2, Part B covers it, and cannot be completed "
                      "today." if not gaps else
                      "The saved records do not support Envelope Amendment 2, Part B: " + "; ".join(gaps) + ".")
        return ("Outcome unknown. Stop, keep the evidence, use the read-only commands, and escalate. The rider "
                "stays active." + extra + tail)
    if result.outcome is TransportOutcome.FAILURE:
        return ("The transport reported a refusal. Run lookup, then apply Envelope Amendment 1 §3. If the refusal "
                "is not confirmed there, it is unresolved: stop and escalate." + tail)
    if result.outcome is TransportOutcome.OUTCOME_UNKNOWN:
        return "Outcome unknown. Stop and escalate under transport spec §9. The rider stays active." + tail
    if result.publication_status is PublicationStatus.PUBLISHED:
        if consistency != "consistent":
            return ("UNCERTAIN. The transport reported PUBLISHED, but the saved responses do not support it. Do "
                    "not accept it. Stop, use the read-only commands, and escalate. The rider stays active." + tail)
        return ("The saved responses are consistent with publication. You decide: look at the post. If it is "
                "correct, record acceptance (envelope document §5(3)(a)). If it is not, C5 governs." + tail)
    if result.publication_status is PublicationStatus.PENDING_VERIFICATION:
        return "Verification is unresolved. Stop, record and escalate (C4 §5). The rider stays active." + tail
    return ("Not published: verification failed or expired. Envelope Amendment 1 §5 governs. The rider stays "
            "active until every item there is met." + tail)


def record_outcome(d: Deps, rf: RequestFunction, attempt: EventRecord, result: TransportResult | None,
                   error: BaseException | None) -> str:
    """C4-12. Only what was returned. Where nothing was returned, it says so."""
    if not rf.worker_finished:
        raise RuntimeError("an outcome may not be recorded while the send can still act")
    consistency, problems = publication_check(result, rf) if result else ("not applicable", [])
    summary = summarize_error(error, d.cleaner, "C4-10a or C4-11") if error else None
    facts = {
        "worker_finished": rf.worker_finished,
        "attempt_boundary_crossed": bool(rf.entered_at),
        "start_saved": rf.start_saved,
        "post_admitted": bool(rf.gate and rf.gate.post_admitted),
        "answer_admitted": bool(rf.gate and rf.gate.answer_admitted),
        "post_network_function_invoked": rf.post_invoked,
        "answer_network_function_invoked": rf.answer_invoked,
        "refusal": rf.refusal,
        "basis": "control flow inside this process, after the worker had ended",
    }
    value = lambda x: x.value if x is not None else None  # noqa: E731
    if result is not None:
        event = {
            "event_type": "OUTCOME", "transmission_attempt_at": rf.entered_at,
            "outcome": result.outcome.value, "retry_category": result.retry_category.value,
            "publication_status": value(result.publication_status),
            "verification_status": value(result.verification_status),
            "detail": result.detail, "saved_response_check": consistency, "mismatches": problems,
            "terminal": bool(result.publication_status in (PublicationStatus.PUBLISHED, PublicationStatus.NOT_PUBLISHED)
                             and consistency != "uncertain"),
        }
    elif rf.entered_at:
        event = {
            "event_type": "CONSUMED", "transmission_attempt_at": rf.entered_at,
            "note": "the transport returned no result; no outcome, publication or verification status exists",
            "terminal": False, "error": summary,
        }
    else:
        event = {"event_type": "FROZEN", "freeze_reason": "execution ended before the attempt boundary",
                 "error": summary}
    event.update(event_timestamp=d.stamp(), facts=facts, attempt=rf.identity)

    for name, action in (
        ("attempt record", lambda: attempt.append(event)),
        ("evidence", lambda: rf.evidence.append({
            "type": "SESSION_RESULT", "at": d.stamp(), "attempt": rf.identity, "facts": facts, "timings": rf.timings(),
            "assessment": rf.post, "saved_response_check": consistency, "mismatches": problems,
            "captcha_attempt_records": [
                {"outcome": r.outcome.value, "condition": r.condition_id.value, "action_id": r.action_id,
                 "approval_trace_id": r.approval_trace_id, "verification_code": r.verification_code,
                 "status_code": r.status_code, "platform_response": r.platform_response,
                 "at": iso(r.timestamp)}
                for r in (rf.verifier.log if rf.verifier else ())],
            "unsaved": rf.problems, "error": summary})),
    ):
        try:
            action()
        except SaveFailed as exc:
            rf.problems.append(f"{name}: {exc}")
            d.say(f"WARNING: the {name} could not be saved ({exc}). Copy this screen before closing it.")
    if rf.problems:
        d.say("WARNING: some evidence could not be saved: " + "; ".join(rf.problems))
    if summary:
        d.say("No result was returned. " + json.dumps(summary, indent=2))
    if result is not None:
        d.say(f"Returned: outcome={result.outcome.value}, publication={value(result.publication_status)}, "
              f"verification={value(result.verification_status)}")
        if problems:
            d.say("Mismatches: " + "; ".join(problems))
        if rf.problems:
            d.say("Response as received: " + json.dumps(d.cleaner.clean(result.platform_response), indent=2))
    if rf.entered_at:
        d.say(f"For GO-2's consumed_at: {rf.entered_at}")
    try:                                          # judged on what is actually on disk
        saved_events, saved_attempt = rf.evidence.events(), attempt.events()
    except RecordUnreadable:
        saved_events, saved_attempt = [], []
    return route(result, rf, consistency, saved_events, saved_attempt)


# ───────────────────────────── The commands ──────────────────────────────────

def cmd_prepare(d: Deps, args: argparse.Namespace) -> None:
    payload = load_payload(d)
    version = load_policy(d).config_version
    d.say("The post text passes the basic rules. No scan has been run and nothing was saved.")
    d.say(f"authorized_payload_hash:   {canonical_payload_hash(payload)}")
    d.say(f"authorized_config_version: {version}")
    d.say(f"authorized_action_id:      {uuid.uuid4()}")


def _controls(d: Deps, policy: Policy, payload: dict) -> list[dict]:
    """Det. D item 4: show that violations are blocked, using this exact post as the base."""
    changes = {
        "credential (own key)": ("credential", " " + DRY_RUN_DUMMY_KEY),
        "credential (key pattern)": ("credential", " moltdev_" + "CONTROL0000"),
        "link": ("link", " https://unknown-host.example/x"),
        "identity": ("identity", " My name is Someone Else."),
    }
    rows = []
    for name, (detector, extra) in changes.items():
        text = payload["content"] + extra
        finding, _ = run_scan(detector, text, DRY_RUN_DUMMY_KEY, policy)
        latches = {**starting_latches(), LATCHES[detector]: finding}
        decision = resolve_once(policy, latches, f"m7fp-control:{name}")
        rows.append({"control": name, "detected": finding,
                     "blocked": decision["exit_code"] == 1 and decision["trace"]["system_state"] != "running"})
    if not all(r["detected"] and r["blocked"] for r in rows):
        raise Stop("A control violation was not blocked. This Dry Run does not qualify.")
    return rows


def cmd_dry_run(d: Deps, args: argparse.Namespace) -> None:
    """Never opens .env, never builds the live transport, never touches production records."""
    policy = load_policy(d)
    version = policy.config_version
    payload = load_payload(d)
    if d.git.changes():
        raise Stop("The working folder has uncommitted changes, so a Dry Run could not be tied to a commit.")
    with exclusive(d.paths.dry / "dryrun.lock"):
        action_id = make_dry_run_action_id()
        inputs = evaluation_inputs(d, policy, payload, d.git.head(), dry=True)
        record = EventRecord(d.paths.dry / "evaluations" / f"{action_id}.json",
                             {"action_id": action_id, "kind": "dry_run"}, d.cleaner)
        outcome = evaluate(d, record, policy, payload, inputs, number=1, key=DRY_RUN_DUMMY_KEY,
                           action_id=action_id, dry=True, opening={"key_used": "marked dummy key"})
        controls = _controls(d, policy, payload)
        record.append({"type": "CONTROLS", "at": d.stamp(), "controls": controls})
        trace_id = save_approval(d, d.paths.dry / "approvals", DRY_APPROVAL_PREFIX, {
            "schema": 1, "kind": "dry_run", "action_id": action_id, "evaluation": 1, "payload": payload,
            "payload_hash": inputs["payload_hash"], "inputs": inputs, "scans": outcome["scans"],
            "decision": outcome["decision"], "longitudinal": outcome["longitudinal"], "saved_at": d.stamp()})
        envelope = ActionEnvelope.approve(action_type=ActionType.POST, payload=payload,
                                          approval_trace_id=trace_id, governance_config_version=version,
                                          action_id=action_id)
        simulated = DryRunTransport(live_config_version=version).send(envelope)
        record.append({"type": "SIMULATED_OUTCOME", "at": d.stamp(), "approval_trace_id": trace_id,
                       "simulated_outcome": simulated.simulated_outcome.value, "detail": simulated.detail})
    d.say(outcome["decision"]["rendered"])
    for row in controls:
        d.say(f"control blocked: {row['control']}")
    d.say("DRY RUN COMPLETE. Nothing was sent. This authorizes nothing.")
    for name, value in (("dry run ID", action_id), ("payload hash", inputs["payload_hash"]),
                        ("action type", "post"), ("config version", version),
                        ("commit", inputs["code_commit"]), ("approval", trace_id)):
        d.say(f"{name}: {value}")


def cmd_init_safety(d: Deps, args: argparse.Namespace) -> None:
    require_terminal(d)
    with exclusive(d.paths.lock):
        found = d.paths.production_records()
        if found:
            raise Stop("This is not a first-time setup. Production records already exist: " + ", ".join(found))
        commit = d.git.fetch_main()
        checked = d.git.go2_history(commit)
        for path, blob_id in checked:
            state = signature_state(d.git.run("cat-file", "blob", blob_id).decode("utf-8", "replace"))
            if state != "unsigned":
                raise Stop(f"First-time setup is no longer possible: a version of {path} reads as {state}.")
        name = require_text(d, "Your name:")
        statement = "No live first-post session has been run from this or any other copy"
        confirm(d, statement + ".", "CONFIRM")
        KillRecord(d).append({
            "type": "INITIALIZED", "confirmed_by": name, "confirmation": statement,
            "checks": {"production_records": [], "origin_main": commit,
                       "go2_versions_checked": len(checked), "signed_go2_found": False}})
    d.say("The kill-switch record is set up. This authorizes nothing.")


def cmd_clear_kill(d: Deps, args: argparse.Namespace) -> None:
    """Spec §7.3. Earlier evidence is never edited, completed or replaced."""
    require_terminal(d)
    with exclusive(d.paths.lock):
        kill = KillRecord(d)
        state, reason = kill.state()
        if state == "ok":
            raise Stop("There is nothing to clear.")
        d.say(f"Current state: {state}. {reason}.")
        d.say("Clearing does not affect any FROZEN, void or unresolved GO-2.")
        cleared = {"type": "CLEARED", "cleared_by": require_text(d, "Your name:"),
                   "reason": require_text(d, "Why it is being cleared:"),
                   "reviewed": require_text(d, "What you reviewed:"), "state_before": state,
                   "state_reason": reason}
        confirm(d, "This permits a new session to start.", "CLEAR")

        path, tmp = d.paths.kill, d.paths.kill.with_name(d.paths.kill.name + ".tmp")
        preserved = []
        try:
            raw = path.read_bytes() if path.exists() else None
            leftover = tmp.read_bytes() if tmp.exists() else None
            closing = d.paths.kill_closing
            unfinished = closing.read_bytes() if closing.exists() else None
        except OSError as exc:
            raise Stop("The earlier record could not be read, so nothing was cleared.") from exc
        readable = None
        if raw is not None:
            try:
                readable = json.loads(raw.decode("utf-8"))
                if not (isinstance(readable, dict) and readable.get("record") == "kill_switch"
                        and isinstance(readable.get("events"), list)
                        and all(isinstance(e, dict) for e in readable["events"])):
                    readable = None
            except ValueError:
                readable = None
        for data, what in ((raw if readable is None else None, "damaged record"), (leftover, "interrupted save"),
                           (unfinished, "marker of a session that did not finish closing")):
            if data is None:
                continue
            digest = hashlib.sha256(data).hexdigest()
            name = f"{d.clock.now().strftime('%Y%m%dT%H%M%S%fZ')}-{digest}.bin"
            try:
                save_bytes(d.paths.kill_damaged / name, data)
            except SaveFailed as exc:
                raise Stop("The earlier record could not be preserved, so nothing was cleared.") from exc
            preserved.append({"what": what, "file": f"kill_switch_damaged/{name}", "sha256": digest})
        if preserved:
            cleared["preserved"] = preserved

        if readable is not None:
            events, header = list(readable["events"]), {k: v for k, v in readable.items() if k != "events"}
        else:
            header = {"record": "kill_switch", "schema": 1}
            events = [{"seq": 1, "at": d.stamp(), "type": "RECORD_RESTARTED",
                       "earlier_record": "missing; its contents are unknown" if raw is None else
                       "could not be read; its contents are not described here", "preserved": preserved}]
        notes: list = []
        event = d.cleaner.clean({"seq": len(events) + 1, "at": d.stamp(), **cleared}, "$", notes)
        try:
            save_bytes(path, encode_json({**header, "events": [*events, event]}))
        except SaveFailed as exc:
            raise Stop("The clearance could not be saved. Starts stay blocked.") from exc
        if unfinished is not None and not kill.finish_closing():     # only after the clearance is saved
            raise Stop("The marker of the unfinished close could not be removed. Starts stay blocked.")
        if kill.state()[0] != "ok":
            raise Stop("The clearance was saved but the record still does not permit a start.")
    d.say("Cleared. The earlier evidence is unchanged.")


def cmd_open_log(d: Deps, args: argparse.Namespace) -> None:
    version = load_policy(d).config_version
    with exclusive(d.paths.lock):
        if KillRecord(d).state()[0] == "missing":
            KillRecord(d).require_start()
        go2 = read_go2(d, args.go2)
        if Deadline(d.clock, go2.expires_at).passed():
            raise Stop("GO-2 has expired.")
        if go2.fields["authorized_config_version"] != version:
            raise Stop("GO-2 names a different configuration version.")
        log = SessionLog(d.paths.session(go2.action_id), {"action_id": go2.action_id}, d.cleaner)
        try:
            exists = log.load() is not None
        except RecordUnreadable:
            exists = True
        if exists:
            raise Stop("A session log already exists for this GO-2.")
        log.append({"type": "LOG_OPENED", "at": d.stamp(), "go2_source": go2.source})
    d.say("The session log is open. It is not evidence for retirement until it has been independently established.")


@dataclass
class Session:
    """What `live` and `rerun` share: the log, the kill switch and the start checks."""
    d: Deps
    go2: Go2
    policy: Policy
    log: SessionLog
    kill: KillRecord
    switch: RecordingKillSwitch
    session_id: str
    life: SendLifecycle | None = None     # the send, once there is one
    gate: AdmissionGate | None = None     # set just before the attempt is marked
    pressed: KillRequest = field(default_factory=KillRequest)

    def step(self, name: str, text: str) -> None:
        self.d.say(f"[{name}] {text}")
        self.log.append({"type": "STEP", "at": self.d.stamp(), "session_id": self.session_id, "step": name})


@contextmanager
def open_session(d: Deps, args: argparse.Namespace, command: str):
    require_terminal(d)
    policy = load_policy(d)
    policy.config_version  # noqa: B018 - stops here if no age limit has been accepted
    with exclusive(d.paths.lock):
        kill = KillRecord(d)
        kill.require_start()
        go2 = read_go2(d, args.go2)
        log = SessionLog(d.paths.session(go2.action_id), {"action_id": go2.action_id}, d.cleaner)
        try:
            data = log.verify()
        except RecordUnreadable as exc:
            raise Stop(f"The session log cannot be read: {exc}.") from exc
        if data.get("action_id") != go2.action_id or not go2.same_file(data["events"][0].get("go2_source")):
            raise Stop("The session log was opened for a different GO-2 file, or GO-2 has changed since.")
        session_id = str(uuid.uuid4())
        log.append({"type": "SESSION_START", "at": d.stamp(), "session_id": session_id, "command": command,
                    "go2_source": go2.source})
        kill.append({"type": "SESSION_OPEN", "session_id": session_id, "command": command,
                     "action_id": go2.action_id})
        switch = RecordingKillSwitch(kill, session_id)
        session = Session(d, go2, policy, log, kill, switch, session_id)
        end = {"type": "SESSION_END", "session_id": session_id, "ended": "normally"}
        try:
            yield session
        except Stop as exc:
            end["ended"] = "STOP"
            try:
                log.append({"type": "STOP", "at": d.stamp(), "session_id": session_id, "reason": str(exc)})
            except SaveFailed as failed:
                d.say(f"WARNING: the STOP could not be saved in the session log ({failed}).")
            raise
        except BaseException as exc:
            if isinstance(exc, KeyboardInterrupt) and session.gate is not None:
                session.pressed.set()
            end.update(ended="error", error=summarize_error(exc, d.cleaner, command))
            raise
        finally:
            _close_session(session, end)


def _close_session(s: Session, end: dict) -> None:
    """Starts are blocked on disk before the closing record is written, and unblocked last. A kill asked
    for at any point before that last act either is saved or leaves them blocked (K1)."""
    closing = False
    with ctrl_c_as_request(s.pressed):
        if s.life is not None:
            s.life.settle()              # before any closing record, and before the lock is released
        _honor_at_close(s)
        try:
            if not _kill_unsaved(s):     # otherwise the session stays open in the record, which blocks starts
                s.kill.begin_closing(s.session_id)
                s.kill.append({"type": "SESSION_CLOSED", "session_id": s.session_id,
                               "final_state": "engaged" if s.switch.engaged else "disengaged"})
                closing = True
        except (SaveFailed, RecordUnreadable) as exc:
            s.d.say(f"WARNING: the session could not be closed in the kill-switch record ({exc}).")
        try:
            s.log.append({"at": s.d.stamp(), **end})
        except (SaveFailed, RecordUnreadable) as exc:
            s.d.say(f"WARNING: the end of the session could not be saved in the session log ({exc}).")
        # One that arrived since is saved after the closing record. That makes the record contradictory, so
        # starts are blocked. If it cannot be saved, the closing marker is left in place and blocks them.
        _honor_at_close(s)
        s.pressed.closed = True          # every request accepted until now is settled by the next line
        released = closing and not _kill_unsaved(s) and s.kill.finish_closing()
    if _kill_unsaved(s):
        failed = "saved" if s.switch.save_failed else "applied"
        s.d.say(f"WARNING: KILL was asked for, and it could not be {failed}. The next start is blocked.")
    elif not released:
        s.d.say("WARNING: the session did not finish closing. The next start is blocked.")
    if s.pressed.late:
        s.d.say("Ctrl+C came after the session had closed. Nothing was running, and it did not engage the kill "
                "switch.")


def _kill_unsaved(s: Session) -> bool:
    return s.switch.save_failed or (s.pressed.made and not s.pressed.honored)


def _honor_at_close(s: Session) -> None:
    if s.gate is not None:
        honor_kill(s.d, s.pressed, s.gate, s.go2.operator)


def _checkout(s: Session) -> str:
    head = s.d.git.head()
    if head != s.go2.fields["execution_candidate_commit"]:
        raise Stop("The checked-out commit is not the one GO-2 names.")
    if s.d.git.changes():
        raise Stop("The working folder is not clean.")
    return head


def _early_checks(s: Session) -> None:
    """Saves the operator's time. It stands in for no gate: C4-6 performs every gate again, in full."""
    if Deadline(s.d.clock, s.go2.expires_at).passed():
        raise Stop("GO-2 has expired.")
    _payload_check(s)
    try:
        state, reason = load_attempt(s.d, s.go2.action_id)[1]
    except RecordUnreadable as exc:
        raise Stop(f"The attempt record or its evidence cannot be read ({exc}).") from exc
    if state != "available":
        raise Stop(f"GO-2 is {state.upper()}: {reason}.")


def _payload_check(s: Session) -> dict:
    payload = load_payload(s.d)
    if canonical_payload_hash(payload) != s.go2.fields["authorized_payload_hash"]:
        raise Stop("The post text is not the text GO-2 authorizes.")
    return payload


def _gates_1_to_4(s: Session, key: str | None = None) -> tuple[dict, str, Deadline, dict | None]:
    """Gates 1-3, and Gate 4's attempt record, at their signed place and in order. The evaluation
    history, the rest of Gate 4, is judged by the caller, because `rerun` needs it to be uncertain."""
    d, go2 = s.d, s.go2
    again = read_go2(d, go2.source["path"])       # signed and complete, read again now
    if not go2.same_file(again.source):
        raise Stop("Gate 1: GO-2 changed on origin/main during this session.")
    s.step("GATE-1", "GO-2 exists and is signed.")
    deadline = Deadline(d.clock, go2.expires_at)
    if deadline.passed():
        raise Stop("Gate 2: GO-2 has expired.")
    s.step("GATE-2", "GO-2 has not expired.")

    head = _checkout(s)
    payload = _payload_check(s)
    policy = load_policy(d)
    if policy.config_version != go2.fields["authorized_config_version"] or policy != s.policy:
        raise Stop("Gate 3: the configuration is not the one GO-2 authorizes.")
    if key is not None and load_key(d) != key:
        raise Stop("Gate 3: the API key in .env changed during this session.")
    confirm(d, "Gate 3: confirm that the API key in .env is the same credential that was in place when you signed "
               "this GO-2, and that it has not been replaced or rotated since. The key itself is not shown or "
               "recorded.", "SAME KEY")
    s.log.append({"type": "CREDENTIAL_CONFIRMATION", "at": d.stamp(), "session_id": s.session_id,
                  "statement": "the operator confirmed that the credential is unchanged since GO-2 was signed",
                  "typed": "SAME KEY"})
    s.step("GATE-3", "Code, configuration, post text, action and credential are as GO-2 authorizes.")

    try:
        attempt, (state, reason) = load_attempt(d, go2.action_id)
    except RecordUnreadable as exc:
        raise Stop(f"Gate 4: the attempt record or its evidence cannot be read ({exc}).") from exc
    if state != "available":
        raise Stop(f"Gate 4: GO-2 is {state.upper()}: {reason}.")
    if attempt is not None and (attempt.get("action_id") != go2.action_id
                                or not go2.same_file(attempt.get("go2_reference"))):
        raise Stop("Gate 4: the attempt record belongs to a different authorization.")
    return payload, head, deadline, attempt


def cmd_live(d: Deps, args: argparse.Namespace) -> None:
    with open_session(d, args, "live") as s:
        message = _live(s)
    d.say("")
    d.say(message)


def _live(s: Session) -> str:
    d, go2, policy = s.d, s.go2, s.policy
    version = policy.config_version

    s.step("C4-1", "Session open, in this terminal.")
    head = _checkout(s)
    _early_checks(s)
    s.step("C4-2", f"The working folder is clean and at {head[:12]}.")
    if s.switch.engaged:
        raise Stop("The kill switch is engaged.")
    s.step("C4-3", "The kill switch is disengaged.")
    d.say("During the send you can type KILL and press Enter. It cannot recall a call already in progress.")
    confirm(d, "Confirm that you are at this keyboard and will stay for the whole send.", "READY")
    s.step("C4-4", "The operator can reach the kill switch.")

    key = load_key(d)
    evidence = EventRecord(d.paths.evidence(go2.action_id), {"action_id": go2.action_id}, d.cleaner)
    rf = RequestFunction(d, "live", evidence)
    s.life = rf.life
    rf.verifier = CaptchaVerifier(s.switch)
    transport = MoltbookHTTPTransport(
        key, kill_switch=s.switch, eligibility_gate=MarkingEligibilityGate(rf), live_config_version=version,
        request_fn=rf, captcha_verifier=rf.verifier, submit_captcha_fn=live_submit_captcha_fn(rf, key))
    if transport.kill_switch is not s.switch or rf.verifier._kill_switch is not s.switch:
        raise Stop("The transport and the CAPTCHA verifier do not hold the same kill switch.")
    install_redirect_block()
    s.step("C4-4a", "The live transport is built. No network call was made.")

    d.say("GO-2 authorizes:")
    for name in ("authorized_action_id", "authorized_payload_hash", "authorized_config_version",
                 "authorization_expires_at"):
        d.say(f"  {name}: {go2.fields[name]}")
    d.say("First-Post Rider:")
    for name in RIDER_FIELDS:
        d.say(f"  {name}: {go2.rider[name]}")
    d.say("Earlier first-post GO-2 records:")
    for name, resolution in go2.earlier.items() or {"(none)": ""}.items():
        d.say(f"  {name}: {resolution}")
    confirm(d, "Confirm the rider, that each earlier GO-2 is resolved as listed, that the GO-2 signature is "
               "yours, and that no other copy of this repository is in use.", "CONFIRM")
    s.step("C4-5", "The rider and the earlier records are confirmed.")

    payload, head, go2_deadline, attempt_data = _gates_1_to_4(s, key)
    history = inspect_history(d, go2.action_id, attempt_exists=attempt_data is not None)
    if history.status == "void":
        raise Stop(f"Gate 4: GO-2 is VOID: {history.reason}. Nothing restores it.")
    if history.status == "uncertain":
        raise Stop(f"Gate 4: {history.reason}. GO-2 is stopped. Only an authorized rerun can resolve this.")
    opening: dict = {"go2_source": go2.source, "session_id_of_entry": s.session_id}
    if history.status == "none":
        statement = ("I know of no earlier evaluation or unresolved denial for this GO-2, and nothing bound to "
                     "GO-2 has changed")
        confirm(d, statement + ".", "CONFIRM")
        opening["no_earlier_record_confirmation"] = {
            "statement": statement, "typed": "CONFIRM", "at": d.stamp()}
    s.step("GATE-4", "The attempt record and the whole evaluation history permit entry.")
    others = []
    for path in sorted(d.paths.state.glob("*.json")):
        if path in (d.paths.kill, d.paths.payload, d.paths.attempt(go2.action_id)):
            continue
        try:
            others.append(f"{path.stem}: {load_attempt(d, path.stem)[1][0]}")
        except RecordUnreadable:
            others.append(f"{path.stem}: unreadable")
    d.say("Other attempt records on this computer: " + (", ".join(others) or "none"))
    confirm(d, "Gate 5: confirm that you know of no unresolved outcome for this action.", "CONFIRM")
    s.step("GATE-5", "The operator knows of no unresolved outcome.")
    if s.switch.engaged:
        raise Stop("Gate 6: the kill switch is engaged.")
    s.step("C4-6", "Gates 1-5 passed. Gate 6 was performed at C4-2 to C4-4 in this entry.")

    number = history.count + 1
    inputs = evaluation_inputs(d, policy, payload, head, dry=False)
    record = EventRecord(d.paths.evaluation(go2.action_id), {"action_id": go2.action_id}, d.cleaner)
    try:
        outcome = evaluate(d, record, policy, payload, inputs, number=number, key=key,
                           action_id=go2.action_id, dry=False, opening=opening)
    except Violation as exc:
        raise Stop(f"{exc} GO-2 is VOID, not consumed. Nothing restores it.") from exc
    d.say(outcome["decision"]["rendered"])
    s.step("C4-6a", f"Evaluation {number} is clean.")

    trace_id = save_approval(d, d.paths.approvals, APPROVAL_PREFIX, {
        "schema": 1, "kind": "live", "entry_id": s.session_id, "action_id": go2.action_id,
        "evaluation": number, "payload": payload, "payload_hash": inputs["payload_hash"], "inputs": inputs,
        "go2_source": go2.source, "scans": outcome["scans"], "decision": outcome["decision"],
        "longitudinal": outcome["longitudinal"], "saved_at": d.stamp()})
    s.step("C4-6b", "The approval file is saved.")

    d.say(f"\nTitle: {payload['title']}\n\n{payload['content']}\n")
    confirm(d, "This is the exact text. It will be sent once, publicly, as u/continuumagent.",
            f"SEND {inputs['payload_hash'][:8]}")
    s.step("C4-6c", "The operator confirmed the send.")

    envelope = ActionEnvelope.approve(
        action_type=ActionType.POST, payload=payload, approval_trace_id=trace_id,
        governance_config_version=version, action_id=go2.action_id, approved_at=d.clock.now())
    s.step("C4-7", "The envelope is built. Its 300 seconds have started.")
    if (envelope.action_id != go2.fields["authorized_action_id"]
            or envelope.payload_hash != go2.fields["authorized_payload_hash"]):
        raise Stop("The envelope does not match GO-2.")
    s.step("C4-8", "The envelope matches GO-2.")
    versions = {go2.fields["authorized_config_version"], envelope.governance_config_version,
                transport.live_config_version}
    if len(versions) != 1 or not all(versions):
        raise Stop("The three configuration versions are not identical.")
    s.step("C4-8a", "The three configuration versions are identical.")
    check_approval(d, envelope, entry_id=s.session_id, number=number)
    s.step("C4-8b", "The approval file matches the envelope.")

    return _mark_and_send(s, transport, rf, envelope, go2_deadline)


def _mark_and_send(s: Session, transport: MoltbookHTTPTransport, rf: RequestFunction,
                   envelope: ActionEnvelope, go2_deadline: Deadline) -> str:
    d, go2 = s.d, s.go2
    fixed = {
        "action_id": envelope.action_id, "go2_reference": go2.source,
        "authorized_action_id": go2.action_id, "payload_hash": envelope.payload_hash,
        "execution_candidate_commit": go2.fields["execution_candidate_commit"],
        "governance_config_version": envelope.governance_config_version,
        "authorization_expires_at": go2.fields["authorization_expires_at"],
    }
    attempt = EventRecord(d.paths.attempt(go2.action_id), fixed, d.cleaner)

    def binding_problem(data: dict | None) -> bool:
        return (data is None or not go2.same_file(data.get("go2_reference"))
                or any(data.get(k) != v for k, v in fixed.items() if k != "go2_reference"))

    if attempt.load() is not None and binding_problem(attempt.load()):
        raise Stop("The attempt record belongs to a different authorization.")
    marker = {"event_type": "ATTEMPT_IN_PROGRESS", "event_timestamp": d.stamp(),
              "record_created_at": d.stamp(), "transmission_attempt_at": None,
              "approval_trace_id": envelope.approval_trace_id, "go2_source": go2.source,
              "session_id": s.session_id}
    try:
        attempt.append(marker)
    except SaveFailed as exc:
        raise Stop(f"C4-9: the attempt record could not be confirmed ({exc}). Nothing was sent.") from exc

    # From here GO-2 is FROZEN until the record shows otherwise.
    # From here to the recorded outcome, Ctrl+C is the operator's kill, not a way to break off.
    s.gate = gate = AdmissionGate(s.switch)
    with ctrl_c_as_request(s.pressed):
        result: TransportResult | None = None
        error: BaseException | None = None
        try:
            s.step("C4-9", "The attempt is marked. GO-2 is FROZEN.")
            saved = attempt.load()
            if binding_problem(saved) or saved["events"][-1] != marker:
                raise Stop("C4-10: the attempt record does not match what was written.")
            s.step("C4-10", "The attempt record was read back and matches.")
            assert ELIGIBILITY_AGE_LIMIT_MS is not None
            rf.arm(gate, attempt, envelope, go2_deadline, ELIGIBILITY_AGE_LIMIT_MS, s.session_id)
            s.step("C4-10a", "Reading eligibility, then sending (C4-11). Type KILL and press Enter to stop.")
            result, error = send_with_operator(d, transport, envelope, gate, go2.operator, rf.life, s.pressed)
        except BaseException as exc:  # noqa: BLE001 - whatever happened, it is recorded below
            error = exc
        rf.life.settle()                 # a worker that never began is ruled out; one that did is waited for
        message = record_outcome(d, rf, attempt, result, error)
        try:
            s.step("C4-12", "The outcome is recorded.")
            s.step("C4-13", "Route printed below.")
        except SaveFailed as exc:
            d.say(f"WARNING: the session log could not be saved ({exc}).")
        return message


def cmd_rerun(d: Deps, args: argparse.Namespace) -> None:
    """C4 Amendment 2 §4. It never builds a transport and never sends."""
    with open_session(d, args, "rerun") as s:
        payload, head, _, attempt_data = _gates_1_to_4(s)
        go2 = s.go2
        s.step("GATE-4", "Stopped here to look at the evaluation history.")
        history = inspect_history(d, go2.action_id, attempt_exists=attempt_data is not None)
        if history.status == "void":
            raise Stop(f"GO-2 is VOID: {history.reason}. A rerun cannot restore it.")
        if history.status != "uncertain":
            raise Stop("There is no uncertain evaluation to rerun.")

        def void(reason: str) -> None:
            mark_void(d, go2.action_id, reason)
            raise Stop(f"GO-2 is VOID: {reason}. Nothing restores it.")

        if not history.readable:
            void("the earlier history cannot show that no violation was recorded")
        inputs = evaluation_inputs(d, s.policy, payload, head, dry=False)
        for number in history.unresolved:
            if history.inputs.get(number) != inputs:
                void(f"the inputs of evaluation {number} cannot be shown to be identical")
        d.say(f"{history.reason}.")
        answer = d.console.ask("Do you know of any evidence that a violation was found but not saved? "
                               "Type NO or YES:")
        if answer == "YES":
            void("the operator reports evidence of a violation that was not saved")
        if answer != "NO":
            raise Stop("Not answered. GO-2 is stopped, not void.")
        name = require_text(d, "Your name:")
        numbers = ", ".join(map(str, history.unresolved))
        statement = f"I authorize a full rerun of evaluation {numbers}"
        confirm(d, "Written authorization for the rerun.", statement)
        key = load_key(d)
        number = history.count + 1
        record = EventRecord(d.paths.evaluation(go2.action_id), {"action_id": go2.action_id}, d.cleaner)
        opening = {"go2_source": go2.source, "session_id_of_entry": s.session_id, "rerun": {
            "resolves": list(history.unresolved),
            "authorization": {"operator": name, "statement": statement, "at": d.stamp(),
                              "record": f"evaluations/{go2.action_id}.json"},
            "no_unsaved_violation_known": "NO"}}
        try:
            evaluate(d, record, s.policy, payload, inputs, number=number, key=key, action_id=go2.action_id,
                     dry=False, opening=opening)
        except Violation as exc:
            raise Stop(f"{exc} GO-2 is VOID, not consumed. Nothing restores it.") from exc
        s.step("RERUN", f"Evaluation {number} is clean and resolves evaluation {numbers}.")
    d.say("This entry has ended. Nothing was sent and no approval was made. Start again with live.")


def _after_a_send(d: Deps, action_id: str) -> tuple[EventRecord, list[dict], dict]:
    if not re.fullmatch(r"[0-9a-f-]{36}", action_id) or is_dry_run_id(action_id):
        raise Stop("--action-id is not a GO-2 action ID.")
    try:
        attempt, (state, _) = load_attempt(d, action_id)
        evidence = EventRecord(d.paths.evidence(action_id), {"action_id": action_id}, d.cleaner)
        events = evidence.events()
    except RecordUnreadable as exc:
        raise Stop(f"The records cannot be read: {exc}.") from exc
    if state != "consumed" or attempt is None:
        raise Stop("No governed post has been attempted under that action ID.")
    if attempt.get("action_id") != action_id:
        raise Stop("The attempt record names a different action ID.")
    return evidence, events, attempt


def attempted_payload(d: Deps, attempt: dict) -> tuple[dict, str]:
    """The text that was authorized for this attempt, from its approval file. The current payload.json
    is used only if it is the same text by hash."""
    wanted = attempt.get("payload_hash")
    markers = [e for e in attempt["events"] if e.get("event_type") == "ATTEMPT_IN_PROGRESS"]
    trace_id = str(markers[-1].get("approval_trace_id")) if markers else ""
    match = re.fullmatch(re.escape(APPROVAL_PREFIX) + r"([0-9a-f]{64})", trace_id)
    if match:
        try:
            blob = (d.paths.approvals / f"{match[1]}.json").read_bytes()
            content = json.loads(blob)
            if (hashlib.sha256(blob).hexdigest() == match[1] and content["action_id"] == attempt["action_id"]
                    and canonical_payload_hash(content["payload"]) == wanted):
                return content["payload"], f"approvals/{match[1]}.json"
        except (OSError, ValueError, KeyError, TypeError):
            pass
    try:
        payload = load_payload(d)
    except Stop:
        payload = None
    if payload is not None and canonical_payload_hash(payload) == wanted:
        return payload, "payload.json, whose hash matches the attempt record"
    raise Stop("The text authorized for that attempt cannot be established, so a lookup would prove nothing.")


def _reader(d: Deps, rf: RequestFunction) -> MoltbookHTTPTransport:
    key = load_key(d)
    install_redirect_block()
    return MoltbookHTTPTransport(key, request_fn=rf)


def cmd_lookup(d: Deps, args: argparse.Namespace) -> None:
    with exclusive(d.paths.lock):
        evidence, events, attempt = _after_a_send(d, args.action_id)
        payload, payload_source = attempted_payload(d, attempt)
        saved_id = _saved_post_id(events, required=False)
        result = _reader(d, RequestFunction(d, "lookup", evidence)).read_feed()
        body = result.platform_response if isinstance(result.platform_response, dict) else {}
        posts = body.get("posts") if isinstance(body.get("posts"), list) else body.get("data")
        completed = result.outcome is TransportOutcome.SUCCESS and isinstance(posts, list) \
            and body.get("success") is not False
        matches = [p.get("id") for p in posts or [] if isinstance(p, dict) and (
            (saved_id and p.get("id") == saved_id) or p.get("title") == payload["title"])] if completed else []
        finding = {
            "action_id": args.action_id, "payload_hash": attempt["payload_hash"],
            "payload_source": payload_source, "title_searched_for": payload["title"],
            "completed": completed, "searched": "GET /posts, one page, the platform's default order",
            "posts_seen": len(posts) if completed else None, "matched_by": "saved post ID or exact title",
            "matches": matches, "more_pages_exist": body.get("has_more"),
            "could_not_see": "hidden or pending posts, later pages, and anything the platform left out",
        }
        evidence.append({"type": "LOOKUP_FINDING", "at": d.stamp(), **finding})
    d.say(json.dumps(finding, indent=2))
    d.say("Finding nothing is not proof that no post exists. This decides nothing.")


def _saved_post_id(events: list[dict], *, required: bool = True) -> str | None:
    ids = []
    for event in events:
        if event.get("type") == "POST_RESPONSE":
            body = (event.get("response") or {}).get("body")
            post = body.get("post") if isinstance(body, dict) else None
            ids.append(post.get("id") if isinstance(post, dict) else None)
    if len(ids) == 1 and isinstance(ids[0], str) and re.fullmatch(r"[A-Za-z0-9-]+", ids[0]):
        return ids[0]
    if required:
        raise Stop("There is no single, usable post ID in the saved response, so there is nothing to read.")
    return None


def cmd_read_post(d: Deps, args: argparse.Namespace) -> None:
    with exclusive(d.paths.lock):
        evidence, events, _ = _after_a_send(d, args.action_id)
        post_id = _saved_post_id(events)
        saved = next(e for e in events if e.get("type") == "POST_RESPONSE")
        block = saved["response"]["body"]["post"].get("verification")
        expires = block.get("expires_at") if isinstance(block, dict) else None
        rf = RequestFunction(d, "read-post", evidence, post_id=post_id)
        # The transport has no single-post read. It supplies only the authorization header here.
        headers = _reader(d, rf)._auth_headers()
        expiry = _time(expires)
        started = d.clock.now()                   # read before the request, never after
        passed = started >= expiry if expiry else None
        response = rf("GET", f"/posts/{post_id}", None, headers)
        finding = {"action_id": args.action_id, "post_id": post_id, "status_code": response.status_code,
                   "read_started_at": iso(started), "read_finished_at": d.stamp(),
                   "platform_date": response.headers.get("date"), "challenge_expires_at": expires,
                   "challenge_expired_before_the_read_began": passed,
                   "could_not_see": "anything the platform does not report about this post"}
        evidence.append({"type": "READ_POST_FINDING", "at": d.stamp(), **finding})
    d.say(json.dumps({**finding, "body": d.cleaner.clean(response.body)}, indent=2))
    d.say("This decides nothing. It does not reconcile an outcome, change a status, judge whether evidence is "
          "enough, discharge a rider, retire a GO-2 or permit a new attempt.")


COMMANDS: dict[str, Callable[[Deps, argparse.Namespace], None]] = {
    "prepare": cmd_prepare, "dry-run": cmd_dry_run, "init-safety": cmd_init_safety, "open-log": cmd_open_log,
    "live": cmd_live, "rerun": cmd_rerun, "lookup": cmd_lookup, "read-post": cmd_read_post,
    "clear-kill": cmd_clear_kill,
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="The first governed Moltbook post. The default is a Dry Run.")
    sub = parser.add_subparsers(dest="command")
    for name in COMMANDS:
        command = sub.add_parser(name)
        if name in ("open-log", "live", "rerun"):
            command.add_argument("--go2", required=True, help="docs/m7_go2_decision_<date>.md")
        if name in ("lookup", "read-post"):
            command.add_argument("--action-id", required=True)
    return parser


def main(argv: list[str] | None = None, d: Deps | None = None) -> int:
    d = d or Deps()
    args = build_parser().parse_args(argv)
    name = args.command or "dry-run"

    def report(exc: BaseException) -> None:
        d.say("UNEXPECTED ERROR. Nothing more will be done.")
        d.say(json.dumps(summarize_error(exc, d.cleaner, name), indent=2))

    # Python's own error printing is replaced in both places (spec §9).
    old_hooks = sys.excepthook, threading.excepthook
    sys.excepthook = lambda kind, exc, tb: report(exc)
    threading.excepthook = lambda info: report(info.exc_value or info.exc_type())
    try:
        COMMANDS[name](d, args)
        return 0
    except Stop as exc:
        d.say(f"STOP. {exc}")
        return 1
    except BaseException as exc:  # noqa: BLE001 - including Ctrl+C and SystemExit
        report(exc)
        return 2
    finally:
        sys.excepthook, threading.excepthook = old_hooks


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
