# Session continuity staging deployment, 6 December 2026

Owner authorized merge, push and staging deployment. Session work merged and pushed to main as `c399b8e`. Final runtime source is `797efd1`, which also includes the concurrent Ops Insights spacing fix. Cloud Build `525c0f44-3340-413d-b223-d15e0846723a` succeeded at 04:08:58 UTC (09:38:58 IST).

## Serving revisions

| Service | Ready revision | Traffic |
| --- | --- | --- |
| Core | `fieldsure-core-staging-00030-cw4` | 100% |
| Worker | `fieldsure-worker-staging-00029-d46` | 100% |
| Web | `fieldsure-web-staging-00024-84f` | 100% |

All three image tags match the final build. Migration execution `fieldsure-migrate-staging-knkdw` succeeded using the same Core image, verified by resolved image digest. Migration head is `0010`; migrations 0009 and 0010 are included. No staging reset or reseed occurred.

[Staging](https://fieldsure-web-staging-xp27dk4rhq-el.a.run.app). Refresh the browser to load the matching voice protocol/client.

## Verification

Current main passed Ruff, mypy, 1,548 Python tests without database dependencies, 384 real-Postgres tests, and 744 web tests plus lint, formatting, TypeScript and production build. The initial full Cloud Build also passed its lint/unit/integrity steps. The final cached build used a clean archive of current main after those checks.

Post-deploy REST checks passed: demo sign-in and sign-out for T-17, M-03 and O-01; technician job and claimable-job reads; manager approval reads; Ops dashboard and account reads. Forbidden approvals, account administration and technician-only claimable-job reads returned 403 for the other roles. Web root and generated JS/CSS assets returned 200. Google OAuth configuration fingerprint matched the pre-deploy baseline. Worker remains fake ERP, with its poller off and scheduler paused.

[Structured evidence](../eval/rehearsal/results/session-continuity-deployment-2026-12-06.json) contains image tags, migration digest, timestamps and individual smoke checks, without tokens or cookies.

## Concurrent rollout reconciliation

Initial full build `005924c3` passed all checks but was cancelled during deployment after a concurrent build and an incoming CSS fix were found. Source-archive comparison showed the concurrent `52aa4772` build came from an older worktree without the session changes. The cancelled build had already updated Core/Worker; its verified Web image was applied to restore a consistent interim session build. One interim CLI attempt used an incorrect account name and was refused; the retry reused the service's existing configured account. No IAM permission was added for that retry.

Final build `525c0f44` replaced the interim and concurrent revisions with one consistent current-main source. Final verification checked serving image tags and traffic, not just Ready flags. The final rollout is successful; the cancelled earlier build is not counted as a successful full deployment.

## Acceptance limits

No Gemini connection was opened for post-deploy smoke testing. The prior approved run exhausted the shared total cap of 54; a future live run requires separate approval. Physical browser/microphone acceptance with Gemini, a combined managed-storage/Gemini browser run and full staging business-flow acceptance remain open. Earlier local real-Vertex lifecycle and separate managed storage results are linked from [the implementation checkpoint](session-resumption-completion.md).
