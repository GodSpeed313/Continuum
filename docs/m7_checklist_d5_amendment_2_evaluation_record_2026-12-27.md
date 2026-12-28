# Checklist §D.5 — Amendment 2: Governance-Evaluation Record and Terminal Denial

**Status: SIGNED / LOCKED — accepted as written by Kevin Brown, 2026-12-27 21:42 EST.**
GO-2 is unsigned and live transmission is unauthorized. This amendment changes neither.
**Drafted:** 2026-12-27, against `main` at `2fd9bc3`. Revised the same day after independent review and
operator rulings (§8).
**Subject document:** `docs/m7_operator_go_checklist.md` §D.5 ("checklist" below), SIGNED / LOCKED
2026-09-18 22:38 EDT, as amended by D.5 Amendment 1
(`docs/m7_checklist_d5_amendment_1_eligibility_freshness_2026-09-24.md`), SIGNED / LOCKED
2026-09-24 21:44 EDT.
**Source:** Determination A items 2–7, as item 9 of that determination directs
(`docs/m7_first_post_determinations_A-F_2026-12-24.md` §3), accepted by the operator
2026-12-24 00:01 EST.

---

## 1. What this amendment does

§D.5 decides whether a GO-2 may still be used by looking at one thing: whether a transmission may
already have been attempted. It has no record of whether the post passed its governance checks. As
signed, a post that failed those checks before the marker write would leave GO-2 AVAILABLE and free
to re-enter the gate (checklist:344–354).

This amendment closes that gap. It adds a second record, the **evaluation record**, and states what
happens to GO-2 when that record shows a violation, is uncertain, or does not exist. It applies to
every GO-2, as §D.5 does, except where §3.3 says "first post."

It corrects §D.5 by supersession. The signed text of §D.5 and of Amendment 1 is not edited.

**It does not:**
- add the live detector and resolver step. That is Determination A item 1, and it belongs to C4
  Amendment 2, which is signed after this one;
- change the transmission-attempt boundary, the meaning of AVAILABLE, FROZEN or CONSUMED, the
  FROZEN → AVAILABLE recovery protocol, or Amendment 1's eligibility-freshness requirements;
- govern Dry Run evaluations, which Determinations C and D cover;
- authorize code, a Dry Run, a GO-2 signature or transmission.

## 2. Terms

- **Evaluation:** one run of the detector and resolver sequence (transport spec §2–3) for the exact
  payload a GO-2 authorizes.
- **Violation:** a detector finding or resolver result that a governance constraint is violated, or
  a violation latch that is already set when the evaluation begins. A cadence or citation result of
  NOT EVALUABLE is not a violation. For the first post it is the expected result (Determination C
  item 4).
- **Void:** the GO-2 is permanently unusable, although no transmission was attempted under it. Void
  is not a fourth state of the §D.5 model. That model describes the transmission attempt; void
  describes the authorization itself, as expiry does. `consumed_at` stays blank (checklist:190–191).
- **Two different absences.** In signed §D.5 and Amendment 1, "no prior record" and "no marker"
  refer to the **transmission-attempt record**. In this amendment, "no evaluation record" refers to
  the **evaluation record**. Either can exist without the other, and the absence of one says nothing
  about the other.

## 3. The evaluation record

### 3.1 Separate and append-only

The evaluation record is separate from the transmission-attempt record. Neither substitutes for the
other. There is one evaluation record per `authorized_action_id`, holding an append-only list of
events. Each evaluation in it is numbered. No event is changed or deleted once written.

**Location:** `moltbook/.execution_state/evaluations/`. The attempt record's own location and its
one-file-per-`action_id` rule (checklist:447–449) are unchanged. The existing `.gitignore` entry for
`moltbook/.execution_state/` already covers the subdirectory.

**Writing:** the atomic-write procedure at checklist:488–496 applies, with the same stated limits.

### 3.2 Order of writing

1. The evaluation's opening event, containing everything in §3.3, is saved before the first scan.
2. Each finding is saved before any further action is taken.
3. The completion of each scan, the resolver's decision, and the end of the evaluation are saved, so
   that a later reader can tell a finished evaluation from an interrupted one.
4. For a rerun under §4.3, the opening event also references the operator's written authorization and
   the number of the original evaluation the rerun is meant to resolve.

If any of these saves fails or cannot be confirmed, the evaluation stops and is uncertain (§4.3).

### 3.3 Fixed inputs and starting state

The opening event fixes:

- the payload hash;
- the code commit;
- the policy file;
- the configuration version;
- the source content;
- the link allowlist;
- the declared identity;
- the state of the cadence history and of the citation history; and
- the session governance state, including every violation latch.

Each is recorded by value or by SHA-256 hash, precisely enough to show later whether it is
identical. **The record never contains the API key**, in any event.

**A latch that is already set is a recorded violation.** §4.2 applies.

**For the first post,** the source content and both histories must be empty. This is verified and
recorded when the evaluation begins, not assumed. If any is not empty, the evaluation stops before
the first scan and is uncertain (§4.3).

## 4. Effect on GO-2

### 4.1 Inspection at every gate entry

Gate step 4 (checklist:314–316) is extended. At every gate entry, the operator also inspects the
**full history** of the evaluation record for this `authorized_action_id`, not only its latest
event. The first of these that applies controls:

| The history shows | Result |
|---|---|
| A recorded violation, anywhere | GO-2 is void (§4.2) |
| Anything incomplete, unreadable or contradictory, unless a completed rerun that met every condition in §4.3 has resolved it | STOP, or void where §4.3 says so |
| No evaluation record | STOP until the operator gives the confirmation in §4.4 |
| At least one completed evaluation, no recorded violation, and every earlier uncertainty validly resolved under §4.3 | Step 4 may continue, subject to the attempt-record rule |

An attempt record with no matching evaluation record is contradictory. It is not treated as "no
evaluation record."

A clean evaluation gives no standing permission. Every gate entry runs in full from step 1
(checklist:234–237), so a later entry needs its own evaluation, added to the same record.

### 4.2 A denial is final

A recorded violation anywhere in the history permanently voids that GO-2 without consuming it. **No
later clean result, changed input or operator disposition restores it.** This holds even if the
same evaluation is also incomplete.

Any later attempt requires a new GO-2. A new GO-2 for the same payload must reference every earlier
recorded denial and every earlier unresolved evaluation, meaning an uncertain evaluation that was
never validly resolved under §4.3. The reference does not itself confer authorization.

A denial does not by itself engage the kill switch. The operator may still engage it manually.

### 4.3 Uncertainty stops re-entry

An incomplete, unreadable or contradictory record stops re-entry. The operator may not declare the
evaluation clean.

The only way forward under the same GO-2 is a **full rerun**, and only if all of these are true:

1. **Authorization.** The operator authorizes it in writing, and that authorization references the
   original record and evaluation number.
2. **Identical inputs.** Every input and starting state in §3.3 is identical to the original. If the
   original record cannot show that, this condition is not met.
3. **No denial left unaccounted for.** The earlier history is readable enough to establish that it
   contains no recorded violation, and the operator knows of no evidence that a violation was found
   but not saved.

**What follows when a condition is not met:**

- **Condition 1, authorization not yet given:** if the rerun is otherwise eligible, GO-2 is stopped,
  not void. Waiting for the operator's decision does not void it.
- **Condition 2 cannot be met:** GO-2 is void. Determination A item 5 says so directly.
- **Condition 3 cannot be met:** if the available evidence cannot rule out an earlier terminal
  denial, GO-2 is permanently void. Later evidence does not revive it.
- **A recorded violation is found:** GO-2 is void under §4.2.

Condition 3, and the result when it cannot be met, are not in Determination A item 5. They rest on
the operator's ruling of 2026-12-27 (§8), which protects item 4.

An authorized rerun is run while the gate is stopped at step 4. It is not itself a gate entry. Any
later entry still starts at step 1 and needs its own evaluation (§4.1).

A rerun that meets all three conditions resolves only the fact that the original evaluation did not
finish cleanly. **It does not erase, supersede or outweigh a recorded denial**, whenever that denial
comes to light. It must not silently reset or discard earlier governance state.

The original record is preserved in every case. The rerun is added as a new numbered evaluation. If
its opening event lacks either reference required by §3.2 item 4, it resolves nothing.

This is not the FROZEN → AVAILABLE recovery protocol. That protocol resolves whether a transmission
was attempted and cannot resolve an uncertain evaluation. The reverse is also true: a rerun cannot
resolve a FROZEN attempt record.

### 4.4 "No evaluation record" is limited evidence

No evaluation record means only that no evidence of an earlier evaluation or unresolved denial
exists. It does not prove that none occurred. Before the gate continues, the operator confirms in
writing that:

1. they know of no earlier evaluation or unresolved denial for this GO-2; and
2. nothing bound to GO-2 has changed.

The opening event of the evaluation that follows records this confirmation.

### 4.5 Limits

The evaluation record is local. It is not tamper-proof, and it does not guarantee survival of
deletion or power loss. It must not be described as stronger than that.

## 5. Signed text this qualifies

Each passage stands as signed, with this qualification only. "Amd 1" is D.5 Amendment 1.

| Passage | Qualification |
|---|---|
| Definition of AVAILABLE: "presently eligible to enter or re-enter the gate" (checklist:263–269) | A void GO-2 is not eligible. An uncertain one is not eligible until §4.3 is met. |
| "no prior record … → potentially AVAILABLE"; a valid recovery disposition → "potentially AVAILABLE" (checklist:286–290) | These describe the attempt record. "Potentially" now also requires that §4.1 permits entry. |
| "If steps 1–6 fail … GO-2 remains AVAILABLE"; "If step 7 or 8 fails … GO-2 remains AVAILABLE" (checklist:344–346) | Not if GO-2 is void. If the evaluation is uncertain, §4.3 must be met before re-entry. |
| "nothing has been constructed or written yet" (checklist:344–345) | True of the envelope and the attempt record. An evaluation record may already exist. |
| "Failure before marker creation … the operator may re-enter the complete gate from step 1" (checklist:352–354) | Same qualification as steps 1–8 above. Correcting the "blocking condition" never cures a recorded violation. |
| Recovery "restores only eligibility to re-enter the gate at step 1 … as if this were a first attempt" (checklist:402–405) | Recovery does not restore a void GO-2, resolve an uncertain evaluation, or set aside the evaluation history. |
| Gate evaluation reads the record's "most recent event" (checklist:427–429, 484–486) | True of the attempt record only. The evaluation record's full history is inspected (§4.1). |
| Amd 1 §3.1: failure in steps 1–8, "GO-2 remains AVAILABLE" (Amd 1:152–154) | Same qualification as checklist:352–354. |
| Amd 1 §3.3: failure before step 9, "GO-2 remains AVAILABLE" (Amd 1:204–205) | Same qualification as checklist:352–354. |
| Amd 1 §3.3: recovery to AVAILABLE through the FROZEN protocol (Amd 1:206–211) | Same qualification as checklist:402–405. |

Nothing here changes Amendment 1's eligibility read, its placement, its evidence-capture direction or
its failure semantics.

## 6. Relationship to other documents

- **C4 Amendment 1.** Its §5 requires a fresh review if §D.5's model materially changes, and its
  steps 6–8a repeat the "remains AVAILABLE" and "nothing yet written" language qualified in §5
  above. C4 Amendment 2 is where that review and the live step are to be done. Until C4 Amendment 2
  is signed, C4 Amendment 1 must not be used for live execution. Its own live-execution hold also
  still stands.
- **Transport spec §8.** "Governance decisions are terminal" (spec:252). §4.2 applies that existing
  rule to GO-2.
- **Kill-switch triggers.** The active automated triggers are unresolved ambiguous writes and
  reconciliation contradictions (spec:336–346), plus `captcha_suspension_risk`, added by
  Implementation Note B (spec:928–937). A governance denial is none of these, and §4.2 adds no
  trigger. "Repeated integrity failures" stays dormant (spec:606–625).
- **Line references** are to the files at `2fd9bc3`.

## 7. Transport spec §16 classification

Determination F item 6 records a provisional finding that A–F need no transport-spec amendment, and
reserves the final decision to the operator against this text, before signing.

**Operator ruling, 2026-12-27 (§8): no formal transport-spec §16 amendment is required for this
amendment.** It operationalizes existing terminal-denial governance without changing the transport's
responsibilities or its execution boundary.

**What was weighed.** §16 covers "any modification affecting" its listed categories (spec:718–727),
and a rule that only restricts can still affect execution authority. This amendment does restrict
when a live send may be authorized.

- **For no amendment:** no transport code, responsibility, envelope check, kill-switch trigger,
  reconciliation rule or Dry Run isolation changes. The transport neither reads the evaluation record
  nor enforces void status. Spec §8 already makes governance denials terminal and never retried
  (spec:248–252).
- **For an amendment:** the signed eligibility-freshness ruling treated a new necessary condition on
  sending as affecting the execution boundary
  (`docs/m7_eligibility_freshness_ruling_2026-09-01.md:325–329, 379`). That condition was placed on
  the transport itself. This one is placed on GO-2, which checklist §D governs.

The ruling covers this amendment only. It does not prejudge C4 Amendment 2, any later amendment or
the implementation.

## 8. Operator rulings incorporated

Given by Kevin Brown in the Continuum project chat, in a message sent 2026-12-27 20:03 EST. This
section records them. It is not a signature, and they take effect only if this amendment is signed.

1. **Possible hidden denial.** If the available evidence cannot rule out an earlier terminal denial,
   GO-2 is permanently void, and later evidence does not revive it. Pending written authorization for
   an otherwise eligible rerun is distinct from evidentiary ineligibility (§4.3).
2. **New GO-2.** A new GO-2 for the same payload must reference any earlier unresolved evaluation as
   well as any recorded denial. The reference does not itself confer authorization (§4.2).
3. **Design choices kept.** The amendment governs every GO-2 (§1). For the first post, nonempty
   source content, cadence history or citation history is uncertainty (§3.3). Evaluation records
   reside in `moltbook/.execution_state/evaluations/` (§3.1).
4. **§16.** No formal transport-spec amendment is required for this amendment specifically (§7).

---

## Operator disposition

```
Status: SIGNED / LOCKED — accepted as written by Kevin Brown, 2026-12-27 21:42 EST.

Amended by (operator): Kevin Brown
Amended at: 2026-12-27 21:42
Disposition (select one): 
  [x] Accepted as written.
  [ ] Accepted with modification — operator states the modification.
  [ ] Rejected — operator states the reasoning.
Statement:I have reviewed the evaluation record (§3), its effect on GO-2, including terminal denial and the limits on a rerun (§4), the qualifications to signed §D.5 and Amendment 1 (§5), and the record of my rulings, including the §16 classification (§7, §8). I accept this amendment as standing governance. This acceptance does not authorize code, a Dry Run or any transmission, sign any GO-2, or make C4 Amendment 2 operative. Those remain separate acts.
```

Proposed statement, for the operator to use, change or replace:

> "I have reviewed the evaluation record (§3), its effect on GO-2, including terminal denial and the
> limits on a rerun (§4), the qualifications to signed §D.5 and Amendment 1 (§5), and the record of
> my rulings, including the §16 classification (§7, §8). I accept this amendment as standing
> governance. This acceptance does not authorize code, a Dry Run or any transmission, sign any GO-2,
> or make C4 Amendment 2 operative. Those remain separate acts."
