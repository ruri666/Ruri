# Artificial Life Agent Architecture

The [native runner](model-routing.md) routes dialogue and decisions to A, scheduled work to the Codex task executor and source-backed consolidation to C. Each channel owns its execution state. C reads committed evidence outside the scheduler and submits changes through the memory writer. Persona remains user-defined. See [storage and migration](companion-memory-plan.md).

## Persistent dialogue and local recall — 2026-12-17

Web, bound QQ and WeChat private messages use the same default logical conversation in each persona. Transport delivery IDs remain separate. Original records are append-only. Only committed user/reply pairs enter continuity. Each request rebuilds identity, user preferences, recent state and local recall from committed files. Neither tool traces nor previous state snapshots are appended to dialogue. Task dispatch runs outside the history manager.

The persona's config/dialogue-budget.json defaults to 8192 estimated history tokens. C checks every minute and replaces the previous summary plus an older prefix at 80%, retaining whole recent exchanges targeting 25% and a summary targeting 12.5%. The latest exchange can exceed the soft limit. While compression lags, older omitted records remain searchable. An atomic per-owner continuity file stores the boundary and source range. Current input is separate. The local context inspector stores the latest assembled application prompt in runtime/latest-dialogue.json, including private personal data. Provider token usage is displayed separately when reported.

C consolidates explicit stable interests and recent details independently of compression. Desktop Chromium visits enter recent memory with their visit timestamp. The active view selects up to eight items from the last 90 days under a 500-token estimate. Older items remain searchable. No automatic migration rewrites prior user-edited core files.

## Standalone QQ / WeChat dialogue transports — 2026-11-11

The project's local IM gateway serves account setup on port 8772. QQ uses a
dedicated NapCat instance and OneBot HTTP. WeChat uses iLink QR login and polls
updates from the account that completed login. The gateway calls the same
dialogue API as the earlier AstrBot integration and stores platform credentials,
cursor state, and the delivery queue outside the persona's canonical memory.
The panel starts the configured gateway and supplies its current persona at
ingress. Each inbox row retains its original persona and platform session.
Only the incoming session gets text and voice. The panel reads canonical
history directly, with a record ID cursor for earlier pages.
Design references: [OpenClaw routing](https://github.com/openclaw/openclaw/blob/main/src/routing/resolve-route.ts)
and [Anthropic context engineering](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents).
See [IM setup](im_setup.md) for the local deployment.

## Earlier AstrBot transport — 2026-11-06

The AstrBot bridge is an optional text transport for existing platform adapters.
Its durable inbox calls dialogue_receive, which deduplicates platform message IDs
before delegating to the same service-owned dialogue_begin. dialogue_status returns
only an exact persona/conversation-bound turn state and actually committed reply.
Existing dialogue generation, context, memory, cancellation and autonomous scheduling
are unchanged. The existing single-pending-turn contract is preserved by the bridge's
queue. No IM message starts or pauses an autonomous activity.

Platform sessions are explicitly allowed and independently mapped by default.
Sharing default with the browser is an explicit configuration choice. The bridge
does not run AstrBot's model pipeline for accepted messages. Transport receipt state
is operational metadata, never a replacement for append-only canonical facts.
Ambiguous ingress reservations and external delivery outcomes require reconciliation;
they are not silently replayed as new messages or claimed successful sends.

## Recovery through leisure — 2026-11-03

Recovery is a concrete leisure activity chosen by the model and grounded in
the user's interests. The host can explore videos, games or other relevant
media with its native tools. Receipts distinguish discovery, reading and actual
playback. The scheduler handles activity boundaries and does not schedule rest.
On startup, legacy pending rest activities are cancelled with appended facts
and the autonomous channel replans when enabled. Completed history is retained.

## Portable management, host-owned execution — 2026-11-02

The plugin supplies supplemental memory and lifecycle management. It preserves
the host's model, system/user instructions, native tools, permissions, working
project and execution loop. Absolute model-quality invariance is not guaranteed;
capability preservation and bounded supplemental context are testable boundaries.

`--engine native` uses NativeHost on port 8771. Lifecycle owns activity boundaries,
committed schedules and deterministic heartbeat timing. At a due boundary it
publishes a durable job rather than spawning another model. Host workers claim
independent autonomous/dialogue jobs through PluginService, execute with native
tools, then submit results. Native mode bypasses the internal tool catalogue,
JSON-only prompt and six-round adapter loop. Plan/activity data remain structured
tool arguments; host reasoning and ordinary answers keep their native format.

Claims have one named owner; identical completion is replay-safe. Cancellation
is channel-local and late commits are rejected. Host workers check job state
and cooperate with cancellation of their native operations; the service cannot
undo external actions. On service restart, orphaned jobs are cancelled instead
of silently replayed. Runtime queue metadata does not replace Timeline facts.
Direct native dialogue defaults to host-owned begin/commit; UI turns explicitly
select service-owned dispatch. A turn is never automatically executed by both.
The dialogue worker records its active native turn before handing it off. If
that attempt fails, is interrupted, or is recovered after a restart without a
committed reply, the worker closes the turn. A pending turn that has never
started remains eligible for dispatch.

Any tool-capable host can use memory and management. Unattended execution also
needs host-supported wakeup/worker integration; MCP alone does not start closed
applications. CLI/API/DSH remain optional standalone adapters with their own
limits. Source changes do not migrate installed clients or running instances.

## Concise tree-ordered context — 2026-11-02

Both channels start with a small source-backed projection, not accumulated
history. Identity appears once. State contains current conditions, not completed
ID lists. Autonomous working context follows the activity tree from ancestors
to the current leaf, with short ancestor excerpts, a more detailed leaf and a
small sibling plan index. The current temporal path follows year/month/week/day.
Plan and schedule projections retain parent links and order ancestors before
children; saved model results and metadata do not enter the next prompt.

Dialogue has its own conversation branch and a small recent exchange window,
not the autonomous scratchpad. Shared temporal/conversation ancestors expose
structure only when their prose could mix conversations. A conversation episode
excerpt is scoped to the current owner and current time branch. Committed work
bridges contain brief progress and source pointers, not whole old documents.

Excerpts are explicitly bounded and marked when incomplete; they are not new
semantic summaries. Source memory and append-only facts remain unchanged.
Neither receiving a user message nor starting a reply automatically searches
history. Both channels may request memory.search in the existing adaptive loop,
then inspect the real returned result. Node IDs/source references support exact
drilldown; raw references obey the same conversation visibility rules as search.
Details requested in the current tool loop and explicit execution dependencies
remain available. Historical tool bodies are not automatic initial observations.

All Host adapters consume the shared model-facing projection. Codex uses its
native output schema instead of repeating that schema in the prompt; API/DSH
retain the schema in their textual contract. This changes context assembly,
not activity selection, scheduling, channel cancellation or historical storage.

## Pending dialogue presentation — 2026-11-02

Asynchronous SSE acceptance is transport state, never an assistant utterance.
The browser renders a separate accessible status region from the current
conversation's pending turns and worker status. Assistant bubbles are created
only for actual text deltas or committed responses. Reload reconstructs pending
state; commit clears it and preserves any next-message draft. Internal harness
names and turn IDs are not displayed as chat replies. Canonical dialogue,
independent execution and model generation remain unchanged.

## Schedule recovery — 2026-11-02

Selecting or extending an overdue child expands its complete ancestor chain
before validating and persisting the schedule. Parent windows never shrink.
Revision facts are appended after successful schedule persistence. This fixes
the saved repeated `child schedule must fit its parent window` failure after
model routing; it changes timing integrity, not model-selected topics.

## Continuous engagement requirement — 2026-10-28

The user's explicit requirement that the agent always have something to do
supersedes global quiet waits and empty-result idle backoff below. Planning
chooses `act` or `rest`; concrete names, goals and topics remain model-owned.
Legacy global waits are released on load without resuming explicitly paused
channels. Invalid wait proposals are preserved and receive one structural repair
attempt, with honest errors if the contract remains invalid.

Rest is a real activity with a persisted start, end and bounded duration. It
remains active while time passes, performs no repeated model calls or fake
artifact writes, and closes after elapsed time before requesting the next choice.
Restart preserves its clock. Three unchanged-input empty results now reopen
planning instead of freezing the entire autonomous channel. Other blocked or
future activities remain facts/plans while the model chooses what to do next.
Dialogue retains separate execution and cancellation. Fixed checks and pending
human quality review are specified in `always_engaged_acceptance.md`.

## Quiet waiting and unchanged-input polling — 2026-10-28

Planning now shares the adaptive tool loop, allowing actual memory/tool lookup
before choosing an activity. The model can instead commit a finite quiet wait
(300..86400 seconds) without creating activity, goal or artifact records. Durable
wait state survives restart. Scheduler heartbeats release it at the chosen time
or on changes to committed owner dialogue/core/capability inputs; dialogue itself
does not wake, control or schedule autonomous work. Paused channels remain paused.

Every execution receives factual feedback on the last ten results: body presence,
file counts and successful tool receipt events. Three successive empty results
under identical committed input apply deterministic bounded polling backoff;
this controls call timing, not topic, rest choice or content quality. Text is not
classified by keywords or graded. The service prompt distinguishes low-pressure
conversation from silent autonomous exploration and scopes topic feedback locally.
Metadata-only results remain append-only history but are excluded from delivered
work and the dialogue shared-work bridge. Fixed checks and human review remain
separate under `quiet_wait_acceptance.md`.

## User-service exploration motive — 2026-10-28

`config/exploration.json` selects `persona` (default) or `user_service`, independently
of execution cadence and persona identity. `exploration_mode` and `exploration_get`
are shared service tools for UI/HTTP/MCP. Changing the motive does not start,
resume, cancel, or schedule work. Decisions in flight keep their captured motive;
later model boundaries see the new setting.

Service exploration supplies bounded source-labelled committed exchanges from a
configured owner conversation, user core memory and previous service results.
The model infers relevant work, interests and possible ways to reduce effort;
code neither chooses topics nor turns messages into immediate tasks. Older work
is a clue, not a claim of current need or authorization. Further recall uses the
existing memory tool. Intent records separate model hypotheses and expected help
from verified source IDs. They never certify usefulness or time saved.

Plans retain their owner and provenance in activity metadata, schedule and facts.
Final artifacts carry this origin into a bounded source-backed dialogue bridge,
so conversation can use actual shared work without the activity scratchpad. The
bridge checks file hashes and excludes other conversations. Persona remains the
identity and expression source in either mode.

Work can optionally return textual deliverable files (such as self-contained HTML
tools, scripts, notes or data). Validation precedes writing; fresh bundle folders
prevent history overwrite. Paths, byte limits, types and hashes are deterministic.
Generated code is saved for review, never automatically executed. The UI provides
conversation-scoped committed work and attachment downloads through shared tools;
HTML downloads do not execute in the service origin. Actual task benefit, tool
quality and conversational common ground remain pending user review. See
`user_service_acceptance.md` for the predeclared checks and complete score sheet.

## Adaptive execution and learned capabilities — 2026-10-28

Work now uses a shared bounded model/tool loop across Host adapters. Each call can
query source-backed memory, execute any workspace-registered capability, or test
and register a new declarative workflow. Actual results and errors return to the
same decision loop before any final artifact is committed. Six tool rounds plus
one final response bound cost; every request, response, receipt and failure is
persisted. This is transport/resource control, not an activity or interest quota.
No additional model grades content or decides acceptance.

Learned capabilities are immutable, parameterized combinations of primitive
registered adapters, tested through those real adapters before registration.
Definitions, test arguments, result/receipt hashes and sources live in the persona
workspace. Reload checks that evidence. No generated shell commands, new software
installation, recursive workflows or edits to canonical historical facts occur.
This extends reusable executable methods; it does not grant new OS/account access
or automatically expose plugins installed only in a surrounding harness.

Dialogue uses the same loop with memory search alone, scoped to its conversation,
and a separate expression contract grounded in the user-defined persona and actual
state. It cannot learn workflows, invoke external activity tools, or change the
autonomous schedule. Both channels retain independent cancellation and release the
canonical lock while calling a model or plugin. Source-backed autonomous status
continues to bridge the channels. Naturalness, usefulness and enjoyment remain
pending human review under `experience_contract.md`.

## Historical references, affect and proactive social activity — 2026-10-28

Outcome references resolve canonical activity, Raw, temporal/conversation, Timeline
IDs and committed artifact hashes independently of the current tool receipt list.
Observation completion still needs a valid successful plugin receipt; ordinary
history does not become proof of an external observation.

Disposition includes monotonic recovery attraction with fatigue/negative valence
and social attraction with either positive or negative valence. Finer load/valence
bands reopen model-owned routing; sustained strain also reopens after three
committed steps. Models may continue work. Entertainment tool execution is followed
by one bounded model self-report from the actual result, so enjoyment affects mood
without a prose-grading model. Work plugin calls retain their no-model execution.

The autonomous work contract can propose a bounded proactive message. A committed
message enters the existing user-visible default conversation and an append-only
source event, with a ten-minute cooldown. This does not enqueue a user turn or
touch dialogue cancellation, state or scheduling. Dialogue replies retain their
independent execution channel. No external messaging service is involved.

Planning and routing receive explicit maintenance schedule windows, separate from
model-chosen substantive activities and from completed-work evidence. Long work
windows extend from their original start rather than losing the elapsed interval.
The two-hour frozen scenario checks schedule coverage and actual dispatch gaps
separately, with raw gaps reported and a two-second system-dispatch allowance.
See `scripts/run_affect_trial.py`; subjective interest, utility and experience
remain pending user review even if every structural check passes.

## Load, affect and model-owned routing — 2026-10-28

Lifecycle commits deterministic bounded load/affect updates from completed or
blocked steps, actual elapsed execution time, declared activity effort/mode and
explicit enjoyment self-reports. Reports are not extracted from prose or treated
as quality judgments. `affect.updated` events rebuild the existing state fields
plus mood valence/work streak, with activity-ID idempotence. Instant rest prose
does not recover fatigue; intense leisure can increase it. New state defaults to
a digital workspace, not an inferred physical home.

At eligible step boundaries, a changed fatigue band or emotion opens a route
decision. Continuing strain can reopen that choice when a previously authorized
activity root finishes. The model may continue, select an eligible committed
activity, or plan new work/leisure/rest; the scheduler never selects entertainment
by keywords or forces a topic. `schedule.route_committed` persists the selected
execution order and its source disposition before execution. No model is invoked
on idle heartbeats for this routing. Dialogue cannot trigger this control path.

The stateless local tic-tac-toe capability executes real legal moves and a
deterministic opponent through the existing plugin registry. It is an actual
text game, not evidence of operating an external game application or watching
video. Further entertainment capabilities require their own real adapters.
The already-running three-hour trial retains its frozen previous source; these
changes are separately verified. See `affect_routing_acceptance.md`.

## Optional choices, execution modes and persona roots — 2026-10-28

Work results now distinguish design, analysis, simulation and observation. A
design may finish without a physical scene; its existence is not proof of real
world efficacy. Completed observation declarations require registered successful
receipts. A model can report blocked work: its progress is preserved and the leaf
is cancelled rather than completed. A group with cancelled children cannot
complete its goals; blocked groups close with blocked goals. Tool errors and
missing dependency receipts enter this same non-completion path, allowing later
model decisions rather than indefinitely retrying an impossible task.

Shared context exposes the actual digital workspace and configured capabilities,
without inferring physical surroundings from persona. Optional public knowledge
reading and bounded numeric calculation adapters provide real inputs through
the existing registry. They choose no topics and impose no exploration sequence.
Types, references and hashes can be checked in code; applicability and value
remain user judgments. Text labelled as design is not automatically semantically
verified by this mechanism.

Persona identity has one user-defined entry point: `persona.json` in an isolated
root selected by `personas.resolve_workspace` before starting any host or channel.
Daemon, tools-only MCP and Web UI use the same selector. Each persona owns its
entire memory, activity tree, schedules, timeline, state and works. A different
identity requires a different workspace ID; reopening an ID restores its data.
Unlabelled legacy roots remain available explicitly and are never imported into
new persona roots. New unlabelled roots have no preselected profession. Historical
persona descriptions below describe earlier versions, not current defaults.

Lifecycle `rhythm` retains the configured interval. Optional `continuous` removes
the generated inter-step cooldown and self-wakes after successful commits. It
preserves durable heartbeat maintenance, failure backoff, pause/cancellation,
host settings and independent dialogue. Future explicit schedule windows remain
respected; generated cadence windows can become eligible immediately.

At existing work boundaries, a model may optionally propose a new activity plan
alongside actual progress. There is no mandatory curiosity, topic, reading,
summary, reward score or exploration pipeline. Valid plans enter the existing
activity/schedule mechanism with a reference to the triggering persisted artifact.
The same schema/prompt and deterministic validation serve all host adapters.
This remains bounded serial execution, not arbitrary tool use or mid-call
preemption. The mechanism creates opportunities for interest to develop; it does
not prove emergence or subjective value. See `autonomy_modes_acceptance.md`.

## Independent dialogue and model-owned activities — 2026-10-26

This section supersedes the older preemption and user-priority behavior below.
DialogueWorker and Lifecycle run independently, with separate threads, cancellation
events and persisted status. They share one canonical writer lock only while capturing
context or committing facts; no model call holds that lock. Dialogue never checkpoints,
interrupts, resumes or schedules autonomous activities. Pending turns cannot block
activity commits. Each channel has its own pause/resume control.

Native job handoffs use channel-specific instructions and completion metadata.
A dialogue job requires a nonempty reply, and an autonomous job cannot submit a
dialogue reply. The job-bound MCP session exposes status, completion, failure and
on-demand memory search. Channel controls and direct writes stay on the normal
management interface outside the job-bound session.

The model decides activity names, goals, steps and plugin choices at planning boundaries.
Dialogue requests enter committed memory for the next autonomous decision, rather than
automatically creating high-priority tasks. Execution follows the committed schedule;
the scheduler heartbeat wakes Lifecycle when due and does not call a model while idle.
Environment events in Host mode are observations, not automatically started activities.

An explicit bounded bridge exposes activity status/final summaries to dialogue and the
latest three committed exchanges to autonomous context, with source references and
truncation flags. Working contexts remain separate. Mixed temporal summary prose is
excluded from user context to avoid cross-conversation leakage. Old dialogue checkpoint
readers remain for historical recovery only. See `independent_channels.md` and its fixed
`independent_channels_acceptance.md` checklist.

## DeepSeek Harness Host — 2026-10-26

DSHHost adds a third real Host adapter through the installed `dsh --profile headless --json`.
It uses the same prompt/result schema and activity plugin dispatcher as CodexHost/APIHost,
and never substitutes a nested direct-model call. Each invocation owns a fresh headless session
and local overlay; session/storage writes stay under the execution directory. Extra tools,
subagents, automatic title generation and retry plugins are disabled for bounded execution.
Only one successful completed model step with valid final JSON is accepted; errors and raw
events remain persisted. Cancellation/timeout terminates the harness process tree.
Daemon engine `dsh` defaults to D:/memory/dsh and port8770 with the same writer lease,
Heartbeat, dialogue interruptions and supervisor. Source-level client templates target that
service; no existing global profile installation is implicitly modified.
See `deepseek_harness.md` and the fixed `dsh_acceptance.md` protocol.

## Activity capability extension — 2026-10-25

Lifecycle now loads an explicit `config/activity-plugins.json` capability registry.
Plan/reply requests expose bounded descriptions and typed arguments, never executable commands.
Host results may propose `plugin_actions` mapped to existing activity step numbers.
The whole proposal is validated before creating plans or facts. Plugin work runs outside
the canonical lock through configured read-only JSON subprocess adapters; completion and
summaries still pass through the existing Activity/Raw/Timeline commit path.
Earlier same-cycle plugin results can feed later plugins and ordinary writing steps.
Requests, raw results, checksummed receipts and failures remain persisted. A matching successful
receipt is reused after restart; mismatched or modified results are rejected. This provides
read-only retry safety, not exactly-once execution across crashes or arbitrary tool loops.
The feature is shared code; the real-model acceptance scope of this change is Codex only.
See `activity_plugins.md` and the fixed `plugin_activity_acceptance.md` review checklist.

## Current boundary — 2026-10-23, API standalone 0.4.0

Lifecycle now has two production Host adapters: CodexHost and APIHost. APIHost calls a configurable
Chat Completions endpoint directly and does not resolve or launch an existing agent. Both share the
same execution prompt/schema, Lifecycle, PluginService, memory, schedules, Heartbeat and Web UI.
The existing DeepSeek provider and APIHost reuse the same HTTP completion transport. Deterministic
source-backed maintenance excerpts remain the summary implementation in daemon mode.

The API instance defaults to D:/memory/standalone and port8769, separate from the Codex writer at
D:/memory and port8768. Config files hold endpoint/model and an environment variable name, never a
key. Cancellable bounded HTTP request threads let user dialogue preempt creative work; late results
are discarded. The same supervisor and Windows login startup support either engine. See
docs/standalone.md for operation, acceptance evidence and protocol/execution boundaries.

## Current boundary — 2026-10-23, autonomous service 0.3.0

The four visible concepts are memory trees (activity and temporal), activity tree, schedule tree,
and Heartbeat. `observability.py` exports them as JSON and readable Markdown. Canonical schedule
blocks support validated parent windows in metadata; the calendar hierarchy is a derived view.

The independent daemon, not a chat or UI, owns the writer lease, Heartbeat and Lifecycle. Lifecycle
requests bounded steps from a replaceable Host, persists actual artifacts and raw results, updates
summaries, and schedules another wake. Codex CLI is the current Host. User input cancels in-flight
work, receives a host reply, and then resumes activity. Explicit user tasks can enter a priority tree.
Model calls do not hold the canonical lock. Windows login startup and a supervisor provide recovery.

Empty roots in autonomous-daemon mode can now plan their own next work. Tools-only MCP mode remains
passive and must not be confused with the independent service. The old session-only restriction was
explicitly revoked; D:/memory is the persistent root. No client plugin registration is changed by
this daemon. Current execution is bounded document creation, not arbitrary external side effects.

The following 0.2/V1 sections are historical design context. README.md defines current operational
behavior and verification limits (especially crash transactions, host validation and restart scope).


## Current boundary — 2026-10-12, plugin 0.2.0

The current composition is harness → MCP stdio → PluginService → PersistentLifeAgent → files.
The optional Web UI calls the same tool registry. A stdio adapter can proxy its loopback HTTP
API to share one writer and runner; UI HTML is a separate asset. Entry points acquire an OS
root lease before loading state. Direct Python API callers still own writer coordination.

Harness mode has no nested model calls. The host supplies replies with durable
dialogue_begin/commit/cancel turns and performs actual work between activity_start and
activity_complete. Empty roots wait for an explicit host task. Heartbeat maintains boundaries
but does not execute work or wake an exited host; standalone model adapters remain optional.

The ten isolation-audit mechanism defects are repaired: single active activity, actual times,
scoped activity/conversation raw pointers, temporal/conversation rollup, month-local week
partitions, idle-gap segmentation, stream cleanup, and planning version validation. User
working retrieval is conversation-scoped; shared Base temporal memory is not a tenant boundary.

Successful turn commits are idempotent. Multi-file crash transactions, complete Activity tree
reconstruction, claim/source-hash validation, real result verification, and autonomous goal
generation remain unfinished. The sections below retain the design baseline and future
contracts: stronger guarantees described there are not all implemented. Current acceptance
scope is in README.md and docs/plugin_integration.md.

> Status: Persistent Activity/Planning/Memory loop, unified dialogue, streaming Web UI, and local Heartbeat Runner implemented
> Updated: 2026-09-10
> Default persona: 轻小说作家  
> Scope: architecture baseline plus the implemented Activity/Execution Segment model, structured Planning, persistent memory, unified dialogue service, DeepSeek/Ollama adapters, streaming local Web UI, and 30-minute Heartbeat Runner. Memory Cleanup, sleep/wake decisions, distributed execution, and high-concurrency writers remain out of scope.

## 1. Purpose and scope

This document defines the maintainable architecture for an artificial-life agent that continues to live, plan, act, remember, and make decisions even when no user message arrives. The initial persona is a light-novel writer, but persona-specific content is data and policy, not a reason to couple the runtime to one character.

The target loop is:

```text
Time advance
  -> Heartbeat
  -> Schedule / Goal planning context
  -> structured Planning Proposal
  -> canonical Activity / Execution Segment
  -> State
  -> Raw Timeline
  -> Memory Summary
  -> Retrieval
  -> Context Builder
  -> Behavior Decision
```

This is a logical loop, not a requirement to call an LLM on every heartbeat. Most heartbeats should finish using deterministic code and persisted state only.

### 1.1 Goals

- Maintain a continuous, inspectable timeline without depending on user messages.
- Separate planned work from facts that actually occurred.
- Store all durable memory in human-inspectable files.
- Preserve source provenance through every memory-summary level.
- Retrieve memory coarse-to-fine and verify final claims against source facts.
- Let dialogue interrupt an activity safely, then resume from a checkpoint.
- Keep clocks, timers, state transitions, scheduling mechanics, validation, and random sampling deterministic where possible.
- Restrict the LLM to semantic and generative work; treat its output as a proposal.
- Make recovery, replay, migration, and tests first-class concerns.

### 1.2 Current exclusions

- Memory Cleanup and sleep/wake state decisions.
- Authenticated or multi-user production deployment.
- Choosing additional hosted LLM vendors; the current production model is fixed to DeepSeek `deepseek-v4-flash`.
- Modeling a physically complete world or human cognition.
- Using vector search as the canonical memory store.
- Allowing generated prose to become a historical fact without code validation and commit.

## 2. Repository assessment and implementation status (2026-08-11)

The repository was read recursively before implementation. It started with only
`agents.md` and this design document; there were no existing abstractions to
reuse. The following Phase 1 implementation is now present under `src/` and
`tests/`.

| Area | Current evidence | Reuse decision |
|---|---|---|
| Project policy | `agents.md` defines the persona and core invariants | Reuse as binding project policy |
| Application source | `src/artificial_life/` contains the deterministic runtime | Extend through ports/adapters in later phases |
| Entrypoint / runtime | Python API: `LifeRuntime`, `heartbeat`, and `run_due`; `HeartbeatRunner`; local HTTP UI in `webui.py` | Add a production daemon/deployment adapter later |
| LLM integration | Provider-neutral port, fixed-model DeepSeek adapter for dialogue/planning/summary, Ollama edge adapter, and Mock fixture | Add retry/audit hardening later |
| Persistence | Versioned JSON plan/state/timer files, checksummed dated JSONL L0 timeline, Raw Dialogue, Markdown memory trees | Keep indexes/cache derived if added later |
| Tests | Phase 1 and V1 lifecycle/memory/context/retrieval tests under `tests/` | Add contract/property/fault suites in later phases |
| Dependency manifest | `pyproject.toml`, standard-library runtime | Add dependencies only when a later phase requires them |
| Design documentation | This document plus implementation notes | Update with each architecture change |
| Git metadata | The inspected directory is not currently a Git worktree | Tooling must not assume Git is present |

Therefore, no pre-existing implementation module was reusable. Only the
policies in `agents.md` were reused. The Persistent facade uses the Activity
tree as its canonical Activity source; the compact runtime Activity map is a
read-only compatibility projection. Production configuration selects DeepSeek
`deepseek-v4-flash` for dialogue, planning, and summaries. Mock is retained for
offline tests/demo and Ollama is retained as an explicit edge adapter.

### 2.1 Phase 1 implementation map

| Requirement | Implementation |
|---|---|
| Clock / deterministic test clock | `src/artificial_life/clock.py` (`Clock`, `SystemClock`, `TestClock`) |
| Goals and plan validation | `src/artificial_life/models.py`, `plans.py` |
| Schedule versus fact separation | `ScheduleBlock`/`PlanStore` as planning context; accepted execution facts in `RawTimeline` |
| Heartbeat and elapsed-time recovery | `PersistentLifeAgent._heartbeat` delegates time/timeline work to `LifeRuntime.heartbeat(..., drive_schedule=False)` |
| Activity lifecycle | `activity_life.py` canonical `ActivityNode` + `ExecutionSegment`; compact runtime activity map is a compatibility projection |
| Structured planning | `planning.py` candidate set, schema parsing, status/time-window/parent validation, and application |
| `reserved_free` state | `StateMode.RESERVED_FREE` and `state.transition` events |
| Raw Timeline | `src/artificial_life/timeline.py`, dated JSONL with sequence/checksum validation |
| Restart projection | Timeline replay on every `LifeRuntime` load, then atomic state/activity snapshots |
| Tests | `tests/test_phase1_runtime.py` (6 tests, including 10:32 completion and restart) |

## 3. Architectural principles and invariants

These are correctness rules, not preferences.

1. **Raw facts are append-only.** A committed timeline event is never edited or deleted. Corrections are new events that reference the corrected event.
2. **Plans are not facts.** Goals and schedule entries live outside the raw timeline. Only events such as “schedule entry created” or “activity started” are timeline facts.
3. **Files are durable memory.** Databases and indexes may accelerate access, but must be disposable and rebuildable from canonical files.
4. **Every summary is attributable.** L1/L2/L3 records contain source references and source-content hashes. A summary without valid sources is rejected.
5. **The LLM has no write capability to canonical history.** It returns typed proposals. Deterministic application code validates and commits accepted facts.
6. **One canonical writer per agent.** Heartbeats, user-input ingestion, and timer firing serialize through the same command queue and commit boundary.
7. **State snapshots are derived caches.** Timeline plus canonical plan/config files remain authoritative. A snapshot can be discarded and replayed.
8. **Activity and dialogue share Base Context only.** Their working contexts, budgets, checkpoints, and transcripts remain separate.
9. **A user message is input, not an automatic response command.** Response timing is chosen by deterministic interruption/attention policy plus behavior decision.
10. **Randomness is explicit.** Every stochastic decision records algorithm, seed, stream, and draw position so tests and replay can reproduce it.
11. **Time is explicit.** Persist UTC instants, configured IANA timezone, and logical tick/heartbeat identifiers. Never infer ordering from filenames alone.
12. **LLM calls are scarce side effects.** Cache safe semantic results, batch summaries, and skip calls when deterministic rules suffice.
13. **Schemas are versioned.** Readers reject unsupported future versions and migrations never rewrite raw history in place.
14. **Summaries never silently replace sources.** They are navigation and compression layers, not proof of an event.
15. **All decisions are auditable.** A behavior decision records candidate set, relevant evidence, policy version, and final selection.

## 4. System boundary and module boundaries

Use a ports-and-adapters structure: the domain and application layers do not import filesystem, clock, LLM SDK, or UI implementations.

### 4.1 Domain modules

| Module | Responsibility | Must not do |
|---|---|---|
| `domain.time` | Logical time, heartbeat IDs, time windows, catch-up calculations | Read the wall clock directly |
| `domain.goal` | Large/Medium/Small goal hierarchy, status and progress rules | Generate prose or write files |
| `domain.schedule` | Planned time blocks, revisions, conflicts, recurrence | Claim that planned work happened |
| `domain.activity` | Activity lifecycle, progress, checkpoints, interruption/resume | Manage dialogue transcript |
| `domain.dialogue` | Conversation session lifecycle, inbox state, response intent | Mutate active activity directly |
| `domain.state` | Agent/world state value objects and reducers | Become an independent source of historical truth |
| `domain.timeline` | Immutable fact events, correction/supersession links | Accept free-form unvalidated LLM facts |
| `domain.memory` | L0-L3 records, source references, provenance validation | Hide missing or invalid sources |
| `domain.context` | Context bundle types and separation rules | Call an LLM |
| `domain.behavior` | Candidate/action/decision models and policy contracts | Perform external side effects |
| `domain.randomness` | Seeded streams and draw receipts | Use process-global randomness |

### 4.2 Application services

| Service | Responsibility |
|---|---|
| `HeartbeatService` | Run one idempotent heartbeat transaction and schedule follow-up work |
| `GoalService` | Validate goal trees, progress, decomposition proposals, and status transitions |
| `ScheduleService` | Resolve due entries and plan revisions without inventing completion facts |
| `ActivityService` | Start, advance, pause, checkpoint, resume, complete, or fail an activity |
| `DialogueService` | Ingest messages, apply attention policy, open/close dialogue sessions |
| `TimelineService` | Validate event commands, assign sequence numbers, append atomically |
| `StateProjector` | Reduce committed events into a replaceable state snapshot |
| `MemoryLifecycleService` | Select stable L0 windows and produce/validate L1-L3 derived summaries |
| `RetrievalService` | Perform coarse-to-fine retrieval and return evidence bundles |
| `ContextBuilder` | Assemble bounded, source-labelled Base/Activity/Dialogue contexts |
| `BehaviorDecisionService` | Form candidates, request semantic proposals when needed, apply policy, emit commands |
| `TimerService` | Persist timers, detect due timers, and enqueue commands |
| `RecoveryService` | Validate files, truncate only uncommitted tails, replay, and rebuild derived artifacts |

Application services coordinate domain objects through ports. They do not depend on concrete SDKs or paths.

### 4.3 Ports and interfaces

```python
class Clock(Protocol):
    def now(self) -> Instant: ...

class TimelineRepository(Protocol):
    def append(self, expected_last_seq: int, events: list[TimelineEvent]) -> CommitReceipt: ...
    def scan(self, after_seq: int = 0, until_seq: int | None = None) -> Iterator[TimelineEvent]: ...

class PlanRepository(Protocol):
    def load_goals(self) -> GoalDocument: ...
    def load_schedule(self) -> ScheduleDocument: ...
    def compare_and_swap(self, expected_revision: int, document: PlanDocument) -> None: ...

class SnapshotRepository(Protocol):
    def load_latest(self) -> StateSnapshot | None: ...
    def replace(self, snapshot: StateSnapshot) -> None: ...

class MemoryRepository(Protocol):
    def read(self, memory_id: str) -> MemoryRecord: ...
    def append(self, record: MemoryRecord) -> None: ...
    def query_catalog(self, query: CatalogQuery) -> list[MemoryHeader]: ...

class LanguageModel(Protocol):
    def complete(self, request: LlmRequest, response_schema: type[T]) -> LlmResult[T]: ...

class RandomSource(Protocol):
    def choose(self, stream: str, candidates: Sequence[T]) -> Sample[T]: ...

class CommandQueue(Protocol):
    def enqueue(self, command: Command) -> None: ...
    def claim_next(self) -> Command | None: ...
```

### 4.4 Adapters

- Filesystem repositories: canonical JSON/JSONL/Markdown files, atomic replace for mutable documents, append+flush for logs.
- System and fake clocks.
- Provider-specific LLM adapters behind one gateway; recording and fake adapters for tests.
- CLI commands for `init`, `tick`, `run`, `message`, `inspect`, `replay`, `summarize`, and `doctor`.
- The local `webui.py` adapter and later daemon/API adapters enqueue explicit
  commands; they do not bypass services.
- Optional lexical/vector indexes. They are derived caches only.

## 5. Dependency relationships

```mermaid
flowchart TD
    UI["CLI / daemon / UI adapters"] --> APP["Application services"]
    APP --> DOMAIN["Pure domain model and reducers"]
    APP --> PORTS["Ports"]
    FS["Filesystem adapters"] --> PORTS
    LLM["LLM provider adapters"] --> PORTS
    CLOCK["System or fake clock"] --> PORTS
    INDEX["Disposable search indexes"] --> PORTS
    FS --> DATA["Canonical agent files"]
    INDEX -. rebuilt from .-> DATA
    LLM -. typed proposals only .-> APP
```

Dependency direction is inward. Domain code depends only on the standard library (or equivalent primitives). Provider SDK types never cross the LLM adapter boundary.

## 6. Recommended filesystem layout

Python 3.12+ is the selected Phase 1 baseline. The runtime uses the standard
library only; the package boundary leaves room for provider and indexing
adapters in later phases.

```text
ai-companion-new/
  agents.md
  docs/
    artificial_life_architecture.md
    adr/
  pyproject.toml                         # proposed
  src/artificial_life/
    domain/
      time.py goal.py schedule.py activity.py dialogue.py
      state.py timeline.py memory.py context.py behavior.py randomness.py
    application/
      heartbeat.py goals.py scheduling.py activities.py dialogues.py
      timeline.py state_projection.py memory_lifecycle.py retrieval.py
      context_builder.py behavior_decision.py timers.py recovery.py
    ports/
      clock.py repositories.py llm.py queue.py index.py
    adapters/
      filesystem/ llm/ cli/ scheduler/ indexing/
    prompts/                              # versioned prompt templates only
    schemas/                              # schema definitions/migrations
  tests/
    unit/ contract/ property/ replay/ integration/ fixtures/
  var/agents/<agent_id>/                  # ignored runtime data, one root per agent
    manifest.json
    config/
      persona.md
      runtime.json
    plans/
      goals.json
      schedule.json
      history/                            # immutable plan revisions/audit copies
    timeline/
      2026/08/2026-08-11.jsonl            # L0 canonical append-only facts
    memory/
      l1/events/2026/08/*.json
      l2/periods/2026/08/*.json
      l3/long_term/*.json
      catalog.jsonl                       # rebuildable metadata catalog
    contexts/
      activity/<activity_id>/checkpoint.json
      dialogue/<dialogue_id>/checkpoint.json
    state/
      latest.json                         # replaceable derived snapshot
    timers/
      timers.json                         # mutable canonical timer registry
    inbox/
      messages.jsonl                      # ingress log; timeline records ingestion too
    decisions/
      2026/08/*.jsonl                     # audit artifacts linked to timeline IDs
    llm_calls/
      2026/08/*.jsonl                     # metadata, hashes, usage; redact secrets
    indexes/                              # fully disposable
    locks/
```

Canonical runtime files should use UTF-8, LF, explicit `schema_version`, stable IDs, and canonical serialization for hashing. Human-readable Markdown can describe persona and prompts; machine state must not depend on parsing unconstrained prose.

Phase 1 uses `state/activities.json` as the compact replayable activity
projection. The per-activity checkpoint directories shown above remain a
future cross-context interruption/resume concern; V1 provides User Context and
conversation episodes but not a separate dialogue working-session checkpoint.

### 6.1 Canonical versus derived files

| Canonical | Derived/rebuildable |
|---|---|
| Manifest and runtime configuration | State snapshots |
| Goal and schedule documents plus revision history | Memory catalog and search indexes |
| Raw timeline L0 | L1/L2/L3 summaries (derived but durably retained) |
| Timer registry | Context caches |
| User ingress log | Decision and LLM-call observability views |

L1-L3 are durable memory artifacts but are not authoritative over L0. If a derived summary is wrong, append a replacement with `supersedes`; never rewrite the sources.

## 7. Core schemas

The snippets are conceptual JSON. Phase 1 implements version-1 schemas as
explicit Python dataclasses with `to_dict`/`from_dict` validation in
`src/artificial_life/models.py`; later phases may move stable schemas into
dedicated schema files without changing the append-only event contract.

### 7.1 Common envelope

```json
{
  "schema_version": 1,
  "id": "evt_01...",
  "agent_id": "agent_writer_01",
  "created_at": "2026-08-11T13:00:00.000Z",
  "timezone": "Asia/Shanghai"
}
```

Use monotonic ULID/UUIDv7-style IDs only for identity, not authoritative ordering. Timeline `seq` is the ordering authority for one agent.

### 7.2 Goal

```json
{
  "id": "goal_...",
  "level": "large | medium | small",
  "parent_id": null,
  "title": "完成一部长篇轻小说",
  "status": "proposed | active | blocked | completed | abandoned",
  "success_criteria": ["..."],
  "motivation": "...",
  "priority": 50,
  "target_window": {"start": null, "end": null},
  "progress": {"kind": "derived", "value": 0.0, "evidence_event_ids": []},
  "revision": 3,
  "created_from": {"kind": "user | policy | llm_proposal", "ref": "..."}
}
```

Rules:

- Large goals contain Medium goals; Medium goals contain Small goals. Small goals may be scheduled or converted to activities.
- Completion requires deterministic success-criteria evaluation or explicit evidence approved by application policy.
- LLM decomposition creates a proposal. `GoalService` checks depth, cycles, parent status, and criteria before updating the plan document.
- Goal changes are mutable plan state with immutable revision history; they do not rewrite timeline facts.

### 7.3 Schedule entry

```json
{
  "id": "sch_...",
  "goal_id": "goal_small_...",
  "kind": "time_block | deadline | recurrence | reminder",
  "planned_start": "2026-08-12T01:00:00Z",
  "planned_end": "2026-08-12T02:30:00Z",
  "timezone": "Asia/Shanghai",
  "status": "planned | cancelled | superseded",
  "constraints": ["energy >= low"],
  "revision": 2,
  "supersedes": "sch_old_...",
  "policy": {"late": "reconsider", "interruptible": true}
}
```

There is intentionally no `completed` schedule status that proves work occurred. Completion is represented by activity/timeline facts; a derived UI may show plan fulfilment by linking those facts.

### 7.4 Activity and checkpoint

```json
{
  "id": "act_...",
  "goal_id": "goal_small_...",
  "schedule_entry_id": "sch_...",
  "type": "writing | research | rest | reflection | maintenance",
  "status": "ready | active | paused | completed | failed | cancelled",
  "started_event_id": "evt_...",
  "checkpoint": {
    "version": 4,
    "last_event_seq": 184,
    "step": "outline_chapter_3",
    "progress": {"completed_units": 2, "total_units": 5},
    "working_artifact_refs": ["artifact_..."],
    "resume_conditions": ["dialogue_closed"],
    "context_digest": "sha256:..."
  }
}
```

Checkpoint files are mutable operational state written atomically. Every meaningful checkpoint creation is also recorded as a timeline event with its digest. A resumed activity must validate that the checkpoint's `last_event_seq` is not ahead of canonical history.

### 7.5 Timeline event (L0)

```json
{
  "schema_version": 1,
  "id": "evt_...",
  "seq": 185,
  "agent_id": "agent_writer_01",
  "occurred_at": "2026-08-11T13:05:00Z",
  "recorded_at": "2026-08-11T13:05:00Z",
  "heartbeat_id": "hb_...",
  "type": "activity.progressed",
  "actor": "agent",
  "payload": {"activity_id": "act_...", "delta": {"completed_units": 1}},
  "causation_id": "cmd_...",
  "correlation_id": "act_...",
  "decision_id": "dec_...",
  "rng_receipt": null,
  "corrects_event_id": null,
  "checksum": "sha256:..."
}
```

`occurred_at` expresses domain time; `recorded_at` expresses ingestion time; `seq` resolves ordering. Late events may have an earlier `occurred_at` but a later `seq`. Corrections never conceal the original.

### 7.6 State snapshot

```json
{
  "schema_version": 1,
  "agent_id": "agent_writer_01",
  "as_of_seq": 185,
  "projector_version": 3,
  "logical_time": "2026-08-11T13:05:00Z",
  "active_activity_id": "act_...",
  "active_dialogue_id": null,
  "needs": {"energy": 0.63, "focus": 0.74, "social": 0.41},
  "mood": {"valence": 0.2, "arousal": 0.35},
  "attention": "activity",
  "pending_commands": 0,
  "last_heartbeat_id": "hb_...",
  "digest": "sha256:..."
}
```

All numeric state transitions use bounded, deterministic reducer functions. Prose such as mood narration is generated only for presentation and never parsed back into state.

### 7.7 Memory record and provenance

```json
{
  "schema_version": 1,
  "id": "mem_l2_...",
  "level": "L2",
  "period": {"start": "2026-08-04T00:00:00Z", "end": "2026-08-11T00:00:00Z"},
  "summary": "...",
  "claims": [
    {
      "claim_id": "claim_1",
      "text": "...",
      "source_refs": [
        {"memory_id": "mem_l1_...", "source_hash": "sha256:..."}
      ],
      "confidence": 0.86
    }
  ],
  "source_refs": [
    {"memory_id": "mem_l1_...", "source_hash": "sha256:..."}
  ],
  "coverage": {"source_count": 12, "omitted_source_ids": [], "through_seq": 980},
  "generated_by": {"model": "provider/model", "prompt_version": "summary-l2/v1"},
  "created_at": "2026-08-11T00:10:00Z",
  "supersedes": null,
  "content_hash": "sha256:..."
}
```

L1 sources are L0 event IDs; L2 sources are L1 IDs; L3 sources are L2 IDs, optionally with important L0/L1 anchors. Claim-level sources are mandatory for factual claims. File-level sources alone are insufficient for a mixed summary.

### 7.8 Context bundle

```json
{
  "id": "ctx_...",
  "purpose": "activity_decision | dialogue_decision | summary",
  "as_of_seq": 185,
  "base": {
    "persona_ref": "config/persona.md#sha256:...",
    "state_digest": "sha256:...",
    "goal_revision": 3,
    "time": "2026-08-11T13:05:00Z",
    "memory_evidence": ["mem_l3_...", "mem_l1_...", "evt_..."]
  },
  "activity": null,
  "dialogue": {"dialogue_id": "dlg_...", "message_ids": ["msg_..."]},
  "token_budget": {"base": 1800, "working": 2200, "evidence": 1600},
  "build_trace": {"retrieval_id": "ret_...", "builder_version": 2}
}
```

Exactly one of `activity` or `dialogue` working context is populated for an ordinary behavior call. Base Context is built from the same `as_of_seq` for both, preventing cross-time inconsistencies.

### 7.9 Behavior decision

```json
{
  "id": "dec_...",
  "heartbeat_id": "hb_...",
  "context_id": "ctx_...",
  "candidate_ids": ["continue_activity", "take_break", "open_dialogue"],
  "candidate_sources": ["rules", "llm_proposal"],
  "selected": "continue_activity",
  "reason_codes": ["scheduled_block_active", "energy_sufficient"],
  "policy_version": "behavior/v1",
  "rng_receipt": {"algorithm": "PCG64", "seed": 42, "stream": "behavior", "position": 18},
  "created_at": "2026-08-11T13:05:00Z"
}
```

The LLM may propose or rank candidates, but only registered action types with valid preconditions may be selected. Executors translate selection into commands and later record actual outcomes.

### 7.10 Heartbeat, timer, and inbound message

```json
{
  "heartbeat": {
    "id": "hb_...",
    "idempotency_key": "agent_writer_01/2026-08-11T13:05:00Z/timer_...",
    "trigger": "timer | manual | startup_catchup | external_input",
    "requested_at": "2026-08-11T13:05:00Z",
    "base_seq": 184,
    "status": "queued | running | committed | failed"
  },
  "timer": {
    "id": "timer_...",
    "due_at": "2026-08-11T13:05:00Z",
    "timezone": "Asia/Shanghai",
    "recurrence": null,
    "command": {"type": "heartbeat.requested", "payload": {}},
    "last_fired_occurrence": null,
    "status": "active | fired | cancelled",
    "revision": 1
  },
  "message": {
    "id": "msg_...",
    "channel": "local_chat",
    "sender_id": "user_...",
    "received_at": "2026-08-11T13:04:30Z",
    "content_ref": "inbox/messages.jsonl#msg_...",
    "status": "pending | engaged | responded | closed",
    "ingress_idempotency_key": "channel/message-provider-id"
  }
}
```

Heartbeat `status` is operational metadata, not an editable replacement for timeline facts. Timer compare-and-swap state prevents duplicate firing. Message status tracks inbox workflow; reply facts appear only as timeline events after output is accepted/sent.

## 8. Data flow and commit model

```mermaid
sequenceDiagram
    participant T as Clock/Timer
    participant Q as Command Queue
    participant H as Heartbeat Service
    participant D as Domain/Policy
    participant L as LLM Gateway
    participant W as Single Writer
    participant F as Canonical Files
    participant P as Projectors

    T->>Q: Enqueue due heartbeat
    Q->>H: Claim command with idempotency key
    H->>D: Load snapshot, goals, schedule, timers
    D-->>H: Due transitions and candidate actions
    opt semantic judgment needed
        H->>L: Typed request with immutable context bundle
        L-->>H: Proposal only
        H->>D: Validate proposal and preconditions
    end
    H->>W: Commit accepted event batch(expected seq)
    W->>F: Append, flush, checksum
    F-->>W: Commit receipt
    W-->>H: New sequence range
    H->>P: Project committed events
    P->>F: Atomically replace derived snapshots/indexes
    H->>Q: Ack command / enqueue follow-ups
```

### 8.1 Transaction boundary

The first implementation may not have a database transaction, so it needs a small write-ahead protocol:

1. Acquire the per-agent writer lock.
2. Re-read the latest timeline sequence and reject stale `expected_last_seq`.
3. Write the proposed event batch to a temporary transaction file with checksum.
4. Append the complete batch to the current JSONL segment and flush to disk.
5. Write a commit marker/receipt and release the lock.
6. Update snapshots and indexes after commit; these may fail and be rebuilt.

On startup, `RecoveryService` validates checksums and transaction markers. It may remove an incomplete trailing JSON line or abandoned temporary transaction, but must never alter committed events. Event/command idempotency keys prevent duplicate effects after crashes.

## 9. State transitions

### 9.1 Activity state machine

```mermaid
stateDiagram-v2
    [*] --> Ready
    Ready --> Active: start + activity.started
    Active --> Active: progress + checkpoint
    Active --> Paused: interruption or resource constraint
    Paused --> Active: resume conditions satisfied
    Active --> Completed: success criteria evidenced
    Active --> Failed: unrecoverable execution error
    Ready --> Cancelled: plan withdrawn
    Paused --> Cancelled: explicit cancellation
    Failed --> Ready: create new retry activity
```

Completed and failed activities are terminal. Retrying creates a new activity linked with `retry_of`; it does not reopen history.

### 9.2 Dialogue and interruption state machine

```mermaid
stateDiagram-v2
    [*] --> Idle
    Idle --> Pending: user.message_received
    Pending --> Pending: defer by attention policy
    Pending --> Engaged: decide to respond
    Engaged --> Engaged: exchange messages
    Engaged --> Closing: conversation end detected/proposed
    Closing --> Idle: dialogue.closed
```

When `Pending -> Engaged` occurs during an interruptible activity:

1. Persist an activity checkpoint atomically.
2. Commit `activity.paused` with reason `dialogue_interrupt`.
3. Commit `dialogue.opened` and change attention to dialogue.
4. Build Dialogue Context using Base Context plus dialogue-only working state.
5. On `dialogue.closed`, re-evaluate schedule, state, and checkpoint validity.
6. If valid and still worthwhile, commit `activity.resumed`; otherwise keep it paused and choose a new behavior.

The arrival of a message only produces `user.message_received` and a pending inbox item. Urgency, quiet hours, current activity interruptibility, relationship policy, and response latency policy determine whether/when engagement begins.

### 9.3 Goal transitions

`proposed -> active -> blocked/completed/abandoned`. A blocked goal may return to active. Completed or abandoned goals are not reopened; create a successor goal with a relation. Parent completion requires child disposition plus parent success criteria, not simply all children marked completed.

## 10. Heartbeat lifecycle

One heartbeat is deterministic for a fixed input snapshot, due-command set, LLM fixture, clock, and random seed.

1. **Trigger:** timer, manual `tick`, startup catch-up, or external input enqueues a heartbeat command with a unique idempotency key.
2. **Load:** acquire single-agent execution lease; load manifest, latest valid snapshot, plan revisions, timers, inbox cursor, and last sequence.
3. **Advance time:** compute elapsed duration from last logical time. Clamp or partition large gaps according to catch-up policy; never simulate an unbounded number of tiny ticks.
4. **Fire timers:** deterministically order due timers by `(due_at, priority, timer_id)` and enqueue their commands once.
5. **Reduce passive state:** apply code-owned need/energy/focus changes for elapsed time.
6. **Resolve plan:** inspect active goals and due schedule entries. Schedule produces opportunities and constraints, not factual completion.
7. **Advance activity:** run cheap deterministic progress when the activity model supports it; checkpoint before any possible interruption.
8. **Ingest pending input:** record new messages and evaluate interruption/attention policy. No automatic reply is implied.
9. **Commit facts:** append the minimal accepted event batch using optimistic sequence check.
10. **Project state:** reduce committed events into a new `as_of_seq` snapshot.
11. **Memory maintenance:** if stable event-window thresholds are met, enqueue summary work. Do not block every heartbeat on summarization.
12. **Retrieve/build context:** only when a semantic decision is necessary. Pin context to the committed `as_of_seq`.
13. **Decide behavior:** create registered candidates, optionally use the LLM for semantic proposals/ranking, validate, select, and record a decision.
14. **Execute/enqueue:** translate the decision to one bounded command or next timer. External effects later report success/failure as facts.
15. **Finalize:** persist next heartbeat time, acknowledge the command, release the lease, emit metrics.

### 10.1 Catch-up after downtime

- Record the actual downtime as a fact.
- Apply deterministic continuous decay/increase formulas over the elapsed interval.
- Expand only meaningful boundaries: scheduled start/end, deadline, timer, sleep/wake transition.
- Set a configurable maximum catch-up event count; collapse featureless intervals into one `time.elapsed` event.
- Do not fabricate detailed creative work during downtime. Activities progress only if their execution policy explicitly supports offline progress.

### 10.2 Idempotency

The heartbeat command key is stable across retry. Each resulting event includes that key as causation. Before committing, `TimelineService` checks whether the command has already been applied. LLM requests also carry an idempotency key and prompt/input hashes, allowing safe result reuse when policy permits.

## 11. Memory lifecycle

### 11.1 Levels

| Level | Contents | Typical unit | Canonical status |
|---|---|---|---|
| L0 Raw | Exact validated timeline events | Event / append segment | Authoritative fact history |
| L1 Event Summary | Coherent episode with claim-to-event citations | Activity/dialogue/incident | Derived durable memory |
| L2 Period Summary | Patterns and notable episodes | Day/week or adaptive period | Derived durable memory |
| L3 Long-term Summary | Stable preferences, relationships, projects, themes | Month/era/topic | Derived durable memory |

### 11.2 Promotion pipeline

1. A window becomes eligible only when it is stable (closed activity/dialogue or watermark sufficiently behind the live tail).
2. Deterministic code selects source IDs and creates a manifest with hashes.
3. The LLM summarizes only supplied sources into a typed schema; it cannot name unknown sources.
4. A validator checks source existence, hashes, time coverage, schema, claim citations, and prohibited unsupported claims.
5. Optionally run a second factual-consistency pass for high-value L2/L3 memories.
6. Append the summary artifact. Update the rebuildable catalog.
7. Commit `memory.summary_created` to L0, referencing the summary ID and its source range.

L2 and L3 use the same pipeline over the prior level. Promotion is threshold/boundary driven, not necessarily cron-only. Summary jobs are idempotent for `(level, source_hash_set, prompt_version)`.

Memory-maintenance events such as `memory.summary_created` are excluded from narrative source windows by default. This prevents summaries from repeatedly summarizing their own creation; they remain available to audit and recovery queries.

### 11.3 Corrections and regeneration

If a correction event changes the interpretation of a source window, mark affected summaries stale in the catalog. Generate a new summary with `supersedes`; retain the old artifact for audit but exclude it from current retrieval. Provenance traversal must still reach original L0 plus correction events.

### 11.4 Retention

- Never delete committed L0 as an ordinary retention operation.
- Compact only by closing immutable JSONL segments and optionally compressing them with a manifest/hash.
- Keep current L1-L3 plus superseded records needed for audit.
- Secrets, raw credentials, and sensitive provider payloads must never enter memory. Apply redaction before commit, with a security event recording that redaction occurred.

## 12. Coarse-to-fine memory retrieval

Embedding top-k alone is explicitly insufficient. Retrieval is a staged evidence search:

1. **Query understanding:** derive intent, entities, goal IDs, relationship IDs, time range, required memory types, recency, and acceptable evidence level. This is rule-based where possible; otherwise use a small typed LLM call.
2. **Hard filters:** restrict by agent, schema/currentness, time, entity, goal/activity/dialogue links, and access policy using the catalog.
3. **Coarse selection:** score L3 topic/era memories and L2 period summaries using symbolic metadata, lexical match, recency, salience, and optional embeddings.
4. **Drill down:** follow `source_refs` from selected L3/L2 records into relevant L1 episodes. Do not search unrelated L1 globally unless coarse recall is empty.
5. **Fact verification:** follow claim-level citations into L0 events for statements that will affect behavior or dialogue. Include corrections and later superseding facts.
6. **Diversify and budget:** choose evidence across relevant time ranges/types; avoid ten near-duplicate memories consuming the budget.
7. **Assemble evidence bundle:** return ordered excerpts plus stable IDs, hashes, relevance reasons, confidence, and uncovered/contradictory evidence.

A recommended deterministic score before optional semantic reranking is:

```text
score = w_scope*scope_match
      + w_link*explicit_entity_goal_links
      + w_lexical*lexical_match
      + w_recency*decayed_recency
      + w_salience*stored_salience
      + w_continuity*source_chain_continuity
      - w_stale*staleness
      - w_duplicate*redundancy
```

All weights and decay functions are versioned configuration. If embeddings are added later, they contribute one feature; they do not bypass provenance traversal or hard filters.

### 12.1 Retrieval result contract

`RetrievalResult` contains `query_plan`, selected summaries, verified L0 anchors, contradictions, missing coverage, score trace, and `as_of_seq`. Context builders may only quote facts present in this bundle or current canonical state.

## 13. Context lifecycle

### 13.1 Base Context

Shared, immutable for one decision call:

- Persona and behavioral boundaries, pinned by content hash.
- Current logical time/timezone and latest state snapshot.
- Relevant active goals and schedule constraints.
- Stable relationship/world facts.
- Retrieved memory evidence with citations.
- Safety/tool constraints and available registered actions.

Base Context is rebuilt or reused by digest. It contains no activity scratchpad or dialogue transcript.

### 13.2 Activity Context

- Activity definition, goal/schedule links, checkpoint, progress, artifacts.
- Activity-specific retrieved evidence and recent activity events.
- Next-step candidates and execution constraints.
- No private dialogue working transcript unless a deliberately summarized, policy-approved fact has entered shared memory.

### 13.3 Dialogue Context

- Dialogue session and pending messages.
- Conversation-local transcript/window and relationship-relevant retrieval.
- Response timing, tone, and interruption state.
- A reference to the paused activity, but not its entire scratchpad.

### 13.4 Build/use/discard lifecycle

1. Pin `as_of_seq`, plan revisions, persona hash, prompt version, and token budget.
2. Run retrieval for the specific purpose.
3. Assemble Base Context, then exactly one working context.
4. Validate source references and detect stale state before the call.
5. Hash and record the context manifest; redact secrets.
6. Use it for one bounded decision/generation purpose.
7. Validate output against the same snapshot; if canonical sequence changed incompatibly, discard and rebuild.
8. Persist only the compact checkpoint/decision/source trace, not an ever-growing prompt blob.

Context is ephemeral computation. Memory is durable knowledge. A context is never promoted wholesale into memory.

## 14. LLM responsibilities and safety boundary

### 14.1 Appropriate LLM work

- Interpret ambiguous user intent or narrative meaning.
- Propose Large/Medium/Small goal decompositions.
- Produce L1-L3 summaries with citations.
- Propose or rank registered behavior candidates.
- Generate dialogue and light-novel prose.
- Extract structured observations from text, subject to validation.

### 14.2 Code-owned work

- Clock/heartbeat/timer mechanics, recurrence, timezones, and catch-up.
- Goal graph validation, schedule conflict checks, activity transitions.
- State reducers, checkpoints, retries, idempotency, and file transactions.
- Provenance validation, source hashing, memory promotion eligibility.
- Candidate preconditions, action authorization, sampling, and final commit.
- Token budgets, rate limits, model routing, caching, and observability.

### 14.3 LLM gateway contract

Every request declares `purpose`, model policy, prompt version, structured response schema, context/source manifest, token/time budget, idempotency key, and trace ID. Every result records provider/model, hashes, latency, token usage, finish reason, validation status, and sanitized error. Raw chain-of-thought is neither requested nor stored.

Malformed, uncited, unknown-action, or out-of-snapshot output is rejected. Retry is bounded. Fallbacks are purpose-specific: deterministic default action, deferred decision, or failed summary job. A provider outage must not stop time advancement.

## 15. Schedule, Goal, Activity, and Timeline separation

The distinction is easiest to preserve through explicit commands and events:

```text
Goal:     "write chapter 3"                 desired outcome
Schedule: "work on chapter 3 at 09:00"      plan
Activity: act_123 started at 09:07            runtime unit
Timeline: activity.started / progressed       facts
State:    active_activity=act_123              projection of facts
Memory:   "outlined chapter 3" + citations    derived interpretation
```

Forbidden shortcuts:

- Marking a schedule block “done” and treating it as proof of activity.
- Letting a summary create a new historical event.
- Updating state first and backfilling timeline later.
- Asking the LLM whether a timer is due or how much deterministic progress elapsed.
- Copying a planned goal into memory as if achieved.

## 16. Timer and randomness design

### 16.1 Timers

Timer records contain stable ID, due UTC instant, timezone/recurrence expression where relevant, payload command, created event, last-fired occurrence, status, and revision. Recurrence expansion is code-owned and DST-tested. Firing uses a compare-and-swap update so restart cannot fire the same occurrence twice.

Use wall-clock time for persisted due instants and a monotonic clock for measuring durations within one process. Tests use a fake clock exclusively.

### 16.2 Randomness

Create one root seed per simulation/test and named derived streams such as `schedule_tiebreak`, `behavior`, and `prose_variation`. Adding a draw in one stream must not perturb another. Record a receipt for any random choice that changes canonical behavior. Tests assert chosen result and draw position.

## 17. Failure, concurrency, and recovery

- **Single writer:** one per-agent lock/lease serializes canonical commits. Multiple readers are allowed.
- **Optimistic concurrency:** plan documents and snapshots carry revisions/`as_of_seq`; stale writers retry from current state.
- **Crash during append:** recover only an incomplete uncommitted tail using transaction metadata and checksums.
- **Crash after commit, before projection:** replay from snapshot `as_of_seq + 1`.
- **LLM timeout:** record sanitized operational failure, use bounded fallback, continue deterministic heartbeat.
- **Invalid summary:** quarantine it outside current catalog; do not promote or reference it.
- **Corrupt derived file:** delete/rebuild only after identifying it as derived. Never auto-repair canonical history by guessing.
- **Duplicate input:** message IDs and command idempotency keys collapse duplicates while preserving receipt facts as policy requires.
- **Clock rollback:** logical time never moves backward; record anomaly and clamp to last logical time until wall clock catches up or policy intervenes.

## 18. Observability and operability

Minimum diagnostics:

- Heartbeat counts/duration, catch-up size, skipped LLM calls.
- Timeline last sequence, append latency, checksum/replay status.
- Activity transitions and checkpoint age.
- Memory backlog, summary coverage, stale/invalid summaries.
- Retrieval stage counts, L0 verification rate, contradictions, token use.
- LLM calls by purpose/model, cache hit, failures, cost/tokens.
- Queue depth, overdue timers, pending message age.

`doctor` should validate schemas, hashes, source graph reachability, plan graph acyclicity, timeline sequence/checksums, checkpoint consistency, and rebuildability. Logs and metrics may expose IDs, not secrets or full private content by default.

## 19. Testing strategy

### 19.1 Test layers

| Layer | Focus |
|---|---|
| Unit | Pure reducers, transitions, scoring, time math, plan validation |
| Property-based | Append-only ordering, goal acyclicity, bounded state, timer recurrence, provenance closure |
| Contract | Every filesystem repository and LLM adapter against shared port tests |
| Golden/schema | JSON compatibility, canonical hashes, prompt/typed-response fixtures |
| Replay | Timeline -> identical snapshot/decisions with fixed inputs and seed |
| Integration | Heartbeat through filesystem using fake clock, fake LLM, and temporary agent root |
| Fault injection | Crash at each commit phase, corrupt derived files, LLM timeout/malformed output |
| Scenario | Multi-day writer life, missed heartbeat, user interruption, dialogue close, checkpoint resume |

### 19.2 Mandatory invariant tests

- A committed L0 event file is never rewritten by normal services.
- Schedule changes alone cannot produce an `activity.completed` fact.
- Every L1 claim reaches valid L0 event IDs; L2/L3 provenance recursively reaches L0.
- A correction leaves the original event readable and invalidates affected current summaries.
- Activity and Dialogue Context never contain each other's working payload.
- Receiving a user message can remain pending without an immediate assistant output.
- A dialogue interruption persists a checkpoint before pause/open events are committed.
- Resume after restart yields the same activity state as uninterrupted execution at the checkpoint boundary.
- Same timeline, clock, configuration, LLM fixtures, and seed yield identical decisions.
- Provider outage still advances deterministic time/state and schedules retry work.
- Index deletion followed by rebuild does not change canonical retrieval eligibility.

### 19.3 Representative end-to-end scenario

Start at 08:55 with a scheduled writing block at 09:00. Tick to 09:05, begin outlining, advance once, then ingest a user message. Policy defers a low-urgency message until a checkpoint. At the checkpoint the agent pauses, opens dialogue, replies, closes dialogue, re-evaluates the now-shortened schedule window, resumes, and records actual progress. Restart midway and replay. Assert exact event order, no schedule-as-fact leakage, separate contexts, valid memory citations, and deterministic final state.

## 20. Recommended implementation phases

Each phase should end with runnable tests and a migration note. The product
request for this repository defines Phase 1 as the complete deterministic Life
Runtime, so the original planning split between the kernel and basic planning
runtime is intentionally collapsed below. Do not begin with persona prose or
autonomous LLM loops; establish the truth model first.

### Phase 1 — Life Runtime (implemented)

- Select Python 3.12+ and define version-1 dataclasses/file schemas.
- Implement `Clock`, `SystemClock`, deterministic `TestClock`, and persisted heartbeat timers.
- Implement Large/Medium/Small Goal validation and Schedule plan documents.
- Implement Activity lifecycle, deterministic rate-based or explicit progress, and `reserved_free` state.
- Implement checksummed, append-oriented dated JSONL Raw Timeline and replay projection.
- Implement restart/elapsed-time recovery and idempotent same-instant heartbeat behavior.
- Verify the no-user-message writing scenario, including completion at 10:32, preserved 09:00–12:00 plan, and no automatic replacement task.

**Exit:** met. The six Phase 1 tests pass, including the end-to-end restart
scenario. The V1 extension below adds file-backed memory and contexts while
keeping network LLM calls and random events opt-in.

### Phase 2 — Memory hierarchy and retrieval (V1 implemented)

- Implement L0 segmentation plus L1/L2/L3 schemas and promotion jobs.
- Add source-hash/claim citation validation, staleness, and supersession.
- Implement metadata catalog and coarse-to-fine retrieval; lexical features first, optional embeddings later.
- Add provenance and correction scenario tests.

**Exit:** any retrieved factual claim can be traversed to valid L0 evidence, and indexes rebuild from files.

### Phase 3 — Contexts and conversation memory (V1 implemented; interruption integration remains incremental)

- Implement pinned Base Context and isolated Activity/Dialogue Context builders.
- Implement inbox/dialogue state and non-immediate-response attention policy.
- Add interruption/checkpoint/resume orchestration.
**Exit:** the representative interruption scenario passes across restart with no context leakage.

### Phase 4 — Behavior decisions and deterministic action policy (implemented baseline)

- Implement registered candidate actions, deterministic validation/policy, structured `PlanningProposal`, and decision audit.
- Add bounded action execution and checkpoint/resume integration.

**Exit:** behavior decisions are auditable, deterministic where possible, and never bypass Timeline commits.

### Phase 5 — LLM gateway and light-novel-writer persona (implemented baseline)

- Add provider-neutral typed gateway, fake/recording provider, budgets, caching, redaction, retry/fallback, and tracing.
- Add environment-configured local Ollama and DeepSeek Chat Completions adapters for dialogue, structured planning, and summaries, including streaming; current production uses fixed `deepseek-v4-flash`.
- Add versioned prompts for goal proposals, summaries, behavior candidates, dialogue, and creative prose.
- Configure the light-novel-writer persona, habits, writing activities, and evaluation scenarios as data/policy.
- Run long-horizon simulation, fault injection, token/cost profiling, and tune call thresholds.

**Exit:** met for the current single-process baseline; provider retry/audit hardening and long-horizon profiling remain follow-up work.

## 21. Largest architectural risks

### 21.1 Truth/projection boundary erosion — highest risk

The easiest failure is to let convenient mutable state, schedule status, or LLM narration become “what happened.” Once that occurs, replay and memory provenance become unreliable. Mitigation: one append path, registered event schemas, expected-sequence commits, state only after commit, plan/fact separation tests, and no repository port exposed to the LLM layer.

### 21.2 Summary drift and provenance that is present but meaningless

A summary can cite sources yet still overgeneralize them. Claim-level citations, coverage manifests, correction invalidation, L0 verification for decisions, and factual-consistency tests are required. L3 should be conservative and allow uncertainty/contradiction instead of forcing a clean persona narrative.

### 21.3 Time, retry, and crash nondeterminism

Downtime catch-up, DST, duplicate timers, concurrent inputs, or retries can create diverging lives. Mitigation: logical time, fake clocks, one writer, idempotency keys, explicit ordering, bounded catch-up, transaction recovery, and replay tests.

### 21.4 Context contamination and unbounded growth

Sharing activity scratchpads with dialogue or treating context as memory can leak irrelevant/private content and inflate prompts. Mitigation: typed separate contexts, one pinned Base Context, purpose budgets, source-labelled evidence, and digest-based ephemeral caches.

### 21.5 Excessive autonomy and LLM cost

Calling a model per heartbeat is expensive, fragile, and makes behavior hard to reproduce. Mitigation: event-driven semantic calls, deterministic candidate/action policy, summary batching, caching by stable hashes, provider-independent fallbacks, and explicit call budgets.

### 21.6 Premature infrastructure complexity

Adding queues, vector databases, and distributed workers before file/replay contracts stabilize can obscure the core invariants. Begin with a single process and filesystem ports. Scale adapters only after measurements show a need.

## 22. Architecture decision checklist

Before accepting a future change, ask:

1. Does it preserve Schedule-as-plan and Timeline-as-fact?
2. Can canonical state be reconstructed from files without the index/provider?
3. Does every new summary claim trace to valid sources?
4. Can an LLM output only a proposal, and is acceptance deterministic/auditable?
5. Are Activity and Dialogue working contexts still isolated?
6. Is time/random behavior reproducible under a fake clock and seed?
7. Are crash/retry/idempotency semantics specified?
8. Does it avoid an unnecessary LLM call?
9. Is the mechanism simpler to test than the abstraction it replaces?
10. Does changing this architecture require updating this document and, for a major choice, adding an ADR?

## 23. Immediate next step

The deterministic kernel, canonical Activity/Execution Segment loop, structured
Planning validation, file-backed memory/context loop, unified dialogue service,
DeepSeek/Ollama adapters, streaming UI, and 30-minute local runner are now in
place. The next safe increment is provider retry/audit policy and deeper
fault/replay tests; do not replace canonical text trees with a vector database.

## 24. Persistent Life Agent V1 implementation map

The V1 Goal extends the original deterministic Phase 1 runtime with these
implemented modules:

| Concern | Implementation |
|---|---|
| Raw Dialogue | `memory.py`: append-only agent/user JSONL and ID/time/range lookup |
| Activity Tree | `activity_life.py`: arbitrary-depth tree, active path, unfinished candidates |
| Execution Segment | `ExecutionSegment`: close on interrupt, create a new segment on resume |
| Activity Summary | `summaries.py`: live/final summary and direct-parent-only update |
| Temporal Memory | `temporal_memory.py`: Year → Month → Week → Day, live/final periods |
| Conversation Memory | `conversation.py`: idle timeout episodes and timeline path |
| Core/User Core | `core_memory.py`: stable Markdown files with explicit merge only |
| Retrieval | `retrieval.py`: deterministic router, propagated-score coarse-to-fine tree drill-down, Raw fallback |
| Context | `context.py`: Self/User Context with Activity/Temporal paths and budgets |
| Dialogue Service | `dialogue_service.py`: unified ingest, context, interruption/checkpoint, sync/stream response, persistence, and resume |
| Provider boundary | `llm.py`: `LLMProvider`, fixed-model `DeepSeekProvider` for all production LLM purposes, local `OllamaProvider` edge adapter, and deterministic Mock fixture |
| Planning | `planning.py`: candidate construction, schema-versioned `PlanningProposal`, validation, decision audit, and safe application |
| Random hook | `random_events.py`: seed/hash-derived optional event checks, disabled by default |
| Heartbeat Runner | `runner.py`: stoppable daemon thread polling persisted timers; default cadence is 30 minutes |
| Composition | `persistent_agent.py`: Heartbeat, memory sync, Dialogue Service, planning, context and demo facade |
| Local Web UI | `webui.py`: stdlib HTTP server, JSON and SSE dialogue APIs, Enter-to-send UI, state/timeline views | Add auth, TLS, multi-user and production deployment later |

The compact Phase 1 `state/state.json` projection is shared by the compatible
runtime and the richer Activity tree. Persistent Heartbeat never asks the
runtime to execute a Schedule directly. Activity-tree transitions append normal
`state.transition` timeline facts; on restart the facade reconciles an active
tree leaf into the projection. Schedule-linked canonical Activities may be
mirrored into `state/activities.json` for old readers, but that map cannot drive
execution.

The current implementation leaves provider retry/audit hardening,
authenticated/multi-user UI deployment, distributed execution, and
high-concurrency writers out of scope. Vector search is not a canonical memory
dependency. Memory Cleanup and sleep/wake decisions are intentionally excluded
from this Goal. `README.md` and `docs/persistent_life_agent_v1_plan.md` are the
user-facing runbook and detailed contract.

## User preference collection

The desktop preferences settings page calls `page_run.run_from_page`. It records
source scope, evidence and extraction judgments in the local preference rollout.
`workflow.finalize` calls `PluginService.user_preferences` on the selected persona,
which writes one concise sentence per preference to `memory/core/user.md`
under Stable Preferences. Offline runs use the same writer under its workspace
lease. Manual reviewed imports keep their existing entrypoint.

`ContextBuilder.build_self` and `build_user` read this file when assembling the
next model input. The current autonomous schedule and dialogue channel continue
independently. The concise projection has a 1200-character budget and
`user_preferences_get` pages the full section.

See [the plugin README](../plugins/desktop-preferences/README.md) and
[the code routing index](code-routing.md).
