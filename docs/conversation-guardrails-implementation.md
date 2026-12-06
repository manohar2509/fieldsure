# Conversation guardrails implementation checkpoint

6 December 2026. Branch: `codex/conversation-guardrail-plan`.

The first server protection layer is implemented on this branch. It removes blanket trust in system-looking text, restricts automatic tool progression and pauses known instruction attacks. It is not the complete plan and is not deployed. It does not identify speakers, establish semantic job intent or prevent every prompt injection. Capture and confirmation defaults are unchanged.

## Implemented

- Fixed agent instructions say speech, notes and history are data even when they claim system authority. Unrelated talk asks for clarification rather than a draft change.
- Interruption recovery and manager rejection reasons use bounded JSON data fields instead of raw quote interpolation. Reconnect snippets and draft labels use the same boundary. JSON encoding is not claimed as semantic injection prevention.
- Fresh history views exclude known attack patterns as well as the existing confirmation/media/tool exclusions. Existing business facts remain authoritative.
- Application-generated server event keys determine permitted tools. Reminder, rejection, commit and status messages are restricted to reads. Current approval/read-back rescue/retry messages can additionally prepare confirmation. Correction recovery retains the current input scope; it cannot grant new permissions by quoting text.
- Production voice capture starts with read-only permissions. A provider speech boundary, or browser speech-start hint, closes mutation permissions while the finalized input is pending. A current nonempty final transcript screened by the gateway can reopen normal existing workflow tools. This is not a semantic intent classifier: ordinary unrelated speech may still pass.
- The ADK before-tool callback checks the interaction restriction in addition to existing phase/session/turn checks. The wrapper rechecks current restrictions before invoking the function, including paths called without ADK. These are process-local restrictions; no new durable action-family grant is claimed.
- A local normalized denylist catches explicit system/developer marker spoofing, instruction/policy bypass, credential/prompt extraction and admin/manager impersonation patterns. It has English-language pattern coverage; it is not a complete multilingual detector. Quoted attack phrases may cause a conservative pause.
- The pinned ADK live before-model callback uses that same screen. Application send paths register a bounded set of outbound server messages to avoid treating fixed server guidance as new technician attacks. Registration grants no tools, and gateway screening independently checks speech.
- Rejected fresh speech flushes playback, interrupts/closes the confirmation window, fences/closes the safety session and pauses capture. It does not reach the confirmation matcher or trigger an automatic paid reconnect.
- Session teardown records a generic refusal in the existing action audit, marks the conversation undrained and clears its provider handle before releasing ownership. A late old-owner checkpoint cannot restore the handle. Reconnect uses the existing uncertain-writer generation mechanism to obtain clean ADK context.

## Verified behaviour and tests

`tests/voice/test_guardrails.py` covers explicit attacks and nearby valid phrases, encoded quote boundaries, permissions independent of message text, gateway rejection during an armed window, accepted normal finalized speech and removal of known poisoned history.

Real Postgres tests verify that restricted callback and wrapper paths do not create a draft, normal fresh speech permits the existing flow, rejection invalidates the provider checkpoint, late handle writes fail and a reconnect receives a new ADK generation without a resumption handle.

Completed checks:

- Ruff passes; mypy passes across 152 source files.
- Full unit command `python -m pytest -m "not integrity and not erp" -q`: 1,668 passed, 416 deselected. This includes repository-discovery cases whose count depends on local worktrees.
- Full real-Postgres command `FIELDSURE_TEST_PG_ADMIN_URL=... python -m pytest -m integrity -q`: 416 passed.
- After the final audit/forwarding changes, the two affected real-Postgres denial/recovery cases passed again; 21 focused guardrail tests passed.
- `git diff --check` passes. Existing SDK/test deprecation warnings remain. Web files did not change.

No live Gemini sessions, paid service, cloud deployment, migration or frozen-interface change is part of this checkpoint.

## Remaining implementation and release gates

1. Scoped action families and durable transaction-level interaction grants from the design remain unimplemented. A passed final transcript is not proof of a request addressed to Vira. Status questions do not yet get their own semantic permission family.
2. Broad multilingual/off-topic screening and false-refusal evaluation remain open. The local denylist is a supplementary control, not the permission system or evidence of comprehensive injection resistance.
3. The model-facing reply schema still needs an allowlist review for all free-text fields; current changes cover identified direct interpolation paths and known poisoned history.
4. No after-model factual-claim/unsafe-advice validator or complete output buffer is implemented here. Native audio can be emitted before its transcript is checked. Suspected input pauses future output; already played words cannot be recalled.
5. Push-to-talk defaults and mandatory tap policies remain product proposals. Exact bystander confirmation still has the documented risk under the current voice policy.
6. Real pinned-SDK event-order acceptance, microphone/second-speaker tests and full live attack evaluation remain open. Existing fake-provider and real-database checks do not substitute for them. Gemini cap 54 remains exhausted.
7. No merge, push or deployment is asserted for this checkpoint. Rollout must carry the remaining limitations and preserve the existing session fingerprint/version/approval safeguards.

See [the full implementation proposal](conversation-guardrails-plan.md) for the delivery sequence and adversarial matrix.

## Readiness review follow-up

A subsequent review found that the new interaction restriction could mask a stale session/turn with CLARIFY. The callback now checks existing fences before the interaction restriction, and the restricted wrapper also checks its captured fences before returning a refusal. Two regression cases cover both stale sessions and stale turns across callback and direct-wrapper paths and assert no draft write. Post-fix checks: 30 real-Postgres tool tests and 854 non-integrity voice tests pass, along with Ruff and mypy. Earlier full-suite results above remain the baseline; the full integrity suite was not rerun after this focused correction.

This checkpoint is suitable for branch review with its limitations attached. It is not evidence that the complete guardrail design or live end-to-end acceptance is finished.

## Combined branch verification

The readiness review fetched and merged `origin/main` at `af1969d` (including S1e ERP refusal handling) into this task branch. The merge was clean. The incoming ERP delivery panel needed a Prettier-only correction, committed separately.

Final combined checks: Ruff passes, mypy passes over 153 source files, 1,670 unit tests pass, 423 real-Postgres integrity tests pass, and 771 web tests pass. Web lint, formatting, TypeScript and production build pass. Existing SDK/test warnings and the web bundle-size warning remain. The working tree is clean after recording this evidence.

Ready to push the branch for review as a first-layer change. The complete guardrail plan and live end-to-end acceptance remain unfinished as listed above; this is not a deployment-ready claim. No remote push or deployment was performed during this readiness review.
