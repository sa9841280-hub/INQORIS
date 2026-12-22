"""Categorical posterior over a finite hypothesis set, in log space.

All updates happen on log weights so that hypotheses with probabilities near
``1e-300`` neither underflow to zero nor break normalisation. The floor
``LOG_FLOOR`` is a modelling choice, not a mathematical fact: it means a
hypothesis that is observed to be very unlikely is kept at a tiny positive
weight rather than being set to exactly zero, so a later observation can still
revive it. The behaviour is documented and tested.
"""

from __future__ import annotations

import math
from typing import Iterable, Sequence

LOG_FLOOR = math.log(1e-300)
"""Smallest log weight kept. Approximately -690.8."""


class PosteriorError(ValueError):
    """Raised for invalid probabilities or likelihoods."""


def _validate_probs(probs: Sequence[float], what: str) -> None:
    total = 0.0
    for value in probs:
        if value != value or value < 0.0 or math.isinf(value):
            raise PosteriorError(f"{what}: invalid probability {value!r}")
        total += value
    if abs(total - 1.0) > 1e-8:
        raise PosteriorError(f"{what}: probabilities sum to {total!r}, not 1.0")


def log_probs(probs: Sequence[float], floor: float = LOG_FLOOR) -> tuple[float, ...]:
    """Convert probabilities to floored log weights."""
    _validate_probs(probs, "log_probs")
    return tuple(max(math.log(p), floor) if p > 0.0 else floor for p in probs)


def probs_from_log(log_weights: Sequence[float]) -> tuple[float, ...]:
    """Normalise log weights to a probability vector."""
    if not log_weights:
        raise PosteriorError("probs_from_log: empty vector")
    top = max(log_weights)
    if top == -math.inf:
        raise PosteriorError("probs_from_log: all weights are zero")
    exponentials = [math.exp(w - top) for w in log_weights]
    total = math.fsum(exponentials)
    if total <= 0.0:
        raise PosteriorError("probs_from_log: normalisation failed")
    probs = tuple(value / total for value in exponentials)
    # Remove the last few ulps of drift so callers always get a proper vector.
    drift = 1.0 - math.fsum(probs)
    if drift != 0.0:
        probs = tuple(probs[:-1]) + (probs[-1] + drift,)
    return probs


def entropy(probs: Sequence[float]) -> float:
    """Shannon entropy in nats. Zero probabilities contribute nothing."""
    total = 0.0
    for value in probs:
        if value > 0.0:
            total -= value * math.log(value)
    return max(0.0, total)


def normalised_entropy(probs: Sequence[float]) -> float:
    """Entropy divided by log(n), so it lies in [0, 1] for n > 1."""
    if len(probs) < 2:
        return 0.0
    return entropy(probs) / math.log(len(probs))


def kl_divergence(p: Sequence[float], q: Sequence[float]) -> float:
    """KL(p || q) in nats. Entries with p == 0 are skipped."""
    if len(p) != len(q):
        raise PosteriorError("kl_divergence: length mismatch")
    total = 0.0
    for p_i, q_i in zip(p, q):
        if p_i > 0.0:
            if q_i <= 0.0:
                return math.inf
            total += p_i * math.log(p_i / q_i)
    return total


def posterior_update(prior: Sequence[float], likelihood: Sequence[float]) -> tuple[float, ...]:
    """Bayes update for one observation: p(h | o, e) proportional to p(h) p(o | h, e).

    The update is performed on log weights and then normalised, so a
    likelihood column of extreme values (for example 1e-40 against 0.99) stays
    numerically stable.
    """
    if len(prior) != len(likelihood):
        raise PosteriorError("posterior_update: length mismatch")
    _validate_probs(prior, "posterior_update prior")
    if not likelihood or max(likelihood) <= 0.0:
        # The observation is impossible under every hypothesis. There is no
        # posterior to compute, and silently flooring would hide a real error.
        raise PosteriorError("posterior_update: observation impossible under every hypothesis")
    logs = []
    for p_h, l_h in zip(prior, likelihood):
        if l_h < 0.0 or l_h != l_h:
            raise PosteriorError(f"posterior_update: invalid likelihood {l_h!r}")
        prior_log = math.log(p_h) if p_h > 0.0 else LOG_FLOOR
        logs.append(max(prior_log, LOG_FLOOR) + (math.log(l_h) if l_h > 0.0 else LOG_FLOOR))
    if max(logs) == -math.inf:
        raise PosteriorError("posterior_update: every hypothesis has zero likelihood")
    return probs_from_log(logs)


def update_many(prior: Sequence[float], observations: Iterable[tuple[Sequence[float], int]]) -> tuple[float, ...]:
    """Apply a sequence of observations, each given as (likelihood column, index)."""
    current = tuple(prior)
    for column, index in observations:
        current = posterior_update(current, column)
    return current


def argmax(probs: Sequence[float]) -> int:
    """Index of the largest probability. Ties go to the lowest index."""
    best = 0
    for index, value in enumerate(probs):
        if value > probs[best]:
            best = index
    return best


def collapse_to_actions(probs: Sequence[float], action_index: Sequence[int]) -> tuple[float, ...]:
    """Sum hypothesis probabilities into action groups."""
    if len(probs) != len(action_index):
        raise PosteriorError("collapse_to_actions: length mismatch")
    groups: list[float] = [0.0] * (max(action_index) + 1)
    for value, group in zip(probs, action_index):
        groups[group] += value
    total = math.fsum(groups)
    return tuple(value / total for value in groups)
