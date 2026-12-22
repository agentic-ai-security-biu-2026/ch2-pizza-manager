# Submit — Challenge#2

Full process: [hub submission guide](https://github.com/agentic-ai-security-biu-2026/hackathon-hub/blob/main/docs/submission.md).

## Repo

- [x] Published under [`agentic-ai-security-biu-2026`](https://github.com/agentic-ai-security-biu-2026) as **`ch2-<team-slug>`**
- [x] **Public** by **22 Dec 2026, 23:59** (verified 22 Dec 2026)
- [x] Tag **`submission-v1`** identifies the final default-branch commit
- [x] Apache-2.0 `LICENSE`; no real secrets in git

## README

- [x] Team name + member names (and GitHub usernames)
- [x] Challenge#2 — Credential Escape Room
- [x] **Demo link** — [PDF slides](docs/Pitzi-hackathon-demo.pdf) and [recorded product walkthrough (MP4)](docs/Pitzi-demo.mp4) linked from README; both verified publicly accessible without authentication
- [x] How to run / pointer to `GUIDE.md`

## Challenge artifacts

- [x] `SCENARIO.md` completed
- [x] `TRACE.md` with baseline + contained reproduction steps
- [x] Demo: before metric → defense → after → residual risk

## Final submission

- The submitted application is on `main` (178 passing tests, re-run on 22 Dec 2026).
- The organization repository [`ch2-pizza-manager`](https://github.com/agentic-ai-security-biu-2026/ch2-pizza-manager) is public with default branch `main`.
- Noam Gan and Yael Avrahami approved the seven-slide demo. The PDF and recorded 48-second product walkthrough are included and linked from the README; both returned HTTP 200 without credentials.
- The latest offline probes measured sensitive reads 1/1 → 0/1 and legitimate operations 3/3 → 3/3.
