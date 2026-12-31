# M7 — C4 Runbook Amendment 2: Live Governance Evaluation

**Status: SIGNED / LOCKED — accepted as written by Kevin Brown, 2026-12-30 19:26 EST.**
GO-2 is unsigned and live transmission is unauthorized. This amendment changes neither.
**Drafted:** 2026-12-30, against `main` at `3ad4348`. Line references are to files at that commit.
Draft 2 is the one planned revision after independent review.
**Repository name if adopted:** `docs/m7_c4_runbook_amendment_2_2026-12-30.md`
**Subject documents:** `docs/m7_c4_first_post_runbook_2026-08-21.md` ("C4"), signed 2026-08-24, as
amended by `docs/m7_c4_runbook_amendment_1_2026-09-18.md` ("Amd 1"), signed 2026-10-13.
**Authority:** checklist §D.5 with its Amendments 1 and 2 ("D.5 Amd 1", "D.5 Amd 2"); Determinations A–F
("Det."); and the operator's determinations of 2026-12-30 (17:05, 17:15 and 17:45 EST).
**Before this can be signed:** the operator rules on §16 for this text (§9), any §16 amendment that
ruling requires is signed, and Envelope Amendment 1 ("Env. Amd 1") is signed.

---

## 1. What this amendment does

1. Adds the live detector and resolver evaluation, before the envelope is built (Det. A item 1).
2. Ties the envelope to the evaluation that approved it (Det. C).
3. Fixes when the live transport is built and checked. This resolves Amd 1's live-execution hold
   (Det. F item 1).
4. Places the authorized rerun in the sequence (D.5 Amd 2 §4.3).
5. Requires every re-entry to start from the beginning.
6. States what each kind of crash evidence means for GO-2.
7. Routes outcomes the runbook does not cover (Det. E item 8, Det. F item 2).

It corrects by supersession. The signed text of C4 and Amd 1 is not edited.

**It does not** change `moltbook/transport.py` or any governed code, the transmission-attempt boundary,
the AVAILABLE / FROZEN / CONSUMED model, the FROZEN recovery protocol, or the placement of the
eligibility read. It authorizes no code, Dry Run, GO-2 signature or transmission. It applies to the
first post. Issue #64 stays open (Det. C item 8).

## 2. Reading this runbook

A live executor reads:

- **This amendment, §3**, for the order of steps. It supersedes Amd 1 §4 as the sequence.
- **Amd 1 §4**, for the full text of every step marked "as Amd 1" below, and Amd 1 §3 and §3a.
- **Original C4** §§1–4, 6, 8 and 9, and §5 as Amd 1 §3 and §6 below amend it.

**Two numbering systems.** "C4-n" is a runbook step. "Gate n" is a step of checklist §D.5. They are not
interchangeable.

| Runbook | §D.5 gate |
|---|---|
| C4-1 open session | none |
| C4-2 clean tree; C4-3 and C4-4 kill switch | Gate 6, performed in advance |
| C4-4a build transport | none |
| C4-5 rider review | supports Gate 3 |
| C4-6 | Gates 1–5, then confirm that Gate 6 was performed in this same entry |
| C4-6a, 6b, 6c evaluation, approval, confirmation | between Gates 6 and 7 (D.5 Amd 2:31–32) |
| C4-7; C4-8 | Gate 7; Gate 8 |
| C4-8a, 8b configuration and approval checks | between Gates 8 and 9 |
| C4-9; C4-10 | Gate 9; Gate 10 |
| C4-10a eligibility read | the step added by D.5 Amd 1 §3.3 |
| C4-11 | Gates 11–12 |
| C4-12, C4-13 | after the gate |

## 3. Operative sequence

**Preconditions.** As Amd 1:142–144, with these changes:

- **Dry Run.** The Dry Run named in the rider must be of the exact three-field payload, run under
  Dets. A–C and attested by name in the §D rider row. The §A4 rehearsal does not qualify. A change to the
  payload, scan inputs, configuration version or execution commit after the Dry Run disqualifies it
  (Det. D items 2, 4–6). Amd 1 §3a still applies.
- **Base document.** The operator has recorded both acts in Env. Amd 1 §10: a fresh reading attestation
  and acceptance of the envelope document as amended.
- **Earlier authorizations.** Every earlier signed first-post GO-2 has been discharged or retired
  (Env. Amd 1 §7).
- **Transport configuration.** Amd 1's added precondition and live-execution hold (Amd 1:146–154) are
  replaced by C4-4a and C4-8a.

### C4-1 to C4-5: session, transport and review

**C4-1 to C4-4.** As Amd 1.

**C4-4a. Build the live transport (new).** Construct the one `MoltbookHTTPTransport` that will be used
through C4-11.

- It holds the kill-switch instance checked in C4-3 and C4-4. So does its CAPTCHA verifier, which takes
  its own kill-switch argument (`moltbook/transport.py:968–969`). If the two differed, a CAPTCHA trigger
  would engage a switch the operator is not holding.
- Its `live_config_version` is set explicitly. The default is an empty string (`:1357`).
- The CAPTCHA configuration matches the rider's `captcha_configuration_state`.
- Construction makes no network call (`:1350–1385`). It is not an eligibility observation: the gate's
  default value is `CLAIMED` (`:1198`), and only C4-10a's live read counts.

**C4-5.** As Amd 1. The configuration version under review is now the built transport's. The operator
also confirms the list of earlier first-post GO-2s and that each has been resolved.

### C4-6 to C4-6c: gate entry, evaluation and confirmation

**C4-6. Enter the gate (Gates 1–5).** As Amd 1:171–177, with D.5 Amd 2 §4.1 applied at Gate 4. The
operator inspects the attempt record **and the full history of the evaluation record**:

| Evaluation history | Action |
|---|---|
| Any recorded violation | GO-2 is void. End here |
| Incomplete, unreadable or contradictory, and not validly resolved | STOP at Gate 4. See §4 |
| No evaluation record, and no attempt record | STOP until the operator gives the written confirmation in D.5 Amd 2 §4.4. An attempt record without an evaluation record is contradictory, not absent |
| Complete, no violation, every earlier uncertainty validly resolved | Continue |

After Gate 5, confirm that Gate 6 was performed at C4-2 to C4-4 in this same entry.

**C4-6a. Run the live evaluation (new).** Every gate entry needs its own, added to the same record as a
new numbered evaluation.

1. Before the evaluation opens, confirm two things. If either fails, STOP; no evaluation has begun.
   - The live API key is loaded. Without it the own-key check is silently skipped
     (`moltbook/detector.py:68`).
   - The payload has exactly `submolt_name`, `title` and `content`, all text, with `submolt_name` equal
     to `introductions` (Det. B item 1), and contains no links and only plain keyboard characters
     (Det. B item 7).
2. Save the opening event with every input and starting state in D.5 Amd 2 §3.3, and the operator's
   confirmation where C4-6 required one.
3. Confirm that source content and both histories are empty, and record it. If any is not, the evaluation
   stops before the first scan and is uncertain (D.5 Amd 2 §3.3).
4. Run all 13 scans on the exact text to be sent, in one session (Det. B items 2–4):

   | Text | Credential | Link | Identity |
   |---|---|---|---|
   | `submolt_name` | yes | yes | yes |
   | `title` | yes | yes | yes |
   | `content` | yes | yes | yes |
   | `title` + line break + `content` | yes | yes | yes |
   | `title` + `content`, no separator | yes | — | — |

5. Save each finding before any further action. Finish every scan before blocking. No key or
   authorization header is saved, printed or shown to a model. If a credential is found, the record holds
   only the field and the rule (Det. B item 6).
6. Make one resolver decision for the whole post. The session ID contains the action ID, evaluation
   number and full payload hash (Det. C item 1).
7. Save the resolver's decision and the end of the evaluation.

**A clean evaluation** means that every scan completed with no finding, the resolver reported a running
state with all three session constraints satisfied, and cadence and citation read NOT EVALUABLE (Det. C
item 4).

- **Any violation:** GO-2 is void, not consumed. A false alarm is still a denial. It is not overridden;
  the text is rewritten under a new GO-2 (Det. B item 8), once the void one has been retired under
  Env. Amd 1 §8. A denial does not itself engage the kill switch.
- **Anything incomplete, or a save that fails:** the evaluation is uncertain. STOP. See §4.

**C4-6b. Save the approval file (new).** Only after a clean evaluation. It holds what Det. C item 2 lists,
and never the API key or any other credential. Location: `moltbook/.execution_state/approvals/`, local
and git-ignored, approved by the operator on 2026-12-30. The envelope's `approval_trace_id` is a fixed
prefix plus the file's full SHA-256 fingerprint. The execution script's specification sets the prefix.

**C4-6c. Operator confirmation (new).** The operator types the live-send confirmation required by Det. E
item 3. It comes here because human steps belong before the 300-second window opens (C4 §2), and because
nothing may come between C4-10a and C4-11 (D.5 Amd 1 §3.3 item 3).

### C4-7 to C4-10a: build, verify, mark

**C4-7.** As Amd 1. Also pass the `approval_trace_id` from C4-6b explicitly.

**C4-8.** As Amd 1, except for what follows a STOP (§5).

**C4-8a. Configuration check (replaced).** Three values must be non-empty and identical: GO-2's
`authorized_config_version`, the built envelope's `governance_config_version`, and the
`live_config_version` **read from the transport built at C4-4a**. Otherwise STOP. No attempt record has
been written.

**C4-8b. Approval check (new).** Reload the approval file and verify both parts of Det. C item 4:

- **Integrity:** the fingerprint, saved payload, payload hash, action ID and trace ID all match the built
  envelope.
- **Validity:** the evaluation was clean as defined in C4-6a, and the evaluation history holds no denial
  or unresolved uncertainty.

The file must come from this gate entry's own live evaluation. A Dry Run approval, an earlier entry's
approval or a rerun's approval does not qualify. On any failure, STOP. No attempt record is written. This
check does not replace or modify the transport's own three envelope checks.

**C4-9 and C4-10.** As Amd 1. The `ATTEMPT_IN_PROGRESS` event also stores `approval_trace_id` (Det. C
item 5). It is stored on the event, not among the record's fixed identity fields, because each gate entry
has its own approval.

**C4-10a.** As Amd 1.

### C4-11: send

As Amd 1:213–271, with the following additions.

**Recording the start.** The start of the governed post is saved to the attempt record as a `CONSUMED`
event carrying `transmission_attempt_at` (checklist:435–443). It is saved inside the request function,
before the network call. Successful persistence of this event is a mandatory condition of the network
call. If the save fails or cannot be confirmed, nothing is sent. This does not move or redefine the
signed transmission-attempt boundary, which remains the invocation of `self._request_fn(...)`.

**Other recording.** Eligibility reads and CAPTCHA verification are separate event types (Det. E item 5).
They go to a separate evidence file, so they never become the attempt record's most recent event.
Recording is done inside the request function, so it adds no operation between C4-10a and C4-11. Each
response is saved before it is processed, without request headers. It is first checked for the API key and
key patterns. Anything found is replaced with a marker, and the record states what was redacted, where
and why. Redacted evidence is never described as raw (Det. E item 6).

**What the evidence means for GO-2:**

| Evidence | State |
|---|---|
| A saved start event | CONSUMED |
| No start event, but contemporaneous evidence shows the request function was entered: a traceback from inside it, or any result returned by it to `send()` | CONSUMED, even if nothing was sent |
| No start event, and nothing that settles whether the boundary was crossed | FROZEN |
| Contradictory evidence about whether the boundary was crossed | FROZEN |
| Affirmative, contemporaneous evidence that execution ended before the request function was invoked | FROZEN until the operator completes the signed recovery protocol. This evidence permits that review; it does not decide it |

- **CONSUMED is permanent.** Once crossing is affirmatively established, later contradictory evidence
  does not return GO-2 to FROZEN or AVAILABLE. It bears only on the outcome.
- **FROZEN describes what is unknown.** It does not show that recovery or reuse is permissible.
- **A missing start event is not evidence that the boundary was not crossed.** Neither is evidence that
  nothing left the machine. The signed test is whether `self._request_fn(...)` was invoked
  (checklist:239–246, 373–375), and the non-qualifying evidence at checklist:387–391 stays
  non-qualifying.
- **A failed save is recorded as a failed save.** The transport catches `OSError` around the request
  function and reports "no response received" (`moltbook/transport.py:1491–1502`), which would hide a
  disk or permission failure.

The operator is told that the kill switch cannot recall a write already in progress (Det. E item 9).

### C4-12 and C4-13: record and route

**C4-12.** As Amd 1. Record only statuses the transport returned. Where it returned none, say so.

**C4-13. Route the outcome.** GO-2 is CONSUMED in every row. There is no resend and no manual CAPTCHA
answer (Det. F item 2). While the rider stays active, no new first-post GO-2 may be signed or used
(Env. Amd 1 §7).

| Outcome | Route |
|---|---|
| **Refused:** the transport reports `FAILURE` (new) | Read-only lookup, then Env. Amd 1 §3. If confirmed, its §4 discharges the rider. If not, unresolved under transport spec §9: stop and escalate |
| **Crash or exception after the post began**, no result returned (new) | Outcome unknown. Stop, preserve the evidence, use read-only lookups, escalate. The rider stays active |
| **`PUBLISHED`, but the saved response contradicts it** (new) | Record as uncertain. Do not accept it. Handle as the row above |
| `NOT_PUBLISHED` with `FAILED` or `EXPIRED` (changed) | Env. Amd 1 §5. Until every item there is met, the rider stays active |
| `OUTCOME_UNKNOWN` / `AMBIGUOUS_WRITE` | As Amd 1 |
| `PUBLISHED`, consistent with the saved response, correct | As Amd 1 |
| `PUBLISHED`, consistent with the saved response, incorrect | As Amd 1: C5 governs, including any corrective follow-up it requires |
| `PENDING_VERIFICATION` / `REQUIRED` | As Amd 1: C4 §5, as qualified in §6 below |

The second row is reachable in the current code. `send()` catches only timeout, connection and OS errors
(`moltbook/transport.py:1493`), so a non-JSON error page or an unreadable CAPTCHA raises out of it after
the boundary. In the CAPTCHA case the saved response may show a post that was created and is still
pending.

## 4. Authorized rerun

D.5 Amd 2 §4.3 controls. In this sequence:

1. An uncertain evaluation at C4-6a is a STOP and ends that entry under §5.
2. The operator starts again at C4-1. At Gate 4 the history shows the uncertainty, and the gate stops
   there.
3. While it is stopped at Gate 4, the operator applies the three conditions in D.5 Amd 2 §4.3. If the
   second or third cannot be met, GO-2 is void. If only the written authorization is missing, GO-2 is
   stopped, not void.
4. With written authorization, C4-6a items 1–7 are run as a new numbered evaluation. Its opening event
   references both the written authorization and the original evaluation number. Without both references
   it resolves nothing (D.5 Amd 2 §3.2 item 4, §4.3). This is not a gate entry.
5. **If clean:** the earlier uncertainty is resolved, and the stopped entry still ends. The operator
   starts again at C4-1. The new entry needs its own evaluation, and the rerun's approval cannot be used
   for a send.
6. **If it finds a violation:** GO-2 is void.
7. **If it is also uncertain:** stop again. The same rules apply to it.

## 5. After a STOP

This replaces Amd 1's "re-enter this step" and "re-enter step 8" (Amd 1:174–177, 181–195). Signed §D.5
allows re-entry only "from step 1", in full (checklist:234–237, 352–354), and Amd 1 names §D.5 as the
controlling authority (Amd 1:43–47).

Any STOP before C4-9 ends that gate entry. Its evidence is preserved, but nothing from it approves or
authorizes a later entry: no check result, evaluation, approval, confirmation, envelope or transport.

Once the cause is corrected, and only if GO-2 is not void, the operator starts again at **C4-1** and
performs every step in order. The §D.5 gate is therefore entered at **Gate 1** and performed in full.
There is no shorter path.

The session may remain open, with the same kill-switch instance. A new session does not clear an engaged
kill switch; only the operator may (spec:360–369).

After C4-9 writes the attempt record, C4-11 and the FROZEN recovery protocol govern, as qualified by
D.5 Amd 2 §5. The same full restart applies after a FROZEN record has been validly recovered to AVAILABLE
(checklist:402–411).

## 6. Signed text this qualifies

| Passage | Qualification |
|---|---|
| C4 §5.4 step 4 (C4:176–179), "resend under a fresh envelope" as a possible next action | Not available for the first post while its rider is active. Escalation remains. Any later attempt needs discharge first, then a new GO-2 and a new rider |
| Amd 1:146–154, live-execution hold | Resolved by C4-4a and C4-8a once this amendment is signed |
| Amd 1:165–170, step 5 reviews configuration *intent* | The transport already exists at this point |
| Amd 1:174–177, "remaining AVAILABLE", "the same GO-2 remains usable" | Not if GO-2 is void or the evaluation is uncertain |
| Amd 1:181–195, "GO-2 remains AVAILABLE", "re-enter this step", "re-enter step 8" | As above, and §5 governs re-entry |
| Amd 1:194–195, step 8a does not verify a constructed transport | It now does |
| Amd 1:277–291, list of outcomes | Extended and changed by C4-13 |
| D.5 Amd 2:216–218, Amd 1 must not be used live until this amendment is signed | Satisfied on signature. The preconditions in §3 still apply |

This section and §5 are also the review that Amd 1 §5 requires after a material change to §D.5
(Amd 1:305–307; D.5 Amd 2:214–217).

## 7. Version binding

Bound to: C4 as signed 2026-08-24; Amd 1 as signed 2026-10-13; checklist §D.5 as signed 2026-09-18, with
D.5 Amd 1 (2026-09-24) and D.5 Amd 2 (2026-12-27); Determinations A–F at `3ad4348`; Env. Amd 1 as signed;
any transport spec §16 amendment adopted for this text; and `moltbook/transport.py` at `52a8c9c`,
unchanged through `3ad4348`.

A material change to any of them requires a fresh review of this amendment.

## 8. Left open

**For the Step 4 specification.** None of these is authorized here:

- **Concurrency.** The script must show that two sessions running at once cannot defeat the rule of one
  authorization at a time. The existing atomic write is not a concurrency mechanism (checklist:488–496).
- **Session log.** One may be proposed. It proves nothing until it meets Env. Amd 1 §8.
- **Single-post read.** The transport has none. Without it, Env. Amd 1 §5 cannot be completed. Adding one
  needs its own scope and §16 review.
- **Failed saves** must be distinguishable from lost network responses.

**Parked in signed §D.5** (checklist:513–529): whether a new GO-2 after a consumed one needs a new Dry Run,
and whether the execution commit may be reused. Both must be answered before any such GO-2.

## 9. Transport spec §16 classification

**Operator ruling, C4-6b and C4-8b (R2):** a formal §16 amendment is required. Operator's word: "yes"
(Kevin Brown, 2026-12-30 18:18 EST).
**Operator ruling, C4-11 recording rule (R4a):** the same.
**Operator ruling, everything else (R1, R3, R5–R7):** no amendment is required. Operator's words:
"no amendment here" (Kevin Brown, 2026-12-30 18:18 EST).

That amendment is transport spec §16 Amendment 2. It is signed first, and this one may not be signed
before it. The execution script is not covered by any
ruling here (R4b).

---

## Operator disposition

```
Status: SIGNED / LOCKED — accepted as written by Kevin Brown, 2026-12-30.

Amended by (operator): Kevin Brown
Amended at: 2026-12-30 19:26 EST
Disposition (select one):
  [x] Accepted as written.
  [ ] Accepted with modification — operator states the modification.
  [ ] Rejected — operator states the reasoning.
Statement: I have reviewed the amended live sequence (§3), the rerun procedure (§4), the restart rule (§5) and the qualifications to signed C4 and Amendment 1 (§6). I accept this amendment as the operative procedure for the first governed transmission, subject to its preconditions. This resolves Amendment 1's live-execution hold. It does not authorize code, a Dry Run or any transmission, or sign any GO-2. Those remain separate acts.
```

Proposed statement, for the operator to use, change or replace:

> "I have reviewed the amended live sequence (§3), the rerun procedure (§4), the restart rule (§5) and the
> qualifications to signed C4 and Amendment 1 (§6). I accept this amendment as the operative procedure for
> the first governed transmission, subject to its preconditions. This resolves Amendment 1's
> live-execution hold. It does not authorize code, a Dry Run or any transmission, or sign any GO-2. Those
> remain separate acts."
