# Eval results

Latest full run in GitHub Actions (live Claude API for end-to-end cases).

| Category | Cases | Passed | Pass rate |
|---|---|---|---|
| retrieval | 15 | 15 | 100% |
| guardrail | 15 | 15 | 100% |
| end_to_end | 10 | 10 | 100% |

Retrieval: hit@3 100%, hit@1 93%.

## Failures

None.

## History

- Offline run 1: retrieval 14/15, guardrails 14/15 (DOB phrasing, "bloodwork" synonym). Fixed.
- Live run 1: end to end 9/10 (agent lacked today's date; didn't book when the patient delegated slot choice). Fixed.
