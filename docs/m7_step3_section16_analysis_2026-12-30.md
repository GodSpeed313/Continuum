# Step 3 — Transport Spec §16 Analysis, Change by Change

**Version 4** (2026-12-30, after independent review). It covers draft 2 of both amendments and ends with a
table showing what was done with each review finding.

**Status: analysis for the operator. Not a ruling, and not a signed artifact.** The final
classification belongs to Kevin Brown, against the final amendment text, before each signature
(Determination F item 6).
**Drafted:** 2026-12-30, against `main` at `3ad4348`. Updated the same day after the operator's
determinations of 17:05, 17:15 and 17:45 EST: R2 reworked, R4 split, E3, E4 and E5 added. R2 and R4a are
updated after independent review. Section numbers refer to draft 2. All readings are provisional pending
independent review. "Spec" is
`docs/m7_moltbook_transport_boundary_and_deployment_spec.md`.

## The test

§16 requires a formal amendment for "any modification affecting" eight things: execution authority,
transport responsibilities, retry behavior, reconciliation ownership, approval validation, kill-switch
triggers, Dry Run isolation, or execution boundaries (spec:718–729).

Two signed precedents point in different directions:

- **Amendment needed.** The eligibility-freshness ruling held that a new necessary condition on sending
  affects the execution boundary (`docs/m7_eligibility_freshness_ruling_2026-09-01.md:325–329,
  378–381`). That condition bound the transport itself and added a responsibility to spec §5.
- **Amendment not needed.** The operator's ruling on D.5 Amendment 2 held that a restriction placed on
  GO-2, which the transport neither reads nor enforces, does not (D.5 Amd 2:232–247). That ruling says
  it does not prejudge C4 Amendment 2 (249–250).

So the working question for each change is: **does it change what the transport must do or know, or
only what must happen before and after the transport is used?**

## Summary

| Item | Change | Category at issue | My reading | Confidence |
|---|---|---|---|---|
| R1 | Live evaluation before the envelope (step 6a) | Execution authority | No amendment | High |
| R2 | Approval file and check (steps 6b, 8b) | Approval validation | **Amendment recommended** | Medium-high |
| R3 | Transport built at 4a, checked at 8a | Execution boundaries | No amendment | High |
| R4a | Runbook rule: the start is saved inside the request function, and a failed save stops the send | Transport responsibilities, execution boundaries | **Amendment recommended** | Medium-high |
| R4b | The code that does this | Same | **Not classified.** Needs a ruling in Step 4 | — |
| R5 | New outcome routes (step 13) | Reconciliation ownership, retry | No amendment | Medium-high |
| R6 | Authorized rerun (§4) | Retry, execution authority | No amendment | High |
| R7 | Restart rule (§5) | Execution authority, kill switch | No amendment | High |
| E1 | Discharge after a confirmed rejection | Reconciliation ownership | No amendment | High |
| E2 | The next attempt still needs a rider | Execution authority | No amendment | High |
| E3 | Discharge after a terminal verification failure | Reconciliation ownership, retry | No amendment | Medium-high |
| E4 | No new attempt while an earlier rider is active or unresolved | Execution authority, retry | No amendment | Medium-high |
| E5 | Pre-transmission retirement of a void or expired GO-2 | Execution authority, retry, reconciliation ownership | No amendment | Medium-high |

---

## C4 Amendment 2

### R1. Live evaluation before the envelope

- **For an amendment:** it adds a condition without which no live send may proceed. The eligibility
  ruling treated a new condition of that kind as affecting the boundary.
- **Against:** the condition is already in the spec. The architecture puts detector evaluation and
  arbiter resolution before the approved envelope (spec:69–100), and the transport may carry only
  envelopes the governance pipeline approved (spec:42–43). The transport stays out of policy
  evaluation and rule arbitration (spec:154–162).
- **Reading:** no amendment. The step carries out spec §2–3 and adds no new rule.

### R2. Approval file and approval check

Step 8b makes a send conditional on checking that the approval is genuine and valid. In plain words,
that is approval validation.

- **For an amendment:**
  - §16 names "approval validation" without limiting it to checks the transport makes (spec:724).
  - Step 8b adds grounds for refusing an approved envelope beyond the three in spec §4 (spec:121–135).
  - The check is mandatory, and it is about the approval itself, not only about GO-2.
  - The eligibility ruling required an amendment before even a runbook change
    (`docs/m7_eligibility_freshness_ruling_2026-09-01.md:378–381`).
- **Against:**
  - Spec §4 states when *the transport* shall reject. Step 8b runs before the transport is called and
    leaves `validate_envelope()` unchanged (`moltbook/transport.py:113–144`).
  - `approval_trace_id` is already a required field (spec:115). Step 8b makes it point to something
    real. It adds no field.
  - The ruling on D.5 Amendment 2 turned on whether the transport reads or enforces the rule
    (D.5 Amd 2:238–247). Here it does neither.
- **Weak support, corrected from the first version of this analysis:** C4 §4 and §D.5 gate step 8
  added manual envelope checks with no §16 amendment. Neither document records that §16 was
  considered, so they show past practice, not a ruling.
- **Reading, changed after independent review:** I now recommend a formal amendment. The reviewer is right
  that §16 does not limit "approval validation" to code inside the transport, and the best counter-argument
  rests on a ruling that was expressly limited to D.5 Amendment 2.

### R3. When the transport is built, and what is checked

- **For an amendment:** it decides which object may send, and blocks on that object's configuration.
- **Against:** the transport already rejects a configuration mismatch (spec:127–129). Step 8a finds the
  same mismatch earlier, before GO-2 is frozen. The constructor makes no network call
  (`moltbook/transport.py:1350–1385`). Using one instance throughout supports spec §16 Amendment 1's
  same-instance rule (spec:753–762).
- **Reading:** no amendment.

### R4a. The binding runbook rule on recording

This item classifies what C4 Amendment 2 itself would require once signed. Deferring the code review
does not settle it.

The rule has two parts: the start of the governed post is saved inside the request function, before
the network call; and if that save fails, nothing is sent.

- **For an amendment:**
  - "Network transmission" is a transport responsibility (spec:146), so a mandatory step inside that
    call is arguably a new one.
  - The second part creates a new reason for a send to stop, at the exact call that defines the
    transmission-attempt boundary (checklist:239–246).
  - The eligibility precedent involved a new condition on the transport's write, and needed an
    amendment.
- **Against:**
  - Structured audit logging and reconciliation inputs are already transport responsibilities
    (spec:149–150). A durable start record is both.
  - The boundary is still the invocation of `self._request_fn(...)`. Its position and its effect on
    GO-2 do not change.
  - The request function is an existing injection point (`moltbook/transport.py:1343–1347, 1367`).
- **Reading, changed after independent review:** I now recommend a formal amendment. Recording an event is
  already assigned to the transport. Making a successful save a condition of the network call is not, and
  that is a new necessary condition of the kind the eligibility ruling covered.

### R4b. The implementation

Not classified here. A custom request function replaces the default one, so Step 4 must show that it
sends exactly what was approved, logs no credential, and offers no other endpoint (spec:166–181).
That needs its own operator ruling against the actual code, whatever is decided on R4a.

### R5. New outcome routes

- **For an amendment:** "reconciliation ownership" is on the list. The operator now performs lookups
  after a `FAILURE`, and may treat a reported `PUBLISHED` as uncertain.
- **Against:** the transport's reported outcome is not altered. Unresolved cases still go to spec §9,
  which already freezes and escalates to the operator (spec:314–320). The transport must never infer
  success from uncertainty (spec:181), and the contradiction route follows that. Nothing is retried. No
  kill-switch trigger is added.
- **Reading:** no amendment. The routes add caution and transfer no authority.

### R6. Authorized rerun

- **For an amendment:** "retry behavior" is on the list, and governance denials are never retried
  (spec:248–252).
- **Against:** a rerun repeats an evaluation that did not finish. It repeats neither a send nor a
  denial. A recorded denial, or one that cannot be ruled out, voids GO-2. D.5 Amendment 2 already
  contains the rule, and you ruled that it needs no amendment.
- **Reading:** no amendment. C4 only gives the rule a place in the sequence.

### R7. Restart rule

- **For an amendment:** it governs when a GO-2 may be used again.
- **Against:** the rule is already signed at checklist:234–237 and 352–354. The kill-switch sentence
  restates spec:360–369.
- **Reading:** no amendment. It brings C4 back in line with §D.5.

## Envelope Amendment 1

### E1. Discharge after a confirmed rejection

- **For an amendment:** it defines when a refusal counts as confirmed, which resembles deciding an
  execution outcome. Spec §9 gives that to the reconciliation layer (spec:301–312).
- **Against:** it decides when the *rider* closes. The rider is a governance artifact that does not
  touch the transport (envelope doc:29–32), and the document says it does not change §9 or §10
  (envelope doc:89–90). The transport has already reported `FAILURE`, and the amendment asks for more
  evidence than that. Anything uncertain stays under §9.
- **Reading:** no amendment.

### E2. The next attempt still needs a rider

- **For an amendment:** it affects what a later send requires.
- **Against:** it keeps an existing requirement in force (checklist:205) and adds nothing for the
  transport.
- **Reading:** no amendment.

---

### E3. Discharge after a terminal verification failure

- **For an amendment:** it sets the evidence on which a non-publication is treated as final, which
  resembles deciding an execution outcome. Implementation Note E reserves any new governance use of
  publication status for its own ruling (spec, Note E point 6).
- **Against:** it decides when the rider closes, not what the transport reports. The status values, the
  CAPTCHA classification and the failure counter are unchanged. An ambiguous result stays open under
  C4 §5. There is no resend, no second answer and no kill-switch change. Note E's reservation concerns
  resolver constraints, and this ruling is in any case the operator's own.
- **Reading:** no amendment for this text. Any new single-post read is classified separately.

### E4. No new attempt while an earlier rider is unresolved

- **For an amendment:** it is a new condition on when a send may be authorized, and "execution
  authority" is on the list.
- **Against:** it extends an existing rule. Spec §9 already freezes outbound execution and forbids any
  retry while an outcome is unknown (spec:314–320). The condition is placed on GO-2, which the
  transport neither reads nor enforces, as in the ruling on D.5 Amendment 2 (D.5 Amd 2:238–247).
- **Reading:** no amendment for the restriction. Draft 2 also covers an earlier GO-2 that is still
  AVAILABLE, which does not change the analysis. Any future *exception* to it needs its own operator
  determination and its own §16 classification.

### E5. Pre-transmission retirement

- **For an amendment:**
  - It sets a condition under which a further send may be authorized, which bears on execution
    authority.
  - It could look like a retry after a governance denial, which spec §8 forbids (spec:248–252).
  - Finding that the boundary was never crossed resembles deciding an execution fact, which spec §9
    assigns to reconciliation (spec:301–312).
- **Against:**
  - It restores nothing. The old GO-2 stays unusable and the denial stays on record.
  - The next attempt is a new authorization that must pass every signed requirement. D.5 Amendment 2
    already provides for a new GO-2 after a denial (D.5 Amd 2:129–131), and the operator ruled that it
    needs no amendment.
  - Spec §9 deals with uncertain outcomes. Retirement applies only where evidence shows there was no
    attempt. Anything uncertain still blocks.
  - It adds no GO-2 state, and the transport neither reads nor enforces it.
- **Reading:** no amendment, as long as the text keeps the denial final and never treats missing
  evidence as proof. If it were loosened on either point, this reading would no longer hold.

---

## If you rule that R2 and R4a need an amendment

One narrow transport-spec amendment can cover both. It has **not** been drafted, because it is a new
artifact you have not authorized. It would need to say three things:

1. Approval provenance, integrity and validity are verified before the transport is called. Spec §4's three
   rejection conditions are unchanged.
2. Saving the start event is a mandatory condition of the network call. A failed save prohibits the call.
   The transmission-attempt boundary does not move.
3. It authorizes no code. The implementation (R4b) gets its own ruling in Step 4.

For the other items, I suggest limiting your ruling to the text of these two amendments, as you did for D.5
Amendment 2.

---

## What was done with each review finding

Each finding was checked against `3ad4348` before revision. All seven blocking findings were accepted.

| Finding | Result in draft 2 |
|---|---|
| B1, R2 needs an amendment | Recommendation adopted here. The ruling is the operator's. C4 Amd 2 §9 blocks signature until it is made |
| B2, R4a needs an amendment | Same. The reviewer's wording on persistence is in C4-11 |
| B3, terminal non-publication | Env. Amd 1 §5 now also requires evidence that the result is final, and a post-specific read that itself reports an unpublished state |
| B4, lookup requirement | Env. Amd 1 §3 Part 2 restored to a completed lookup that finds no match |
| B5, overlapping AVAILABLE GO-2s | Env. Amd 1 §7. Stated as a default: every earlier GO-2 blocks unless discharged or retired |
| B6, session log | Env. Amd 1 §8. No evidentiary value until independently established |
| B7-A, "resend" in original C4 | Qualified in C4 Amd 2 §6 |
| B7-B, C5 corrections | Preserved in Env. Amd 1 §7, with no general exception |
| B7-C, base-document attestation | Env. Amd 1 §10, and a precondition in C4 Amd 2 §3 |
| Six non-blocking observations | All included: C4-11, §5, §4, C4-6a, §8, and C4-6a with C4-11 |

**One extension beyond the review.** The reviewer's B5 wording lists the conditions that block. Draft 2 blocks
on anything not discharged or retired, so a GO-2 in an unlisted condition also blocks.
