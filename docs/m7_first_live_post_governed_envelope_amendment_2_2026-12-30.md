# M7 — First-Post Envelope Document, Amendment 2: Two Further Discharge Paths

**Status: SIGNED / LOCKED — accepted as written by Kevin Brown, 2026-12-30 21:05 EST (Part A and Part B).**
GO-2 is unsigned and live transmission is unauthorized. This amendment changes neither.
**Drafted:** 2026-12-30, against `main` at `617756d`, on the operator's authorization of 20:35 EST. Draft 2 is the
correction pass authorized at 20:43 EST. Draft 3 is the consistency correction authorized at 21:00 EST. Drafting only.
**Repository name if adopted:** `docs/m7_first_live_post_governed_envelope_amendment_2_2026-12-30.md`
**Subject documents:** `docs/m7_first_live_post_governed_envelope.md` ("envelope doc") as amended by its Amendment 1 ("Env. Amd 1"),
signed 2026-12-30 19:19 EST. Neither text is edited.

---

## 1. What this amendment does

Env. Amd 1 leaves two outcomes with no way to close the rider. This amendment adds a separate path for each.

| | Part A | Part B |
|---|---|---|
| Situation | GO-2 is CONSUMED, but evidence shows the post's network call was never made | A post was created and is awaiting verification, but no answer was ever sent |
| Did the platform receive the post? | No | **Yes** |

**They are separate.** Neither path may be used for the other situation, neither supplies evidence for the other, and the operator may
accept one without the other.

## 2. What applies to both

- **GO-2 stays CONSUMED.** Discharge restores no transmission authority. There is no resend, no later verification answer and no
  automatic recovery.
- **First-post governance continues,** as Env. Amd 1 §6 states. Each later attempt needs its own GO-2 and its own fully populated rider.
- Discharge under Part A or Part B counts as discharge for Env. Amd 1 §7.
- **M7 is not thereby met.** The operator decides that separately.
- Discharge does not clear an engaged or unknown kill switch.
- If any required item is missing or contradictory, the rider stays active and the matter goes to the operator. Elapsed time does not
  change that.
- Where `send()` returned no publication or verification status, none is supplied. The record says so.

### 2.1 Script-generated evidence (both parts)

> Where either discharge path relies on script-generated evidence, the recording mechanism's coverage, integrity, failure behavior and
> ability to establish the relevant control-flow facts must first be independently demonstrated.

Script-generated evidence is anything the execution script produced, including a saved event, a saved response, a captured error, a session
log or a RESOLUTION TRACE. The demonstration requires all of these:

1. **Independence.** Someone other than the author of the script examined it at the exact commit that ran.
2. **Control flow.** The record can be produced only on the control path it describes, and it establishes the fact it is cited for. The
   records cited for the central fact of each path must establish that:
   - **Part A:** the network function was never invoked for the governed post, before or after the record was made.
   - **Part B:** no verification answer was ever admitted, before or after the record was made.
3. **Coverage and failure behavior.** It is established what the script records, and fails to record, when a save fails, the process ends
   early or an error is raised.
4. **Integrity.** The preserved record is shown to be the one the script produced for that attempt, or what cannot be shown is stated.
5. **Written findings.** The findings, the tests or analysis behind them and any limits are cited in the operator's disposition.

The operator then decides whether the demonstrated value is enough. A limit found under item 3 or 4 counts against the record wherever it
bears on the fact in item 2.

**None of these is a demonstration:** the record's own wording, the script having been built or accepted, tests passing without the
examination above, or a review of a different commit. Until it is demonstrated, the record is preserved but has no evidentiary value for
discharge, and the rider stays active.

## 3. Part A: discharge after proven non-transmission

**Scope.** The attempt boundary was crossed, so GO-2 is CONSUMED and pre-transmission retirement (Env. Amd 1 §8) does not apply. The
request function then ended before it invoked the network function for the governed post.

The rider for that `action_id` is discharged only when all of these are true:

1. **Affirmative evidence.** Preserved, contemporaneous evidence establishes that the network function was never invoked for the governed
   post. It must show where execution stopped, such as a saved record that admission was refused, a saved record that the start save
   failed, or a captured error whose control path ends before the network function.
2. **Complete coverage.** The evidence accounts for the only attempt made under that GO-2, from the attempt boundary to the point where
   execution stopped.
3. **No contrary evidence.** No platform response to the post exists, no matching post has been found, and no other record suggests that
   the network function was invoked.
4. **Preservation.** The evidence, the attempt record and the RESOLUTION TRACE for the action are persisted.
5. **Written disposition.** The operator states that the network function was never invoked, cites the evidence for items 1–3 and states
   what that evidence proves.

**Not enough, alone or together:** a missing response, a missing record that the network function was invoked, a timeout, a lookup that
finds nothing, a kill that came after admission, elapsed time, or the operator's recollection.

**A crash after the start of the post was saved is outside this path** unless other evidence meets item 1. Transmission is then unknown.

## 4. Part B: discharge for a created post that was never answered

**Scope.** All of these are true:

- the saved response to the governed post shows a created post awaiting verification, in the documented form
  (`docs/moltbook_api_spec.md:130–134`), with nothing in it contradictory;
- preserved, affirmative evidence shows that **no** verification answer was ever admitted, whether because the kill switch was engaged, a
  condition for sending the answer was not met, or the challenge could not be read. Missing verification records alone are insufficient;
- `send()` returned no result.

This is not non-transmission, and it is not a non-publication. The withheld answer establishes neither. If an answer was admitted, even if
its result is unknown, this path does not apply.

The rider for that `action_id` is discharged only when **every requirement of Env. Amd 1 §5, items 1–6, is met**, read with these two points
only:

- **Item 1 (platform response).** No answer was sent, so no verification response exists. The platform's statement must come from the
  post-specific read. The same read may also serve as item 3 if it meets both.
- **Item 5 (preservation).** No `CaptchaAttemptRecord` exists. The record says so and why, and includes the evidence that no answer was
  admitted.

Nothing in Env. Amd 1 §5 is relaxed. In particular, item 2 still requires proof that the result is final, a "not found" result is still not
enough, and the expiry of the challenge is still not enough by itself.

**This path cannot be completed today,** for the reasons Env. Amd 1 §5 gives: no read of a single post is authorized or built, and it is not
established what final state the platform reports.

## 5. Signed text this qualifies

| Passage | Qualification |
|---|---|
| Env. Amd 1 §6, "Discharge under §4 or §5" | Also covers discharge under Parts A and B |
| Env. Amd 1 §8 | Unchanged. It still requires that the attempt boundary was never crossed |
| C4 Amendment 2, C4-13, "Crash or exception after the post began" (line 235): outcome unknown, rider stays active | Still the starting position. The rider may later be discharged if Part A or Part B is met in full |
| C4 Amendment 2, C4-11, evidence table | Unchanged. GO-2 is CONSUMED "even if nothing was sent" |
| C4 §5 (verification pending) | Unchanged. It covers a pending status that `send()` returned. Part B covers the case where nothing was returned |
| C5 | Unaffected. It applies only to `PUBLISHED` |

## 6. The base document

Env. Amd 1 §10 requires a fresh reading attestation and a separate acceptance of the base document. This amendment supplies neither. Because
it is a further material change, both should be made after it is settled, so that one reading covers all three texts.

## 7. Transport spec §16 classification

**Operator ruling, Part A:** no additional §16 amendment is required. Operator's words: "I rule that Envelope Amendment 2 Part A and Part B need no additional §16 amendment." (Kevin Brown, 2026-12-30 21:05 EST).
**Operator ruling, Part B:** no additional §16 amendment is required. Same statement (Kevin Brown, 2026-12-30 21:05 EST).

Proposed by the operator on 2026-12-30 at 20:43 EST, for each part: no additional §16 transport amendment required. The proposal
becomes a ruling only when the operator records it above.

---

## Operator disposition

```
Status: SIGNED / LOCKED — accepted as written by Kevin Brown, 2026-12-30 21:05 EST (Part A and Part B).

Amended by (operator): Kevin Brown
Amended at: 2026-12-30 21:05 EST
Part A (select one):
  [x] Accepted as written.
  [ ] Accepted with modification — operator states the modification.
  [ ] Rejected — operator states the reasoning.
Part B (select one):
  [x] Accepted as written.
  [ ] Accepted with modification — operator states the modification.
  [ ] Rejected — operator states the reasoning.
Statement: I rule that Envelope Amendment 2 Part A and Part B need no additional §16 amendment. I accept both parts as written. This does not authorize code, a Dry Run, any GO-2 or transmission.
```

Sections 1, 2, 5 and 6 apply to whichever part is accepted. A rejected part has no effect.

Proposed statement, for the operator to use, change or replace:

> "I have reviewed Part A and Part B separately. I accept both parts as written, including the
> requirement in §2.1 that script-generated evidence be independently demonstrated before it supports a discharge under either part. This acceptance
> does not restore any consumed authority, accept the base document, or authorize code, a Dry Run, any GO-2 or transmission."
