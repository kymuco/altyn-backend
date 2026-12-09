# Acceptance review: baseline f74001c

Sources: supplied product case PDF (assignments 1 and 2, appendices 1 and 2), competition regulation section 1, source archive README. No original case records committed.

Priority: correctness over extra features. Scope: planned/physical residence consistency, reciprocal partner invariant, generalize snapshot date, preserve current API fields. Test-first on existing draft branch; main unchanged.

- RED: tests/test_acceptance_review.py, four scenarios.
- GREEN: only changes required by these scenarios.
- Full CI and Docker; final evidence on exact commit.

Known remaining gaps: full original-data REST acceptance, frontend integration and offline client assets, explicit API response models, dependency locking, independent security review. Building department specialization and temporary reservation policy need customer confirmation. Not a production certification.

RED evidence: commit e0a8ddb, GitHub run 48278513989, 62 tests, three assertion failures and one snapshot KeyError. Existing 58 tests passed. GREEN patch targets only the four reproduced defects; pending full verification.
