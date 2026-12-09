# Final backend acceptance — source case and regulation

Baseline 4f4b089. Written case assignments: Excel HR import, rule-constrained automatic placement, manual correction, room/current free beds, own-camp sports booking, instructor attendance, capacity. Regulation section 1: five modules and five roles, LAN operation, unseen situation.

Task: atomic batch residence confirmations and an independent daily HTTP acceptance runner (temporary local SQLite, generated account, no archive upload). RED then GREEN. Keep allocation logic and existing fields unchanged. Compare roster against HR lists and guest intervals, not algorithm output alone. Fail on mismatch, conflicts or violations for strict dataset acceptance. Distinguish planned and actual. Run generated archive in CI. Report original-data execution separately; no claim of whole-product acceptance without clients.

Ruling: batch confirms arrival/departure only; no physical eviction or implicit confirmation by planning. The runner simulates punctual arrivals/departures and stops on an unexpected failure. No real personal data committed. Customer policy for department specialization remains unconfirmed.

RED: commit 6d4d0e6, run 48281368893; 65 tests, two expected HTTP 404 failures (missing batch route) and one expected missing run_rest method error. GREEN implementation pending verification.

Second RED: commit 0ec516f, run 48282087994; 64 passed, one failed (missing imported_rotations field). GREEN changes acceptance runner to upload workbooks via production multipart route and compare imported dates with source. No production allocation changes.
