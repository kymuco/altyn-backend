# Login admission and API stabilization

**Goal:** Bound online password guessing before PBKDF2; retain existing login response and authorization behavior.
**Scope:** Development branch feat/core-v0.1. No allocation changes or original case records.

- [x] RED: tests/test_login_admission.py reproduces missing durable limits, concurrent admission and client-address limit.
- [x] GREEN: add SQLite admission counters keyed by exact login identity and ASGI peer; atomic admission transaction, 5 attempts/name and 30/peer in 60-second windows, expired counters removed. Return HTTP 429 plus Retry-After without hashing password for denied attempts.
- [ ] Verify full CI including Docker; report exact job conclusions.
- [x] Document API semantics, trusted proxy assumptions and limitations.

Ruling: limits count all admitted attempts, not just failures, to bound expensive work before authentication. A short lockout can affect a legitimate account; shared NAT/proxy traffic also shares the peer budget. Do not trust raw forwarding headers inside the application. These are MVP defaults, not customer-approved policy.

Evidence: baseline commit 6c1c6bf; run 48277087118; 55 tests, 3 expected assertion failures (200 vs 429 for account/peer limit, and seven 401 vs five 401 plus two 429 for concurrent attempts). GREEN verification pending CI on the implementation commit.
