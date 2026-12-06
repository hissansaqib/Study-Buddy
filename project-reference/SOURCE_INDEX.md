# Study Buddy — Source Reference Pack

These documents are provided as read-only project references. Place this folder in the Study Buddy repository (recommended location: `project-reference/`) so future IDE agents can inspect the authoritative project context.

## Source authority and precedence

1. `01_Original_Project_Proposal.md` is the authoritative source for the intended product vision and feature requirements. It defines what Study Buddy must ultimately deliver.
2. `02_Final_Master_Development_Blueprint.md` is the authoritative engineering plan. It supersedes the earlier Master Implementation Roadmap and defines the finalized 21-phase dependency order, architecture constraints, task methodology and acceptance gates. If a feature detail is unclear, consult the original proposal; do not silently remove requirements.
3. `03_P00-T01_Reconnaissance_Report.md` records the development machine and empty workspace findings as reported by Antigravity for P00-T01. Treat machine measurements as a dated snapshot and re-check values when they materially affect a later decision.

## Rules for AI agents

- Read these references before proposing architecture or implementation changes.
- Do not edit these source reference files in place. Record approved changes in the project's maintained documentation and decision records.
- Do not assume a feature is implemented merely because it appears in the proposal or roadmap. Consult `FEATURE_STATUS.md`, `IMPLEMENTATION_LOG.md`, the actual repository and test results.
- The final blueprint's 21-phase plan is authoritative unless a documented architectural review approves a change.
- Preserve the original proposal's full feature scope, including preferred Java support, unless the project owner explicitly changes it.
