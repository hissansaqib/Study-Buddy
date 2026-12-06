# Study Buddy — Code Execution Isolation Evaluation

**Document ID:** `docs/P00-T07_CODE_EXECUTION_ISOLATION_EVALUATION.md`  
**Phase / Activity:** Phase 0, Activity 6 (`P00-T07`, revised `R1`)  
**Status:** **Research & Feasibility Evaluation Complete — No Isolation Software Installed or Configured**  
**Date:** `2026-12-06`

---

## 1. Executive Summary

This document evaluates code-execution isolation approaches for safely running student-submitted **C++**, **Python** (MVP Required), and **Java** (Phase 12 Preferred) programs in **Study Buddy** on the target Windows 11 Home machine (`15.70 GiB` RAM, Intel Core i7-13620H, provisionally selected `qwen2.5-coder:7b` `Q4_K_M` via Ollama).

- **Environment Finding:** Docker, Podman, WSL2, and Windows Sandbox are **not installed**; `WindowsSandbox.exe` is absent (Windows 11 Home does not support Windows Sandbox). WMI/`systeminfo` virtualization indicators remain **inconclusive** (`HypervisorPresent: True`, `VirtualizationFirmwareEnabled: False`).
- **Provisional Research Recommendation:** **WSL2-backed Linux container isolation**, with **Podman** as the preferred candidate and **Docker Desktop** as an alternative, running hardened, disposable per-run containers behind a **provisional 1-execution-at-a-time MVP queue**. This is a **research recommendation, not an installation authorization**; WSL2 and UEFI/BIOS virtualization prerequisites remain unverified.
- **Native Windows Alternative:** A Native Windows worker (`AppContainer` + `Restricted Token` + `Job Objects`) is **not** an automatically approved fallback; it is classified as an **unverified alternative requiring a separate prototype and security review** if WSL2 virtualization proves unavailable. Plain `subprocess` execution is explicitly rejected.

---

## 2. Environment Verification Results

Verified via read-only PowerShell inspection on `2026-12-06`:
- **OS:** `Microsoft Windows 11 Home`, Version `10.0.26300`, Build `26300`, `64-bit`
- **RAM:** `15.70 GiB` total visible | `5.12 GiB` free at inspection time
- **Storage:** `C:` `59.34 GiB` free | `D:` `227.32 GiB` free
- **Docker:** `NOT_FOUND` (`Docker Desktop.exe`: `False`)
- **Podman:** `NOT_FOUND`
- **WSL:** `C:\Windows\system32\wsl.exe` stub exists; `wsl --status` reports **WSL is not installed**
- **Windows Sandbox:** `C:\Windows\System32\WindowsSandbox.exe` = `False`

---

## 3. Virtualization Findings and Unresolved Uncertainty

- **Observed Readings:**
  - `Win32_ComputerSystem.HypervisorPresent`: `True`
  - `Win32_Processor.VirtualizationFirmwareEnabled`: `False`
  - `Win32_Processor.VMMonitorModeExtensions`: `False`
  - `systeminfo`: `Hyper-V Requirements: A hypervisor has been detected. Features required for Hyper-V will not be displayed.`
- **Engineering Assessment:** On Windows 11 Home, when a Windows hypervisor layer (such as Virtualization-Based Security / Core Isolation) is active, the host OS runs in the root partition under the hypervisor, which commonly causes WMI `VirtualizationFirmwareEnabled` and `VMMonitorModeExtensions` to report `False` even when VT-x is enabled in UEFI/BIOS.
- **Unresolved Status (`AMB-001`):** Hardware virtualization capability in UEFI/BIOS and whether `Virtual Machine Platform` / `WSL2` can be enabled without conflict remain **unverified** (no BIOS/UEFI or Windows feature changes were made).

---

## 4. Isolation Approaches Investigated

### Container Security Boundary & Hardening Controls (Applies to Approaches A & B)
- **Shared-Kernel Reality:** Containers running under Docker or Podman in WSL2 **share the Linux kernel inside the WSL2 virtualized Linux environment**. Container isolation is **not** an absolute security guarantee.
- **Container Escape Consequences:** Hardening reduces attack surface but does not eliminate Linux kernel or runtime vulnerabilities. If a hostile student program escapes the container, it gains execution within the WSL2 Linux VM environment and access to any paths, sockets, or resources exposed inside that VM (and potentially host drives if WSL2 DrvFs mounts are exposed).
- **Control-by-Control Assessment (What Each Contributes vs. Does Not Guarantee):**
  - `--network=none`: Disables container network interfaces, preventing standard TCP/UDP/DNS traffic; **does not** prevent covert communication via shared mounts or exposed host sockets.
  - `--read-only`: Mounts the container root filesystem read-only; **does not** automatically bound writable `tmpfs` or bind-mounted work directories unless explicit size/quota options are applied.
  - Non-root user (`--user`): Prevents root-level actions inside the container; **does not** eliminate unprivileged kernel exploit paths.
  - `--cap-drop=ALL`: Removes Linux capabilities; **does not** by itself restrict system calls unless paired with seccomp/AppArmor profiles.
  - `--memory` / `--cpus`: Bounds container cgroup memory and CPU share; **does not** prevent the WSL2 VM itself from consuming host RAM if `.wslconfig` is unconfigured.
  - `--pids-limit`: Caps process/thread creation to mitigate fork bombs; **does not** guarantee cleanup if the runtime daemon crashes.
  - Bounded writable `tmpfs` + restricted per-run mount: Limits scratch disk writes and exposes only the job's input/source directory; **never** mount host user folders, database paths, `.env` files, or Docker/Podman sockets.
  - `--rm` + disposable environment: Requests automatic container removal on exit; **does not** prove every process, temp file, or container was cleaned up without explicit backend verification and orphan sweeping.

### A. Docker Desktop with WSL2 Backend
- **Windows 11 Home Compatibility:** Officially supported for **Linux containers** via WSL2 + Virtual Machine Platform ([Docker WSL2 Docs](https://docs.docker.com/desktop/features/wsl/), accessed `2026-12-06`).
- **Resource Overhead (Unmeasured Estimate):** WSL2 utility VM + Docker Desktop GUI typically requires `~1.5–2+ GiB` RAM when active (unmeasured on this machine; depends on `.wslconfig` and workloads).
- **Offline & Toolchains:** Works offline after images are built/pulled; commercial licensing terms apply depending on organization context.

### B. Podman with WSL2 (`podman machine`)
- **Windows 11 Home Compatibility:** Officially supported on Windows 10/11 Home via WSL2 utility VM ([Podman Desktop Windows Docs](https://podman-desktop.io/docs/installation/windows-install), accessed `2026-12-06`).
- **Architecture & Overhead (Unmeasured Estimate):** Daemonless, rootless container engine inside a WSL2 VM; CLI-only `podman` avoids persistent GUI overhead (`~0.8–1.5 GiB` estimated, unmeasured on this machine). Open-source Apache 2.0 license.

### C. Windows Sandbox
- **Availability:** **Not available on Windows 11 Home** (requires Windows 10/11 Pro, Enterprise, or Education; `WindowsSandbox.exe` is absent). **Eliminated.**

### D. WSL2-Based Custom Execution Worker
- **Assessment:** Running code directly inside WSL2 without containers exposes a shared Linux environment across runs and mounts Windows drives (`/mnt/c`, `/mnt/d`) by default. WSL2 alone is **not** an adequate security boundary for untrusted student code.

### E. Native Windows Process Execution (Job Objects + Restricted Tokens + AppContainer)
- **Role Distinction ([Microsoft Learn](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects), accessed `2026-12-06`):**
  - **Job Objects:** Provide process-tree termination (`JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`), memory caps, CPU rate limits, and active-process caps. **Job Objects are process/resource management, NOT a security sandbox by themselves.**
  - **Restricted Tokens (`CreateRestrictedToken`):** Strip administrative privileges and SIDs.
  - **AppContainer / LPAC:** Provides default-deny filesystem, registry, and network isolation unless explicit capability SIDs and NTFS ACLs are granted.
- **Toolchain Complexity:** Launching multi-process toolchains (`g++` + `cc1plus` + `ld` + `as`, `python`, and future `javac`/`java`) inside an AppContainer requires carefully scoped read ACLs to compiler binaries, headers, standard libraries, and runtime DLLs without over-exposing the host.
- **Classification:** **Unverified alternative requiring a separate prototype and security review**—not an approved or ready fallback. Plain `subprocess` execution is **rejected**.

### F. Dedicated Full Virtual Machine (e.g., VirtualBox / QEMU)
- **Assessment:** Estimated `~2–4+ GiB` static guest RAM allocation (unmeasured) and slow per-run reset make it impractical alongside `qwen2.5-coder:7b` on a 16 GB RAM machine. **Eliminated for MVP.**

---

## 5. Code-Execution Threat Model (12 Threats)

Classifications used: **Mitigated with specified controls** | **Partially mitigated** | **Requires additional controls** | **Unresolved**.

| # | Threat | Hardened Container (`Podman`/`Docker` WSL2) | Native (`AppContainer` + Restricted Token + Job Object) | Plain Subprocess |
|---|---|---|---|---|
| 1 | Host personal file access | **Mitigated with specified controls** (only disposable run dir mounted; no `/mnt/c` or host user paths; no Docker/Podman socket) | **Requires additional controls** (AppContainer default-deny + strict NTFS ACLs; unprototyped for toolchains) | **Unresolved** |
| 2 | App secrets / env vars | **Mitigated with specified controls** (clean container env; no host secrets mounted) | **Mitigated with specified controls** (explicitly scrubbed env block + restricted token) | **Unresolved** |
| 3 | Unrestricted network access | **Partially mitigated** (`--network=none` blocks IP interfaces; does not stop covert channels if shared sockets/mounts exist) | **Partially mitigated** (AppContainer blocks network by default; requires verifying zero network capabilities) | **Unresolved** |
| 4 | Infinite loops / CPU abuse | **Mitigated with specified controls** (backend wall-clock timeout + `--cpus` + container kill) | **Mitigated with specified controls** (backend timer + Job Object CPU rate/time limit) | **Partially mitigated** (timeout only) |
| 5 | Excessive memory allocation | **Mitigated with specified controls** (`--memory` + `--memory-swap` equal + `.wslconfig` VM cap) | **Mitigated with specified controls** (Job Object commit/memory limit) | **Unresolved** |
| 6 | Excessive disk writes | **Mitigated with specified controls** (`--read-only` rootfs + size-bounded `tmpfs` / quota-checked run dir) | **Requires additional controls** (AppContainer/ACLs do not cap disk bytes without per-run quota/monitoring) | **Unresolved** |
| 7 | Excessive stdout/stderr | **Mitigated with specified controls** (worker reads bounded byte stream and truncates/kills) | **Mitigated with specified controls** (worker reads bounded byte stream and truncates/kills) | **Partially mitigated** |
| 8 | Fork bombs / child processes | **Mitigated with specified controls** (`--pids-limit` + process-group/container kill) | **Mitigated with specified controls** (`JOB_OBJECT_LIMIT_ACTIVE_PROCESS` + `KILL_ON_JOB_CLOSE`) | **Unresolved** |
| 9 | Sandbox escape | **Partially mitigated** (WSL2 Linux kernel shared across containers; reduced via `--cap-drop=ALL`, non-root, seccomp; not immune to kernel/VM exploits) | **Requires additional controls** (shared Windows kernel/Win32 API surface; requires prototype & mitigation policies) | **Unresolved** |
| 10 | Cross-job interference | **Mitigated with specified controls** (fresh ephemeral container + unique run dir; unique dir alone is insufficient) | **Requires additional controls** (unique dir + job termination; shared OS temp/state must be verified) | **Unresolved** |
| 11 | Post-run file/process persistence | **Mitigated with specified controls** (`--rm` + explicit backend `rm -f`/kill verification and orphan sweep) | **Mitigated with specified controls** (`KILL_ON_JOB_CLOSE` + verified directory deletion) | **Unresolved** |
| 12 | Main DB / internal service access | **Mitigated with specified controls** (`--network=none` + no DB/app mounts + localhost firewall/isolation) | **Requires additional controls** (no network capability + strict DB path ACLs + localhost port isolation) | **Unresolved** |

---

## 6. Minimum Execution-Worker Requirements (Technology-Independent)

1. Separate worker boundary from the main backend process (`SEC-001`).
2. Unique, disposable working directory per execution (`SEC-002`).
3. Size-bounded source-code and stdin transfer.
4. No unrestricted host filesystem access or mounted secrets/sockets (`SEC-002`).
5. Network disabled by default (`SEC-002`).
6. Hard wall-clock compile and execution timeouts (`SEC-003`).
7. Memory, CPU, disk-write, and process-count limits (`SEC-003`).
8. Output (stdout/stderr) byte-size caps with explicit truncation status (`SEC-003`).
9. Controlled child-process creation and verified process-tree termination on cancel/timeout (`SEC-003`).
10. Verified cleanup of temporary files/containers after success, failure, or timeout (`SEC-003`).
11. Complete isolation between consecutive execution jobs.
12. Normalized structured result contract (`status`, `compile_ok`, `exit_code`, `stdout`, `stderr`, `duration_ms`, `timed_out`, `limit_exceeded`).
13. Accurate compiler (`g++`, `javac`) and runtime (`python`, `java`) diagnostic capture.
14. Privacy-aware logging (no student secrets or unrelated host data).
15. Graceful failure handling when the worker/runtime is unavailable.
- **Language Images/Toolchains:** C++ (`g++`), Python (`python3`), and Java (`openjdk` in Phase 12) can use dedicated minimal images or one shared educational runner image behind the same adapter.

---

## 7. Comparison Matrix

*Note: All RAM figures below are **unmeasured external estimates**, not measurements from this computer.*

| Criterion | Docker (WSL2) | Podman (WSL2) | Windows Sandbox | WSL2 Custom Worker | Native (AppContainer + Job Obj) | Dedicated VM |
|---|---|---|---|---|---|---|
| **Win 11 Home Compat** | Yes (WSL2) | Yes (WSL2) | **No** (Pro+) | Yes (WSL2) | Yes (Native) | Yes |
| **Isolation Strength** | High (shared WSL2 kernel) | High (shared WSL2 kernel) | High (GUI VM) | Low–Mod | Unverified (shared Win kernel) | Very High |
| **RAM Overhead (Est.)** | ~1.5–2+ GiB *(unmeasured)* | ~0.8–1.5 GiB *(unmeasured)* | ~1.5–2+ GiB *(unmeasured)* | ~0.5–1 GiB *(unmeasured)* | <50 MiB *(unmeasured)* | ~2–4+ GiB *(unmeasured)* |
| **C++ / Python / Java** | Excellent | Excellent | Manual | Good | Complex toolchain ACLs | Good |
| **Offline Operation** | Yes | Yes | Yes | Yes | Yes | Yes |
| **Network Control** | `--network=none` | `--network=none` | Config XML | Requires `netns` | AppContainer | Virtual NIC |
| **Filesystem Protection** | `--read-only` + mount | `--read-only` + mount | Disposable VHD | Needs `/mnt` disabled | AppContainer + ACLs | VM disk |
| **Limits & Cleanup** | cgroups + `--rm` + sweep | cgroups + `--rm` + sweep | Slow close | Needs cgroups/rlimits | Job Objects + dir rm | VM reset |
| **Concurrency** | Multi-container | Multi-container | Single | Multi-process | Multi-job | Single |
| **Implementation Complexity** | Low–Medium | Low–Medium | High (unsuitable) | High | High (needs prototype) | High |
| **Maintenance** | Low | Low | N/A | Medium | High | High |
| **Future Hosted Deploy** | **Excellent** (OCI) | **Excellent** (OCI) | None | Low | Low (Windows-only) | Low |

---

## 8. Recommended Practical Architecture

1. **Provisional Research Recommendation:** **WSL2-backed Linux container execution**, with **Podman** as the preferred candidate and **Docker Desktop** as an alternative, using hardened per-run containers (`--network=none`, `--read-only`, `--cap-drop=ALL`, `--memory`, `--cpus`, `--pids-limit`, non-root user, bounded `tmpfs`, verified cleanup). This is a **research recommendation, not an installation authorization**; the exact choice between Podman and Docker is not yet final.
2. **Native Windows Alternative:** Not an automatically approved fallback; if UEFI/BIOS VT-x or WSL2 proves unavailable, a Native Windows worker (`AppContainer` + `Restricted Token` + `Job Objects`) requires a **separate prototype and security review** before acceptance.
3. **Provisional MVP Concurrency Policy:** **1 execution at a time (sequential queue)** for the MVP. This does *not* guarantee acceptable memory consumption on 16 GB RAM alongside `qwen2.5-coder:7b` (`~4.22 GiB` delta); actual combined memory and security behavior must be validated during integration.
4. **Backend-to-Worker Contract:** Backend `CodeExecutionAdapter` sends a structured JSON request (language, source, stdin, timeouts, limits) to the worker and receives a normalized result; the backend owns persistence, learning-event emission (`INT-005`), and UI formatting.
5. **Java Support (Phase 12):** Adds a Java container image/stage (`javac` + `java`) behind the exact same `CodeExecutionAdapter` contract.

---

## 9. Risks and Unresolved Decisions

1. **Virtualization & WSL2 Readiness (`AMB-001`):** UEFI/BIOS VT-x and Windows `Virtual Machine Platform` status remain unverified.
2. **Combined RAM Pressure:** Running `qwen2.5-coder:7b` (`~4.22 GiB` delta, leaving `1.01 GiB` free in Stage 1) concurrently with a WSL2 container VM could trigger heavy swapping unless `.wslconfig` caps and sequential execution are tuned and tested.
3. **Podman vs. Docker Final Selection:** Deferred until WSL2 availability is confirmed.
4. **Native Windows Feasibility:** Unproven for multi-process C++/Python/Java toolchains under AppContainer.

---

## 10. Recommended Next Steps

1. Project Owner review of `AMB-001` (confirming UEFI/BIOS VT-x availability and authorizing a future controlled WSL2 + Podman/Docker setup check, placing VM/image storage on `D:`).
2. Complete remaining Phase 0 activities (Activity 7: Language Toolchains; Activity 8: Editor & Storage Strategy; Activity 9: Formal ADRs; Activity 10: Project-Wide NFR Acceptance Criteria).
3. Validate actual combined memory and container-hardening behavior in Phase 8 before Phase 9/11 integration.

---

## 11. Official Documentation References

*(All accessed `2026-12-06`; no container or sandbox features were executed locally.)*

1. Docker Desktop WSL 2 Backend: `https://docs.docker.com/desktop/features/wsl/`
2. Podman Desktop Windows Installation: `https://podman-desktop.io/docs/installation/windows-install`
3. Microsoft Learn — Job Objects: `https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects`
4. Microsoft Learn — Restricted Tokens: `https://learn.microsoft.com/en-us/windows/win32/secauthz/restricted-tokens`
5. Microsoft Learn — AppContainer Isolation: `https://learn.microsoft.com/en-us/windows/win32/secauthz/appcontainer-isolation`
