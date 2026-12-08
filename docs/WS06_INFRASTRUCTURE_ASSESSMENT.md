# WS-06-T01 — Sandbox Infrastructure Assessment

**Document ID:** `docs/WS06_INFRASTRUCTURE_ASSESSMENT.md`  
**Task:** `WS-06-T01` — Sandbox Infrastructure Assessment and Java Integration Plan  
**Starting Commit:** `2928360`  
**Inspection Date:** `2026-12-08`  
**Status:** **Assessment Complete — No System Software Installed or Modified**

---

## 1. Host Environment Inspection (`2026-12-08`)

All findings below were gathered via read-only PowerShell inspection without modifying Windows features, BIOS/UEFI settings, or installed software.

### 1.1 Operating System, Hardware & RAM
- **OS:** `Microsoft Windows 11 Home`, Version `10.0.26300`, Build `26300`, `64-bit`
- **BIOS:** `LENOVO LTCN44WW, 4/1/2026`
- **CPU:** `13th Gen Intel(R) Core(TM) i7-13620H` (`10` physical cores / `16` logical processors)
- **RAM:** `15.70 GiB` total visible | `5.08 GiB` free at inspection time

### 1.2 Virtualization Support (`AMB-001`)
- `Win32_ComputerSystem.HypervisorPresent`: `True`
- `Win32_Processor.VirtualizationFirmwareEnabled`: `False`
- `Win32_Processor.VMMonitorModeExtensions`: `False`
- `Win32_Processor.SecondLevelAddressTranslationExtensions`: `False`
- `systeminfo` (`Hyper-V Requirements`): `A hypervisor has been detected. Features required for Hyper-V will not be displayed.`

**Assessment:** On Windows 11 Home, when the Windows hypervisor layer (such as Virtualization-Based Security / Core Isolation) is active, the host OS runs in the root partition under the hypervisor. This commonly causes WMI `VirtualizationFirmwareEnabled`, `VMMonitorModeExtensions`, and `SecondLevelAddressTranslationExtensions` to report `False` even when Intel VT-x is enabled in UEFI/BIOS. Therefore, hardware virtualization and `Virtual Machine Platform` readiness remain **unverified (`AMB-001`)** until controlled WSL2 installation and verification are authorized.

### 1.3 WSL2 & Container Runtime Status
- **WSL2:** `C:\Windows\system32\wsl.exe` stub exists, but `wsl --status` and `wsl --version` both report: *The Windows Subsystem for Linux is not installed.*
- **`.wslconfig`:** `%USERPROFILE%\.wslconfig` does **not** exist (`False`).
- **Podman:** `NOT_FOUND` (`Podman Desktop.exe`: `False`).
- **Docker:** `NOT_FOUND` (`Docker Desktop.exe`: `False`).
- **Windows Sandbox:** Unsupported on Windows 11 Home (`WindowsSandbox.exe` absent).

### 1.4 Disk Space & Storage Constraints
| Drive | Used (GB) | Free (GB) | Notes |
|---|---:|---:|---|
| `C:` | `146.16` | `49.26` | OS drive; constrained headroom for large VM disks/images |
| `D:` | `52.12` | `227.17` | Preferred bulk storage drive (`D:\OllamaModels` already resides here) |
| `M:` | `0.02` | `0.13` | Not suitable for VM/image storage |

**Constraint:** Placing WSL2 virtual disks (`ext4.vhdx`) and container image stores on `C:` would consume ~10% of remaining free space (`49.26 GB`). All WSL2/Podman VM disks and OCI image layers should be placed on `D:` (`227.17 GB` free).

### 1.5 Existing Host Toolchains vs. Execution Configuration
| Toolchain | Host Path & Version | Role & Separation Rule |
|---|---|---|
| **Python (Backend)** | `%LOCALAPPDATA%\StudyBuddy\venv\Scripts\python.exe` (`Python 3.12.10` via `py -3.12`) | **Backend FastAPI runtime only.** Note: bare `python` on `PATH` resolves to `Python 3.10.0` (`AppData\Local\Programs\Python\Python310\python.exe`). |
| **Python (Student)** | Not executed on host | Must run inside isolated Linux container (`python:3.12-slim` family, digest-pinned). |
| **GCC / G++ (Host)** | `C:\msys64\ucrt64\bin\{g++,gcc}.exe` (`14.2.0`, MSYS2 UCRT64 Rev2) | **Host dev-only.** Never invoked by Study Buddy for student code. |
| **C++20 (Student)** | Not executed on host | Must compile & run inside isolated Linux container (`gcc:14` family, `-std=c++20`, digest-pinned). |
| **Java (Host)** | `C:\Program Files\Common Files\Oracle\Java\javapath\{java,javac}.exe` (Oracle JDK `25.0.2` LTS, `2026-01-20`, `JAVA_HOME` unset) | **Host-only.** Distinct from future student execution container (`eclipse-temurin:25-jdk` family). |

---

## 2. Audit of Current `ContainerExecutionAdapter`, Settings, Tests & Docs

### 2.1 Files Audited
- **Execution & Services:** `backend/app/services/execution_adapter.py`, `backend/app/services/coding_lab_service.py`, `backend/app/services/practical_challenge_service.py`
- **APIs & Config:** `backend/app/api/coding_lab.py`, `backend/app/api/challenges.py`, `backend/app/api/settings.py`, `backend/app/config.py`, `.env.example`
- **Tests:** `backend/tests/test_execution_adapter.py`, `backend/tests/test_coding_lab_api.py`, `backend/tests/test_ws05_practical_challenges.py`, `backend/tests/test_settings_preferences_api.py`
- **Docs:** `docs/P00-T07_CODE_EXECUTION_ISOLATION_EVALUATION.md`, `docs/P00-T08_LANGUAGE_TOOLCHAINS.md`, `docs/CODING_LAB_DESIGN.md`, `docs/DECISIONS.md`

### 2.2 Verified Existing Security Guarantees
1. **Out-of-process boundary:** `ContainerExecutionAdapter` invokes `subprocess.Popen(..., shell=False)`; student code never runs inside the FastAPI host process.
2. **Fail-closed unavailability:** When neither `podman` nor `docker` is detected, `check_status()` returns `available=False` and `execute()` returns `status="sandbox_unavailable"`.
   - `POST /api/coding-lab/execute` records a `coding.execution.attempted` event (`outcome_status="unavailable"`) and raises `503 SANDBOX_UNAVAILABLE`.
   - `POST /api/challenges/sessions/{id}/submit` records `outcome_status="draft_unexecuted"` (`is_correct=False`) with zero passing mastery.
3. **Input & output bounds:** Enforces `MAX_CODE_BYTES = 32_768`, `MAX_STDIN_BYTES = 4_096`, `MAX_OUTPUT_CHARS = 65_536` via bounded daemon reader threads (`_read_bounded_stream`).
4. **Container hardening flags:** `_base_container_cmd()` passes `--rm`, `-i`, `--network=none`, `--read-only`, `--cap-drop=ALL`, `--memory=256m`, `--cpus=1.0`, `--pids-limit=64`, `--user=65534:65534`, `--tmpfs /tmp:rw,exec,nosuid,size=64m`, and `-v <temp_dir>:/workspace:ro`.
5. **Hidden test privacy:** `practical_challenge_service.py` never returns hidden test inputs or expected outputs in `GET /api/challenges`, `POST /api/challenges/sessions`, `GET /api/challenges/sessions/{id}`, or `POST /api/challenges/sessions/{id}/submit` (returning only `hidden_test_count`, `hidden_passed`, and `hidden_total`).
6. **Read-only runtime status:** `GET /api/settings/runtime` reports `sandbox_available`, `sandbox_runtime`, and `sandbox_isolation_enforced=True` without exposing host filesystem secrets or allowing UI mutation.

### 2.3 Hardening & Production Gaps Identified in `ContainerExecutionAdapter`
Before enabling live execution in `WS-06-T03`, the following **8 concrete gaps** must be resolved:

| # | Current Gap in `execution_adapter.py` | Required Fix for Live Execution (`WS-06-T03`) |
|---|---|---|
| 1 | `_detect_runtime()` / `check_status()` only calls `shutil.which()`. If `podman` is installed but `podman machine` is stopped or images are missing offline, `check_status()` would report `available=True`. | Verify live runtime health (`<runtime> info --format ...` with bounded timeout) and confirm pinned images exist locally (`<runtime> image exists <digest>`). |
| 2 | On `TimeoutExpired`, `_run_subprocess()` calls `proc.kill()`, which only kills the Windows CLI wrapper (`podman.exe`/`docker.exe`) and can leave an orphan container running inside WSL2. | Assign deterministic `--name sb_exec_<uuid>` and `--label study_buddy.exec=true`; run `<runtime> rm -f <name>` on timeout/exception and sweep stale `study_buddy.exec=true` containers on startup. |
| 3 | Missing `--memory-swap=<same>` (containers can spill into swap) and `--security-opt=no-new-privileges:true`. | Add `--memory-swap=<memory>` (disabling swap) and `--security-opt=no-new-privileges:true` to `_base_container_cmd()`. |
| 4 | No concurrency gate: concurrent `/api/coding-lab/execute` or challenge runs can spawn parallel containers on `15.70 GiB` RAM alongside Ollama. | Enforce a 1-execution-at-a-time sequential gate (`threading.Semaphore(1)` / bounded queue) per `ADR-005` and `CODING_LAB_DESIGN.md`. |
| 5 | C++ compiles **twice** (`compile_cmd` then `g++ ... && /tmp/main` inside `RUN_TIMEOUT_SECONDS = 5.0`), doubling compile time and risking false `run` timeouts. | Compile once into a temporary build dir (or single-container session), then execute the compiled binary under `RUN_TIMEOUT_SECONDS`. |
| 6 | `practical_challenge_service.py` calls `execute()` per test case, which would re-compile C++ (and Java) for every visible + hidden test case. | Add a batch/compiled-artifact execution path (`compile` once, then run each test case in a fresh ephemeral `--network=none` container). |
| 7 | Image names (`gcc:14`, `python:3.12-slim`) are mutable tags hardcoded in `execution_adapter.py`, with no `backend/app/config.py` settings. | Pin immutable `repo@sha256:...` digests and externalize bounded sandbox configuration in `backend/app/config.py`. |
| 8 | Windows `tempfile.TemporaryDirectory()` bind-mount path translation (`C:\Users\...:/workspace:ro`) and `65534:65534` read permissions across WSL2 DrvFs are untested. | Validate bind-mount path conversion and non-root read permissions in `WS-06-T02` before enabling `WS-06-T03`. |

---

## 3. Sandbox Architecture Assessment & Recommendation

### 3.1 Route Comparison
| Option | Win 11 Home | Security Boundary | RAM Overhead (Est.) | Alignment & Verdict |
|---|---|---|---|---|
| **WSL2 + Podman (CLI)** | Yes | Hardened OCI Linux containers inside WSL2 VM (`--network=none`, `--read-only`, `--cap-drop=ALL`, non-root) | `~0.8–1.5 GiB` (no GUI daemon; stoppable via `podman machine stop`) | **Recommended (Preferred)** — Apache 2.0, daemonless/rootless inside VM, matches `ADR-005`. |
| **WSL2 + Docker Desktop** | Yes | Hardened OCI Linux containers inside WSL2 VM | `~1.5–2+ GiB` (persistent GUI + daemon) | **Approved Alternative** — Use only if Podman hits a WSL2 blocker; commercial license terms apply. |
| **Windows Sandbox** | **No** (Pro+) | Hyper-V GUI VM | `~1.5–2+ GiB` | **Rejected** — Unsupported on Windows 11 Home. |
| **WSL2 Direct (No Containers)** | Yes | Shared Linux userland + `/mnt/c`, `/mnt/d` exposure | `~0.5–1 GiB` | **Rejected** — Insufficient isolation (`P00-T07`). |
| **Native Windows (`AppContainer`)** | Yes | Unprototyped Windows ACLs for multi-process toolchains | `<50 MiB` | **Not Approved** — Would require separate security prototype (`ADR-005`). |
| **Host `subprocess`** | Yes | None | Negligible | **Prohibited** — Violates `SEC-001` and `AGENTS.md`. |

### 3.2 Justification for WSL2 + Podman
1. **Lowest VM RAM footprint among container routes:** On a `15.70 GiB` machine running `qwen2.5-coder:7b` (`~4.22 GiB` RAM delta in `P00-T06`), avoiding Docker Desktop's persistent GUI/daemon overhead is critical.
2. **Rootless, daemonless container execution:** Podman runs containers without a privileged host daemon socket, reducing container-escape blast radius.
3. **Full OCI compatibility:** Identical `run` CLI flags and digest-pinned OCI images work across Podman and Docker (`ContainerExecutionAdapter` already supports both).

---

## 4. Runtime Images, Resource Limits & Mandatory Safeguards

### 4.1 Language Runtime Specifications
All images must be pulled once during `WS-06-T02` and pinned by **immutable `sha256` digest** in `backend/app/config.py`.

| Language | Base Image Family | Compile Command | Run Command | Memory / Swap | CPUs | PIDs | `/tmp` `tmpfs` | Timeouts (Compile / Run) |
|---|---|---|---|---|---|---|---|---|
| **Python 3.12** | `python:3.12-slim` | N/A | `python3 -I /workspace/main.py` | `256m` / `256m` | `1.0` | `64` | `rw,noexec,nosuid,size=64m` | N/A / `5.0s` |
| **C++20 (GCC 14)** | `gcc:14` | `g++ -std=c++20 -O2 -Wall -Wextra /workspace/main.cpp -o /tmp/main` | `/tmp/main` | `256m` (`384m` compile ceiling) / equal | `1.0` | `64` | `rw,exec,nosuid,size=64m` | `10.0s` / `5.0s` |
| **Java 25 LTS** | `eclipse-temurin:25-jdk` | `javac -J-Xmx256m -J-XX:ActiveProcessorCount=1 -J-XX:+UseSerialGC -d /tmp/classes /workspace/Main.java` | `java -Xmx192m -Xms32m -XX:ActiveProcessorCount=1 -XX:+UseSerialGC -XX:MaxMetaspaceSize=64m -Djava.io.tmpdir=/tmp -cp /tmp/classes Main` | `384m` (`512m` ceiling) / equal | `1.0` | `128` | `rw,noexec,nosuid,size=64m` | `15.0s` / `6.0s` |

**Java Version Rationale:** `eclipse-temurin:25-jdk` (OpenJDK 25 LTS, GPLv2+CPE, JCK-tested) matches `ADR-006` and the host's Oracle JDK `25.0.2` LTS generation while remaining 100% isolated from the host JDK. Note that Java requires `--pids-limit=128` (higher than Python/C++'s `64`) for JVM GC/JIT/signal threads and explicit `-Xmx192m` + `-XX:+UseSerialGC` so the JVM respects the `384m` container cgroup ceiling without OOM-killing.

### 4.2 Mandatory Safeguards Verification Matrix
| Safeguard | Enforcement Mechanism |
|---|---|
| **No network access** | `--network=none` on every compile and run container. |
| **Strict CPU, memory, PID, time, size limits** | `--cpus=1.0`, `--memory` + `--memory-swap` equal, `--pids-limit=64` (`128` Java), `10s–15s` compile / `5s–6s` run hard timeouts, `32 KB` code / `4 KB` stdin / `64 KB` stdout+stderr caps. |
| **No host filesystem access beyond controlled workspace** | `--read-only` rootfs, `-v <ephemeral_run_dir>:/workspace:ro` (or `:ro` compiled artifact dir), bounded `64m` `tmpfs` for `/tmp`. Never mount host user folders, `%LOCALAPPDATA%\StudyBuddy`, `.env`, or runtime sockets. |
| **Non-root execution** | `--user=65534:65534` and `--security-opt=no-new-privileges:true`. |
| **No privileged containers** | Never pass `--privileged`; always pass `--cap-drop=ALL`. |
| **Fail-closed when unavailable** | `check_status()` probes live runtime + local image digests; returns `sandbox_unavailable` (`503` in Coding Lab, `draft_unexecuted` in Practical Challenges). |
| **No student code in FastAPI host process** | All execution runs via `ContainerExecutionAdapter` out-of-process CLI into WSL2 container. |
| **Hidden challenge tests never exposed to browser** | `expected_answer_json` stays backend-only; API returns only `hidden_test_count`, `hidden_passed`, `hidden_total`. |

---

## 5. System-Level Installation Requirements, Disk & RAM Budget

*(Do **not** execute these steps until Project Owner approval is granted.)*

### 5.1 Ordered Installation Steps (Owner-Approved Phase `WS-06-T02`)
1. **Verify UEFI/BIOS Virtualization (only if Step 2 fails):** Confirm Intel VT-x is enabled in Lenovo BIOS (`LTCN44WW`).
2. **Install WSL2:** Run `wsl --install --no-distribution` in an elevated PowerShell and reboot Windows. Verify `wsl --status` reports WSL 2 default version.
3. **Configure `.wslconfig` RAM Cap:** Create `%USERPROFILE%\.wslconfig` before starting any container VM:
   ```ini
   [wsl2]
   memory=2GB
   processors=2
   swap=1GB
   ```
   *(Protects `15.70 GiB` host RAM when running alongside Ollama `qwen2.5-coder:7b`.)*
4. **Install Podman (CLI-only preferred):** Install Podman for Windows and configure `podman machine` VM disk and image storage on **`D:`** (e.g., `D:\PodmanData`) rather than `C:`.
5. **Initialize & Start Podman Machine:** `podman machine init --cpus 2 --memory 2048 --disk-size 20` (targeting `D:`), then `podman machine start`.
6. **Pull & Digest-Pin Runtime Images (Offline Cache):**
   - `podman pull docker.io/library/python:3.12-slim`
   - `podman pull docker.io/library/gcc:14`
   - `podman pull docker.io/library/eclipse-temurin:25-jdk`
   - Record immutable `sha256` digests (`podman image inspect --format '{{.RepoDigests}}' ...`) into `backend/app/config.py`.
7. **Smoke-Verify Hardened Flags:** Test `--network=none`, `--read-only`, `--cap-drop=ALL`, `--user=65534:65534`, DrvFs bind-mount readability, and `rm -f` cleanup for Python, C++20, and Java 25.

### 5.2 Approximate Disk Requirements (on `D:`, `227.17 GB` Free)
| Component | Approximate Disk Usage |
|---|---:|
| WSL2 kernel + Podman Machine base rootfs (`ext4.vhdx`) | `~1.0 – 1.5 GB` |
| `python:3.12-slim` OCI image | `~150 MB` |
| `gcc:14` OCI image | `~1.4 – 1.6 GB` |
| `eclipse-temurin:25-jdk` OCI image | `~450 – 550 MB` |
| Podman overlay/build/log headroom | `~1.5 – 2.0 GB` |
| **Total Estimated Footprint** | **`~4.5 – 5.8 GB`** |

---

## 6. Blockers, Risks & Recommended WS-06 Implementation Sequence

### 6.1 Blockers & Risks
| ID | Blocker / Risk | Severity | Mitigation |
|---|---|---|---|
| `AMB-001` | WMI virtualization flags masked by Windows hypervisor; VT-x/WSL2 readiness unverified. | **High** | Controlled `wsl --install` check in `WS-06-T02`; verify BIOS VT-x if `wsl` reports virtualization disabled. |
| `RISK-RAM` | `15.70 GiB` total RAM (`5.08 GiB` free at rest) shared between Windows, Ollama `qwen2.5-coder:7b` (`~4.22 GiB` delta), and WSL2 Podman VM. | **High** | Cap `.wslconfig` at `2GB`, enforce sequential `Semaphore(1)` execution, use SerialGC + `-Xmx192m` for Java, and benchmark combined RAM in `WS-06-T03`. |
| `RISK-DISK` | `C:` has only `49.26 GB` free. | **Medium** | Place Podman machine disk and image storage on `D:` (`227.17 GB` free). |
| `RISK-ORPHAN` | `proc.kill()` on timeout leaves container running inside WSL2. | **Medium** | Deterministic `--name` + `podman rm -f` on timeout/finally + startup orphan sweep. |
| `RISK-DRVFS` | Windows temp dir bind-mount permissions with `--user=65534:65534`. | **Medium** | Verify `icacls` / WSL2 DrvFs read permissions in `WS-06-T02` smoke test. |

### 6.2 Recommended Implementation Sequence
1. **`WS-06-T01` (Current):** Sandbox infrastructure assessment & Java integration plan (**Complete — awaiting approval**).
2. **`WS-06-T02` (System Setup & Smoke Verification):** Owner-approved WSL2 + `.wslconfig` + Podman on `D:` + digest-pinned image pulls (`python:3.12-slim`, `gcc:14`, `eclipse-temurin:25-jdk`).
3. **`WS-06-T03` (Adapter Hardening & Live Python/C++ Verification):** Fix the 8 gaps in `ContainerExecutionAdapter` (daemon/image check, orphan `rm -f`, `--memory-swap`, `no-new-privileges`, `Semaphore(1)`, single-compile multi-test runner), verify live Python & C++20 execution + combined RAM with Ollama.
4. **`WS-06-T04` (Java Backend & Migration):** Alembic `0012_java_language_support`, `ContainerExecutionAdapter` Java 25 support, `curriculum_seed.py` Java topics/questions/challenges, `cross_language_service` / `analytics_service` / `revision_service` 3-language support.
5. **`WS-06-T05` (Java Frontend & CodeMirror):** Install `@codemirror/lang-java` (offline), update `CodeMirrorEditor.tsx`, `workspaceState.ts`, `CodingLabPage.tsx`, `CrossLanguagePage.tsx`, `AnalyticsPage.tsx`, `RevisionPage.tsx`, `SettingsPage.tsx`, etc.
6. **`WS-06-T06` (WS-06 Exit Gate):** Full backend/frontend automated suites, live container execution verification for Python/C++/Java, live Chrome E2E & privacy audit. *(AI Code Analyzer remains deferred.)*


---

## 7. WS-06-T02 Live Setup & Verification Results (`2026-12-08`)

Owner-approved WSL2 + Podman infrastructure installation and verification completed on `2026-12-08`. **Application code remains untouched and fail-closed until `WS-06-T03`.**

### 7.1 Installed Versions & Operational Status
- **WSL:** `3.0.5.0` | **Kernel:** `6.18.58.1-1` | **Default Version:** `2`
- **Virtualization Services:** `WSLService: Running (Automatic)`, `hvhost: Running (Manual)`, `vmcompute: Manual` (active when WSL2 VM runs); no pending Windows reboot.
- **Podman CLI:** `podman version 5.8.10` (`C:\Program Files\RedHat\Podman\podman.exe`, added to Machine `PATH`).
- **WSL Distribution:** `podman-machine-default` (WSL2, Fedora-based Podman Machine OS `quay.io/podman/machine-os:5.8`), `PID 1 = /init`.

### 7.2 Storage Location & Disk Usage
- **Moved VM Storage to `D:`:** Initial `podman machine init` created `ext4.vhdx` under `C:\Users\HISSAN\.local\share\containers\podman\machine\wsl\wsldist\podman-machine-default`. Moved via `wsl --manage podman-machine-default --move D:\Podman\wsldist\podman-machine-default` and verified `HKCU:\Software\Microsoft\Windows\CurrentVersion\Lxss\*` `BasePath = D:\Podman\wsldist\podman-machine-default`.
- **Container Image Store:** `/var/lib/containers/storage` inside `D:\Podman\wsldist\podman-machine-default\ext4.vhdx` (`3.17 GB` actual `.vhdx` size after pulling all 3 images and pruning unused rootless cache).
- **Disk Usage After T02:**
  - `C:`: `146.24 GB` used / **`49.18 GB` free** (vs. `49.28 GB` pre-T02; OS drive preserved).
  - `D:`: `55.30 GB` used / **`224.00 GB` free** (vs. `227.17 GB` pre-T02; `+3.18 GB` for VM + all 3 images).

### 7.3 Resource Configuration & Justification (`%USERPROFILE%\.wslconfig` + Podman Machine)
- **`%USERPROFILE%\.wslconfig`:**
  ```ini
  [wsl2]
  memory=2GB
  processors=2
  swap=1GB
  ```
- **Podman Machine:** `cpus=2`, `memory=2048 MiB` (`1906 MiB` visible inside Linux VM), `disk-size=20 GiB`.
- **Empirical Justification:**
  - Inside the `2 GB` VM, idle/post-test Linux memory used was `388–414 MiB` (`1491–1517 MiB` available, `0–1 MiB` swap used).
  - All 3 toolchains (Python `3.12.16`, `g++ 14.4.0 -std=c++20 -O2`, and Java `25.0.5.1` `javac` + `java -Xmx192m`) compiled and ran cleanly inside `2 GB` VM RAM.
  - On the `15.70 GiB` host, free RAM was `6.38 GiB` with Podman running and **`1.91 GiB` free** when `qwen2.5-coder:7b` was loaded in Ollama simultaneously with a running Java 25 container. Raising `.wslconfig` to `3–4 GB` would risk host memory starvation/swapping during concurrent Ollama inference, so **`memory=2GB` / `processors=2` / `swap=1GB` is justified and retained**.

### 7.4 Rootful-in-VM Requirement (Important Finding)
- Initial testing in Podman's default `rootless` WSL2 mode failed for every resource-limited container with:
  `crun: open 'memory.max' for writing: No such file or directory`
  because WSL2 uses `/init` as `PID 1` (`CgroupManager=cgroupfs`), so unprivileged `user` (UID 1000) lacks delegated cgroup v2 `memory`/`cpu`/`pids` controllers.
- **Resolution:** Switched the Podman VM to `podman machine set --rootful` (`Rootless=false` *inside the isolated WSL2 VM*, while **all containers still run non-root** as `--user=65534:65534`, `--cap-drop=ALL`, `--security-opt=no-new-privileges:true`, `--network=none`, `--read-only`). Cgroup v2 enforcement (`memory.max`, `memory.swap.max`, `pids.max`, `cpu.max`) now works cleanly.

### 7.5 Verified Runtime Images, Immutable Digests & Smoke Tests
| Language | Image Tag | Immutable RepoDigest (`sha256`) | Image Size | Verified Version & Smoke Test |
|---|---|---|---|---|
| **Python 3.12** | `docker.io/library/python:3.12-slim` | `docker.io/library/python@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016` *(index: `4a68d3169325c47e1bafbb86425220f03fbdff6f079a419e8d39407183288217`)* | `124 MB` | `Python 3.12.16` — `python-smoke-ok 3.12.16` (`256m`, `pids=64`, exit `0`) |
| **C++20 (GCC 14)** | `docker.io/library/gcc:14` | `docker.io/library/gcc@sha256:6c530332472c90f01c645c37b849518d5d26e450ff7812d49ace44fade708727` *(index: `089b7840f4a38eb08cc15f3846c98047a67bc0dcad7cb1d4eeffb37108639f85`)* | `1.56 GB` | `g++ (GCC) 14.4.0` — `cpp20-smoke-ok size=3` (`256m`, `pids=64`, exit `0`) |
| **Java 25 LTS** | `docker.io/library/eclipse-temurin:25-jdk` | `docker.io/library/eclipse-temurin@sha256:eb239215d8ac266fa3bee3a79b24274dcfb53ce7e762d24d2147685435b1aaec` *(index: `9732b1c9dff273bc6957727651d8ec17d8d9fd961d774539c54f5f67b0a54db6`)* | `429 MB` | `javac 25.0.5.1` / `openjdk 25.0.5.1` — `java25-smoke-ok 25.0.5.1` (`384m`, `pids=128`, exit `0`) |

### 7.6 Security, DrvFs & Ollama Coexistence Verification
- **Network Disabled (`--network=none`):** `socket.create_connection(("1.1.1.1", 80), timeout=2)` failed with `OSError: [Errno 101] Network is unreachable`.
- **Non-Root & Capabilities:** `uid=65534 gid=65534`, `CapEff: 0000000000000000`, `NoNewPrivs: 1`.
- **Cgroup v2 Limits & OOM Kill:** Verified `memory.max: 268435456` (`256m`), `memory.swap.max: 0`, `pids.max: 64`, `cpu.max: 100000 100000`. Allocating `300 MB` in `256m` container terminated with exit code **`137`** (OOM killed).
- **Orphan Cleanup:** Background container `--name sb_test_timeout --label study_buddy.exec=true` force-removed with `podman rm -f`; `podman ps -a --filter label=study_buddy.exec=true` returned `[]`.
- **D: Bind-Mount & DrvFs Behavior:** Mounted `D:\StudyBuddySandbox\...:/workspace:ro`. Inside the container, DrvFs presents files with synthetic `1000:1000` ownership and `0777` (`drwxrwxrwx` / `-rwxrwxrwx`) mode bits, **so POSIX mode bits alone do not restrict writes**; security relies on the kernel **`:ro` bind-mount flag** and `--read-only` rootfs. Verified `65534:65534` can read `/workspace`, **cannot** write `/workspace/fail.txt` (`OSError: Read-only file system`), **cannot** write `/fail_root.txt` (`OSError: Read-only file system`), and `/mnt` inside the container is empty (`[]`).
- **Ollama Coexistence:** With `podman-machine-default` running (`6.38 / 15.70 GiB` host free), `qwen2.5-coder:7b` responded `OK` in `12.48s` (`1.91 / 15.70 GiB` host free while loaded), and a concurrent Java 25 container compiled & ran (`exit 0`) with `1491 MiB` free inside WSL2.

### 7.7 Operational Limitations & Recovery Commands
- **Ephemeral Subshell Keepalive Note:** On Windows, starting `podman machine start` inside a short-lived non-interactive subshell whose process tree is reaped on exit terminates `gvproxy.exe` / WSL keepalive. Start `podman machine start` from a persistent process/service or let `WS-06-T03` manage lifecycle cleanly; note `win-sshproxy.exe` Docker API forwarding exited `0` during start (not needed because Study Buddy uses `podman` CLI directly).
- **Startup / Stop / Recovery Commands:**
  - Start VM: `podman machine start`
  - Stop VM (reclaim ~1.5 GB RAM): `podman machine stop`
  - Emergency WSL reset: `wsl --shutdown` then `podman machine start`
  - Check status & images: `podman machine list` and `podman images --digests`


---

## 8. WS-06-T03 Hardening & Live Adapter Verification (`2026-12-08`)

- **All 8 `WS-06-T01` Adapter Gaps Resolved in `backend/app/services/execution_adapter.py` & `backend/app/config.py`:**
  1. `check_status()` probes live `<runtime> info` and `<runtime> image exists <digest>` per language.
  2. Deterministic `--name sb_exec_<uuid12>`, `--label study_buddy.exec=true`, and `podman rm -f -t 0` immediate `SIGKILL` cleanup on timeout/exception + `cleanup_orphan_containers()`.
  3. `--memory-swap=<memory>` and `--security-opt=no-new-privileges:true` enforced alongside `--network=none`, `--read-only`, `--cap-drop=ALL`, `--user=65534:65534`.
  4. `_EXECUTION_SEMAPHORE = threading.Semaphore(1)` serializes container runs.
  5. Removed duplicate C++ compilation; `g++` runs directly without `sh -c` or `chmod` (DrvFs `/build` already permits `65534:65534` execution).
  6. `execute_batch()` compiles C++20 and Java 25 once per submission and runs each test case in a fresh ephemeral `--network=none` container.
  7. Verified `WS-06-T02` SHA-256 digests externalized in `backend/app/config.py`.
  8. Live `ContainerExecutionAdapter` verified on Windows + WSL2 + Podman for Python 3.12, C++20, and Java 25 (`0` orphans, fail-closed when VM stopped).
