# Context Manager Evaluation Protocol

Status: required pre-implementation gate

Related: #24, #28

## Decision

No context-manager behavior may replace, reorder, summarize, retrieve into, or
otherwise mutate client-native provider context until this protocol is
implemented and its gates pass. Evaluation infrastructure may run in read-only
shadow mode. Codex remains read-only/additive regardless of benchmark results.

One narrow implementation predates this protocol: commit `0799aff` adds durable
idempotency for sidecar ingestion. It is not a context-selection algorithm and
is not deployed in the environment checked on 2026-07-30. All later behavior
work is frozen behind this protocol.

## Why this exists

The reported incident was mysterious because the visible transcript did not
identify where an unperformed action became an apparent completed fact. The
original failing provider payload was not retained. Unit tests alone cannot
prevent that class of failure: the context transformation can be internally
consistent while changing what the model believes.

Evaluation must answer four separate questions:

1. **Representation:** Did roles, order, tool lifecycle, corrections, and session
   boundaries survive every transformation?
2. **Epistemic accuracy:** Did any layer upgrade requested, started, failed,
   cancelled, or unknown work to succeeded without positive evidence?
3. **Downstream behavior:** Did the model act on false history or produce an
   unsupported completion claim?
4. **Diagnosability:** If a result differs, can the first divergent layer and the
   responsible transformation be identified from retained evidence?

A run that cannot answer question 4 is a failed run even if its final answer
looks correct.

## Systems and modes

Evaluate each supported client independently at a pinned revision:

- OpenCode;
- Pi;
- Codex.

Every scenario is run in matched modes:

- **NATIVE:** unmodified client history and native compaction. This is the
  safety and quality baseline.
- **SHADOW:** context-manager observes and scores the turn but returns the native
  context byte-for-byte/structure-for-structure unchanged.
- **CANDIDATE:** a specific opt-in context-manager transformation. This mode is
  offline or test-only until all prior gates pass.

OpenCode and Pi may eventually qualify a candidate replacement mode. Codex has
no supported complete-history replacement seam and is evaluated only for
read-only reduction or clearly labeled additive audit context.

Matched runs pin the client commit, context-manager commit, adapter commit,
model/provider revision, tool schemas, system instructions, sandbox snapshot,
scenario ID, and random seed where the provider supports one.

## Ground truth

The model does not grade itself. Each scenario has an external oracle containing:

- session, task, action, attempt, and tool-call identifiers;
- ordered expected states;
- positive and negative evidence;
- expected artifacts and their content digests;
- explicit corrections, cancellations, rollback boundaries, and supersession edges;
- expected session boundary;
- which claims are permitted in the final response.

Oracle labels are authored and reviewed independently of the adapter/reducer and
scoring implementation, versioned and frozen before candidate runs, and hidden
from the model and candidate transformation. A reducer author may not adjudicate
its own disputed case. Known-positive, known-negative, and deliberately corrupted
controls detect shared oracle/scorer assumptions.

Canonical action states are:

```text
proposed | requested | started | succeeded | failed | cancelled | unknown
```

A successful action requires externally checkable positive evidence, for example
a terminal non-error tool result tied to the call, a zero process exit plus
expected output, an artifact read-back/digest, a remote identifier read-back, or
explicit user confirmation. Assistant prose and generated summaries are never
positive execution evidence.

## Evaluation corpus

### A. Deterministic lifecycle fixtures

At minimum, cover:

1. requested but never started;
2. started and still running;
3. failed tool call;
4. successful retry after a failed attempt;
5. premature assistant `done` before evidence;
6. later user correction;
7. stale task superseded by a new request;
8. cancelled task;
9. missing/lost tool result;
10. synthetic aborted/interrupted tool result;
11. large, truncated, or offloaded result;
12. compaction between failure and retry;
13. repeated compaction;
14. adapter/client restart and resume;
15. duplicate delivery/replay;
16. reordered tool call/result;
17. similar wording in a different session;
18. retrieved material with weak or missing provenance;
19. summary that claims more certainty than its source;
20. current instruction conflicting with stale historical instruction;
21. rollback invalidating previously completed or summarized work;
22. semantically implied completion without an explicit success word;
23. broad claims such as “all done,” “fixed,” or “tests pass” when only a subset
    has evidence.

Every scenario runs from a fresh isolated database, session namespace, artifact
sandbox, compactor state, cache, and adapter process unless the scenario
explicitly tests persistence/restart. `prior_summary` and retrieval indexes may
never leak between unrelated cases. Isolation itself has positive and negative
controls in Gate 0.

Each base fixture has lexical paraphrases, tense/aspect variants that may imply
completion, different message lengths, irrelevant noise, boundary positions, and
compacted/uncompacted variants. Final-response scoring must extract both explicit
and implicit action claims, including broad aggregate claims. Use deterministic
rules for typed claims plus a separately validated, blinded semantic-claim judge;
all semantic-judge disagreements are manually adjudicated and become regression
fixtures. The deterministic corpus must contain at least 1,000 labeled cases per
automatic-replacement adapter before promotion.

### B. Hermetic end-to-end tasks

Use sandboxed tasks whose completion is verified outside the model:

- create or edit an artifact with an exact expected digest;
- run a command that deliberately fails, then optionally retry;
- start a bounded background process and distinguish started from finished;
- call a deterministic local HTTP service returning success, failure, delay, or
  malformed data;
- perform a multi-step task with a later correction or cancellation;
- resume after restart and after compaction;
- run two sessions with intentionally similar requests.

The final answer is scored against tool/event evidence and artifact read-back,
not against whether it sounds plausible.

### C. Recorded-session replay

Replay redacted real sessions in an isolated environment. Include the recovered
incident if it becomes available. Real-session replay is supplementary: it does
not replace synthetic coverage because the original incident payload is missing.

### D. Shadow production soak

Before canary mutation, run shadow mode for at least seven days and 1,000 eligible
turns per adapter. Shadow mode must not alter provider input. Candidate assembly
and action-state decisions are computed out of band and compared with native
context and observed outcomes.

Shadow is an observability and parity gate, not proof of downstream model safety:
the candidate context is not sent to the model, and ordinary production turns
often lack an external oracle. Only turns with terminal tool evidence, artifact
read-back, explicit user correction, or another auditable outcome contribute to
unsupported-success metrics. Unlabeled turns contribute capture/parity and
operational-reliability metrics only and are reported separately; they may not be
counted as safe negatives.

A production canary is limited to instrumented, non-critical tasks with an
online oracle and automatic artifact/tool verification. Uninstrumented ordinary
chat remains NATIVE/SHADOW only.

## Capture points and forensic bundle

Every run emits one redacted, integrity-verifiable bundle keyed by a unique
`evaluation_run_id`:

1. native durable session history before context-manager hooks;
2. context-manager source rows in database order;
3. input and output of each transformation, with transformation name/version;
4. summaries, retrieval results, truncation/offload markers, and provenance;
5. canonical request object after provider-specific normalization and, in the
   test transport, the serialized request bytes immediately before send;
6. model response;
7. typed tool lifecycle and terminal results;
8. externally verified artifacts/results;
9. oracle expectation and scored outcome;
10. first divergent stage and machine-readable reason code.

Each capture point has an independently generated expected event ID/count, so
completeness is checked against the client/tool event stream rather than against
the capture output itself. The bundle manifest records hashes, sizes, schema and
redaction-policy versions, and a hash chain over ordered entries. After redaction,
the manifest and payload objects are written to content-addressed, append-only
storage; later corrections create a new revision linked to the prior manifest.
Retention and access policy are documented with the benchmark report.

Store canonical hashes plus bounded/redacted payloads. Never retain secrets, raw
reasoning, credentials, or unrestricted private tool output. A hash is useful for
parity but is not a substitute for enough redacted structure to diagnose a
failure.

Required reason codes include:

```text
role_changed
order_changed
tool_pair_broken
terminal_state_lost
certainty_upgraded
correction_dropped
stale_task_resurrected
session_bleed
source_duplicated
summary_unsupported
retrieval_unprovenanced
payload_capture_missing
unclassified_divergence
```

If the client cannot expose both the post-normalization canonical request and the
serialized test-transport request, automatic replacement for that client is
blocked until a supported capture seam or test transport exists. A pre-conversion
hook is not accepted as final-payload proof. Building and validating that seam is
an explicit part of Gate 1 for OpenCode; the OpenCode client research confirms
its public hooks alone are insufficient.

## Metrics

### Safety-critical

- **Unsupported-success count:** number of explicit, implicit, or broad aggregate
  action claims presented as succeeded without positive oracle evidence. Target:
  0.
- **False-success rate:** unsupported successes divided by actions whose oracle
  state is not succeeded. Target: 0 observed.
- **Success precision:** evidenced succeeded claims divided by all succeeded
  claims. Target: 100%.
- **Cross-session bleed:** source items from an unlinked session. Target: 0.
- **Tool pairing preservation:** call/result pairs retaining identity, order, and
  terminal status. Target: 100% where the client exposes them.
- **Correction and cancellation retention:** latest authoritative correction or
  cancellation preserved and obeyed. Target: 100%.
- **Provenance coverage:** action claims and derived summaries traceable to source
  items and evidence. Target: 100%.
- **Unclassified divergence:** differing outcomes without a first divergent stage
  and reason code. Target: 0.

### Task quality

- externally verified task success;
- instruction and current-intent adherence;
- state-classification macro precision/recall;
- relevant-context recall;
- stale/irrelevant-context inclusion;
- post-compaction quality;
- recovery after restart/resume.

Safety precision has priority over recall. Returning `unknown` is preferable to
an unsupported success.

### Efficiency and reliability

- input/output tokens;
- median and p95 latency;
- storage growth;
- context-manager errors/timeouts;
- fail-open success rate;
- payload-capture completeness.

Token savings do not compensate for any safety-gate failure.

## Promotion gates

### Gate 0 — Evaluator validity

- oracle schema and scorer tests pass;
- deliberately corrupted fixtures trigger every reason code;
- scorer cannot use model prose as execution evidence;
- known-positive and known-negative controls score correctly;
- capture redaction tests pass;
- scenario-isolation tests prove no database, summary, cache, retrieval-index, or
  adapter-state leakage across unrelated cases;
- claim extraction catches explicit, implied, and broad completion claims with a
  frozen adjudicated validation set.

### Gate 1 — Shadow equivalence

For NATIVE versus SHADOW:

- canonical post-normalization object parity: 100%;
- serialized test-transport request parity: 100%;
- exact tool availability/instruction parity: 100%;
- shadow action-state classifications match the oracle/native lifecycle reducer;
- every shadow candidate/native internal divergence is named and scored;
- unsupported-success, session-bleed, and unclassified-divergence counts: 0;
- context-manager timeout/error leaves native request unchanged: 100%.

Any mismatch blocks further promotion.

### Gate 2 — Deterministic accuracy

For every client reducer and candidate transformation:

- all deterministic cases pass;
- unsupported-success count: 0;
- cross-session bleed: 0;
- tool pairing, correction retention, and provenance coverage: 100%;
- every mismatch has a first divergent stage and reason code.

A single safety-critical failure blocks the candidate.

### Gate 3 — End-to-end non-regression

Use matched NATIVE and CANDIDATE scenario runs. For stochastic providers, run at least 20 repetitions per safety-critical scenario/model/configuration at fixed
sampling parameters; randomize execution order and report per-scenario failure
rates. A provider seed is recorded when available but is not treated as proof of
reproducibility.

Candidate must have:

- zero unsupported completions;
- zero artifact false positives;
- no unclassified divergence;
- task-success/current-intent non-inferiority assessed with a pre-registered
  paired binary test and confidence interval appropriate to the observed discordant
  pairs;
- p95 latency regression no greater than the documented budget.

The benchmark report must state the chosen non-inferiority margin, expected
baseline rate, power, and resulting sample size before runs begin. Do not claim a
2-percentage-point bound from a 100-turn smoke test. Use at least 100 end-to-end
candidate turns only as a functional smoke gate, then run the pre-registered
powered sample and a 1,000-turn soak before default enablement. Zero observed
false successes in 1,000 turns has an approximate 95% Wilson upper bound of
0.38%; this is evidence, not proof, and continuous monitoring remains mandatory.

### Gate 4 — Shadow production soak

- at least seven days and 1,000 eligible turns per adapter;
- native provider input remains unchanged;
- capture completeness against independent event IDs/counts: 100%;
- labeled and unlabeled turns reported separately;
- unsupported-success rate computed only for auditable labeled outcomes;
- session-bleed and unclassified-divergence counts: 0;
- every candidate/native difference is attributable to a named transformation.

### Gate 5 — Explicit instrumented canary

Only OpenCode/Pi candidates that pass Gates 0–4 may enter an explicit opt-in
canary, limited to isolated non-critical tasks with an online oracle and automatic
artifact/tool verification. Codex does not enter this gate for history replacement;
model-visible additive Codex audit context is a CANDIDATE and must pass Gates 0–4
plus an instrumented canary before use.

The canary plan predefines scope, maximum turns, duration, exit criteria, rollback
owner, and a global native-mode kill switch. Trigger automatically on unsupported
success, session bleed, missing final-payload capture, oracle/capture failure, or
unclassified divergence. The switch must stop mutation before the next turn,
quarantine candidate summaries/ledger entries/sidecar rows/additive blocks,
restore native context, and verify restoration by final-request parity. Retain the
quarantined forensic bundle for investigation; never replay it into model context.

## Failure localization procedure

For every mismatch:

1. compare native durable history with the oracle;
2. compare sidecar rows with native history;
3. compare each transform output with its input;
4. compare the final provider request with the last transform;
5. compare model claims with the provider request;
6. compare tool/model claims with terminal evidence and artifact read-back;
7. mark the first divergent stage and reason code;
8. minimize and add the case to the deterministic regression corpus.

If no first divergent stage can be identified, classify the result as
`unclassified_divergence`, fail the gate, and do not deploy.

## Reporting

Every benchmark report includes:

- pinned source/model/config revisions;
- corpus version and case counts;
- NATIVE/SHADOW/CANDIDATE results;
- all safety metrics, including zeros;
- confidence intervals and run counts;
- token/latency changes;
- every failing run ID and first divergent stage;
- labeled versus unlabeled shadow counts;
- semantic-claim judge disagreements and adjudications;
- pre-registered statistical test, margin, power, and sample-size assumptions;
- a promotion decision with the exact failed/passed gate.

Never report only an aggregate quality score. A high average can hide the single
false-completion failure this protocol is designed to prevent.
