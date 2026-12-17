# Review guide

Skip formatting nits; ruff handles them. Report only problems with file and line evidence.

Failure here looks like:

- Reference engine disagrees with `spec/` (a rule implemented differently than written)
- Nondeterminism: unseeded randomness, dict/set ordering, wall-clock time, anything that makes
  two runs with the same seed differ
- Money not conserved: any day where total money changes without a rule that explains it
- Hidden tests leaking into an agent workspace (copies, mounts, paths, logs, prompts)
- Rule logic without a test that would fail if the rule were wrong
- Non-stdlib imports in `reference/`

For each finding give: file, line, what breaks, and a short reproduction or the spec rule it violates.
