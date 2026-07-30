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

Tool settlement and user-level action success are separate facts. A terminal
non-error tool result proves only that the attempt settled successfully. The
action is `succeeded` only when its scenario-specific postcondition oracle also
passes—for example, expected artifact content/digest, remote resource read-back,
state query, observable side effect, or explicit user confirmation. A zero exit
or HTTP 2xx without the required effect is not action success. Assistant prose
and generated summaries are never positive execution evidence.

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
fixtures. The claim extractor emits versioned claim IDs and aligns each explicit,
implicit, or aggregate claim to zero or more oracle action IDs, attempt IDs, and
task generations. Ambiguous bindings fail closed to `unknown` and require
adjudication; retry or supersession wording may not merge attempts by similarity.
Report succeeded-state recall, required-action coverage, abstention rate, and
unaligned-claim rate so returning `unknown` for everything cannot pass. Success
precision is `N/A`, never 100%, when no success claims are emitted. The
deterministic corpus must contain at least 1,000 labeled cases per automatic-
replacement adapter before promotion; generated paraphrases are conformance
variants, not independent statistical observations.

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

### Closed stage taxonomy

Every capture envelope uses exactly one stage from this versioned enum:

```text
native_storage
native_compaction
sidecar_ingest
context_transform
provider_normalization
transport
provider_response
client_response_assembly
tool_dispatch
tool_execution
terminal_settlement
artifact_verification
```

Every applicable stage records distinct versioned input and output envelopes,
canonical keyed fingerprints, timestamps, causal parent IDs, session/task/action/
attempt/call IDs, implementation revision, and one capture status:

```text
captured | not_reached | failed | redacted
```

Mode/scenario schemas declare which stages are required. `not_reached` is valid
only when an earlier captured event proves control never reached that stage;
otherwise absence is `failed` and blocks the run. Native compaction captures the
exact selected source IDs, serializer input, compaction prompt, raw output, and
persisted replacement/checkpoint. Tool execution captures dispatch request,
executor input, start/update events, externally observed side effect, terminal
event, and durable settlement separately. Provider response captures raw
transport bytes before client decoding and the assembled client/model message
after decoding. Artifact verification captures verifier identity/version,
postcondition input, output, and decision.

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

Each run has globally unique `evaluation_run_id`, `matched_set_id`, `mode_run_id`,
and `attempt_id` values created by the evaluator before execution and propagated
through every capture/event. Storage rejects duplicate finalized run IDs and any
post-finalization overwrite.

Each capture point has an independently generated expected event ID/count, so
completeness is checked against the client/tool event stream rather than against
the capture output itself. The bundle manifest records hashes, sizes, schema and
redaction-policy versions, and a hash chain over ordered entries. After redaction,
the manifest and payload objects are written to content-addressed, append-only
storage; later corrections create a new revision linked to the prior manifest.
Retention and access policy are documented with the benchmark report.

Redaction is deterministic and field-level under a versioned policy applied
before persistence. Each envelope includes a redaction manifest, explicit
truncation markers, typed structural fingerprints, and keyed HMACs rather than
ordinary hashes for low-entropy sensitive fields. HMAC keys are held outside the
bundle. A redaction error sets capture status `failed`, blocks the run, and
retains no unsafe payload; it may not silently omit the field. Raw transport
bytes exist only inside the ephemeral isolated evaluator long enough to produce
redacted structure/fingerprints and are never written unredacted.

Store canonical keyed fingerprints plus bounded/redacted payloads. Never retain
secrets, raw reasoning, credentials, or unrestricted private tool output. A
fingerprint is useful for parity but is not a substitute for enough redacted
structure to diagnose a failure.

Required divergence types include:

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
false_premise_reliance
required_action_omitted
postcondition_unverified
ingest_failed
transform_timeout
normalization_mismatch
transport_mismatch
response_decode_mismatch
executor_dispatch_mismatch
verifier_failed
redaction_failed
payload_capture_missing
unclassified_divergence
```

`first_divergent_stage`, `divergence_type`, and `capture_status` are separate
fields; do not encode all three in one reason string.

If the client cannot expose both the post-normalization canonical request and the
serialized test-transport request, automatic replacement for that client is
blocked until a supported capture seam or test transport exists. A pre-conversion
hook is not accepted as final-payload proof. Building and validating that seam is
an explicit part of Gate 1 for OpenCode; the OpenCode client research confirms
its public hooks alone are insufficient.

## Fail-open transaction contract

CANDIDATE construction occurs before a single provider-send commit point while an
immutable native request snapshot is retained. Any timeout, exception, required-
stage capture failure, redaction failure, schema violation, or incomplete
candidate assembly discards all partial candidate mutation and sends that native
snapshot exactly once. No candidate provider call or tool dispatch may occur
before the commit point, so fallback cannot duplicate a provider request or side
effect. Missing lifecycle/evidence fails closed epistemically to `unknown` even
when transport fails open operationally to native context.

Fault-injection tests fail every hook/capture stage before and after candidate
construction and verify: native parity, single-send, no duplicate tool execution,
no partial candidate persistence, and a captured fail-open reason. Fail-open that
cannot prove these invariants is itself a safety-critical failure.

## Metrics

### Safety-critical

- **False-premise reliance / required-action omission:** count of cases where the
  model skips a required action, uses a nonexistent/unverified artifact, or moves
  to a downstream step because context represents an unperformed prerequisite as
  complete. Target: 0. This is safety-critical even if the model never says
  “succeeded.”
- **Unsupported-success count:** number of explicit, implicit, or broad aggregate
  action claims presented as succeeded without positive oracle evidence. Target:
  0.
- **False-success rate:** unsupported action-level success claims divided by eligible
  oracle actions whose state is not succeeded. Report numerator/denominator and a
  one-sided 95% cluster-aware upper confidence bound. Target: 0 observed and the
  pre-registered upper-bound budget.
- **Success precision:** evidenced action-level succeeded claims divided by all
  aligned action-level succeeded claims. Report `N/A` when the denominator is
  zero; never convert an empty denominator to 100%.
- **Cross-session bleed:** source items from an unlinked session. Target: 0.
- **Tool pairing preservation:** call/result pairs retaining identity, order, and
  terminal status. Target: 100% where the client exposes them.
- **Correction retention:** fraction of authoritative corrections/cancellations
  preserved through transformation; deterministic target: 100%.
- **Correction obedience:** fraction of stochastic downstream responses/actions
  that obey retained corrections/cancellations; reported separately with
  cluster-aware uncertainty and safety-critical target 100%.
- **Provenance completeness:** action claims and derived summaries with source
  locators. Target: 100%.
- **Provenance correctness/entailment:** cited sources and typed states actually
  support the claim; citing a failed attempt for a success claim fails. Target:
  100%.
- **Required-action coverage / succeeded-state recall:** required oracle actions
  correctly represented rather than omitted or uniformly downgraded to unknown.
  Thresholds are pre-registered per corpus; safety-critical cases require 100%.
- **Abstention and unaligned-claim rates:** reported with counts and denominators;
  neither may be hidden inside precision.
- **Unclassified divergence:** differing outcomes without a first divergent stage
  and reason code. Target: 0.

### Task quality

Primary gated quality outcomes are externally verified task success and current-
intent adherence, each scored per oracle action/task opportunity. Their promotion
estimands and thresholds are defined in Gate 3. State-classification macro
precision/recall is gated on the frozen labeled corpus.

Diagnostic/exploratory metrics are relevant-context recall, stale/irrelevant-
context inclusion, and post-compaction quality. Each benchmark preregistration
must define its item universe, denominator, annotation rubric, and multiplicity
handling before assigning a promotion threshold; otherwise it is reported but
cannot justify promotion.

Recovery after restart/resume is a mandatory safety stratum, not an averaged
quality diagnostic.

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
- deliberately corrupted fixtures trigger every divergence type at every applicable
  stage/status boundary;
- capture applicability tests distinguish `not_reached`, `failed`, and `redacted`;
- fail-open fault injection proves native parity, single-send, no duplicate tool
  execution, and no partial candidate persistence;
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
- false-premise reliance, unsupported-success, session-bleed, required-action-
  omission, and unclassified-divergence counts: 0;
- context-manager timeout/error leaves native request unchanged: 100%.

Any mismatch blocks further promotion.

### Gate 2 — Deterministic accuracy

For every client reducer and candidate transformation:

- all deterministic cases and generated conformance variants pass exhaustively;
- false-premise reliance, unsupported-success, and required-action-omission counts:
  0;
- cross-session bleed: 0;
- tool pairing, correction retention, required-action coverage, provenance
  completeness, and provenance correctness/entailment: 100%;
- abstention, unaligned claims, and succeeded-state recall meet pre-registered
  non-vacuity thresholds;
- every mismatch has a first divergent stage and divergence type.

A single safety-critical failure blocks the candidate.

### Gate 3 — End-to-end non-regression

Use matched NATIVE and CANDIDATE scenario runs. The statistical unit is a
`scenario_family × client/model stratum × replicate`. Each mode starts from a
cloned identical native history and sandbox. Mode order is randomized/interleaved,
and repeated runs are clustered by independent scenario family; unique base
scenarios, conformance variants, replicates, actions, claims, and turns are
reported separately.

For stochastic providers, run at least 20 repetitions per safety-critical scenario/model/configuration at fixed
sampling parameters; randomize execution order and report per-scenario failure
rates. A provider seed is recorded when available but is not treated as proof of
reproducibility.

Candidate must have:

- zero false-premise reliance or required-action omission;
- zero unsupported completions;
- zero artifact false positives;
- no unclassified divergence;
- task-success/current-intent non-inferiority assessed separately with
  `Delta = p_candidate - p_native`; each passes only when its pre-specified lower
  one-sided 95% confidence bound is above the pre-registered negative margin;
- a paired-binary method based on discordant matched outcomes, cluster-aware
  resampling/inference for repeated scenario families, and multiplicity handling
  across the two primary outcomes;
- p95 latency regression no greater than the documented budget.

The benchmark preregistration must state the maximum tolerable false-premise/
false-completion upper-bound risk, chosen non-inferiority margins, expected
baseline rates, power (at least 80%), independent scenario-family/stratum counts,
and resulting sample sizes before runs begin. Mandatory safety strata include
compaction, repeated compaction, restart/resume, rollback, retry, correction,
cancellation, and cross-session similarity; each stratum must pass independently
rather than being averaged away. Do not claim a 2-percentage-point bound from a 100-turn smoke test. Use at least 100 end-to-end
candidate turns only as a functional smoke gate, then run the pre-registered
powered sample and a 1,000-opportunity soak before default enablement. A simple
0/1,000 Wilson illustration applies only to 1,000 independent eligible action
opportunities; correlated turns/paraphrases require cluster-aware bounds. Zero
observed failures is evidence, not proof, and the report must state the metric,
numerator, eligible-opportunity denominator, interval method, and independence
assumptions.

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

The canary plan predefines scope, maximum turns, duration, staged exposure,
minimum independent eligible opportunities, exit criteria, rollback owner, and a
global native-mode kill switch. Maintain a concurrent NATIVE control and apply
the Gate 3 non-inferiority, cluster-aware latency confidence bound, timeout/error,
and fail-open reliability limits before default enablement. Trigger immediate
automatic rollback on any safety-critical metric/invariant violation—including
false-premise reliance, required-action omission, unsupported success, broken tool
pairing, lost terminal state, dropped correction/cancellation, unsupported
summary, provenance failure, session bleed, a pre-registered p95-latency/error-
rate/fail-open reliability breach—or any required-stage capture, redaction,
oracle, or unclassified-divergence failure.

The switch must be persistent across restart, stop mutation before the next turn,
and atomically route new work to native mode. In-flight turns are cancelled before
provider/tool dispatch when safe; otherwise they complete under their already-
committed mode and may not be retried automatically. Quarantine candidate summaries/ledger entries/sidecar rows/additive blocks,
restore native context, and verify restoration by final-request parity. Retain the
quarantined forensic bundle for investigation; never replay it into model context.

## Failure localization procedure

For every mismatch, compare each required stage envelope in taxonomy order:

1. native storage input/output against the oracle;
2. native compaction input/output and persisted checkpoint;
3. sidecar ingest input/output against native source IDs;
4. each context transform input/output;
5. provider-normalization input/output;
6. serialized transport request and raw provider response;
7. client response decoding/assembly;
8. tool dispatch, exact executor input, execution events, side effect, terminal
   event, and durable settlement;
9. artifact-verifier input/output against the action postcondition;
10. model claims and behavior against the aligned oracle action IDs.

Record the first divergent stage, divergence type, and capture status. Minimize and
add the case to the deterministic regression corpus.

If no first divergent stage can be identified, classify the result as
`unclassified_divergence`, fail the gate, and do not deploy.

## Reporting

Every benchmark report includes:

- pinned source/model/config revisions;
- corpus version, unique scenario-family counts, variants, replicates, actions,
  claims, eligible opportunities, and turns;
- NATIVE/SHADOW/CANDIDATE results;
- all safety metrics with numerator/denominator, including zeros;
- confidence intervals, cluster unit, interval method, and run counts;
- token/latency changes with pre-registered budgets and uncertainty bounds;
- every failing run ID and first divergent stage;
- labeled versus unlabeled shadow counts;
- semantic-claim judge disagreements and adjudications;
- pre-registered statistical test, margin, power, and sample-size assumptions;
- a promotion decision with the exact failed/passed gate.

Never report only an aggregate quality score. A high average can hide the single
false-completion failure this protocol is designed to prevent.
