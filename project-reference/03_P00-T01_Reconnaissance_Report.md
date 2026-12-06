# **P00-T01 Reconnaissance Report — Study Buddy**

### **A. Workspace Overview**

- **Workspace path:** `c:/Users/HISSAN/OneDrive/Desktop/Study Buddy AI Project`
- **Existence and accessibility:** Exists and is accessible (`Test-Path -LiteralPath` returned `True`).
- **Directory contents and state:** **Completely empty** (`Get-ChildItem -LiteralPath ... -Force` returned 0 items, including hidden files).
- **Existing project artifacts:** None. There are no documentation files, frontend/backend indicators, dependency manifests, or source-code directories.
- **Git repository:** No existing repository is present.
- **Notable path observation:** The workspace resides under `OneDrive\Desktop\`, which means OneDrive folder synchronization may apply to files created here.

### **B. Git and Repository Status**

- **Git CLI:** Installed and accessible (`C:\Program Files\Git\cmd\git.exe`, `git version 2.52.0.windows.1` via `git --version`).
- **Repository root:** None (`git rev-parse --is-inside-work-tree` returned `fatal: not a git repository (or any of the parent directories): .git`).
- **Current branch / working-tree / last commit / outstanding changes:** Not applicable (no Git repository exists; none was initialized).

### **C. Operating System**

Inspected via `Get-CimInstance Win32_OperatingSystem` and `$PSVersionTable`:

- **OS Edition:** `Microsoft Windows 11 Home`
- **OS Version & Build:** `10.0.26300` (Build `26300`)
- **Architecture:** `64-bit`
- **Shell / Terminal Environment:** Windows PowerShell `5.1.26100.10068` (`PSEdition: Desktop`)

### **D. Hardware Specifications**

Inspected via `Get-CimInstance` (`Win32_Processor`, `Win32_OperatingSystem`, `Win32_ComputerSystem`, `Win32_VideoController`) and `Get-Command nvidia-smi`:

- **CPU:** `13th Gen Intel(R) Core(TM) i7-13620H`     &#x20;
  - Physical cores: `10`
  - Logical processors: `16`
  - Max clock speed: `2400` MHz
- **Memory (RAM):**     &#x20;
  - Installed physical RAM (`TotalPhysicalMemory`): `16,857,817,088` bytes (\~15.70 GiB / 16 GB)
  - Total visible OS memory (`TotalVisibleMemorySize`): `16,462,712` KB (\~15.70 GiB)
  - Available physical RAM at inspection time (`FreePhysicalMemory`): `5,557,312` KB (\~5.30 GiB)
- **Graphics Hardware (GPU):**     &#x20;
  - Detected adapter: `Intel(R) UHD Graphics` (integrated GPU; `VideoProcessor`: `Intel(R) UHD Graphics Family`, `Status`: `OK`, `DriverVersion`: `32.0.101.7092`)
  - Reported `AdapterRAM`: `2,147,479,552` bytes (\~2.00 GiB). *Note:* On integrated Intel UHD Graphics, `Win32_VideoController.AdapterRAM` reflects a 32-bit WMI cap / shared system memory allocation rather than dedicated VRAM.
  - Discrete NVIDIA GPU / `nvidia-smi`: Not installed / not found in `PATH`.
- **Hardware limitations:** No dedicated GPU / discrete VRAM was detected; local AI inference and compilation workloads share the 16 GB system RAM.

### **E. Storage Availability**

Inspected via `Get-CimInstance Win32_LogicalDisk -Filter "DriveType=3"`:

- **`C:` (`Windows-SSD`, NTFS — contains the project workspace):**     &#x20;
  - Total capacity: `209,829,490,688` bytes (\~195.42 GiB / 209.83 GB)
  - Available free space: `66,177,060,864` bytes (\~61.63 GiB / 66.18 GB)
- **`D:` (`New Volume`, NTFS):**     &#x20;
  - Total capacity: `299,891,683,328` bytes (\~279.30 GiB / 299.89 GB)
  - Available free space: `249,701,322,752` bytes (\~232.55 GiB / 249.70 GB)
- **Storage assessment:** `C:` has \~61.63 GiB free, which can accommodate typical application dependencies and small-to-moderate local AI models, though large or multiple quantized LLM weights, container images, and build caches could tighten `C:` capacity unless larger assets are placed on `D:` (\~232.55 GiB free).

### **F. Development Toolchains**

Inspected via `Get-Command`, `where.exe`, `py -0p`, `vswhere.exe`, and `--version` / `-version` flags:

#### **General & JavaScript/TypeScript Tools**

| Tool    | Status                   | Version            | Location / Notes                   |
| ------- | ------------------------ | ------------------ | ---------------------------------- |
| Git     | Installed and accessible | `2.52.0.windows.1` | `C:\Program Files\Git\cmd\git.exe` |
| Node.js | Installed and accessible | `v24.20.0`         | `C:\Program Files\nodejs\node.exe` |
| npm     | Installed and accessible | `11.19.0`          | `C:\Program Files\nodejs\npm.ps1`  |
| pnpm    | Not installed            | —                  | Not found in `PATH`                |
| Yarn    | Not installed            | —                  | Not found in `PATH`                |
| Bun     | Not installed            | —                  | Not found in `PATH`                |
| CMake   | Not installed            | —                  | Not found in `PATH`                |

#### **Python**

Multiple Python installations exist:

| Tool / Interpreter           | Status                   | Version                          | Location / Notes                                                                                                                  |
| ---------------------------- | ------------------------ | -------------------------------- | --------------------------------------------------------------------------------------------------------------------------------- |
| `python` (default on `PATH`) | Installed and accessible | `Python 3.10.0`                  | `C:\Users\HISSAN\AppData\Local\Programs\Python\Python310\python.exe`                                                              |
| `pip` / `pip3`               | Installed and accessible | `pip 26.2.1`                     | Bound to Python 3.10 (`...\Python310\Scripts\pip.exe`)                                                                            |
| `py` launcher                | Installed and accessible | `Python 3.14.3` (default target) | `C:\Windows\py.exe`; `py -0p` lists `-3.14-64` and `-3.10-64`                                                                     |
| `python3`                    | Installed and accessible | `Python 3.14.3`                  | `C:\Users\HISSAN\AppData\Local\Microsoft\WindowsApps\python3.exe` (points to `Python314` / `AppData\Local\Python\bin\python.exe`) |
| MSYS2 UCRT64 `python`        | Installed and accessible | `Python 3.12.7`                  | `C:\msys64\ucrt64\bin\python.exe`                                                                                                 |

#### **Java**

| Tool                   | Status                   | Version                                      | Location / Notes                                               |
| ---------------------- | ------------------------ | -------------------------------------------- | -------------------------------------------------------------- |
| `java`                 | Installed and accessible | `25.0.2` (LTS, `2026-01-20`, HotSpot 64-Bit) | `C:\Program Files\Common Files\Oracle\Java\javapath\java.exe`  |
| `javac`                | Installed and accessible | `25.0.2`                                     | `C:\Program Files\Common Files\Oracle\Java\javapath\javac.exe` |
| `JAVA_HOME`            | Not set                  | —                                            | `[bool]$env:JAVA_HOME` is `False`                              |
| Installed JDK/JRE dirs | Installed                | `jdk-25.0.2`, `jre1.8.0_481`, `latest`       | Observed under `C:\Program Files\Java`                         |

#### **C++ Toolchains**

| Tool                          | Status                   | Version                                   | Location / Notes                                                                 |
| ----------------------------- | ------------------------ | ----------------------------------------- | -------------------------------------------------------------------------------- |
| `gcc`                         | Installed and accessible | `14.2.0` (`Rev2, Built by MSYS2 project`) | `C:\msys64\ucrt64\bin\gcc.exe`                                                   |
| `g++`                         | Installed and accessible | `14.2.0` (`Rev2, Built by MSYS2 project`) | `C:\msys64\ucrt64\bin\g++.exe`                                                   |
| `clang` / `clang++`           | Not installed            | —                                         | Not found in `PATH`                                                              |
| MSVC `cl.exe`                 | Not installed            | —                                         | Not found in `PATH`                                                              |
| Visual Studio (`vswhere.exe`) | Not installed            | —                                         | `C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe` not found |

### **G. Local AI Environment**

Inspected via `Get-Command` and `Test-Path` against standard `PATH` and AppData/ProgramFiles/UserProfile locations:

- **Ollama (`ollama`):** Not installed (not in `PATH`; absent from `%ProgramFiles%\Ollama\ollama.exe`, `%LOCALAPPDATA%\Programs\Ollama\ollama.exe`, and `%USERPROFILE%\.ollama\models`).
- **LM Studio (`LM Studio.exe` / `lms.exe`):** Not installed (not in `PATH`; absent from `%ProgramFiles%\LM Studio\LM Studio.exe`, `%LOCALAPPDATA%\Programs\LM Studio\LM Studio.exe`, `%USERPROFILE%\.lmstudio\bin\lms.exe`, `%USERPROFILE%\.lmstudio\models`, and `%USERPROFILE%\.cache\lm-studio`).
- **llama.cpp (`llama-cli`, `llama-server`):** Not installed (not in `PATH`). *(Note: `main` resolved to `C:\Windows\system32\main.cpl`, the Windows Mouse Control Panel, not `llama.cpp`.)*
- **Locally installed models:** None found in checked standard directories.
- **Operational status:** No local LLM runtime is currently installed or operational.

### **H. Code-Execution Isolation Prerequisites**

Inspected via `Get-Command`, `Test-Path`, `wsl --version`, `wsl --list --verbose`, and `Get-CimInstance`:

- **Docker / Docker Desktop:** Not installed (not in `PATH`; `C:\Program Files\Docker\Docker\Docker Desktop.exe` does not exist).
- **Podman:** Not installed (not in `PATH`; absent from standard `ProgramFiles\RedHat\Podman` and `LOCALAPPDATA\Programs\Podman` paths).
- **WSL (`wsl.exe`):** `C:\Windows\system32\wsl.exe` stub exists, but **WSL is not installed** (`wsl --version` and `wsl --list --verbose` both report: `The Windows Subsystem for Linux is not installed.`).
- **Virtualization / Hypervisor properties:**     &#x20;
  - `Win32_ComputerSystem.HypervisorPresent`: `True`
  - `Win32_Processor.VirtualizationFirmwareEnabled`: `False`
  - `Win32_Processor.VMMonitorModeExtensions`: `False`

### **I. Architectural Constraints and Risks**

1. **No dedicated GPU / VRAM:** Only integrated `Intel(R) UHD Graphics` is present; local LLM inference must fit within CPU/iGPU execution and share the 16 GB system RAM (\~5.30 GiB free at inspection time).
2. **No local AI runtime installed:** Ollama, LM Studio, and `llama.cpp` are all absent; local AI capability will require runtime installation and model provisioning in a later phase.
3. **No container/WSL isolation prerequisites ready:** Docker, Podman, and WSL are not installed, and `VirtualizationFirmwareEnabled` reports `False` in WMI (`HypervisorPresent` is `True`, which can occur under Windows Hypervisor/VBS even when VT-x status in WMI differs, or may indicate BIOS virtualization is disabled). Safe isolated execution of student C++/Python/Java code cannot rely on pre-existing container infrastructure without setup and BIOS/feature verification.
4. **Multiple Python installations:** Python `3.10.0` (`python`), `3.12.7` (MSYS2 UCRT64), and `3.14.3` (`py` / `python3`) coexist on the system, creating potential interpreter/package mismatch risks if scripts or virtual environments do not pin an explicit interpreter.
5. **Storage split across `C:` and `D:`:** `C:` has \~61.63 GiB free while `D:` has \~232.55 GiB free. Large LLM weights or container images placed on `C:` could constrain system disk space.
6. **Workspace inside OneDrive:** The workspace is located under `OneDrive\Desktop\`, which may cause file-locking or sync overhead for high-churn directories (e.g., dependencies, databases, build outputs) if OneDrive sync is active on Desktop.
7. **Missing `JAVA_HOME` and CMake/MSVC:** `JAVA_HOME` is unset (though `java`/`javac` 25.0.2 are on `PATH`), and C++ builds currently have MSYS2 `gcc`/`g++` 14.2.0 only (no CMake, Clang, or MSVC).

### **J. Unknown or Unverified Information**

- Whether OneDrive is actively syncing `c:/Users/HISSAN/OneDrive/Desktop/Study Buddy AI Project` (not checked).
- Why `Win32_ComputerSystem.HypervisorPresent` is `True` while `Win32_Processor.VirtualizationFirmwareEnabled` is `False` (requires firmware/BIOS or `systeminfo` / Windows Features inspection without modifying settings).
- Whether any non-standard or portable local AI runtimes, models, or container tools exist on `D:` or in custom directories outside `PATH` and standard install locations (not exhaustively scanned).
- Actual memory bandwidth and shared-GPU memory limits under load for integrated Intel UHD Graphics.
- Whether administrator privileges are available for future installation of WSL2/Docker/sandbox components (not checked).

### **K. Reconnaissance Conclusion**

The target workspace `c:/Users/HISSAN/OneDrive/Desktop/Study Buddy AI Project` exists and is completely empty, with no Git repository. The development machine runs Windows 11 Home (64-bit, Build 26300) on an Intel Core i7-13620H with 16 GB RAM, integrated Intel UHD Graphics (no discrete GPU), \~61.63 GiB free on `C:`, and \~232.55 GiB free on `D:`. Core language tools are already present—Git 2.52.0, Node.js v24.20.0 / npm 11.19.0, Python (3.10.0, 3.12.7, 3.14.3), Java 25.0.2 (`java`/`javac`), and MSYS2 `gcc`/`g++` 14.2.0—while local AI runtimes (Ollama, LM Studio, `llama.cpp`) and isolation tools (Docker, Podman, WSL) are not installed.

Before technology selection in subsequent Phase 0 tasks, the following should be clarified or verified:

1. Whether BIOS/UEFI hardware virtualization (VT-x) is enabled or can be enabled if container/VM-based code execution isolation is desired.
2. Whether OneDrive sync is active on the Desktop workspace and whether large assets (local LLM models, datasets, caches) should target `D:`.
3. Which Python interpreter version should be standardized for development and tooling.

---

### **Final Integrity Verification**

- **Project files:** Confirmed no files or directories were created, modified, renamed, or deleted (workspace item count remained `0`).
- **Software/packages:** Confirmed no software or packages were installed, uninstalled, upgraded, or downgraded.
- **Machine/environment settings:** Confirmed no environment variables, `PATH`, Windows settings, or services were modified.
- **Git state:** Confirmed no Git repository was initialized and no Git state was altered.
- **Restrictions:** All checks were strictly read-only; no credentials, tokens, or secrets were inspected or printed, and no external network requests were made.