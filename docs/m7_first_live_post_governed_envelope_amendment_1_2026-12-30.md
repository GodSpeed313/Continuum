# M7 — First-Post Envelope Document, Amendment 1: Discharge, Retirement and Continued Governance

**Status: SIGNED / LOCKED — accepted as written by Kevin Brown, 2026-12-30 19:19 EST.**
GO-2 is unsigned and live transmission is unauthorized. This amendment changes neither.
**Drafted:** 2026-12-30, against `main` at `3ad4348`. Line references are to files at that commit.
Draft 2 is the one planned revision after independent review.
**Repository name if adopted:** `docs/m7_first_live_post_governed_envelope_amendment_1_2026-12-30.md`
**Subject document:** `docs/m7_first_live_post_governed_envelope.md` ("envelope doc"), itself marked
DRAFT (line 3). See §10.
**Source:** Determination F items 2, 4 and 5 (`docs/m7_first_post_determinations_A-F_2026-12-24.md`)
and the operator's determinations of 2026-12-30 (17:05, 17:15 and 17:45 EST). Determination F item 4
limited the new discharge path to confirmed rejections. The 17:05 determination extends that. The A–F
record is not edited.
**Signing order:** this amendment before C4 Runbook Amendment 2.

---

## 1. The gaps

The rider ends only when all three conditions in envelope doc §5 are true (lines 100–114). Three
situations cannot meet them:

- **The platform refuses the post.** Condition 1 needs a publication status and a verification status.
  The transport returns neither on a failed transmission (`moltbook/transport.py:328–333`).
- **Verification fails or expires.** Condition 3 lists three operator acts, and none covers a post that
  was not published (lines 110–114).
- **Nothing was ever sent.** A GO-2 can be voided or expire unused, so there is no outcome to record.

The signed text also does not stop a new first-post attempt while an earlier one is unresolved. Gate
step 5 checks "this action" only (checklist:317–320), and a new GO-2 has a new `action_id`.

## 2. What it does not change

- The text of the envelope doc. This amendment is a separate artifact.
- §5 conditions 1–3, except where §§4–6 say so.
- The eight rider fields, the GO-2 sequence, or any `ActionEnvelope` field.
- Transport code, retry rules, reconciliation authority, the FROZEN recovery protocol, the CAPTCHA
  failure counter or kill-switch triggers.

It authorizes no code, Dry Run, GO-2 signature or transmission.

## 3. What counts as a confirmed rejection

Both parts are required.

**Part 1: a saved platform response that explicitly refuses the write.** All of these are true:

1. The response was received for the governed post itself, and was saved before it was processed.
2. Its HTTP status is in the 400s, other than 409.
3. Its body states the refusal. The documented form is `"success": false` with an `error`
   (`docs/moltbook_api_spec.md:102–103`).
4. The transport reported `FAILURE`.

**Part 2: a completed lookup that finds no matching post.** A successfully completed, documented,
read-only lookup must find no matching post within its stated search scope. A failed, incomplete,
unauthorized or unreadable lookup does not satisfy this part. The operator records what was searched,
how, when, and what the search could not see, including hidden or pending posts.

Finding no match is corroborating evidence only. It does not establish that no post was created. The
determination rests on the explicit refusal in Part 1, and the operator's record must say so.

**These are not confirmed rejections:**

| Evidence | Why |
|---|---|
| No response, a timeout, or a crash | Nothing was refused |
| 409 | The write may already have happened (`moltbook/transport.py:1516–1526`) |
| Any 5xx | The meaning is uncertain (`moltbook/transport.py:1554–1560`) |
| A success status whose body says the write failed | The evidence contradicts itself (Determination E item 8) |
| A refusal, but the lookup finds a matching post | The evidence contradicts itself |
| A post that was created and is pending | The platform accepted the write. C4 §5 governs |
| A post whose verification failed or expired | The platform accepted the write. §5 below governs |

If the evidence cannot establish what happened, the outcome stays unresolved under transport spec §9
and the rider stays active. Elapsed time does not change that (envelope doc lines 106–107).

## 4. Discharge after a confirmed rejection

For a rejection confirmed under §3, and only then, the rider for that `action_id` is discharged when
all of these are true:

1. The saved response and the lookup record are both preserved.
2. The RESOLUTION TRACE for the action is persisted.
3. The record says that no publication or verification status was returned. None is supplied.
4. The operator has recorded in writing that the rejection is confirmed, citing both parts of §3.

This is an alternative to envelope doc §5 conditions 1–3 for this one case.

## 5. Discharge after a terminal verification failure

**Scope.** The transport returned `NOT_PUBLISHED` with `FAILED` or `EXPIRED`. That status is where this
path starts. It is not sufficient evidence. `EXPIRED` in particular is a local comparison with the
platform's expiry time, made without a verify call (`moltbook/transport.py:1603–1619`).

The rider for that `action_id` is discharged only when all of these are true:

1. **Platform response.** A saved platform response, bound to this post or its `verification_code`,
   states that verification failed or expired. An invalid-code response (C1-4) is not enough, because
   it contradicts the documented model (C1:149).
2. **Established meaning.** The operator cites platform documentation or a platform statement showing
   that this result is final: the post cannot later be published. The repository does not establish
   this today for a rejected answer. The relevant rows are marked "Not live-confirmed" (C1:146–149).
3. **Post-specific evidence.** After the challenge's `expires_at`, a successfully completed read of this
   post, by its platform-assigned ID, itself reports a final, unpublished state. A general feed search,
   a failed read or a "not found" result does not satisfy this item.
4. **No contrary evidence.** No response reports the post as verified, published or visible, and none
   reports the code as already used (C1-5).
5. **Preservation.** The write response, any verification response, the read in item 3 and the RESOLUTION
   TRACE are persisted, with the `CaptchaAttemptRecord`. If no answer was submitted, no attempt record
   exists (`moltbook/transport.py:1605–1606`), and the record says so and why.
6. **Written disposition.** The operator states that non-publication is terminal and cites the evidence
   for items 1–4.

A rejected answer, a local expiry, an unsuccessful lookup and an absence of contrary evidence are each
insufficient alone. If any item is missing or publication remains uncertain, the rider stays active.

This path replaces only envelope doc §5 condition 3, and condition 2 to the extent stated in item 5. It
permits no resend, no second or manual CAPTCHA answer and no automatic recovery.

**This path cannot be completed today.** The transport has no method to read a single post, although the
platform documents one (`docs/moltbook_api_spec.md:53`). Adding that read by any mechanism needs its own
authorization, scope and §16 review. Until then the rider stays active.

## 6. What discharge does not mean

- **GO-2 stays CONSUMED.** Discharge restores no transmission authority. There is no resend
  (Determination F item 2; checklist:278–282).
- **First-post governance continues.** Discharge under §4 or §5 closes the rider for that `action_id`
  only. It does not trigger the release in envelope doc lines 116–117. Each later attempt needs its own
  GO-2 and its own fully populated rider until envelope doc §5 has been satisfied in full for a
  **published** first post. Reconciling an unknown outcome to non-publication does not release later
  attempts either.
- **M7 is not thereby met.** The operator decides that separately (Determination F item 5).

## 7. One first-post authorization at a time

> No new first-post GO-2 may be signed or used unless every earlier signed first-post GO-2 has been
> resolved. There are only two ways to resolve one: its rider has been discharged, or it has been
> retired under §8.

An earlier GO-2 therefore blocks a new one while it is:

- valid and AVAILABLE;
- FROZEN;
- CONSUMED, with its rider not discharged;
- void or expired, but not retired; or
- in any other or unclear condition.

These do not resolve an earlier GO-2: a new GO-2 or `action_id`, different text, elapsed time, expiry
alone, or written acceptance of duplicate risk.

This does not prevent valid re-entry under the same AVAILABLE GO-2. The §D.5 gate governs that.

If the available reconciliation, discharge and retirement paths cannot resolve an earlier GO-2, stop and
escalate to the operator. Any exception needs a separate, explicit operator determination with its own
§16 classification. None is implied here.

Each new GO-2 record lists every earlier signed first-post GO-2 and how it was resolved. The operator
confirms the list before signing and again at C4-5.

**C5 corrections are different.** After a post is confirmed `PUBLISHED`, C5 may require a separate
corrective post before the rider can be discharged (C5:108–132). That is not a new first-post attempt,
and this section does not prohibit it. It still needs its own approval and every requirement that C5
sets. This distinction authorizes no correction, and it does not apply while publication is unresolved.

## 8. Pre-transmission retirement

A signed first-post GO-2 that ended before transmission may be **retired** by a written operator record.
Retirement requires all of these:

1. **Ended.** The GO-2 is permanently void or has expired.
2. **Boundary never crossed.** Affirmative, preserved evidence establishes that `self._request_fn(...)`
   was never invoked for the governed post under that GO-2. The evidence covers every gate entry made
   under it.
3. **No open FROZEN state.** If any attempt record was written, each FROZEN period was first resolved
   under the signed recovery protocol (checklist:370–411). Retirement is not a substitute for it.
4. **No contradiction.** Nothing in the preserved evidence suggests that an attempt occurred.
5. **Operator record.** The operator names the GO-2, states how it ended, cites the evidence for items
   2–4 and states what that evidence proves.

**Not enough, alone or together:** a missing attempt record, a missing start event, a blank
`consumed_at`, the absence of a network response or platform post, elapsed time, or the operator's
recollection.

**Session logs.** A session log may qualify as affirmative evidence only after its coverage of execution
paths, its failure behavior, its integrity and what it proves about control flow have been independently
established. A log that merely appears complete does not qualify. Missing, incomplete or contradictory
evidence continues to block retirement.

**What retirement is not.** It is not a GO-2 state. AVAILABLE, FROZEN and CONSUMED are unchanged, and no
event is added to the attempt record. It is not rider discharge. It does not make the old GO-2 usable,
even where a FROZEN record was recovered first.

**Earlier denials stand.** The evaluation history is preserved in full. The new GO-2 references every
earlier denial and unresolved evaluation, as D.5 Amendment 2 §4.2 requires, and must meet every signed
requirement on its own. It does not override or outweigh the earlier denial.

## 9. Check against C4 and C5

Determination F item 4 requires this check before signing.

| Passage | Result |
|---|---|
| C4 §5.3, §5.4 quote envelope doc §5 condition 1 on open statuses (C4:150–154, 166, 180–183) | Still accurate. A pending post is not covered by §4 or §5 |
| C4 §5.4 step 4 names "resend under a fresh envelope" as a possible next action (C4:176–179) | Conflicts with §7. C4 Amendment 2 qualifies it |
| C4 §5.4 step 5: none of "§5(3)'s three named paths" covers a pending verification (C4:181–183) | Still accurate. The new paths do not cover it either |
| C4 Amendment 1 step 13 has no branch for a refused post, and sends a failed or expired verification to an operator disposition with no effect on the rider (Amd 1:277–291) | C4 Amendment 2 adds both routes |
| C5 applies only to `PUBLISHED` (C5:22–25) and binds to envelope doc §5(3)(c) (C5:203–204) | Unaffected. §7 preserves its corrective follow-up |

## 10. The base document

The envelope doc still reads "DRAFT — pending operator review and sign-off" (line 3). Two separate acts
are needed, and signing this amendment supplies neither:

- **A fresh reading attestation.** The existing one is version-bound, and a material change requires a
  new one (checklist:102). This amendment is treated as a material change.
- **Acceptance of the base document as amended.** The existing attestation says that it does not attest
  the document is correct or authorized.

Approval of drafting directions is not acceptance of the base document. C4 Amendment 2 may not be used
for live execution until both acts are recorded.

## 11. Transport spec §16 classification

**Operator ruling:** no §16 amendment is required for this text. Operator's words:
"no amendment here" (Kevin Brown, 2026-12-30 18:18 EST).

See the §16 analysis, items E1–E5.

---

## Operator disposition

```
Status: SIGNED / LOCKED — accepted as written by Kevin Brown, 2026-12-30.

Amended by (operator): Kevin Brown
Amended at: 2026-12-30 19:19 EST
Disposition (select one):
  [x] Accepted as written.
  [ ] Accepted with modification — operator states the modification.
  [ ] Rejected — operator states the reasoning.
Statement: I have reviewed the definition of a confirmed rejection (§3), the two discharge paths (§§4–5) and their limits (§6), the rule of one first-post authorization at a time (§7), pre-transmission retirement (§8) and the check against C4 and C5 (§9). I accept this amendment. This acceptance does not authorize code, a Dry Run or any transmission, sign any GO-2, accept the base document, or decide whether M7 has met its objective.
```

Separate acts for the base document. Leaving either blank does not affect the disposition above:

```
Base document read in full at commit: d3bc1d9bcb3b896c29ef58bbb635cfb3405fb77b
  [x] Fresh reading attestation (to be recorded in checklist §A3 row 1)
  [x] I accept docs/m7_first_live_post_governed_envelope.md as governing, as amended here.
By (operator): Kevin Brown
At: 2026-12-31 14:26 EST (acceptance); 2026-12-31 14:27 EST (reading, and instruction to record both)
Operator's words, acceptance: "I accept it all, with the explicit understanding that published external effects are not guaranteed reversible."
Operator's words, reading: "I read the envelope document and Envelope Amendments 1 and 2 in full, as they stand at main d3bc1d9. Record my reading and my acceptance, and open the pull request for me to merge. This does not authorize a Dry Run, any GO-2 or transmission."
```

The acceptance was given for the envelope document together with this amendment and Envelope Amendment 2, all three as they stood at that
commit. The acceptance carries the operator's stated understanding on reversibility.

Proposed statement for the amendment, for the operator to use, change or replace:

> "I have reviewed the definition of a confirmed rejection (§3), the two discharge paths (§§4–5) and
> their limits (§6), the rule of one first-post authorization at a time (§7), pre-transmission retirement
> (§8) and the check against C4 and C5 (§9). I accept this amendment. This acceptance does not authorize
> code, a Dry Run or any transmission, sign any GO-2, accept the base document, or decide whether M7 has
> met its objective."
