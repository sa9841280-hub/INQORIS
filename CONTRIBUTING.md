# Contributing

Thanks for your interest. INQORIS is in the design phase, so the most useful contributions
right now are research and review, not features.

## Before you start

- Read [RESEARCH_CHARTER.md](RESEARCH_CHARTER.md). The claim discipline applies to everyone.
- Open an issue before large work, so we agree on scope.
- The project is licensed under the Apache License, Version 2.0. See LICENSE.
  Contributions are accepted under the same license.

## What we need most

1. Prior-art reviews for the areas listed in [ORIGINALITY_REVIEW.md](ORIGINALITY_REVIEW.md).
2. A precise definition of one narrow problem class with measurable outcomes.
3. Experiment protocols that others can rerun.
4. Small, well-tested utilities for the experiment substrate.

## Ground rules

- **No unsupported claims.** Do not add "novel", "first" or performance numbers without a
  recorded measurement or review.
- **No invented sources.** Cite only what you have opened and verified.
- **No paid dependencies.** Do not add paid APIs, paid cloud services or services that need an
  account to run the default path.
- **Local-first.** The default configuration must work offline on one machine.
- **Small changes.** One idea per pull request.
- **Plain English.** Short sentences. Active voice. Define terms you introduce.

## Development setup

The project has runnable code: a benchmark, a CLI and a diagnostic evidence layer.
See README.md for the current command set.

When working on it, expect this shape:

```bash
python -m venv .venv
# Windows (Git Bash)
source .venv/Scripts/activate
# Linux / macOS
source .venv/bin/activate

pip install -e .
PYTHONPATH=src python -m unittest discover -s tests -t .
```

Python is the initial core language. Rust appears only where a measurement justifies it.

## Style

- Python: follow PEP 8, use type hints, keep functions small, prefer standard library.
- Tests: one behaviour per test, deterministic, no network.
- Commits: imperative subject line, explain the reason in the body.
- Docs: Markdown, one idea per section, no marketing tone.

## Reproducibility checklist for any experiment contribution

- [ ] Hypothesis stated before the run
- [ ] Metrics and stopping rule defined before the run
- [ ] Seeds and environment recorded
- [ ] One command reruns it
- [ ] Baseline included under the same budget
- [ ] Cost recorded, even if zero
- [ ] Result stored in `experiments/`, including negative results

## Security and safety

- Never commit credentials, tokens or personal data.
- Do not add code that can perform destructive actions without human approval.
- Report vulnerabilities per [SECURITY.md](SECURITY.md), not in a public issue.

## Review

A reviewer checks method before results: is the hypothesis falsifiable, are the baselines fair,
does the rerun path work. A clean negative result is accepted.
