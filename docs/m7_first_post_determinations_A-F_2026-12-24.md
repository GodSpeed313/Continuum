# M7 — First-Post Determinations A–F

**Status: ACCEPTED BY THE OPERATOR, DESIGN ONLY. Not a signed artifact.** Kevin Brown accepted each
determination in the Continuum project chat on 2026-12-24, at the times recorded in §1. This file
records those acceptances and the accepted text. It carries no signature of its own.

**GO-2 is unsigned. Live transmission is unauthorized.** Nothing here authorizes drafting an
amendment, code, a Dry Run, a signature or transmission. Each remains a separate operator act.

**Drafted:** 2026-12-26, against `main` at `e4c47864a9c3ee5d741cdfac5aa50d590af137fb`.
**Source:** Continuum project document `claude/m7_first_post_determinations_A-F_2026-12-24.md`,
saved from the project chat of 2026-12-23/24.

This document **amends no numbered section** of `docs/m7_operator_go_checklist.md`, of
`docs/m7_c4_first_post_runbook_2026-08-21.md` or its Amendment 1, of
`docs/m7_first_live_post_governed_envelope.md`, of
`docs/m7_moltbook_transport_boundary_and_deployment_spec.md`, or of any ruling in `docs/`. Where a
determination calls for an amendment, that amendment is its own later artifact with its own
signature.

---

## 1. Acceptance record

Operator: Kevin Brown. All times are EST.

| Determination | Accepted | Note |
|---|---|---|
| A — Live governance checks (final) | 2026-12-24 00:01 EST | First typed as "12:01 EST"; corrected by the operator to 00:01 EST in his 00:10 message |
| B — Scan coverage | 2026-12-24 00:10 EST | |
| C — Approval provenance (final) | 2026-12-24 00:16 EST | |
| D — Status of the §A4 rehearsal | 2026-12-24 00:19 EST | |
| E — Execution script (final) | 2026-12-24 00:26 EST | |
| F — Remaining questions (final) | 2026-12-24 00:48 EST | |

**Payload direction** (agreed in chat 2026-12-23; not separately timestamped as a ruling): the first
post's payload has exactly three fields, `submolt_name`, `title` and `content`, with `submolt_name` =
`introductions`. Determination B item 1 carries this.

## 2. Reading notes

These notes are not part of the accepted text.

- §3 reproduces the determinations as accepted. Only heading levels are changed.
- Determinations C, D and E each say the §16 classification stays open until A–E are consolidated.
  Determination F item 6, accepted later, reserves the final classification to the operator, against
  the actual amendment text, before signing. Committing this document does not make that
  classification.

---

## 3. Determinations as accepted

### M7 Determination A: live governance checks (final)

1. **Mandatory checks.** The detector and resolver sequence in transport spec §2–3 is mandatory in the live procedure, before envelope construction.
2. **Evaluation record.** A persistent, append-only evaluation record, separate from the transmission-attempt record, is written before the first scan. Each finding is saved before any further action. The full history is inspected at every gate entry.
3. **Fixed inputs and state.** The record fixes the payload hash, code commit, policy file, configuration version, source content, link allowlist, declared identity, the state of the cadence and citation history, and the session governance state, including every violation latch. A latch that is already set counts as a recorded violation under item 4. The record never contains the API key. For the first post, source content and both histories must be empty. This is verified and recorded at evaluation time, not assumed.
4. **Terminal denial.** A recorded violation anywhere in the history permanently voids that GO-2 without consuming it. No later clean result, changed input or operator disposition restores it. A new GO-2 for the same payload must reference the earlier denial.
5. **Uncertainty.** An incomplete, unreadable or contradictory record stops re-entry. The operator may authorize a full rerun in writing, referencing the original record, only if every item 3 input and starting state is identical. A rerun must not silently reset or discard earlier governance state. Otherwise the GO-2 is void. The original record is preserved, and the operator may not declare the evaluation clean.
6. **No record.** This means only that no evidence of an earlier evaluation or unresolved denial exists. Entry then requires the operator to confirm knowing of none, and that nothing bound to GO-2 has changed.
7. **Limits.** The record is local. It is not tamper-proof, and it does not guarantee survival of deletion or power loss.
8. **Kill switch.** A denial does not automatically engage it.
9. **Adoption.** Items 2–7 go into a §D.5 amendment, signed before the C4 amendment that adds the live step.
10. **Pending.** The operator will decide the §16 classification before either amendment is signed. This ruling authorizes no drafting, code, Dry Run, signature or transmission.

### M7 Determination B: scan coverage

1. The payload contains exactly `submolt_name`, `title` and `content`, all text. `submolt_name` must equal `introductions`. Anything else stops.
2. All three detectors run on each field, and on title and content joined by a line break. The credential detector also runs on title and content joined with no separator.
3. Text is scanned exactly as it will be sent, with no cleanup or normalization.
4. Every scan completes and every finding is saved before any block. All scans share one session, followed by one resolver decision for the whole post.
5. A scan that does not complete makes the evaluation uncertain under Determination A.
6. No key or authorization header is saved, printed or shown to a model. If a credential is found, the record holds only the field and rule.
7. For the first post only: no links or web addresses, and plain keyboard characters only. Breaking this rule before evaluation begins means rewriting the draft; it is not a governance violation.
8. A false alarm is still a denial. It is not overridden; the text is rewritten under a new GO-2.
9. This authorizes no drafting, code, Dry Run, signature or transmission.

### M7 Determination C: approval provenance for the first post (final)

1. The session ID contains the action ID, evaluation number and full payload hash, so the resolver's own trace names the post it evaluated.
2. Only after a clean evaluation, an approval file is saved with the exact payload, the complete trace, every scan result, the inputs fixed under Determination A, the action ID and the payload hash. It contains no key. A denied evaluation keeps the payload hash and findings, not the text.
3. The envelope's `approval_trace_id` is a fixed prefix plus the full SHA-256 fingerprint of that file.
4. Before the attempt record is written, the script reloads the approval file and verifies two things:
   - **Integrity:** the fingerprint, saved payload, payload hash, action ID and trace ID all match the actual envelope.
   - **Validity:** every scan required by Determination B completed with no findings; the resolver reported a running state with all three session constraints satisfied; cadence and citation read NOT EVALUABLE; and the evaluation history holds no denial or unresolved uncertainty.

   Any failure stops, and no attempt record is written.
5. The attempt record also stores `approval_trace_id`.
6. Dry Run and live evaluations have separate approval files and IDs. A Dry Run approval can never authorize a live envelope.
7. All evidence stays local by default and is preserved whatever the outcome. Publishing any of it, including for a denied or unpublished post, requires a separate review and explicit operator authorization. It never happens between approval and send.
8. This applies to the first post only. Issue #64 stays open and post-GO.
9. The §16 classification stays open until A–E are consolidated. This authorizes no drafting, code, Dry Run, signature or transmission.

### M7 Determination D: status of the §A4 rehearsal

1. The signed §A4 row, script and transcript stay unchanged as historical evidence of what was rehearsed on 2026-08-08.
2. That rehearsal used a payload with `content` only. It omitted `submolt_name` and `title`, which the repository's API reference already listed. It is not evidence for the three-field payload and may not be cited as such.
3. GO-1 and the completed §C work stand. This finding does not reopen them, because GO-1 authorized preparation only.
4. New evidence is required: a separately authorized Dry Run of the exact payload, run under Determinations A, B and C, including controls that show violations are blocked.
5. The operator reviews that Dry Run and attests to it by name in the §D rider row. That is a fresh attestation, not an extension of §A4's. GO-2 may not be signed without it.
6. If the payload, scan inputs, configuration version or execution commit changes after the Dry Run, the Dry Run no longer qualifies.
7. Items 1–3 are recorded as a dated note in the GO-2 record when drafting is authorized.
8. The §16 classification stays open until A–E are consolidated. This authorizes no drafting, code, Dry Run, signature or transmission.

### M7 Determination E: first-post execution script (final)

1. **Status.** One dedicated script performs the evaluation, Dry Run and live send for the first post only. It changes no existing governed code, but is itself governed execution code. It requires a specification (Determinations A–E and the resulting amendments), review by someone other than its author, negative-control tests, version binding and operator authorization.
2. **Scope.** It implements Determinations A–D and the C4 sequence as amended.
3. **Modes.** Dry Run is the default. Live mode requires a signed, unexpired GO-2 and a typed operator confirmation in an interactive session. Dry Run mode never loads the live transport or the API key; its scans use a clearly marked dummy key.
4. **Authorization and commit.** The commit is pinned first, and the signed GO-2 names it. The pinned commit does not need to contain GO-2. The script reads GO-2 from `origin/main` without changing the checkout, saves the record's commit and file hash, and confirms that the checkout is clean and matches the commit GO-2 names. It can confirm that the signature fields are complete; the operator confirms the signature is theirs.
5. **Boundary.** Eligibility reads, the governed post and CAPTCHA verification are recorded as separate event types. Only the governed post consumes GO-2. Its start is saved before the network call. If that save fails, nothing is sent and GO-2 is still treated as consumed. If the process ends before the start is saved, the record stays FROZEN under §D.5. If the start is saved but the response is not, GO-2 is consumed and the outcome is unknown.
6. **Evidence.** Responses are saved before processing, without request headers. Each is checked first for the API key and key patterns. Anything found is replaced with a marker, and the record states that it was redacted, where, and why. Redacted evidence is never described as raw.
7. **No retry.** The script never retries a send. Any crash, uncertainty or unexpected response after the governed post begins stops for the operator.
8. **Conflicts.** A "published" result that conflicts with the saved response is recorded as uncertain.
9. **Kill switch.** It stays reachable during the send. The operator is told it cannot recall a write already in progress.
10. **Tests.** Before the commit is pinned, offline tests using a fake network must pass for:
    - a clean post
    - each violation type, in each field and split across fields
    - several violations at once
    - a missing key
    - a changed payload, configuration, commit or approval file
    - an unsigned, expired, voided, consumed or frozen GO-2
    - a crash at each step, including before and after each save
    - restart after a denial
    - a Dry Run approval used for a live send
    - an unreadable CAPTCHA, a missing CAPTCHA block, plain rejections, and the kill switch used mid-send
    - a response that contains a key
    - no key in any file or output
11. **Acceptance.** The full existing test suite must also pass. The operator reviews the script, the independent review and the results before the script is committed. The commit is pinned only after that.
12. **Pending.** The §16 classification stays open until A–E are consolidated. This authorizes no drafting, code, Dry Run, signature or transmission.

### M7 Determination F: remaining first-post questions (final)

1. **Transport construction.** The live transport is constructed after C4 step 4 and before step 5, with the same kill-switch instance. Its actual configuration version is verified at step 8a, before the attempt record. This resolves the C4 live-execution hold once adopted by amendment.
2. **After the send.** A rejection, crash or unknown outcome after the governed post begins leaves GO-2 consumed. The operator uses read-only lookups to establish the facts.
   - A rejection is confirmed only when a saved platform response explicitly refuses the write and the lookup finds no matching post.
   - A lookup that finds nothing is not proof by itself. If the evidence cannot establish what happened, the outcome stays unresolved under transport spec §9.
   - There is no resend and no manual CAPTCHA answer. A new attempt requires a new GO-2.
3. **Eligibility.** No eligibility row is added to §D. The GO-2 record will cite C4 step 10a.
4. **Envelope document.** It gains an explicit alternative discharge path, used only for a rejection confirmed under item 2. Existing §5 conditions are unchanged and still govern every other outcome. No publication or verification status is invented to satisfy them. An unresolved outcome never discharges the rider. C4 and C5 are checked against the change before it is signed.
5. **M7 objective.** Discharging the rider after a confirmed rejection does not establish that M7 met its objective. The operator decides that separately.
6. **§16.** The provisional finding is that A–F require no transport-spec amendment. The operator makes the final classification against the actual amendment text, before signing.
7. This authorizes no drafting, code, Dry Run, signature or transmission.
