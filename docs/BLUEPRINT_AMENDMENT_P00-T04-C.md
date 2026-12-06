# Blueprint Amendment `P00-T04-C` — Controlled Staged MVP Delivery

**Project:** Study Buddy — An AI-Powered Personalized Programming Learning Companion  
**Amendment ID:** `P00-T04-C`  
**Approval Date:** `2026-12-06`  
**Decision Authority:** Project Owner (explicitly selected **Alternative C** from `docs/MVP_AND_FULL_COMPLETION_SCOPE.md`)  
**Status:** **Approved** (Planning & Sequencing Amendment Only — Implementation Not Started)

---

## 1. Purpose and Rationale

This amendment formally records the Project Owner's selection of **Alternative C (Staged MVP Delivery)** and authorizes a controlled sequencing exception to `project-reference/02_Final_Master_Development_Blueprint.md` (§4 and §8.2) so Study Buddy can deliver a lean, genuinely usable **MVP** first, then progressively complete all remaining project requirements.

**Why staged MVP delivery is adopted:**
- Delivering Study Buddy's defining innovation—an interconnected learning cycle where lectures, permanent chats, assessments, and coding practice feed a multidimensional profile that drives explainable recommendations—requires core capabilities from Phases 15, 16, and 19.
- Executing Phases 7, 10, 12, 13, and 14 before any usable release would turn the first milestone into nearly the entire application (`100 / 0 / 1` under Alternative A).
- Releasing after Phase 11 without Phases 15–16 and 19 (Alternative B) would omit the defining personalization cycle.

---

## 2. Immutable Reference & Scope Preservation

- `project-reference/02_Final_Master_Development_Blueprint.md` remains an **immutable read-only reference** and is not edited in place.
- All **17 consolidated modules** and all **101 requirements** in `docs/REQUIREMENTS_TRACEABILITY.md` (v1.1) are preserved in full.
- **No requirement is deleted, downgraded, or silently weakened.** C++ and Python remain `Required`; Java remains `Preferred`.
- All security (`SEC-001`–`SEC-004`), data integrity (`DATA-001`–`DATA-004`), privacy (`DATA-005`–`DATA-008`), AI reliability (`AI-001`–`AI-010`), and quality gates remain mandatory.

---

## 3. Amended Sequencing Provisions

1. **Authorized Early MVP Capability Slices:**
   After completing **Phases 0–6, 8–9, and 11** (including their full exit gates), the project is authorized to deliver **early, limited MVP capability slices** of:
   - **Phase 15 (Learning Profile & Learning Analytics):** Multidimensional profile projection (`INT-001`, `INT-003`–`INT-004`, `INT-006`, `FR-060`–`FR-061`) and MVP Learning Analytics (`FR-160`) operating over C++, Python, and Phase 6/9/11 events.
   - **Phase 16 (Personalization Engine):** Explainable rule-based recommendations (`FR-070`–`FR-073`) and personalized assessment selection/generation (`FR-085`, targeting question types causing difficulty) operating **only** on available, verified MVP evidence from the MVP profile—without implying that deferred modules or their evidence sources are already implemented.
   - **Phase 19 (Dashboard):** Core Dashboard overview (`FR-010`–`FR-012`, `FR-015`–`FR-016`) backed by real persisted MVP records.
2. **Early Slices Do Not Complete Parent Phases:**
   Delivering these MVP slices does **not** mean Phases 15, 16, or 19 are complete. Their full Blueprint exit gates remain **open (not closed)** during MVP.
3. **Mandatory Deferred Phase Order:**
   Following MVP delivery, all deferred phases must be completed in their **authoritative relative order**:
   - **Phase 7** (Temporary AI Chat & privacy-preserving signals)
   - **Phase 10** (Progressive 4-stage Hint System)
   - **Phase 12** (Java language parity)
   - **Phase 13** (AI Code Analyzer)
   - **Phase 14** (Personal Code Library)
   - **Phase 17** (Cross-Language Learning & Concept Switching)
   - **Phase 18** (Quick Revision Center & all 6 Personalized Revision modes)
4. **Full Exit-Gate Verification:**
   After Phases 7, 10, 12, 13, 14, 17, and 18 are implemented and their evidence/functionality are integrated, the **complete Phase 15, Phase 16, and Phase 19 Blueprint exit gates** (including `FR-013` and `FR-014`) must be verified.
5. **Final Integration & Release Phase:**
   **Phase 20** (Unified workspace, split-window layouts `UX-003`, full system regression, `NFR-003` deployment-readiness audit, and end-to-end release verification) remains the final integration and release phase.
