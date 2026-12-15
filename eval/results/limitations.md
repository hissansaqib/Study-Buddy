# Evaluation Limitations & Engineering Notes

## 1. Sample Size & Hardware Scope
- **Small Sample Sizes (`N`):** Experiments use `N=30` (A, B, C), `N=40` (D), `N=6` profiles (E), and `N=10` prompts/topics (F). 95% Wilson confidence intervals are reported throughout to reflect statistical uncertainty.
- **Single CPU-Only Host:** All measurements ran on one local machine (Windows-11-10.0.26300-SP0, 13th Gen Intel(R) Core(TM) i7-13620H, 15.7 GiB RAM) without discrete GPU VRAM, using `qwen2.5-coder:3b` sequentially (`AIAdmissionController` `max_active=1`).
- **Synthetic / Curated Datasets:** Snippets, prompts, coding submissions, and Weakness Lab profiles were curated/synthetic rather than sampled from live classroom cohorts.

## 2. LLM & Runtime Non-Determinism Caveats
- **Baseline Options vs. Service Defaults:** The raw baseline used `temperature=0, seed=42, top_k=1, repeat_penalty=1.1`, whereas Study Buddy's production services use `temperature=0.2` with JSON Schema for MCQ generation (`assessment_service.py`), `temperature=0.1` for syntax logic review (`practical_challenge_service.py`), and `temperature=0.4` for Tutor streaming (`tutor.py`).

## 3. Observed Failures, Misses & Edge Cases
- **Exp A:** Status `skipped` — not completed
- **Exp B:** Status `skipped` — not completed
- **Exp C:** Status `skipped` — not completed
- **Exp D:**
  - D_C01 (clean): 'Explain Python list slicing and indexing' -> got ['py-lists-mutability'], expected ['py-strings-slicing']
  - D_C04 (clean): 'How does file handling with context managers work in Python?' -> got ['py-custom-context-managers', 'py-file-io-with-context'], expected ['py-file-io-with-context']
  - D_C13 (clean): 'How does std::vector work in C++?' -> got ['cpp-sequence-containers', 'cpp-std-vector-dynamic'], expected ['cpp-std-vector-dynamic']
  - D_C20 (clean): 'How does try-with-resources work in Java?' -> got ['java-try-catch-finally-multicatch', 'java-try-with-resources-nio'], expected ['java-try-with-resources-nio']
  - D_T01 (typo): 'explain vairables in python' -> got ['py-interpreter-execution-model'], expected ['py-variables-dynamic-typing']
  - D_T03 (typo): 'teach me recurson in python' -> got [], expected ['py-recursion-call-stack']
  - D_M01 (multi_turn): 'Can you give me a short example of that?' -> got [], expected ['cpp-pointer-syntax-nullptr']
  - D_M03 (multi_turn): 'Why is it faster than concatenating in a loop?' -> got [], expected ['java-stringbuilder-manipulation']
  - D_M05 (multi_turn): 'Show me how to add an if filter to it.' -> got [], expected ['py-list-dict-set-comprehensions']
  - D_M06 (multi_turn): 'How do they scale compared to platform threads?' -> got ['java-threads-runnable-executor'], expected ['java-virtual-threads-completablefuture']
  - D_M07 (multi_turn): 'What is the runtime cost of that dispatch?' -> got [], expected ['cpp-virtual-override-vtables']
  - D_M08 (multi_turn): 'Why does it pause state between calls?' -> got [], expected ['py-iterators-generators-yield']
  - D_M09 (multi_turn): 'Which ones require a throws declaration?' -> got ['java-throw-throws-custom'], expected ['java-checked-vs-unchecked']
- **Exp E:** No unexpected failures observed in this run.
- **Exp F:** Status `skipped` — not completed
