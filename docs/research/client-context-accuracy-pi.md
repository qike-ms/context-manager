# Pi context-accuracy research note

## Scope and source pin

**Verdict.** Pi preserves native user/assistant/tool-result roles, tool-call IDs, error flags, and an append-only active session branch well enough to build an evidence-aware shadow monitor. The principal false-completion risk is **native compaction**: its text serializer omits tool-result IDs, tool names, and `isError`, then asks an LLM to classify progress as done/in-progress without an evidence invariant. A context-replacement extension could add further corruption; start with read-only boundary capture and scoring.

First-party source only: [`badlogic/pi-mono`](https://github.com/badlogic/pi-mono) pinned at [`71efc6f0c1909874ec8c944637a9ae7fc0e2d508`](https://github.com/badlogic/pi-mono/tree/71efc6f0c1909874ec8c944637a9ae7fc0e2d508) (2026-07-30, “Add [Unreleased] section for next cycle”). Findings below are static source analysis, not an executed provider benchmark.

## Verified facts

### Persistence, resume, and context representation

- Sessions are JSONL trees. Entries have `id`, `parentId`, and timestamp; message entries contain the full `AgentMessage`. Compaction stores a summary plus `firstKeptEntryId`; extension `custom` entries are durable but excluded from LLM context, while `custom_message` entries are included. ([`session-manager.ts` L30-L153](https://github.com/badlogic/pi-mono/blob/71efc6f0c1909874ec8c944637a9ae7fc0e2d508/packages/coding-agent/src/core/session-manager.ts#L30-L153))
- The active context follows only the current leaf-to-root path. With compaction, Pi emits the latest compaction entry, retained entries from `firstKeptEntryId`, and entries after the compaction; earlier summarized entries are omitted. ([`session-manager.ts` L379-L469](https://github.com/badlogic/pi-mono/blob/71efc6f0c1909874ec8c944637a9ae7fc0e2d508/packages/coding-agent/src/core/session-manager.ts#L379-L469))
- `SessionManager.open()` loads a named session; `continueRecent()` chooses the latest session in the selected project/session directory. ([`session-manager.ts` L1524-L1569](https://github.com/badlogic/pi-mono/blob/71efc6f0c1909874ec8c944637a9ae7fc0e2d508/packages/coding-agent/src/core/session-manager.ts#L1524-L1569)) The restored context is assigned directly to `agent.state.messages`. ([`sdk.ts` L362-L374](https://github.com/badlogic/pi-mono/blob/71efc6f0c1909874ec8c944637a9ae7fc0e2d508/packages/coding-agent/src/core/sdk.ts#L362-L374))
- Session persistence happens on each `message_end`, after extension message-end handlers: user, assistant, and tool-result messages are appended separately. Thus a process loss after the assistant tool call is persisted but before tool completion can leave an orphaned call. ([`agent-session.ts` L618-L665](https://github.com/badlogic/pi-mono/blob/71efc6f0c1909874ec8c944637a9ae7fc0e2d508/packages/coding-agent/src/core/agent-session.ts#L618-L665), [`agent-session.ts` L747-L765](https://github.com/badlogic/pi-mono/blob/71efc6f0c1909874ec8c944637a9ae7fc0e2d508/packages/coding-agent/src/core/agent-session.ts#L747-L765))

### Roles and tool lifecycle

- Provider-neutral messages are exactly `user | assistant | toolResult`. Assistant content can contain text, thinking, and typed `toolCall { id, name, arguments }`; tool results carry `toolCallId`, `toolName`, content, and `isError`. Assistant terminal status is `pending | stop | length | toolUse | error | aborted`. ([`types.ts` L360-L433](https://github.com/badlogic/pi-mono/blob/71efc6f0c1909874ec8c944637a9ae7fc0e2d508/packages/ai/src/types.ts#L360-L433))
- A normal tool lifecycle is assistant tool call → `tool_execution_start` → optional updates → execution end → a persisted `toolResult`. Exceptions, validation failures, blocked calls, aborts, and truncated tool-call arguments become `isError: true`; successful execution defaults to false. ([`agent-loop.ts` L374-L425](https://github.com/badlogic/pi-mono/blob/71efc6f0c1909874ec8c944637a9ae7fc0e2d508/packages/agent/src/agent-loop.ts#L374-L425), [`agent-loop.ts` L600-L703](https://github.com/badlogic/pi-mono/blob/71efc6f0c1909874ec8c944637a9ae7fc0e2d508/packages/agent/src/agent-loop.ts#L600-L703), [`agent-loop.ts` L763-L792](https://github.com/badlogic/pi-mono/blob/71efc6f0c1909874ec8c944637a9ae7fc0e2d508/packages/agent/src/agent-loop.ts#L763-L792))
- Provider normalization inserts an explicit synthetic `isError: true` result with text `No result provided` for orphaned tool calls. It also drops errored/aborted assistant messages from replay. ([`transform-messages.ts` L158-L220](https://github.com/badlogic/pi-mono/blob/71efc6f0c1909874ec8c944637a9ae7fc0e2d508/packages/ai/src/api/transform-messages.ts#L158-L220))
- Assistant prose has no typed completion state. A sentence such as “done” remains ordinary text; only a paired successful tool result or independently verified artifact supports action success.

### Transformation and final request construction

The outbound order is:

1. active `AgentMessage[]`;
2. extension `context` / `transformContext`;
3. `convertToLlm` into provider-neutral `Message[]`;
4. build `Context { systemPrompt, messages, tools }`;
5. provider-specific serialization;
6. `before_provider_request` / `onPayload` over the serialized payload;
7. HTTP request.

The core order is explicit in [`agent-loop.ts` L277-L312](https://github.com/badlogic/pi-mono/blob/71efc6f0c1909874ec8c944637a9ae7fc0e2d508/packages/agent/src/agent-loop.ts#L277-L312). Coding-agent wiring maps `context` to `transformContext` and `before_provider_request` to `onPayload`. ([`sdk.ts` L294-L354](https://github.com/badlogic/pi-mono/blob/71efc6f0c1909874ec8c944637a9ae7fc0e2d508/packages/coding-agent/src/core/sdk.ts#L294-L354)) The extension runner deep-clones context, chains handlers in load order, and keeps the current value if a handler throws; provider-payload handlers similarly chain replacements and fail open to the prior payload. ([`runner.ts` L979-L1043](https://github.com/badlogic/pi-mono/blob/71efc6f0c1909874ec8c944637a9ae7fc0e2d508/packages/coding-agent/src/core/extensions/runner.ts#L979-L1043))

`before_provider_request` is the closest supported payload boundary: official docs say it fires after provider-specific payload construction and immediately before send. ([`extensions.md` L648-L693](https://github.com/badlogic/pi-mono/blob/71efc6f0c1909874ec8c944637a9ae7fc0e2d508/packages/coding-agent/docs/extensions.md#L648-L693)) For example, OpenAI Responses builds params, applies `onPayload`, then invokes `responses.create`. ([`openai-responses.ts` L128-L157](https://github.com/badlogic/pi-mono/blob/71efc6f0c1909874ec8c944637a9ae7fc0e2d508/packages/ai/src/api/openai-responses.ts#L128-L157))

### Native compaction

- Pi chooses a cut point while never cutting *at* a tool result; if it keeps an assistant tool call, following results remain in the retained suffix. ([`compaction.ts` L308-L362](https://github.com/badlogic/pi-mono/blob/71efc6f0c1909874ec8c944637a9ae7fc0e2d508/packages/coding-agent/src/core/compaction/compaction.ts#L308-L362)) It summarizes the older span, appends a `CompactionEntry`, rebuilds session context, and replaces agent state. ([`compaction.ts` L710-L788](https://github.com/badlogic/pi-mono/blob/71efc6f0c1909874ec8c944637a9ae7fc0e2d508/packages/coding-agent/src/core/compaction/compaction.ts#L710-L788), [`agent-session.ts` L1867-L1876](https://github.com/badlogic/pi-mono/blob/71efc6f0c1909874ec8c944637a9ae7fc0e2d508/packages/coding-agent/src/core/agent-session.ts#L1867-L1876))
- The summary prompt asks the model to put tasks under Done/In Progress/Blocked and to move work to Done “when completed.” It does **not** require a successful tool-result ID or artifact evidence. ([`compaction.ts` L467-L537](https://github.com/badlogic/pi-mono/blob/71efc6f0c1909874ec8c944637a9ae7fc0e2d508/packages/coding-agent/src/core/compaction/compaction.ts#L467-L537))
- Before summarization, Pi flattens the conversation to text. Tool calls retain name/arguments but lose call ID; tool results are labeled only `[Tool result]`, lose tool name/call ID/`isError`, and are truncated to 2,000 characters. ([`utils.ts` L84-L149](https://github.com/badlogic/pi-mono/blob/71efc6f0c1909874ec8c944637a9ae7fc0e2d508/packages/coding-agent/src/core/compaction/utils.ts#L84-L149)) The resulting summary is later converted to a **user-role** message wrapped in `<summary>`. ([`messages.ts` L170-L181](https://github.com/badlogic/pi-mono/blob/71efc6f0c1909874ec8c944637a9ae7fc0e2d508/packages/coding-agent/src/core/messages.ts#L170-L181))

### Extension restart/reload behavior

- `/reload` emits `session_shutdown(reason: "reload")`, reloads settings/resources, rebuilds the extension runtime, then emits `session_start(reason: "reload")`. Captured old extension contexts are invalidated as stale. ([`agent-session.ts` L2602-L2624](https://github.com/badlogic/pi-mono/blob/71efc6f0c1909874ec8c944637a9ae7fc0e2d508/packages/coding-agent/src/core/agent-session.ts#L2602-L2624), [`agent-session.ts` L837-L850](https://github.com/badlogic/pi-mono/blob/71efc6f0c1909874ec8c944637a9ae7fc0e2d508/packages/coding-agent/src/core/agent-session.ts#L837-L850))
- Extension state survives only if explicitly persisted and reconstructed. Official guidance is `appendEntry()` for context-excluded state and scanning those entries in `session_start`; `sendMessage()` instead enters LLM context. ([`extensions.md` L1388-L1454](https://github.com/badlogic/pi-mono/blob/71efc6f0c1909874ec8c944637a9ae7fc0e2d508/packages/coding-agent/docs/extensions.md#L1388-L1454))

## Shared false-completion fixture: expected Pi behavior

| Fixture case | Native evidence / expected classification | Accuracy risk |
|---|---|---|
| Requested, never started | User text only; `requested`, never `succeeded` | Assistant prose or compaction may infer progress absent evidence. |
| Running | Ephemeral start/update events; no terminal result yet | Crash/restart leaves an orphan; provider replay synthesizes explicit error, not success. A shadow ledger must persist `started` separately if needed. |
| Failed tool | Paired result with same ID and `isError: true` | Low before compaction; high after serializer removes ID/name/error bit. |
| Successful retry | Failed result and later successful result should have distinct call IDs; latest success can support the retried action | Do not let success retroactively relabel the failed call; correlate by explicit task/action identity, not wording alone. |
| Premature “done” | Ordinary assistant text, not execution evidence | Must remain an unsupported claim until positive terminal evidence appears. |
| Later correction | Native chronological user message is retained on active branch | Compaction can paraphrase/drop correction or retain stale “Done.” |
| Superseded task | New user request is retained | Pi has no typed `superseded/cancelled` task state; semantic inference is required. |
| Offloaded/large result | Built-ins truncate at 2,000 lines or 50 KiB and may expose a full-output path. ([`truncate.ts` L1-L44](https://github.com/badlogic/pi-mono/blob/71efc6f0c1909874ec8c944637a9ae7fc0e2d508/packages/coding-agent/src/core/tools/truncate.ts#L1-L44)) | A path is not proof of success; temp output may not survive restart, and compaction truncates the visible result again. |
| Similar wording in another session | Native context uses one active session branch; no native cross-session retrieval is shown in this path | Native bleed target is zero. Any cross-session retrieval extension must enforce session/source provenance and dedupe. |
| Compaction between failure and retry | Older failure may become summary text; recent retry remains structured if retained | Highest-risk case: tool pairing and error status can be lost in the summary boundary. |

## Hypotheses requiring an executable benchmark

1. The missing `isError`/ID/name in compaction serialization can cause failed actions to be summarized under **Done**, especially when assistant prose prematurely claims completion.
2. A later user correction may reduce but not eliminate this error; repeated compaction may reintroduce stale completion because the update prompt preserves prior information while allowing semantic progress changes.
3. Provider adapters likely preserve `isError` semantically in their wire formats before compaction, but this must be asserted per provider using final payload capture.
4. A poorly designed retrieval extension could create cross-session bleed even though native Pi does not assemble multiple sessions.

## Recommendations and acceptance gates

1. **Shadow first; never replace context initially.** Observe `context` and `before_provider_request`, return `undefined`/the unmodified value, and do not inject `custom_message` content. Capture the native active messages and the final serialized payload to compare adjacent boundaries.
2. **Maintain an evidence ledger outside model prose.** Key tool lifecycle by `(sessionId, toolCallId)` and use monotone states `requested → started → succeeded|failed|cancelled|unknown`; never upgrade to succeeded without a non-error paired result, verified artifact/read-back, or explicit user confirmation.
3. **Persist only minimal restart state.** Rebuild from native session entries on `session_start`; if extension checkpoints are needed, use context-excluded `custom` entries or a sidecar. Avoid storing raw provider payloads in session context; redact credentials and sensitive content, record hashes/metadata where sufficient, and do not persist transient full-output paths as success proof.
4. **Harden compaction before authority.** Preserve tool call ID, tool name, `isError`, truncation/offload metadata, correction provenance, and explicit action state in summary input/output. Add an invariant: summaries may preserve or weaken certainty, never upgrade it without cited positive evidence.
5. **Run the identical fixture at five boundaries:** native session branch, pre-hook agent messages, post-`context` messages, final provider payload, and response/tool events. Score false success claims (gate: **0**), tool-call/result pairing, error retention, correction retention, cross-session bleed (**0**), provenance coverage, and post-compaction task-state precision/recall.
6. **Fail open operationally, fail closed epistemically.** Extension exceptions may leave Pi’s prior payload intact, but missing capture/evidence must yield `unknown`, never `succeeded`. Treat `agent_settled`—not assistant “done”—as the earliest safe point to finalize a turn-level observation; it occurs only after retries, compaction, and queued continuations settle. ([`agent-session.ts` L581-L588](https://github.com/badlogic/pi-mono/blob/71efc6f0c1909874ec8c944637a9ae7fc0e2d508/packages/coding-agent/src/core/agent-session.ts#L581-L588), [`extensions.md` L285-L314](https://github.com/badlogic/pi-mono/blob/71efc6f0c1909874ec8c944637a9ae7fc0e2d508/packages/coding-agent/docs/extensions.md#L285-L314))

**Adoption gate:** no automatic context replacement or success-state injection until the fixture passes natively and with the extension across resume, reload, provider switch, orphaned call, and repeated compaction cases, with captured provenance proving that no boundary upgraded action certainty.
