# Vision

## The problem

Engineering work is mostly search under uncertainty. A team meets a problem, guesses which
approach will work, tries it, and learns something. Much of the cost comes from experiments
that answer little, and from conclusions drawn without controls.

Software and AI workflow reliability make this worse. Systems fail in ways that are hard to
reproduce. A fix that helps one case can hide a regression in another. People record results
informally, so knowledge leaves with the people.

## The goal

INQORIS aims to be infrastructure that runs this loop on purpose:

- Represent an engineering problem in a form a machine can reason about.
- Collect what is already known, from the repository itself and from literature.
- Propose competing hypotheses about causes and fixes.
- Design experiments that separate those hypotheses at acceptable cost.
- Run the experiments in a controlled, sandboxed and reproducible way.
- Judge the result by evidence, including uncertainty and cost.
- Keep the knowledge, so later problems start further ahead.

The result should be a system that gets better at solving problems because it gets better at
asking questions.

## What "discovery" means here

Discovery means a measurable improvement in a solution, supported by evidence a careful
engineer can re-check. It does not mean an unverified claim, a plausible story, or output that
looks correct. A negative result that rules out an approach is a valid discovery.

## Design stance

**General-purpose in principle, narrow in practice.** The long-term target is any engineering
domain with measurable outcomes. The first domain is software engineering and AI workflow
reliability, because it is measurable, cheap to test locally, and rich in hard problems.

**Model-agnostic.** Large language models are components, not the architecture. Any component
can be replaced by a classical algorithm, a specialized model or a human. The system must keep
working when a model is swapped or absent.

**Local-first.** The default configuration runs on one machine with no paid service. Results
must reproduce without a vendor account.

**Evidence over confidence.** Every decision the system makes should point to the evidence and
the uncertainty behind it.

**Human authority.** The system proposes. A human approves anything that can destroy data,
spend money, reach the network, or change a system outside the sandbox.

## Non-goals

- An autonomous agent that edits production systems without approval.
- A leaderboard-chasing benchmark runner.
- A wrapper that presents one model's output as a research result.
- A claim of novelty before prior-art review and experimental validation.

## Success signals

Early (first two phases):

- A single, well-specified experiment class runs reproducibly on a laptop.
- An information-gain experiment selector uses fewer trials than a random selector on the same
  problem, and the difference is measured, not assumed.

Long term:

- The system transfers to a second engineering domain without rewriting the core.
- Independent people reproduce a published result from the repository alone.
- Experts in the field accept the results as useful, whatever their novelty.

## What this project will not promise

No timeline promises, no performance claims without measurement, and no novelty claims before
review. If the hypothesis fails, that is recorded as a result.
