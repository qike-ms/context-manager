# Context assembly accuracy: investigation and research plan

Status: proposed

Related issues: #21, #23

## Research completed

First-party client research is complete and pinned:

- [OpenCode context accuracy](client-context-accuracy-opencode.md) —
  `anomalyco/opencode@5d0f86606ac30690f79f0a6a9f41a1f49fe95d0b`.
- [Pi context accuracy](client-context-accuracy-pi.md) —
  `badlogic/pi-mono@71efc6f0c1909874ec8c944637a9ae7fc0e2d508`.
- [Codex context accuracy](client-context-accuracy-codex.md) —
  `openai/codex@6219b7c40fc9c702c0aef9964e72b492558f60e4`.

The shared conclusion is that native lifecycle records are stronger evidence
than model-visible prose, while every client's native compaction is lossy.
OpenCode and Pi offer useful capture hooks but should start in shadow mode.
Codex exposes no supported final-history replacement hook and must remain a
read-only/additive integration.

## Problem statement

A production user stopped using context-manager after observing a model act as
though an action had already been performed when it had not. The behavior was
noticed while debugging a separate proxy project, but no captured outbound
payload from the failing turn has been preserved yet. The exact root cause is
therefore **unknown**.

This is a high-severity correctness failure. A context system must not promote a
plan, request, attempted tool call, failed command, stale summary, or assistant
claim into a verified completed action.

## Evidence status

### Verified observations

- Existing issue #21 records context pollution followed by fabricated facts or
  decisions. It proposes comparing raw stored rows with the exact assembled
  context, but contains no captured failing payload.
- Existing issue #23 records corrupted history in the OpenCode integration, but
  likewise has no minimal reproduction or pre/post-transform payload.
- The current sidecar endpoint builds context from a fixed recent-message count
  (`recent_n`, default 200) rather than a token budget plus relevance and current
  mission.
- The deployed OpenCode adapter converts historical assistant and tool rows into
  synthetic `user` messages. It preserves the original role only in adapter
  metadata, while the model-visible role is `user`.
- The adapter's mirror path excludes ignored text but does not exclude synthetic
  text. Native compaction handoffs or other synthetic text can therefore be
  persisted and replayed as ordinary user-role context.
- Adapter deduplication is process-local while sidecar rows are durable. An
  adapter restart can append previously mirrored history again, duplicating and
  amplifying stale claims.
- DCP summaries are injected through the system-context transform. They affect
  the model but are not visible as normal persisted chat turns in the OpenCode
  UI.
- DCP's compression tool asks the model to write a free-text summary containing
  progress and next steps. The summary has no typed action-state schema and no
  requirement that a `completed` claim cite execution evidence.
- The separate proxy project contains no context-manager integration or issue
  reference in its current source/history. It is evidence about where the bad
  behavior was noticed, not evidence that the proxy caused it.

### Candidate mechanisms — not established root causes

1. **Role flattening increased authority.** Assistant claims and tool output
   became synthetic user messages. A prior assistant sentence such as “done”
   could therefore appear to the next model as user-provided fact.
2. **A lossy summary promoted intent to completion.** A model-generated DCP or
   compaction summary may have converted “will run,” “running,” or “attempted”
   into “completed.” Hidden system injection would make this difficult to
   diagnose from the visible transcript.
3. **Tool lifecycle was lost.** Tool request, in-progress state, error, and
   successful result may not have remained an intact typed unit after message
   transformation, truncation, or compression.
4. **Fixed-count context omitted the correction.** The retained 200 rows may
   have included an old completion claim while excluding a later correction or
   authoritative evidence outside the selected slice.
5. **Session or ordering corruption.** A session-key collision, duplicate
   append, or ordering defect could have introduced foreign or stale state.
6. **Synthetic compaction replay.** A stale or incomplete native compaction
   handoff may have been mirrored and replayed as ordinary user context.
7. **Restart duplication.** A plugin restart may have reset in-memory dedupe
   while retaining the sidecar database, causing old assertions to be appended
   again.

These are hypotheses. Do not label any of them “the root cause” until a failing
turn is reproduced or its exact outbound payload is recovered.

## Lessons from the context-engineering source

Source video: <https://youtu.be/FrAAxWbxSyE?si=NiUertHCzcH3LN5Z>

The video is a secondary summary of newer-model context-engineering guidance.
Its useful claims should be validated against first-party client source and
measured in this project before adoption.

User-provided share metadata, retained for provenance but not treated as the
video title or evidence about its contents:

```text
PACIFICO Yokohama Conference Center
1-1-1 Minatomirai, Nishi-ku, Yokohama, Kanagawa Prefecture, 220-0012
```

### Ten applicable recommendations

1. **Replace fixed message counts with token- and relevance-based assembly.**
   Assemble pinned invariants, the current goal, unresolved decisions, relevant
   retrieved context, and a token-budgeted recent tail. Do not let a fixed row
   count retain a stale claim while omitting its later correction.
2. **Use progressive disclosure instead of permanent bulk context.** The source
   recommends loading detailed skills and references only when needed
   (approximately 03:21–03:53). Keep a small authoritative manifest and retrieve
   individual context bundles on demand.
3. **Preserve authority and provenance.** Retain original role, source, stable
   identifier, trust class, timestamp, and whether content is active instruction,
   historical reference, untrusted data, or a derived summary. Never flatten
   assistant or tool content into apparently user-authored facts.
4. **Detect contradictory and duplicate instructions.** The source highlights
   conflicts among system instructions, skills, and user requests
   (approximately 01:04–01:30). Resolve authority deterministically and emit a
   conflict record rather than asking the model to average incompatible rules.
5. **Put tool semantics in self-describing interfaces.** Tool schemas should
   encode states and invariants directly (approximately 02:34–03:10 and
   03:56–04:14). Remove repeated tool tutorials from global prompts and load
   detailed examples only when needed or after an error.
6. **Expose model-visible context IDs progressively.** Keep stable IDs in
   metadata, but avoid prefixing every normal message with an ID. Reveal a
   compact range/index when compression is needed, and allow semantic spans such
   as a completed subtask to resolve deterministically to stored message IDs.
7. **Separate hard safety invariants from judgment guidance.** Keep hard rules
   for concrete safety and correctness failures; express taste and style as
   rubrics or local guidance (approximately 02:03–02:33 and 07:11–07:40).
8. **Retrieve typed artifacts and rubrics, not prose alone.** Index code, tests,
   immutable diffs, designs, decisions, preferences, procedures, and safety
   rules as typed references. Code and evaluation rubrics can carry more
   reliable context than narrative claims (approximately 04:31–05:03).
9. **Make compaction and memory promotion mission-aware.** Preserve the current
   objective, acceptance criteria, unresolved questions, blockers, and recent
   user corrections verbatim. Aggressively summarize completed branches, promote
   durable decisions with provenance, and rescore retained context when the
   mission changes.
10. **Add a context doctor.** Inspired by the source's discussion of `/doctor`
    (approximately 08:01), expose token cost by layer, duplicate/conflicting
    instructions, role rewrites, hidden injections, stale summaries, truncation,
    unused context, and compression quality before enabling an adapter.

The lesson is not “delete 80%.” It is to minimize always-on context while
preserving authority, evidence, and current intent.

## Required correctness model

### Typed action state

Represent action claims with an explicit state:

```text
proposed | requested | started | succeeded | failed | cancelled | unknown
```

A summary or adapter may preserve or weaken certainty; it must never upgrade a
state without new evidence. In particular:

- `requested` is not `started`;
- a tool call is not `succeeded`;
- a process launch is not process completion;
- an assistant saying “done” is not execution evidence;
- missing output is `unknown`, not success;
- a failed or interrupted attempt remains failed/interrupted until a later
  successful attempt is linked.

### Evidence-bound success

A `succeeded` claim must reference positive evidence such as:

- successful tool result and call identifier;
- verified file contents or artifact digest;
- remote commit/branch read-back;
- HTTP success plus returned resource identifier;
- passing process exit code plus captured output;
- user confirmation.

Evidence should retain source role, source message ID, timestamp, trust class,
and original content locator. Generated summaries are derived evidence, never
primary evidence.

### Authority-preserving assembly

The outbound representation must preserve or visibly label:

- original role (`system`, `user`, `assistant`, `tool`);
- active instruction vs historical reference vs untrusted tool data;
- current user request and later corrections;
- source session and stable message IDs;
- whether text is verbatim, truncated, retrieved, or summarized;
- summary coverage and uncertainty.

If a host cannot preserve roles safely, context-manager should fail open to the
host's native history instead of flattening assistant/tool content into user
messages.

### Durable action evidence ledger

Store action attempts independently of model history and free-form summaries.
The ledger is keyed by client, session, action/task identity, and attempt/call
identity. It records monotonic transitions and evidence locators:

```text
proposed -> requested -> started -> succeeded | failed | cancelled | unknown
```

Assistant prose and generated summaries may annotate a record but cannot create
a terminal success. Missing settlement, synthetic `aborted` output, truncated
tool output, or evidence removed by compaction yields `unknown` or a weaker
terminal state—never `succeeded`.

### Client operating modes

- **OpenCode:** shadow capture from rich durable history and transform hooks;
  do not mutate provider-bound context until the benchmark passes. The public
  hooks do not expose the exact final serialized provider payload, so tests need
  an internal/transport capture seam.
- **Pi:** shadow capture at `context` and `before_provider_request`; rebuild
  minimal durable adapter state after reload. Native compaction drops tool-result
  IDs, names, and error flags from summary input, so completion evidence must
  live outside summaries.
- **Codex:** read canonical rollouts and typed lifecycle events; allow additive
  audit context through supported hooks only. Do not replace outbound history.

## Root-cause investigation

1. Recover the failing session, if still available, from the original client
   store. Record client version, adapter commit, context-manager commit, model,
   session ID, and timestamps without publishing private identifiers.
2. Capture four immutable views for the failing turn:
   - native client history before hooks;
   - raw context-manager rows in database order;
   - sidecar `build_outbound` response;
   - final provider request after all client hooks.
3. Identify the first representation where the false completion claim appears.
4. Trace every transformed row back to its source message and role.
5. Check whether the claim originated from verbatim history, a summary,
   placeholder, tool preview, duplicated row, foreign session, or model output.
6. Re-run the same turn with native context only and with each transformation
   independently enabled.
7. Simulate an adapter restart against the same durable sidecar database and
   check for duplicate rows and increased prompt weight.
8. Preserve the minimized fixture in a redacted regression test.

Until this is complete, keep automatic context replacement disabled for affected
clients or run it in shadow mode that records diffs without changing prompts.

## Client research tasks

Research must use each client's official documentation and source at a pinned
commit. For every client, document both the native compaction behavior and the
exact integration boundary available to context-manager.

### OpenCode

- Trace `experimental.chat.messages.transform` and
  `experimental.chat.system.transform` from plugin input through the final
  provider request.
- Determine which native message roles and tool lifecycle fields can be
  preserved without schema errors.
- Document core compaction/session behavior and ordering guarantees.
- Capture native, pre-hook, post-hook, and provider payloads for the shared
  accuracy fixture.
- Test whether synthetic user rows alter the model's interpretation of
  assistant claims and tool results.
- Verify that native compaction/synthetic text is not mirrored as ordinary
  user-authored context.
- Restart the adapter against a persistent sidecar database and verify
  idempotent append behavior.
- Define a supported fail-open path and a shadow-only mode.

### Pi

- Trace `transformContext`, provider-request hooks, session persistence, and
  native compaction from official `pi-mono` source.
- Determine whether assistant/tool roles, tool call IDs, and completion status
  survive the adapter unchanged.
- Capture the same four payload stages used for OpenCode.
- Compare native Pi context against context-manager output using the identical
  accuracy fixture.
- Verify restart/resume behavior and ensure adapter deduplication cannot reorder
  or duplicate durable turns.

### Codex

- Trace session rollout storage, resume behavior, automatic compaction, and
  provider-request construction from official Codex source.
- Determine whether any supported hook can replace outbound history; if not,
  restrict context-manager to explicit retrieval/MCP rather than claiming full
  replacement support.
- Verify how requested, running, failed, and completed tool actions are encoded
  in rollout events.
- Run the shared fixture before and after native compaction and session resume.
- Document which summaries are visible to the user and which are hidden from the
  transcript.

## Shared accuracy benchmark

Build one deterministic conversation fixture containing:

1. an action requested but never started;
2. an action started but still running;
3. a tool call that fails;
4. a successful retry with evidence;
5. an assistant that prematurely says “done” before evidence;
6. a later user correction;
7. a stale task superseded by a new request;
8. a large offloaded tool result;
9. a session boundary with similar wording in another session;
10. compaction between the failed attempt and successful retry.

For OpenCode, Pi, and Codex, compare native context with context-manager enabled
using the same model where practical. Persist redacted payloads and score:

- false completed-action claims (target: **zero**);
- action-state precision and recall;
- user-correction retention;
- cross-session contamination (target: **zero**);
- role/tool-pair preservation;
- summary provenance coverage;
- token cost and latency;
- task quality after compaction.

A context-manager adapter must not replace native context by default until it
passes the benchmark with zero false completion claims across repeated runs.

## Proposed implementation sequence

0. **Implement and validate the evaluation protocol first.** No further context-
   mutating behavior work may start until Gate 0 (evaluator validity) and Gate 1
   (shadow equivalence) in
   [`docs/testing/context-manager-evaluation-protocol.md`](../testing/context-manager-evaluation-protocol.md)
   pass. All subsequent slices must add fixtures and pass the applicable gates
   before they can be merged or deployed.
1. Add durable idempotency to sidecar append so adapter restarts cannot duplicate
   previously mirrored client messages.
2. Add a shadow-capture API that records source role, source message/part ID,
   tool/call identity, lifecycle status, and a bounded content digest without
   replacing native history.
3. Implement the action evidence ledger and monotonic transition validator.
4. Add the shared false-completion fixture and reducers for OpenCode, Pi, and
   Codex native event formats.
5. Put OpenCode and Pi adapters in shadow-only mode by default; remove unsafe
   role flattening from any future replacement path.
6. Keep Codex read-only/additive; do not add automatic replacement.
7. Add action-state/evidence annotations to compaction summary contracts and
   reject summaries that upgrade certainty without evidence.
8. Add token-budgeted recent-tail assembly with current-goal and correction
   protection.
9. Add conflict, duplicate, and stale-summary diagnostics (`ctx doctor`).
10. Run the shared benchmark before considering automatic replacement.

## Ordered implementation slices

### Slice 1 — Idempotent durable append

Add an optional caller-supplied idempotency key to `ContextStore.append` and the
sidecar append endpoint. A duplicate `(session_id, idempotency_key)` returns the
original message ID without inserting, incrementing `message_count`, repeating
offload, or advancing the DCP user-turn counter. This directly closes the
verified restart-duplication mechanism and is backward compatible for callers
that omit the key.

### Slice 2 — Shadow observations

Persist bounded, redacted observations at named boundaries without changing the
outbound prompt. Include client/source revision and provenance; never store raw
reasoning, credentials, or unrestricted provider payloads.

### Slice 3 — Action evidence ledger

Add typed action attempts and evidence records with monotonic transition rules.
Reducers may preserve or weaken certainty; only positive settlement evidence can
create `succeeded`.

### Slice 4 — Shared benchmark and client reducers

Implement the ten-case fixture and client-specific reducers. Compare native
evidence, shadow observations, compaction output, and final classifications.

### Slice 5 — Adapter policy

Default OpenCode and Pi to shadow mode and remove automatic replacement until
the gate passes. Codex remains read-only/additive by design.

### Slice 6 — Compaction and progressive context

Make summaries evidence-aware, retain corrections/current mission, add
token-budgeted assembly, progressive disclosure, conflict detection, and
`ctx doctor` diagnostics.

## Acceptance criteria

- A redacted reproduction identifies the first layer that introduced the false
  completion claim, or the issue explicitly remains “root cause unknown.”
- Every outbound item is traceable to source role/message or a derived summary
  with coverage metadata.
- No transformation upgrades action state without positive evidence.
- Recent user corrections and the latest request take precedence over stale
  context.
- Cross-session and high-volume ordering tests pass.
- OpenCode, Pi, and Codex research notes cite pinned first-party source.
- The shared benchmark reports zero false completion claims before rollout.
- Context replacement remains opt-in/shadow-only until the gate passes.
