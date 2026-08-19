# Rules — tests (apps/api/tests, apps/web)

- Domain unit tests: no LLM, no I/O — state machine, invariants, event ordering.
- Application tests: fake ports (FakeGit, FakeCodingAgent, InMemoryRepos) — full
  run lifecycle without API/model/subprocess.
- Adapter contract tests: Claude stream-json fixtures → expected normalized events;
  git adapter against a temp repo; SQLite repos against a temp DB.
- Never call real Claude/Anthropic/network in tests.
- Test behaviour, not implementation details; a failing test message must say
  which business rule broke.
- New bug fix ⇒ regression test first.
