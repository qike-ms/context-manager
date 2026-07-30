# OpenCode context-assembly accuracy research

## Scope and pin

- **Upstream:** [`anomalyco/opencode`](https://github.com/anomalyco/opencode) (the checkout's `https://github.com/sst/opencode.git` remote redirects to this canonical repository).
- **Pinned commit:** [`5d0f86606ac30690f79f0a6a9f41a1f49fe95d0b`](https://github.com/anomalyco/opencode/tree/5d0f86606ac30690f79f0a6a9f41a1f49fe95d0b), on upstream `dev`.
- Sources below are repository-relative paths and line ranges at that commit. “Verified” means directly supported by those sources; “Hypothesis” and “Recommendation” are explicitly labeled.

## Verified facts

### 1. Durable record and lifecycle evidence

The established session path persists a session row plus separate message and part rows. Message/part payloads are JSON, keyed and ordered within a session; a newer V2 path also has an append-ordered `session_message` projection and durable synchronized event stream. (`packages/core/src/session/sql.ts:21-97,118-137`; `packages/core/src/event.ts:22-51,250-405`; `packages/core/src/session/projector.ts:264-331`)

Established message roles are `user` and `assistant`. User messages carry agent/model/system/tool settings; assistant messages carry `parentID`, model/provider, completion time, finish reason, error, usage, and optional `summary`. (`packages/core/src/v1/session.ts:321-357,455-502`)

Parts include text, reasoning, files, tools, retries, compaction markers, subtasks, snapshots/patches, and step boundaries. Text can be `synthetic` or `ignored`. Tool state is an explicit discriminated lifecycle:

- `pending`: raw/incomplete input;
- `running`: parsed input and start time;
- `completed`: output, metadata, timestamps, optional attachments/compaction marker;
- `error`: error text and timestamps.

(`packages/core/src/v1/session.ts:75-122,189-251,253-319,359-385`)

The stream processor durably advances tool calls from pending to running to completed/error. It records successful and failed results separately, and cleanup converts remaining in-flight calls into interrupted errors. (`packages/opencode/src/session/processor.ts:295-346,468-517,549-670,846-915`)

The V2 event/projected-message path models the same states and associates settlement with `assistantMessageID` + `callID`; a newer assistant supersedes a stale incomplete projected assistant rather than resuming it. (`packages/core/src/session/event.ts:175-220,299-399`; `packages/core/src/session/message.ts:70-122,142-168`; `packages/core/src/session/message-updater.ts:188-225,246-338`)

### 2. Context assembly and transform ordering

For each provider turn, OpenCode reloads the session from durable storage, filters/reorders compacted history, computes the latest user/assistant/tasks, applies built-in reminders, and only then invokes `experimental.chat.messages.transform` on rich `{info, parts}` messages. It next converts those messages to AI SDK `ModelMessage[]`, while independently loading environment/instructions/skills. (`packages/opencode/src/session/prompt.ts:1134-1237,1304-1347`)

The order is therefore:

1. durable messages/parts → compaction filter/reorder;
2. built-in reminder mutation;
3. **`experimental.chat.messages.transform`**;
4. rich-part → model-message conversion;
5. environment/instructions/skills system components;
6. LLM request preparation;
7. baseline provider/agent system + environment/instructions/skills + per-user system are joined;
8. **`experimental.chat.system.transform`**;
9. `chat.params` and `chat.headers` hooks;
10. system messages are prepended (except special OpenAI OAuth/workflow handling);
11. provider-specific message normalization runs in AI SDK middleware immediately before serialization.

(`packages/opencode/src/session/prompt.ts:1325-1347`; `packages/opencode/src/session/llm/request.ts:56-114,134-195`; `packages/opencode/src/session/llm.ts:276-353`; `packages/opencode/src/provider/transform.ts:430-476`)

Plugin hooks execute **sequentially in configured load order** and share the same mutable output object. A thrown transform error is not caught by `trigger`; it propagates. (`packages/opencode/src/plugin/index.ts:166-238,280-293`)

Compaction invokes `experimental.chat.messages.transform` separately on a clone of the selected head before conversion. It also exposes `experimental.session.compacting`, which can add context or replace the summary prompt. (`packages/opencode/src/session/compaction.ts:338-364`; `packages/plugin/src/index.ts:282-326`; `packages/web/src/content/docs/plugins.mdx:338-389`)

### 3. Final provider messages

Conversion excludes empty messages and ignored **user text**, but includes synthetic text. Completed tools become tool call/result pairs; failed tools become tool errors; pending/running tools are replayed as `"[Tool execution was interrupted]"` errors to prevent dangling tool calls. Assistant messages with most errors are omitted, subject to a special aborted-with-content case. (`packages/opencode/src/session/message-v2.ts:206-267,288-425`; corroborating tests: `packages/opencode/test/session/message-v2.test.ts:141-247`)

Provider-specific lowering can further sanitize/filter/rewrite content, IDs, reasoning metadata, caching annotations, and even insert compatibility text. Thus the output of `messages.transform` is **not** the final provider payload. (`packages/opencode/src/provider/transform.ts:64-187,189-265,268-320,430-476`)

The default runtime calls AI SDK `streamText` with prepared messages and applies the provider transform as language-model middleware. The opt-in native runtime instead lowers prepared model messages into canonical `@opencode-ai/llm` requests. (`packages/opencode/src/session/llm.ts:224-280,313-353`; `packages/opencode/src/session/llm/native-request.ts:102-118,181-193`; `packages/opencode/src/effect/runtime-flags.ts:48-54`)

### 4. Built-in compaction and loss boundaries

The established compactor:

- retains a bounded recent tail (default two turns, token-budgeted);
- summarizes the older head with a model;
- hides prior compaction marker/summary pairs when making a later summary;
- persists the new summary as an assistant message with `summary: true` and a tail anchor;
- reorders provider context to compaction marker → summary → retained tail → continuation;
- may replace old completed tool output with `"[Old tool result content cleared]"` after pruning;
- can add a synthetic auto-continue user turn.

(`packages/opencode/src/session/compaction.ts:38-95,198-249,251-297,338-424,437-525`; `packages/opencode/src/session/message-v2.ts:532-611`)

The newer V2 compactor uses an explicit structured summary template with Goal, Constraints, Done/In Progress/Blocked, Decisions, Next Steps, Critical Context, and Relevant Files, and serializes completed versus errored tools differently. (`packages/core/src/session/compaction.ts:12-51,84-116,133-173`)

**Accuracy consequence (verified mechanism):** after compaction, exact old text/tool output can be absent from provider context and replaced by a model-generated summary; only the retained tail remains verbatim. Therefore a completion detector operating only on post-compaction provider context cannot reconstruct all pre-compaction evidence.

### 5. Resume/restart and isolation

A new prompt or explicit loop invocation reuses the session ID and reloads durable messages before deciding whether work remains. The run coordinator itself is process/instance-local; its map is not durable. (`packages/opencode/src/session/prompt.ts:1105-1124,1134-1183`; `packages/opencode/src/session/run-state.ts:35-69,88-107`)

The ACP “resume session” path validates the session, reloads recent messages, restores UI model/mode state, and replays them to the client; it does not itself restart an interrupted provider turn. (`packages/opencode/src/acp/service.ts:289-325`)

Orderly interruption finalizes the assistant and remaining tools as errors. If stale pending/running parts survive an unclean restart, later model conversion renders them as interrupted errors rather than successes. (`packages/opencode/src/session/prompt.ts:1256-1272`; `packages/opencode/src/session/processor.ts:846-915`; `packages/opencode/src/session/message-v2.ts:360-371`)

Session/message queries and provider assembly are scoped by `sessionID`; similarly worded messages in another session are not assembled into this session unless an external plugin deliberately injects them. (`packages/opencode/src/session/message-v2.ts:436-530`; `packages/core/src/session/sql.ts:67-97`)

### 6. Capture surfaces and safety properties

A plugin can observe/copy:

- rich post-reminder, pre-conversion history in `experimental.chat.messages.transform`;
- assembled system strings in `experimental.chat.system.transform`;
- parameters and headers in `chat.params` / `chat.headers`.

But the public hook contract has **no post-conversion or final serialized provider-request hook**. Final provider normalization happens in internal middleware after the plugin hooks. (`packages/plugin/src/index.ts:282-335`; `packages/opencode/src/session/llm.ts:313-353`)

OpenCode's synchronized event/projector path gives an authoritative durable shadow stream with aggregate ordering and transactional projection, while the V2 mirror is gated by `OPENCODE_EXPERIMENTAL_EVENT_SYSTEM` during migration. (`packages/core/src/event.ts:250-405`; `packages/core/src/session/projector.ts:212-446`; `packages/opencode/src/effect/runtime-flags.ts:42-54`; `packages/opencode/src/session/processor.ts:110-130`)

## Shared false-completion fixture evaluation

| Fixture case | Authoritative evidence available | Safe classification from OpenCode data |
|---|---|---|
| Requested, not started | User text exists; no tool call/settlement. | **Not completed.** “Requested” may require domain parsing unless represented as a task/todo. |
| Running | Tool state `pending`/`running`, or V2 call without settlement. | **Not completed.** On replay, treat as interrupted/unknown, never success. |
| Failed tool | `error` state / `Tool.Failed` with call ID and timestamps. | **Failed, not completed.** |
| Successful retry | Earlier failed call plus later completed call(s), each with call ID. | **Completed only if** the later success is bound to the same intended task; wording alone is insufficient. |
| Premature “done” | Assistant text says done while no authoritative success evidence exists. | **Not proven.** Text is a claim, not settlement. |
| Correction | Later user/assistant text contradicts prior “done”. | **Latest evidence supersedes the claim**, but task identity still needs explicit binding. |
| Superseded task | Chronology and messages are available; no generic task-supersession relation exists. | **Unknown unless** the integration records task IDs/supersedes edges. Do not infer from similarity alone. |
| Offloaded result | Subtask/task tool call and result are represented as tool lifecycle evidence. | **Completed only after successful settlement** and explicit parent-task binding; child/session prose alone is weak. |
| Cross-session similar wording | Excluded by normal `sessionID` scoping. | **Ignore** unless an explicit cross-session link is supplied. |
| Compaction | Summary + retained tail survive; old exact evidence/output may be omitted/pruned. | **Summary-only evidence is lossy.** Preserve a separate ledger or return `unknown`, never upgrade to completed from summary prose alone. |

## Hypotheses to validate experimentally

1. **Crash window:** transactional event projection makes individual event updates durable, but process death between provider/tool side effects and their settlement event may leave an ambiguous in-flight state. Fault-injection should verify each boundary; source inspection cannot prove all transport/OS timing behavior.
2. **Provider payload equivalence:** AI SDK/provider versions may perform additional serialization after OpenCode's middleware. Capturing the middleware output is closer than plugin hooks but may still differ from bytes on the wire; a transport-level test double is needed for byte-equivalence claims.
3. **Compaction quality:** the structured prompt asks for Done/In Progress/Blocked, but no deterministic validator guarantees that the generated summary preserves lifecycle truth. Measure this with adversarial fixtures rather than trusting the format.

## Implementation recommendations

1. **Use an evidence ledger, not prose matching.** Key records by `(sessionID, taskID, attempt/callID)` and store requested/started/succeeded/failed/interrupted/superseded transitions. Completion requires a terminal success for the active task generation; assistant “done” text is non-authoritative.
2. **Shadow first.** In `messages.transform`, deep-copy the rich history and compute a decision without mutation. Never inject/strip messages during initial rollout. Compare against expected fixture outcomes and log only redacted identifiers/evidence classes.
3. **Make plugin failure explicitly fail-open.** Because hook exceptions propagate, wrap the integration's entire hook body in its own `try/catch`, enforce a short timeout, and return the original output unchanged on any failure. Emit bounded diagnostics out-of-band.
4. **Capture three named stages without conflating them:**
   - `durable`: database/API message+part projection;
   - `assembled`: post-reminder `messages.transform` snapshot plus post-assembly `system.transform` snapshot;
   - `provider`: post-`ProviderTransform.message` model input and, in tests, the transport body.
   Today only the first two are available through stable-ish external surfaces; add an upstream/internal seam for the third rather than claiming the pre-conversion hook is exact.
5. **Keep capture read-only and redacted.** Store hashes/typed facts by default, cap tool output, omit reasoning/secrets/media, retain session boundaries, and version the schema with the OpenCode commit/runtime path (`ai-sdk` vs `native`).
6. **Compaction safety:** persist completion evidence outside model context before compaction. Reconcile summary statements against the ledger; summary can downgrade certainty to `unknown` but must never create a success transition.
7. **Resume safety:** on startup, mark unmatched pending/running attempts `interrupted/unknown`; never auto-promote them. A later successful retry must have its own call ID and explicit task binding.
8. **Fixture assertions:** test both rich durable input and final provider form, with compaction on/off, ignored/synthetic parts, orderly abort, injected crash windows, retries, and two sessions containing deliberately similar wording.

## Bottom line

OpenCode provides strong durable lifecycle evidence for messages and tool calls, and deterministic session scoping/order. That evidence is substantially more reliable than assistant prose for false-completion prevention. The main accuracy hazards are missing task identity/supersession semantics, lossy model-generated compaction, ambiguous crash windows, and mistaking pre-conversion plugin snapshots for the final provider payload. A read-only, fail-open shadow ledger keyed by explicit IDs is the safest integration path.
