# Diagnostic evidence layer v2

Status: design specification with a prototype implementation in
`src/chaosmind/evidence_v2/`. Post-remediation execution note: dynamic
collection from target code is disabled. Static source/AST collection is
supported; dynamic coverage and SBFL from caller-supplied targets are
unavailable. No verified isolation boundary exists, and synthetic evidence
never authorizes production trust. This prototype is not production-ready.

## 1. Goal

Replace the failed name-based evidence layer with one that preserves
uncertainty explicitly, supports multiple evidence sources, detects
contradictory evidence, and never treats missing information as negative
evidence or structural completeness as correctness.

## 2. Principles

1. Uncertainty is a first-class value, not a side effect.
2. Multiple evidence sources (static call graph, dynamic coverage, SBFL,
   slicing) feed one shared representation.
3. Absence of evidence is not evidence of absence.
4. A complete mapping is not a correct mapping.
5. Every hypothesis carries auditable evidence.
6. Abstention is a valid and preferred outcome.
7. Independent validation is possible (each source can be checked alone).

## 3. Components

### 3.1 Evidence sources
- Static call graph (type-aware, from bytecode or AST).
- Dynamic coverage traces (per-test class/method execution).
- Spectrum-based scores (from pass/fail outcomes).
- Optional: mutation impact, slicing.

Each source emits a set of (test, component, weight, source_id) records.

### 3.2 Evidence store
A table of records with provenance. No record is deleted when a source
disagrees; disagreement is retained as a conflict.

### 3.3 Uncertainty model
For each (test, component) pair, store:
- support: number and weight of sources agreeing.
- conflict: number of sources disagreeing.
- unknown: true if no source covers the pair.
- confidence: a calibrated value derived from support and conflict, not from
  structural completeness.

### 3.4 Hypothesis scoring
Combine evidence with an explicit prior. Use a probabilistic graphical model
(Bayesian network or factor graph) where missing nodes are unobserved, not
zero. Abstain when confidence is below a pre-declared threshold.

### 3.5 Contradiction detection
If two sources disagree on a (test, component) pair beyond a tolerance,
flag the pair as contradictory and exclude it from high-confidence scoring.

### 3.6 Audit trail
Every hypothesis output lists the evidence records that support it, the
sources that disagree, and the uncertainty value.

## 4. What it must not do

- Must not treat a structurally complete map as correct.
- Must not convert missing data to zero likelihood.
- Must not tune thresholds on evaluation data.
- Must not claim real-world debugging capability.

## 5. Next step

Build a small prototype of the static call-graph source plus the evidence
store on one development bug, and measure mapping precision against dynamic
coverage ground truth. Do not implement the full layer yet.

## 6. Open questions

- How to calibrate confidence without evaluation labels (development-only
  calibration, with explicit limits).
- Whether the runtime cost of dynamic coverage is acceptable (11 of 399
  classes measured so far; measurement method must be validated first).
- How to handle multiple faulty components (joint priors).
