# Study Buddy — Language Toolchain and Version Selection

**Document ID:** `docs/P00-T08_LANGUAGE_TOOLCHAINS.md`  
**Phase / Activity:** Phase 0, Activity 7 (`P00-T08`)  
**Status:** **Research & Recommendation Complete — No Software Installed or Modified**  
**Date:** `2026-12-06`

---

## 1. Executive Summary

This document evaluates and recommends language toolchains and versions for **Study Buddy** across **C++** (MVP Required), **Python** (MVP Required — both backend runtime and student execution runtime), and **Java** (Phase 12 Preferred). Recommendations distinguish **host development tools** from **student-code execution tools** (which target Linux containers per the provisional `P00-T07` recommendation, while remaining adaptable if the final Phase 8 isolation mechanism changes).

- **C++:** **GCC 14 (`g++` 14.x)** targeting **`-std=c++20`** (with `-std=c++23` optional).
- **Python (Backend):** **Python 3.12** compatibility target; **standard Windows CPython `3.12.10`** selected (`DEC-02`, `2026-12-06`) for the initial Phase 1 backend `venv` (noting later 3.12 security releases are source-only).
- **Python (Student Execution):** **Python 3.12** (`python:3.12-slim` family) remains the provisional target for a future Linux container, subject to Phase 8 validation and image-digest pinning.
- **Java (Phase 12):** **Eclipse Temurin / OpenJDK 25 LTS** (`25.0.2` Oracle JDK already present on host; Temurin container integration deferred to Phase 12).

---

## 2. Current Environment Inventory

Verified via read-only PowerShell inspection on `2026-12-06`:

| Language / Tool | Executable Path | Verified Version | Host Status |
|---|---|---|---|
| **GCC (`gcc`)** | `C:\msys64\ucrt64\bin\gcc.exe` | `14.2.0` (MSYS2 UCRT64 Rev2) | Installed & accessible |
| **G++ (`g++`)** | `C:\msys64\ucrt64\bin\g++.exe` | `14.2.0` (MSYS2 UCRT64 Rev2) | Installed & accessible |
| **Clang / CMake** | — | — | `NOT_FOUND` |
| **Python 3.10** | `C:\Users\HISSAN\AppData\Local\Programs\Python\Python310\python.exe` | `3.10.0` | Installed & accessible |
| **Python 3.12** | `C:\msys64\ucrt64\bin\python.exe` | `3.12.7` | Installed & accessible |
| **Python 3.14** | `C:\Users\HISSAN\AppData\Local\Python\pythoncore-3.14-64\python.exe` | `3.14.3` | Installed & accessible |
| **Java (`java` / `javac`)** | `C:\Program Files\Common Files\Oracle\Java\javapath\java.exe` (and `javac.exe`) | `25.0.2` LTS (`2026-01-20`) | Installed & accessible (`JAVA_HOME` unset) |

---

## 3. C++ Toolchain Evaluation

- **Recommended Compiler & Standard:** **GCC 14 (`g++` 14.x)** with **`-std=c++20`** as the default educational standard (mature `libstdc++` support for concepts, ranges, `std::format`; `-std=c++23` available as an opt-in flag) ([GCC 14 Status](https://gcc.gnu.org/gcc-14/changes.html), accessed `2026-12-06`).
- **Host vs. Execution Separation:** The host's MSYS2 `g++ 14.2.0` is suitable for local developer sanity checks, but **must not** be assumed as the final student-code execution toolchain. Student C++ code should compile and run inside the Phase 8 isolated environment (provisionally a Linux container image such as `gcc:14` or Debian/Ubuntu with `g++ 14`).
- **Diagnostics & Offline Use:** `g++` provides clear line/column diagnostics (`-Wall -Wextra`) for Coding Lab (`FR-101`) and works fully offline once the container image or toolchain is present.

---

## 4. Python Backend Runtime Evaluation

- **Lifecycle Context (Accessed `2026-12-06`):**
  - **Python 3.10** reached **end-of-life (EOL) on October 1, 2026** ([Python Devguide](https://devguide.python.org/versions/)).
  - **Python 3.12** (latest security patch **`3.12.16`**, released **October 25, 2026**) is in security-fix mode with EOL in **October 2028** ([Python 3.12.16 Release](https://www.python.org/downloads/release/python-31216/)). **Important Windows limitation:** **Python 3.12.10** was the last full bugfix release of Python 3.12 with official Windows binary installers; later security releases (including `3.12.16`) are **source-only**.
  - **Python 3.14** (`3.14.3` released **February 3, 2026**; latest maintenance release **`3.14.10`** released **October 25, 2026**, superseding `3.14.8` as of `2026-12-06`) is in active bugfix mode with EOL in **October 2030** ([Python Source Releases](https://www.python.org/downloads/source/), [PEP 745](https://www.python.org/dev/peps/pep-0745/)).
- **Backend Target & Selected Distribution (`DEC-02`):** **Python 3.12** remains the compatibility target for FastAPI ([FastAPI Docs](https://fastapi.tiangolo.com/)), SQLAlchemy ([SQLAlchemy Docs](https://docs.sqlalchemy.org/)), and Alembic ([Alembic Docs](https://alembic.sqlalchemy.org/)). The Project Owner has selected **standard Windows CPython `3.12.10`** for the initial Phase 1 backend virtual environment (`venv`). Because later 3.12 security releases (including `3.12.16`) are source-only, future patch updates are a maintenance consideration rather than an unresolved Phase 1 selection. Python 3.14 is not adopted.
- **Host Note:** The existing `3.12.7` at `C:\msys64\ucrt64\bin\python.exe` is an MSYS2 build and is **not** equivalent to a standard CPython Windows installation (`AMB-003`).

---

## 5. Python Student Execution Runtime Evaluation

- **Recommended Version:** **Python 3.12 (`python:3.12-slim` container image family)** for student-submitted code execution.
- **Host vs. Container Distinction:** Unlike the Windows host backend (where `3.12.16` has no official Windows binary installer), the future Linux-container student execution runtime is **not** subject to the Windows installer limitation. Exact image selection and immutable digest pinning remain deferred to Phase 8.
- **Rationale:** Matches the backend's target Python generation, supports modern student syntax (match/case, type hints, f-strings), has minimal image size for offline caching, and runs cleanly inside the Phase 8 isolated worker.

---

## 6. Java Toolchain Evaluation (Phase 12 — Preferred)

- **Recommended Distribution & Version:** **Eclipse Temurin / OpenJDK 25 LTS** (preferred over Java 21 LTS due to its longer support runway on Adoptium's published support roadmap; GPLv2 with Classpath Exception, JCK-tested) ([Adoptium Support Roadmap](https://adoptium.net/support/), accessed `2026-12-06`).
- **Host vs. Execution Distinction:** The host's existing **Oracle JDK `25.0.2` LTS** (`JAVA_HOME` unset) is distinct from the future **Eclipse Temurin 25 LTS** Linux container image (`eclipse-temurin:25-jdk` family).
- **Timing:** **Defer Java execution integration to Phase 12** per the approved MVP scope; no Phase 0 installation or `JAVA_HOME` changes are required now.

---

## 7. Cross-Language Execution Architecture & Container Reproducibility

- All three languages (`g++`, `python3`, `javac`/`java`) plug into the same backend `CodeExecutionAdapter` contract (`SEC-001`–`SEC-003`), returning normalized `compile_ok`, `exit_code`, `stdout`, `stderr`, and `duration_ms`.
- **Container Image Reproducibility:** Tags such as `gcc:14`, `python:3.12-slim`, and `eclipse-temurin:25-jdk` are convenient version-family references that move as upstream images are updated. During Phase 8/12 implementation, Study Buddy must select and test a specific image version, **record its immutable image digest**, and update images deliberately through documented changes—without pretending an exact digest can be selected during this research-only activity.

---

## 8. Recommended Toolchain and Version Matrix

| Language | Project Role | Recommended Toolchain | Exact Version | Host Dev Req | Execution Env Req | Scope | Confidence | Outstanding Dependencies |
|---|---|---|---|---|---|---|---|---|
| **C++** | Student code | GCC (`g++`) | `14.x` (`-std=c++20`) | Optional (`14.2.0` installed) | Linux container `g++ 14` | **MVP** | High | Phase 8 isolation decision (`AMB-001`) |
| **Python** | Backend API | CPython (`venv`) | `3.12.10` (Win binary; `3.12` target) | Selected for Phase 1 `venv` (`DEC-02`) | Host/local server | **MVP** | High | Future source-only patch maintenance |
| **Python** | Student code | CPython | `3.12` (`python:3.12-slim` family; Linux container) | Not required on host | Linux container (Windows installer limit N/A) | **MVP** | High | Phase 8 isolation (`AMB-001`) & digest pinning |
| **Java** | Student code | Eclipse Temurin / OpenJDK | `25 LTS` | Optional (Oracle `25.0.2` installed) | Linux container `eclipse-temurin:25-jdk` | **Post-MVP** (Phase 12) | High | Phase 12 parity & Phase 8 |

---

## 9. Risks, Dependencies, and Deferred Decisions

1. **Future Python 3.12 Security-Update Maintenance (`DEC-02`):** `3.10.0`, `3.12.7` (MSYS2), and `3.14.3` coexist on the host; `DEC-02` selected standard Windows CPython `3.12.10` for the initial Phase 1 `venv`. Because later 3.12 security releases are source-only, future patch updates are a maintenance consideration.
2. **Isolation Dependency (`AMB-001`):** Containerized toolchains depend on Phase 8's isolation decision (WSL2 + Podman/Docker vs. Native Windows alternative).
3. **Final Stack ADR:** Backend Python version is tied to the Phase 0 Activity 9 stack decision.

---

## 10. Recommended Next Steps

Phase 0 is complete (`PASS` per `docs/P00-T12_PHASE0_EXIT_GATE_REVIEW.md`), and application implementation has **not** started. Next:
1. Await explicit Project Owner authorization to begin **Phase 1** (using Windows CPython `3.12.10` for the backend `venv`).
2. Defer Phase 8 container image digest pinning and Phase 12 Java integration to their owning phases.

---

## 11. Official Documentation References

*(All accessed `2026-12-06`)*
1. Python Developer's Guide — Status of Python Versions: `https://devguide.python.org/versions/`
2. Python 3.12.16 Release (Oct 25, 2026) & Release History: `https://www.python.org/downloads/release/python-31216/`
3. Python Source Releases: `https://www.python.org/downloads/source/`
4. PEP 745 — Python 3.14 Release Schedule: `https://www.python.org/dev/peps/pep-0745/`
5. GCC 14 Release Series — Changes & C++20/23 Support: `https://gcc.gnu.org/gcc-14/changes.html`
6. FastAPI Official Documentation: `https://fastapi.tiangolo.com/`
7. SQLAlchemy Official Documentation: `https://docs.sqlalchemy.org/`
8. Alembic Official Documentation: `https://alembic.sqlalchemy.org/`
9. Eclipse Adoptium Support Roadmap: `https://adoptium.net/support/`
10. Oracle Java SE Support Roadmap: `https://www.oracle.com/java/technologies/java-se-support-roadmap.html`
11. Docker Official Images (`gcc`, `python`, `eclipse-temurin`): `https://hub.docker.com/_/gcc`, `https://hub.docker.com/_/python`, `https://hub.docker.com/_/eclipse-temurin`
