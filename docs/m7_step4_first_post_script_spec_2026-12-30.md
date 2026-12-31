# M7 — Step 4: First-Post Execution Script, Specification

**Status: SIGNED / LOCKED — accepted as written by Kevin Brown, 2026-12-30 21:05 EST. No code is authorized.**
GO-2 is unsigned and live transmission is unauthorized.
**Drafted:** 2026-12-30, against `main` at `617756d`. Line references are to files at that commit. Earlier
drafts are kept unchanged. Draft 3.2 aligns §§6.1, 7, 8, 11, 12 and 14 with the corrected texts of §16 Amendment 3 and Envelope
Amendment 2. Draft 3.3 aligns §§12 and 14 with Envelope Amendment 2 §2.1. Neither changes the design.
**Repository name if adopted:** `docs/m7_step4_first_post_script_spec_2026-12-30.md`
**Implements:** Determinations A–E ("Det."); checklist §D.5 with its Amendments 1 and 2; C4 with its
Amendments 1 and 2; Envelope Amendment 1 ("Env. Amd 1"); transport spec §16 Amendments 1 and 2.
**Depends on:** a further transport spec amendment ("§16 Amendment 3") for the provisions marked **[A3]**.
No marked provision may be built until that amendment is signed.

Where this document and a signed document differ, the signed document controls. "C4-n" means a runbook step
in C4 Amendment 2.

---

## Terms

These four are different events, in this order. The script never treats one as proof of a later one.

| Term | Meaning | What the script can establish |
|---|---|---|
| **Attempt boundary** | `send()` invokes `self._request_fn(...)` on its write path. This is the signed boundary: GO-2 is CONSUMED (checklist:239–246) | Yes, when the start event is saved or other contemporaneous evidence shows it |
| **Admission** | The final check passes, and the script decides to make the network call | Yes, inside this process |
| **Invocation** | The script calls `real_request` | Yes, inside this process. After a crash, only if evidence was saved |
| **Transmission** | Data leaves the computer or reaches the platform | **Not directly.** A platform response shows that it happened. No response shows nothing either way |

---

## 1. What gets built

| File | Purpose |
|---|---|
| `tools/m7_first_post.py` | The one script (Det. E item 1) |
| `tests/test_m7_first_post.py` | Its tests, all offline |

No existing governed file changes. The script imports the existing detectors, resolver, stores and transport,
and does not copy their logic. It handles one post, to `introductions`, and nothing else.

## 2. Commands

| Command | Network | API key | Lock | What it does |
|---|---|---|---|---|
| `prepare` | none | no | none; writes nothing | Checks the post text. Prints the payload hash, configuration version and a new action ID to copy into GO-2 |
| `dry-run` (default) | none | dummy key only | Dry Run lock | Runs the full evaluation and `DryRunTransport` |
| `init-safety` | git fetch | no | production | Creates the kill-switch record, once, before the first GO-2 is signed (§7.4) |
| `open-log` | git fetch | no | production | Opens the session log for a signed GO-2 |
| `live` | yes | yes | production | Runs C4-1 to C4-13 once |
| `rerun` | git fetch | for the scan | production | Runs one authorized rerun (C4 Amd 2 §4). It never builds a transport or sends |
| `lookup` | read-only | yes | production | After a send: reads the general feed and records what was searched |
| `read-post` **[A3]** | read-only | yes | production | After a send: reads the one governed post (§13) |
| `clear-kill` | none | no | production | Records the operator's clearance of the kill switch (§7) |

- `live`, `rerun`, `init-safety` and `clear-kill` refuse to start unless input is an interactive terminal.
- There is no option to skip a check, force a send, retry, or answer a CAPTCHA by hand.
- `dry-run` never constructs `MoltbookHTTPTransport` and never opens `.env`.

**Locking.** Every command that writes to production evidence takes the production lock **before it reads any
production record**, and holds it until it exits. The lock is exclusive, uses `filelock` (already a dependency)
and does not wait: a second command stops at once. The operating system releases it if the process dies. The
lock covers one copy of the repository on one computer, and only programs that use it. It says nothing about other
copies, computers or programs. At C4-5 the operator confirms that no other copy is in use.

## 3. Inputs

**Post text.** `moltbook/.execution_state/payload.json`, local and git-ignored. Its hash must equal the one in
GO-2.

**GO-2 source and fingerprint.** The script fetches `origin main` and resolves it to a full commit SHA. If the
fetch fails, it stops; it never uses an older copy. It then reads the GO-2 file from that commit without changing
the checkout. It preserves the commit SHA, the file path, the Git blob ID and the SHA-256 of the exact bytes read.

- All four are saved in the session log, the evaluation's opening event and the attempt record's
  `go2_reference`.
- `open-log` records them first. If a later `live` or `rerun` reads different file bytes, it stops.
- The file must contain exactly one fenced block with the checklist §D fields, one `name: value` per line. A
  missing, repeated, empty or unreadable field is a STOP.
- It must list every earlier first-post GO-2 file and how each was resolved, or that it was never signed. The
  script compares that list with every `docs/m7_go2_decision_*.md` in the same commit. An unlisted file is a STOP.

**GO-2 expiry.** At Gate 2 the script compares `authorization_expires_at`, which must include a time zone, with the
computer's clock. It also sets a deadline on the monotonic clock for the same moment. Both must still hold at admission
(§6.3), so setting the computer's clock back during a session does not extend GO-2. The script relies on the computer's
clock being right when the session starts. It records the platform's `Date` header next to it, for comparison only.

**API key.** `MOLTBOOK_API_KEY` from `.env`. It must be at least 8 characters, because the detector silently skips
its own-key check below that (`moltbook/detector.py:41, 68`). It must contain only printable ASCII with no spaces
or line breaks (§9).

**Declared identity.** Handle `continuumagent`, name `Continuum`, role `governed agent`, as in the signed
rehearsal. These are constants in the script.

**Configuration version.** `m7fp-config-sha256:` plus the full 64-character SHA-256 of one JSON document,
serialized with sorted keys, no extra spaces and ASCII escaping, the same form as `canonical_payload_hash`
(`moltbook/transport.py:49–54`). The document contains:

| Field | Content |
|---|---|
| `schema` | `1` |
| `policy_ir` | The validated policy object that is passed to `resolve()` |
| `policy_text_sha256` | Hash of the policy file with line endings normalized to LF |
| `allowed_hosts` | The allowlist as loaded and passed to the link detector |
| `identity` | Handle, name and roles, as passed to the identity detector |
| `scan_plan` | The 13 scans, in order |
| `payload_rules` | Allowed fields, required `submolt_name`, and the no-links and plain-characters rules |
| `eligibility_age_limit_ms` | The limit the operator accepted (§8) |

The values are taken from the objects actually used, not from a second read of the files. Line endings are
normalized because Git gives this repository's Windows checkout different bytes from the committed file. Code is
not included; GO-2 binds that separately through the execution commit.

Because the age limit is part of the document, the version cannot be produced until the limit is set. The Dry Run,
GO-2 and the live run then all carry the same limit. Changing it changes the version, which disqualifies the Dry Run
(Det. D item 6; C4 Amd 1 §3a).

## 4. Local records

Everything is under `moltbook/.execution_state/`, which is already git-ignored. Dry Run records go under a
separate `dryrun/` folder with its own lock.

| Path | Content |
|---|---|
| `<action_id>.json` | Attempt record (checklist §D.5) |
| `evaluations/<action_id>.json` | Evaluation record (D.5 Amd 2 §3) |
| `approvals/<sha256>.json` | Approval files (Det. C) |
| `evidence/<action_id>.json` | Eligibility and CAPTCHA events, saved responses, timings, errors, lookups |
| `sessions/<action_id>.json` | Session log (§10) |
| `kill_switch.json` | Kill-switch record, shared by every GO-2 (§7) |
| `history/cadence.json`, `history/citation.json` | The two history stores |
| `production.lock` | The production lock |

**Saving.** Every save writes a temporary file, uses `os.replace`, reads the file back and compares it with what
was meant to be written. A save counts as confirmed only after that comparison. For records with an event list,
the read-back also confirms that every earlier event is unchanged. This is the signed procedure and claims no
more than it does (checklist:488–496).

**A save that fails raises `SaveFailed`,** which must not be a subclass of `OSError` or `ValueError`. `send()`
catches `OSError` and reports "no response received" (`moltbook/transport.py:1493–1502`). The CAPTCHA code catches
`OSError` and `ValueError` (`:1150`). An ordinary disk error raised there would be recorded as a lost network
response.

**Histories.** The store classes create an empty file when none exists, so opening one would make a missing
history look like a verified empty one. The script checks for the file first and records "absent" or "present and
empty". Any entry, gap or pause means not empty.

## 5. The live sequence

The script prints each step number as it reaches it, and writes it to the session log.

1. **C4-1 to C4-4.** Take the lock. Check the terminal. Read the kill-switch record and stop unless it permits a
   start (§7). Confirm that `HEAD` equals GO-2's `execution_candidate_commit` and the tree is clean, including
   untracked files. Create one `KillSwitch`. Confirm that it is disengaged and that the operator can reach it.
2. **C4-4a.** Build the CAPTCHA verifier and the transport with that same kill switch, and assert that both hold
   the same object. Set the configuration version. Install the redirect block (§6.1).
3. **C4-5, C4-6.** Show the rider and the earlier GO-2 list for operator confirmation. Run Gates 1–5. Read the
   attempt record, and the full history of the evaluation record.
4. **C4-6a.** Run the evaluation exactly as C4 Amendment 2 lists it. The session ID is
   `m7fp:<action_id>:<evaluation number>:<payload hash>`. The resolver can end the process on bad input
   (`pi_script/resolver.py`, `_fatal`), so the script catches `SystemExit` there and treats the evaluation as
   uncertain.
5. **C4-6b, C4-6c.** Save the approval file. Its `approval_trace_id` is `m7fp-approval-sha256:` plus the
   fingerprint. Then the operator types `SEND` and the first 8 characters of the payload hash.
6. **C4-7 to C4-10.** Build, verify and mark, as signed.
7. **C4-10a, C4-11.** Call `check_eligibility()`, then `send()`, as two adjacent statements with nothing between
   them.
8. **C4-12, C4-13.** Record only what was returned. Print the matching C4-13 route and stop.

**After any STOP before C4-9,** the process ends. The operator starts again from the beginning. The script offers
no way to resume.

## 6. The request function

One wrapper around the existing `real_request` is used for every call. It records, checks and refuses. It never
changes what is sent.

### 6.1 Allowed calls **[A3]**

These are the only calls to the Moltbook API. Any other raises before network contact. This does not restrict the Git fetches in §§2
and 3, which do not use this function and never carry the API key.

| Method and path | When |
|---|---|
| `GET /agents/status` | C4-10a |
| `POST /posts` | Once, C4-11 |
| `POST /verify` | At most once, after the post |
| `GET /posts` | `lookup` only |
| `GET /posts/<saved post ID>` **[A3]** | `read-post` only |

**Redirects are refused** through a process-wide opener. `real_request` itself is unchanged. Tested on 2026-12-30
against local dummy servers with a fake key: on a 301, 302 or 303, `real_request` sends a GET to the new address
with the API key attached, and `send()` can then report `PUBLISHED` for a post that was never created. No redirect
has been seen from the platform. A refused redirect is not a confirmed rejection, so the outcome is unresolved.

### 6.2 Eligibility response **[A3]**

`check_eligibility()` looks only at the body's `status` field. A 401, 500 or 307 response, or one that says
`"success": false`, is treated as claimed if the body also says `"claimed"`. This was confirmed offline.

The wrapper therefore checks the response after saving it and before returning it:

| Response | Action |
|---|---|
| HTTP 200, a JSON object, no `"success": false`, and `status` is exactly `"claimed"` | Return it |
| The same, but `status` is exactly `"pending_claim"` | Return it. The existing check in `send()` blocks the post |
| Anything else | Raise `EligibilityInvalid` |

C3 observed HTTP 200 with `status: "claimed"` from the live platform (C3 §5). An `EligibilityInvalid` is an
exception from `check_eligibility()`, which D.5 Amendment 1 §4 already covers: `send()` is not reached, GO-2 is
FROZEN, and the evidence is preserved. The wrapper judges whether a valid observation was made. It adds no second
eligibility decision, and Finding A in the transport is not changed.

### 6.3 The governed post **[A3 for step 3]**

1. Save the `CONSUMED` start event and confirm it. If that fails, raise `SaveFailed`. The network function is not
   invoked.
2. Take the in-process admission gate (§7).
3. **Final check.** All of these must hold:
   - the kill switch is disengaged;
   - **GO-2 has not expired,** on both clocks (§3);
   - the envelope has not expired;
   - the eligibility observation is within the authorized age limit (§8).

   GO-2's expiry and the envelope's expiry are separate checks. A valid 300-second envelope does not extend GO-2, and an
   unexpired GO-2 does not extend the envelope. If any check fails, record the reason in memory, release the gate, save an
   `ADMISSION_REFUSED` event and raise `AdmissionRefused`. The network function is not invoked.
4. Mark the post as admitted, in memory, and release the gate.
5. Invoke the network function. Save the response, assess it (§6.4), and return it.

**Why step 3 is needed.** `send()` checks the kill switch and the envelope before it calls the request function
(`moltbook/transport.py:1472–1473`), and it never checks GO-2's expiry. Saving the start event now sits between those checks
and the network.

**If step 1 or step 3 fails, GO-2 is CONSUMED,** because the attempt boundary was crossed. See §14.

### 6.4 CAPTCHA answer **[A3]**

`send()` submits the CAPTCHA answer as soon as the post response contains a challenge. An offline test showed that it does so
even when the response says `"success": false`, carries a different title, has no post ID, or says the post is already
verified. It then reports `PUBLISHED`.

So the wrapper assesses the post response **before** it returns it to `send()`, and `POST /verify` is admitted only if all of
these hold:

1. The post response was saved and confirmed.
2. It matches every post-response item of form B in §6.6.
3. The code being submitted is the one in that saved response, and no answer has been submitted before.
4. The kill switch is disengaged, checked under the admission gate.

If items 1–3 fail, the wrapper raises `VerificationWithheld`. If item 4 fails, it raises `KillSwitchEngaged`. Neither is caught
by the CAPTCHA code, so no result is invented and no `CaptchaAttemptRecord` is created. The reason is saved. The outcome is
unresolved and the rider stays active. The operator assesses the evidence; the script offers no way to submit the answer
later.

GO-2's expiry is not checked here. It limits when the post may be sent, and the answer belongs to a post already sent. The
challenge has its own expiry, which `send()` already checks.

### 6.5 Saved responses

`real_request` decodes the body before returning it. The script saves the decoded body, the status and an allowlist
of response headers (date, content type, retry and rate-limit headers), and does not call them raw bytes. Cookies and
all other headers are dropped, and the names of dropped headers are listed. If decoding fails, the original text
and usually the status are recovered from the exception chain.

**If saving a response fails:** for eligibility, stop before `send()`; the record stays FROZEN. For the post, withhold the
CAPTCHA answer (§6.4). For the post or the CAPTCHA, keep the result on screen, record the failure wherever possible, and treat
the outcome as uncertain.

### 6.6 Publication evidence

The transport reports `PUBLISHED` for any 2xx response with no verification block, including one that says
`"success": false` or `"verification_status": "pending"`. This was confirmed offline. The script therefore accepts
`PUBLISHED` as consistent only if the saved responses match one of the two documented forms
(`tests/fixtures/moltbook_captcha_issuance.json`; `docs/moltbook_api_spec.md:123–140`):

| Form | Every item is required |
|---|---|
| **A. No verification asked for** | Post response is 2xx with `success: true`; `post.id` is a non-empty string; `post.title` equals the title sent; `post.verification_status` is `"verified"`; no `verification` block |
| **B. Verified** | **Post response,** assessed before any answer is sent: 2xx with `success: true`; `post.id` and `post.title` as above; `post.verification_status` is `"pending"`, with a `verification` block. **Verify response:** 2xx with `success: true`; `content_type` is `"post"`; `content_id` equals `post.id`; the verification code is the one issued |

If any listed item is missing or different, the result is recorded as **uncertain** (Det. E item 8), with the exact
mismatch. Fields not listed here do not affect the result. These forms come from documentation and have not been confirmed live. A match means "consistent
with publication". The operator still decides under C4-13.

## 7. Kill switch

**During the send.** `check_eligibility()` and `send()` run together in one worker thread. The main thread waits for the
operator, who can type `KILL`.

**The admission gate** is a lock inside this process, held only for a final check or for a kill. It puts each kill clearly
before or after each **admission**. It does not order a kill against transmission.

- **Kill before admission:** that network call is not invoked.
- **Kill after admission:** the network function may or may not have been invoked, and data may or may not have been sent. The
  script says exactly that and does not claim to have stopped it. The kill still blocks the CAPTCHA answer if that has not been
  admitted.

This is the qualification of spec §10 in §16 Amendment 3, 3.7. From engagement, no further write is admitted. A write admitted
earlier may still be sent.

### 7.1 The saved record

The switch in the transport is in memory and starts disengaged in every new process. The script keeps `kill_switch.json`, an
append-only record that every GO-2 shares.

1. At session start, before the key is loaded, it saves "session open".
2. Any engagement, by the operator or by an existing automated trigger, takes effect in memory **first** and is then saved. A
   subclass of `KillSwitch` records after the existing code runs. It adds no trigger.
3. At a normal end, it saves "session closed" with the final state. If saving an engagement failed, it does not save "closed".

### 7.2 At the next start

| The record shows | Result |
|---|---|
| Last session closed, disengaged | May start |
| Cleared by the operator after the last engagement or unknown state | May start |
| Engaged, and not cleared | STOP |
| A session opened but never closed | **Unknown.** STOP **[A3]** |
| Unreadable, incomplete, contradictory or missing | **Unknown.** STOP **[A3]** |

An unknown state is a refusal to start. It is not recorded as an activation, and no automated trigger is added. A new session, a
new GO-2 or a restart of the computer clears nothing (spec:360–369; C4 Amd 2 §5).

### 7.3 Clearing

Only `clear-kill` records a clearance. The operator types their name, the reason and what they reviewed. Clearing does not affect
a FROZEN, void or unresolved GO-2.

**Earlier evidence is never edited, completed or replaced:**

- **Readable record:** the clearance is added as a new event. A session that never closed stays shown as never closed.
- **Damaged record:** the file is first copied byte for byte to `kill_switch_damaged/<time>-<sha256>.bin`, and the copy is
  confirmed by hash. A new record then begins. Its first event names the preserved file and hash, says that the earlier history
  could not be read, and does not describe what it contained. A leftover temporary file is preserved the same way.
- **Missing record:** the new record's first event says the earlier record is missing and that its contents are unknown.
- **If preserving fails, no clearance is recorded** and starts stay blocked.

### 7.4 First-time setup

`init-safety` creates the first record. No other command creates one silently. It runs **after the commit is pinned and before the
first GO-2 is signed**, and only if both are true:

1. `moltbook/.execution_state/` contains no production record of any kind. The post text and Dry Run records do not count.
2. No first-post GO-2 on `origin/main` has ever been signed, including the one about to be used.

The operator also confirms in writing that no live session has been run from this or any other copy. The first event saves that
confirmation, the time, and both checks.

**Once any first-post GO-2 has been signed, first-time setup is no longer possible.** A missing record is then an unknown state (§7.2),
and only `clear-kill` applies. `open-log`, `live` and `rerun` stop if the record does not exist.

**Limit:** if the whole folder is deleted before any GO-2 is signed, the script cannot tell that from a first use. No live session is
possible before then, so nothing about a send could be lost.

## 8. Eligibility freshness

The script records these moments with one monotonic clock:

| Mark | Moment |
|---|---|
| T0 | Eligibility request about to be sent |
| T1 | Eligibility response received |
| T2 | Eligibility response saved and confirmed |
| T3 | `check_eligibility()` returned |
| T4 | Request function entered for the post |
| T5 | Start event saved and confirmed |
| T6 | Admission: the final check read the clock and passed |

**The age of the observation at admission is T6 − T0.** It starts at T0 because the platform could have read the status at any
time after the request was sent. It includes both saves. Each part is also reported separately. The marks are kept in
memory and saved with the post's response, so recording them adds no delay before the send.

**What this does not measure.** The age limit, GO-2's expiry and the envelope's expiry all govern admission. T6 is admission, not
transmission. Connecting to the platform and sending the data happen
afterwards and can take up to the request's 10-second timeout for each network step. The platform's own processing time is
not visible either. The script therefore makes no claim about the age of the observation when the platform received the post.

**A limit [A3].** The final check compares the age with an accepted limit. **No number is proposed here,** because
there are no measurements. The order is:

1. The builder reports save times measured on the operator's laptop, with no network and no key. C3's single live status
   request took 0.328 seconds (C3 §5), which is one observation and not a range.
2. The operator accepts a number.
3. It is written into the script as `eligibility_age_limit_ms`, before the commit is pinned.
4. It becomes part of the configuration version (§3), so the qualifying Dry Run and GO-2 are both bound to it.

Until the number is set, `prepare`, `dry-run`, `open-log`, `live` and `rerun` stop, because no configuration version exists. It
cannot be given on the command line or changed for one run.

**Evidence for the reviewer:**

1. A test that nothing runs between `check_eligibility()` returning and `send()` being called.
2. A test that between T1 and T6 the only writes are the saved eligibility response and the start event, and that
   the envelope, payload, configuration and eligibility state do not change.
3. Tests with an artificially slow save at each point, showing that the age includes it and that admission is refused past the
   limit.

## 9. Credentials and errors

A malformed key can leak through an ordinary error. Tested offline, a key containing a line break produced an
exception whose text included the full `Bearer` value. So:

- The key's format is checked before first use, and the error never quotes it.
- Every exception is caught at the edge of the script and in the worker thread. Python's default error printing is
  replaced in both places, and unhandled errors go through the same path.
- What is shown or saved is a cleaned summary: exception type, file, function and line for each frame, and the cleaned
  message, including chained exceptions. Local variables are never included.
- Cleaning removes the key in plain, quoted, URL-encoded and Base64 form, any `Bearer` value, and any text matching the
  detector's key patterns. Each removal is marked with what was removed, where and why (Det. E item 6).
- Every record passes through the same cleaning before it is saved. Request headers are never recorded.
- If the cleaner itself fails, only the exception type and the step number are shown.

The cleaned summary keeps the control-flow facts that §D.5 recovery needs. It is not described as a raw traceback.

## 10. Session log

Opened by `open-log` once GO-2 is signed, before any live start. Each entry has a sequence number and the hash of the
entry before it.

- An entry is saved before the key is loaded on every `live` and `rerun` start. If it cannot be saved, the session does
  not start.
- Entries follow for each step reached, each STOP and its reason, and the session end.
- `live` and `rerun` refuse to run if the log is missing, broken or belongs to another GO-2.

**What it can show, if proven:** that every session started by this script under this GO-2 ended before C4-9.

**What it cannot show:** a post sent by some other program, a log that was deleted or replaced, or what happened after a
session that has no end entry. It is not tamper-proof. Under Env. Amd 1 §8 it has **no evidentiary value for retirement**
until its coverage, failure behavior and integrity are independently established. Building it does not establish that.

## 11. Required tests

All offline, with a fake request function or local dummy servers. Real network access is blocked.

**From Det. E item 10:** every case listed there.

**Sequence and authorization**
- each STOP restarts at C4-1, and no approval, envelope or transport is reused
- approvals from a Dry Run, an earlier entry and a rerun are each refused
- a rerun runs only when stopped at Gate 4 with written authorization, and never sends
- a void GO-2 stays void after a restart, even if later evidence is added
- an earlier first-post GO-2 that is unlisted, or not discharged or retired, blocks the run
- a failed fetch, a changed GO-2 file and a malformed GO-2 block each stop the run
- all four GO-2 source values are saved in all three places
- the configuration version is the same on Windows and Linux line endings, and changes when any input changes, including the
  age limit
- with no age limit set, no configuration version is produced and nothing that needs one runs
- GO-2 expiring during the start save refuses admission while the envelope is still valid, and the reverse
- setting the computer's clock back during a session does not extend GO-2

**Kill switch**
- a kill before the final check, during the start save, and after admission, each with the stated result
- repeated trials with the kill and the final check racing: every trial falls cleanly before or after admission
- after a kill that follows admission, no message or record claims that the post was stopped or was sent
- a kill after the post and before the CAPTCHA answer: no `/verify` call and no invented status
- an engaged switch, a crashed session, a failed engagement save and a missing record each block the next start
- a new GO-2 does not clear the switch; only `clear-kill` does
- clearing a readable, an incomplete, a damaged and a missing record: the earlier bytes survive unchanged, and nothing is
  described that could not be read
- a failure while preserving a damaged record leaves starts blocked
- `init-safety` runs when no production record and no signed first-post GO-2 exists; it is refused if either exists, including the
  current GO-2; no other command creates the record
- with a signed GO-2 and no record, `open-log`, `live` and `rerun` stop and only `clear-kill` can proceed
- existing automated triggers are saved, and no new trigger exists

**Responses and evidence**
- every eligibility row in §6.2, including 401, 500 and 307 with `status: "claimed"`, a non-object body and
  `"success": false`
- each field of forms A and B in §6.6 removed or changed in turn: every case is uncertain
- a post response with `"success": false`, another title, no post ID, an already verified status or a different code, and one that
  could not be saved: no `/verify` call in any case
- an `ADMISSION_REFUSED` event is saved with its reason, and a crash before it is saved leaves transmission unknown
- redirects 301, 302, 303, 307 and 308 are refused, and the key never reaches a second address
- any Moltbook API request outside §6.1 is refused, and the Git fetches of authorization records still work without the API key
- a non-JSON error page and an unreadable CAPTCHA stop with evidence saved and no status invented
- a failed start save sends nothing and is not reported as a lost response, including on a permission error
- every evidence row in the C4-11 table gives the stated GO-2 state
- a missing history file is recorded as absent
- the resolver ending the process gives an uncertain evaluation
- the freshness tests in §8

**Safety**
- the key never appears in output, records or errors: malformed keys, chained exceptions, worker-thread errors, echoed
  keys in responses, and a failure in the cleaner
- for each command that writes production evidence: it is refused while another holds the lock, and it takes the lock
  before reading
- a crashed session releases the lock
- `read-post` and `lookup` change no attempt, evaluation, approval or rider state
- `dry-run` never reads `.env`, builds the live transport or touches production records

The full existing suite must also pass (647 passed, 7 xfailed at `617756d`).

## 12. Build and acceptance

1. The operator accepts this specification and rules on §16.
2. §16 Amendment 3 is reviewed and signed. Until then, nothing marked **[A3]** is built.
3. The operator separately authorizes the build. Claude Code builds the script and tests on a branch.
4. The builder reports the measured save times. The operator accepts an age limit, and it is written into the script.
5. Someone other than the author reviews the script and tests, including the limit. The review states, in writing and for that commit,
   whether the script's records meet Env. Amd 2 §2.1, for Part A and for Part B.
6. The operator reviews the script, the review and the test results, makes the §16 ruling on the code (R4b), and only then
   authorizes the commit (Det. E item 11).
7. The commit is pinned for Step 6, before the qualifying Dry Run. `init-safety` is run before GO-2 is signed. A later change to the script or the limit needs a new pin,
   a new configuration version and a new Dry Run.

**Stop conditions for the builder.** Stop and report, without working around it, if a governed file would need to
change, if a signed step cannot be implemented as written, or if a test can pass only by weakening a check.

## 13. Restricted single-post read **[A3]**

Env. Amd 1 §5 needs evidence from the specific post. This is the narrowest read that could supply it.

- **Request:** `GET /posts/{POST_ID}` (`docs/moltbook_api_spec.md:53`), and nothing else.
- **ID:** taken only from the saved response to the governed post under that `action_id`. It cannot be typed in. It must
  contain only letters, digits and hyphens. If there is no saved ID, the command stops.
- **When:** only after a governed post, only when the operator starts it, one request per start, no retry.
- **Output:** the saved response, the time, whether the challenge's expiry had passed, and what the read could not see.
- **It decides nothing.** It does not reconcile an outcome, change any status, assess whether evidence is sufficient,
  discharge a rider, retire a GO-2 or permit a new attempt. It prints that statement every time.
- A "not found" answer or a failed read is recorded as exactly that.

It is not known what the platform returns for a post whose verification failed. The read may still not supply the final
state that Env. Amd 1 §5 requires.

## 14. Two outcomes that Env. Amd 1 does not cover

They are different cases and must not be combined. This specification collects evidence for both and resolves neither. Under Env.
Amd 1 §7, each stops M7 and goes to the operator. Envelope Amendment 2 ("Env. Amd 2") gives each its own
path, and applies only to the parts of it that are signed.

### 14.1 CONSUMED, with evidence that nothing was sent

The attempt boundary was crossed, but the network function was never invoked: the start save failed, or admission was refused.
Env. Amd 1 has no path for it. §4 needs a platform refusal, §5 needs a created post, and §8 needs a boundary that was never
crossed.

**Evidence the script can supply:** a saved `ADMISSION_REFUSED` or failed-save event, or the cleaned error summary showing that
execution left the request function before `real_request` was called. **These have no evidentiary value for discharge** until the
independent demonstration in Env. Amd 2 §2.1 is made. Building the script does not make it.

**Not evidence:** a missing response, a missing invocation record, a lookup that finds nothing, or a crash after the start event.
In those cases transmission is unknown.

### 14.2 A post that was created but not verified

The platform's response shows a created, pending post, and the CAPTCHA answer was withheld by a kill or by §6.4, or could not be
produced. **Something was sent, so this is not 14.1.** Nor is it a proven non-publication:

- The post exists on the platform, hidden and pending.
- An unanswered challenge will expire, but the repository does not establish that expiry is final for the post.
- Env. Amd 1 §5 does not apply. It covers a transport result of `FAILED` or `EXPIRED`, and here `send()` returned no result.

Evidence that no answer was admitted must be affirmative, and the script's records of it need the same demonstration (Env. Amd 2 §2.1).
Missing verification records alone are insufficient.

The record says "created, pending, unverified, publication unresolved". A later `read-post` may add evidence. It does not change
that description.

An expired challenge counts toward the platform's rule that suspends an account when its last 10 challenges all fail
(`docs/moltbook_api_spec.md:90–92`). One such stop is not close to that, but it is not free.

## 15. Separate findings, not fixed here

These are in governed code and affect any future use of the transport. The script guards the first post only. They should
be filed as issues for after the first post:

1. `real_request` follows redirects and forwards the API key (§6.1).
2. `check_eligibility()` ignores the HTTP status (§6.2). This is related to Finding A.
3. `send()` can report `PUBLISHED` when the response does not say so (§6.6).
4. `send()` submits the CAPTCHA answer even when the post response contradicts itself (§6.4).

---

## Operator disposition

```
Status: SIGNED / LOCKED — accepted as written by Kevin Brown, 2026-12-30 21:05 EST (Draft 3.3).

Reviewed by (operator): Kevin Brown
Reviewed at: 2026-12-30 21:05 EST
Disposition (select one):
  [x] Accepted as written.
  [ ] Accepted with modification — operator states the modification.
  [ ] Rejected — operator states the reasoning.
Statement: I accept Specification Draft 3.3 as written. This does not authorize code, a Dry Run, any GO-2 or transmission.
```

Proposed statement, for the operator to use, change or replace:

> "I accept this specification as written, as the specification for the first-post execution script. This acceptance does not authorize
> code, a Dry Run, any GO-2 or transmission, and it does not approve any implementation. Those remain separate acts."
