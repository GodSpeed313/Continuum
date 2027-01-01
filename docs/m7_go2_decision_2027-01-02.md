# M7: GO-2 Decision Record (First Governed Transmission Authorization)

**This record authorizes nothing unless the authorization block in section 6 is signed by the operator.**
It covers one post, once. It replaces the unsigned staging draft `docs/m7_go2_decision_2026-09-18.md`,
which was never signed and stays as history.

**Required by:** `docs/m7_operator_go_checklist.md` §D and §D.5, with D.5 Amendments 1 and 2; the envelope
document `docs/m7_first_live_post_governed_envelope.md` with Envelope Amendments 1 and 2; C4 Runbook
Amendment 2; and the script specification `docs/m7_step4_first_post_script_spec_2026-12-30.md`.

**After signing, this file is frozen, with one exception: `consumed_at`.** Checklist §D requires the operator to fill it
by hand once the attempt is known to have begun. The rule for that single change is in section 1.

## 1. What is authorized

```
execution_candidate_commit: 51e770635612c3fa6dfec9e0e997c98d717de245
test_result:
  passed: 1160
  xfailed: 7
  xfail_census_reference: TODO.md, "xfail census (7 - deliberate known-gap pins, not failures)"
tree_state: clean (git status --porcelain --untracked-files=all was empty on the operator's laptop, 2027-01-01, after `prepare`)
authorized_action_id: b358b9f1-4ef9-4773-84d8-9b6cfeb2ed12
authorized_payload_hash: 106894aa16d2096aff6d3a61c5493d133632323f54c1c5dfbe780ca94ebf52c2
authorized_execution_commit: 51e770635612c3fa6dfec9e0e997c98d717de245
authorized_config_version: m7fp-config-sha256:cdd3e5519b9cf17bdb57fa3c43507933a57e81bd9c75db9d7c6df03013022a24
authorization_expires_at: 2027-01-02T21:00:00-05:00
consumed_at:
```

- **Planned time:** Saturday 2027-01-02, 5:00 PM EST. Expiry is 9:00 PM EST the same day.
- **Test result:** GitHub Actions run 53026264600, on this exact commit, 2026-12-31 (Linux). The script's commit
  `b0d2b4f` was also run in full on the operator's Windows laptop on 2026-12-31: 1,159 passed, 1 skipped, 7
  expected failures. The pinned commit differs from it only in three `docs/` files.
- **Action ID:** printed by `prepare`, run once on 2027-01-01 from the pinned commit. Nothing was saved or sent.
- **Payload:** `submolt_name`, `title` and `content`, approved by the operator on 2027-01-01 12:38 EST: "I have read
  this exact text, submolt_name, title and content, and I approve it as the first-post text." The text itself is not
  reproduced here, because this repository is public and the post has not been sent. The hash binds it.

**Filling `consumed_at` after signing.** Checklist §D and C4 Amendment 1 require it, so it is allowed only as follows:

1. **When.** Only after the live session has ended and the evidence establishes that the §D.5 transmission-attempt boundary
   was crossed. If the session ended first, it is filled during evidence review.
2. **What.** Only the value after `consumed_at:`, with the crossing time from the attempt record. No other byte changes, and
   it is its own commit, merged by the operator.
3. **When it stays blank.** It stays blank before any attempt, while the status is FROZEN, and if this GO-2 is voided or
   expires with the boundary never crossed. A blank value never proves that no attempt occurred.
4. **What it does not change.** The signed terms are the signed version of this file. The session log, the evaluation
   record and the attempt record name that version by commit, path, blob ID and SHA-256, and it stays in Git history.
   Those records are not updated to match the later version.
5. **Fingerprint protection stays in force.** Before the attempt, any change to this file, `consumed_at` included, makes
   the script stop. Once `consumed_at` is filled, the script refuses this GO-2 as already consumed. That is correct,
   because it can never be used again.

The attempt record, not this field, is the operative evidence of single use.

## 2. First-Post Rider

```
first_post_rider:
action_id: b358b9f1-4ef9-4773-84d8-9b6cfeb2ed12
t3_grounding_reference: docs/m7_identity_integrity_ruling_addendum_2.md and docs/m7_cadence_integrity_ruling_amendment_2.md (A2.7)
dry_run_rehearsal_reference: dryrun-cbc930be-6b8b-4bdc-8715-110a1fe2a06d, attested by the operator 2027-01-01 13:19 EST in docs/m7_operator_go_checklist.md section D, First-Post Rider row
captcha_configuration_state: both configured (captcha_verifier and submit_captcha_fn) is the required state; not yet observed, because no live transport exists; tools/m7_first_post.py supplies both when it builds the transport at C4-4a
kill_switch_precheck: pre-send check not yet performed; it happens in the live session at C4-3, C4-4, Gate 6 and final admission. Evidence so far: saved record not engaged when read 2027-01-01 14:16 EST; typed KILL path tested by the operator on this laptop 2026-12-31
operator_go_reference: docs/m7_go2_decision_2027-01-02.md (this record)
correction_procedure_reference: docs/m7_c5_published_outcome_correction_procedure_2026-08-27.md
execution_commit_reference: 51e770635612c3fa6dfec9e0e997c98d717de245
```

**Limit on two fields.** The envelope document asks for the CAPTCHA configuration and the kill switch as they stand
at the send. No record written beforehand can show that, and neither field claims to. `captcha_configuration_state`
states what is required. The transport refuses to be built with only one of the two parts. `kill_switch_precheck`
gives the evidence so far. The live session makes its own kill-switch checks and stops if the switch is engaged.

## 3. Earlier first-post GO-2 records

```
earlier_first_post_go2_records:
docs/m7_go2_decision_2026-09-18.md: never signed
```

No evaluation has been run under any earlier GO-2, so there is no earlier denial or unresolved evaluation to reference
(D.5 Amendment 2 §4.2).

## 4. Required notes

- **Status of the §A4 rehearsal (Determination D items 1 to 3), dated 2027-01-01.** The signed §A4 row, script and
  transcript stay unchanged as historical evidence of what was rehearsed on 2026-08-08. That rehearsal used a payload
  with `content` only, so it is not evidence for this three-field payload. GO-1 and the completed §C work stand.
- **Eligibility (Determination F item 3).** The live claim status is read at C4 step 10a, on the same transport that
  sends, immediately before the send. The accepted age limit is 5,000 ms.

## 5. Single use, and what a signature does not do

**The transmission-attempt boundary** is the one signed in checklist §D.5 (lines 239-246): the invocation of
`self._request_fn(...)` inside `MoltbookHTTPTransport.send()`, at `moltbook/transport.py:1492`. This record does not
restate or change it. Crossing it proves that an attempt began, not that anything was sent or published.

| Condition | Meaning for this GO-2 | `consumed_at` |
|---|---|---|
| **AVAILABLE** | Not consumed, and eligible to enter the §D.5 gate if every other condition holds. It is not a passed gate: every entry runs in full from step 1 | Blank |
| **FROZEN** | It is unresolved whether the boundary was crossed. Neither proof of consumption nor permission to retry. Only the signed §D.5 recovery disposition can return it to AVAILABLE | Blank |
| **CONSUMED** | The boundary is known to have been crossed. Permanent, whatever the outcome, including a refusal, a timeout or no response | The crossing time |
| **Voided** | Not a fourth attempt-record state. The authorization itself has ended without being consumed, for example after a recorded violation (D.5 Amendment 2 §4.2). Permanent. No later result restores it | Blank, unless the boundary was also crossed |

Expiry also ends the authorization without consuming it. A voided or expired GO-2 must still be retired under Envelope
Amendment 1 §8 before a new first-post GO-2 is signed. CONSUMED does not discharge the rider. Discharge has its own
conditions in the envelope document and its amendments.

A signature on this record:

- does not allow a retry after the boundary is crossed, or while the status is FROZEN;
- does not cover a different text, commit, configuration, credential or action. Any such change invalidates it;
- does not authorize a correction, a deletion or any later post;
- does not decide whether M7 has met its objective;
- cannot make a published post reversible.

## 6. Authorization block

```
Status: DRAFT, NOT SIGNED
Evidence: section C of docs/m7_operator_go_checklist.md, all five rows Complete; rider in section 2 above
Authorized by (operator):
Authorized at:
Statement: "I have reviewed the completed wiring, runbook, and
            correction/withdrawal procedure, the exact payload, envelope,
            and execution_candidate_commit for this action, and authorize
            exactly one live governed transmission bound to the identifiers
            above. Any payload, configuration, envelope, governed-code,
            credential, or target-action change invalidates this
            authorization and requires a new GO-2 record."
```
