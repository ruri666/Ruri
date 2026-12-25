Project: Artificial Life Agent

Persona:

\- 人设由用户通过 persona 工作区入口指定；每个人设独立工作区，不混入其他人设或默认职业。



Core invariants:

- User dialogue and autonomous life have independent execution channels and cancellation/state controls. Dialogue must not preempt, pause, resume, or directly schedule autonomous activities.
- The model decides what activities and steps to undertake; committed schedules and deterministic scheduler heartbeats control execution timing. User dialogue influences later model decisions through source-backed committed context.

\- Timeline facts are append-only.

\- Schedule describes plans; Timeline describes facts.

\- Memory files are the source of truth.

\- Summaries must reference their sources.

\- LLM cannot directly mutate historical facts.

\- Deterministic logic belongs in code when possible.

\- Activity and Dialogue share Base Context but have separate working context.

\- User messages do not automatically imply immediate replies.

\- All randomness must be seedable in tests.

\- Avoid unnecessary LLM calls.

\- Prefer simple, testable mechanisms over complex abstractions.



Before changing architecture:

\- Read docs/artificial\_life\_architecture.md.

Use `docs/code-routing.md` to locate the owning code and nearby tests for dialogue, IM, task dispatch, TTS, and the autonomous lifecycle.

