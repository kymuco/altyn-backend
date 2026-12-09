# Login admission and API stabilization

**Goal:** Bound online password guessing before PBKDF2; retain existing login response and authorization behavior.
**Scope:** Development branch feat/core-v0.1. No allocation changes or original case records.

- [ ] RED: tests/test_login_admission.py reproduces missing durable limits, concurrent admission and client-address limit.
- [ ] GREEN: add SQLite admission counters keyed by exact login identity and ASGI peer; atomic admission transaction, 5 attempts/name and 30/peer in 60-second windows, expired counters removed. Return HTTP 429 plus Retry-After without hashing password for denied attempts.
- [ ] Verify full CI including Docker; report exact job conclusions.
- [ ] Document API semantics, trusted proxy assumptions and limitations.

Ruling: limits count all admitted attempts, not just failures, to bound expensive work before authentication. A short lockout can affect a legitimate account; shared NAT/proxy traffic also shares the peer budget. Do not trust raw forwarding headers inside the application. These are MVP defaults, not customer-approved policy.
