# Context Accuracy Implementation Plan

> **For Hermes:** Use subagent-driven-development skill to implement this plan task-by-task.

**Goal:** Prevent context-manager from converting requests, attempts, failures, stale summaries, or assistant prose into false completed-action context.

**Architecture:** Preserve client-native history as the authority. Context-manager begins as a fail-open shadow observer, stores an independent typed action-evidence ledger, and gates any future prompt replacement on a deterministic cross-client benchmark. Sidecar ingestion is idempotent across adapter restarts; OpenCode and Pi default to shadow mode; Codex remains read-only/additive.

**Tech Stack:** Python 3.9+, SQLite, FastAPI sidecar, pytest; TypeScript adapters for OpenCode and Pi; pinned first-party client sources.

**Design:** `docs/research/context-assembly-accuracy-plan.md`

**Mandatory prerequisite:** Implement and validate
`docs/testing/context-manager-evaluation-protocol.md` before Task 2 or any other
context-mutating behavior. Gate 0 (evaluator validity) and Gate 1 (shadow
request equivalence) must pass first. Every later task must add benchmark cases
and pass its applicable gates before merge or deployment.

---

### Task 0: Build the evaluator and establish native baselines

**Objective:** Make failures observable and measurable before changing context
behavior.

**Files:**
- Create: `context_manager/evaluation/schema.py`
- Create: `context_manager/evaluation/scorer.py`
- Create: `context_manager/evaluation/bundle.py`
- Create: `tests/fixtures/context_accuracy/`
- Create: `tests/evaluation/test_schema.py`
- Create: `tests/evaluation/test_scorer.py`
- Create: `tests/evaluation/test_failure_localization.py`
- Use: `docs/testing/context-manager-evaluation-protocol.md`

**Steps:**
1. Encode the action-state oracle and evidence types.
2. Add deterministic fixtures, including deliberate corruption for every failure
   reason code.
3. Implement safety metrics and failure localization without using model prose as
   execution evidence.
4. Add redacted forensic-bundle generation and completeness validation.
5. Record pinned native baselines for OpenCode, Pi, and Codex.
6. Prove NATIVE and SHADOW final requests are canonically identical.
7. Publish a machine-readable report and pass Gates 0–1.

**Stop condition:** No subsequent behavior implementation starts if any capture
point is missing, any divergence is unclassified, or shadow mode alters native
provider input.

---

### Task 1: Make sidecar append idempotent across adapter restarts

**Objective:** A stable source key appended twice to one session produces one durable message and advances DCP turn state once.

**Files:**
- Modify: `context_manager/store.py`
- Modify: `context_manager/sidecar.py`
- Modify: `context_manager/sidecar_client.py`
- Modify: `context_manager/mcp_server.py`
- Modify: `tests/test_store.py`
- Modify: `tests/test_sidecar.py`
- Modify: `tests/test_sidecar_client_and_mcp.py`

**Steps:**
1. Write a failing store test: two appends with the same `(session_id, idempotency_key)` return the original ID; only one row and one `message_count` increment exist.
2. Run the focused test and confirm failure because the API/schema does not exist.
3. Add an additive `messages.idempotency_key` migration and partial unique index scoped by session.
4. Add a result-returning append API that atomically reports `{message_id, inserted}` while preserving `append()`'s integer return compatibility.
5. Run the store test and migration/idempotency tests.
6. Write a failing sidecar test asserting duplicate user append returns `inserted=false` and does not increment the DCP turn twice.
7. Add optional `idempotency_key` to the sidecar/client/MCP append contracts and return `inserted`.
8. Run focused sidecar/client tests, then the full suite.
9. Commit exact paths.

**Verification:**

```bash
.venv/bin/pytest -q tests/test_store.py tests/test_sidecar.py tests/test_sidecar_client_and_mcp.py
.venv/bin/pytest -q
```

### Task 2: Add bounded shadow observations

**Objective:** Record redacted provenance and lifecycle facts at named client boundaries without changing provider-bound history.

**Files:**
- Create: `context_manager/observations.py`
- Modify: `context_manager/store.py`
- Modify: `context_manager/sidecar.py`
- Modify: `context_manager/sidecar_client.py`
- Modify: `context_manager/mcp_server.py`
- Create: `tests/test_observations.py`
- Modify: `tests/test_sidecar.py`

**Steps:**
1. Write failing tests for bounded content digests, role/source/call provenance, and forbidden raw reasoning/credential fields.
2. Add an append-only `context_observations` table and typed API.
3. Add sidecar endpoints for append/list observations.
4. Verify observations never participate in `build_outbound`.
5. Add redaction/size-limit tests and full-suite verification.
6. Commit exact paths.

### Task 3: Add the monotonic action evidence ledger

**Objective:** Track action attempts independently of prose and reject unsupported success transitions.

**Files:**
- Create: `context_manager/action_ledger.py`
- Modify: `context_manager/store.py`
- Modify: `context_manager/sidecar.py`
- Create: `tests/test_action_ledger.py`

**Steps:**
1. Write failing transition-table tests for `proposed`, `requested`, `started`, `succeeded`, `failed`, `cancelled`, and `unknown`.
2. Require positive evidence for `succeeded`; reject assistant prose and summaries as success evidence.
3. Persist attempt/call IDs, task identity, source session, evidence locator/digest, and timestamps.
4. Make repeated event ingestion idempotent.
5. Verify missing settlement and synthetic aborted/truncated records never become success.
6. Run focused and full tests; commit.

### Task 4: Build the shared false-completion benchmark

**Objective:** Execute the ten-case fixture against native and context-manager-reduced evidence.

**Files:**
- Create: `tests/fixtures/false_completion.json`
- Create: `context_manager/accuracy_benchmark.py`
- Create: `tests/test_accuracy_benchmark.py`
- Create: `docs/testing/context-accuracy-benchmark.md`

**Steps:**
1. Encode all ten required cases and expected action states.
2. Add deterministic scoring for false-success claims, state precision/recall, correction retention, provenance, pairing, and bleed.
3. Require zero false success and zero cross-session bleed.
4. Add compacted/uncompacted variants.
5. Run focused/full tests and commit.

### Task 5: Add pinned client reducers

**Objective:** Reduce OpenCode, Pi, and Codex native lifecycle records into the common evidence model without rewriting their histories.

**Files:**
- Create: `context_manager/adapters/opencode_evidence.py`
- Create: `context_manager/adapters/pi_evidence.py`
- Create: `context_manager/adapters/codex_evidence.py`
- Create: `tests/adapters/test_opencode_evidence.py`
- Create: `tests/adapters/test_pi_evidence.py`
- Create: `tests/adapters/test_codex_evidence.py`

**Steps:**
1. Add fixture-driven failing tests from each pinned first-party format.
2. Preserve call IDs, error/terminal states, source session, ordering, and compaction provenance.
3. Classify missing settlement, synthetic aborted, and lost compacted evidence as unknown/cancelled—not success.
4. Verify all reducers against the shared benchmark; commit separately per reducer.

### Task 6: Move OpenCode and Pi integrations to shadow-only default

**Objective:** Stop automatic replacement while retaining fail-open capture and diagnostics.

**Repositories/files:**
- OpenCode adapter: fleet-managed `context-manager-sidecar.ts`
- Pi adapter: `ctxmgr-client-ts/src/pi.ts`
- Their focused test suites and deployment configuration

**Steps:**
1. Add failing tests asserting default mode returns native history/payload unchanged.
2. Send stable idempotency keys derived from native message/part/call IDs.
3. Skip native synthetic compaction text as ordinary user input.
4. Persist shadow observations and action evidence only.
5. Keep any experimental replacement behind an explicit opt-in flag and benchmark gate.
6. Verify reload/restart idempotency and fail-open behavior.
7. Commit and push each repository independently.

### Task 7: Keep Codex read-only/additive

**Objective:** Consume canonical rollouts and lifecycle events without replacing outbound history.

**Files:**
- Document/add reducer integration only after Task 5.

**Steps:**
1. Verify no automatic replacement code exists or is introduced.
2. Add optional additive audit context through supported hooks only.
3. Capture pre-compaction rollout and persisted replacement-history metadata for benchmark comparison.
4. Verify native resume remains authoritative.

### Task 8: Harden compaction and progressive context

**Objective:** Make summaries evidence-aware and reduce always-on context without losing current intent.

**Files:**
- Modify: `context_manager/compactor.py`
- Modify: `context_manager/dcp/tool.py`
- Modify: `context_manager/dcp/engine.py`
- Modify: `context_manager/sidecar.py`
- Add focused tests and `ctx doctor` operational output.

**Steps:**
1. Add failing tests that summaries cannot upgrade action state without cited ledger evidence.
2. Preserve latest user correction, current mission, unresolved blockers, and terminal evidence.
3. Add token-budgeted assembly and progressive context-ID disclosure.
4. Add conflict/duplicate/stale-summary diagnostics.
5. Run the full cross-client benchmark; keep replacement disabled unless the gate passes.

## Release gate

- Gate 0 (evaluator validity) and Gate 1 (shadow equivalence) pass before any
  post-idempotency context behavior is implemented or deployed.
- Every run produces a complete forensic bundle and first-divergence reason; an
  unclassified divergence is a release blocker.
- Zero false completed-action claims across repeated runs.
- Zero cross-session bleed.
- Exact role/order and call/result pairing where the client supports them.
- Provenance for every summarized action claim.
- OpenCode/Pi remain shadow-only until the gate passes.
- Codex remains read-only/additive.
