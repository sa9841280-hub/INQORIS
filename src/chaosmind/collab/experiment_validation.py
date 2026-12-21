"""Comparison, criteria validation and evidence links for Phase 14.

Execution success never means scientific validation. An overall result of
"met" means only that the declared criteria were met by that run's recorded
data. It is not a real-world validation.

Run rows, validation rows and evidence rows are append-only. This module has
no service method that updates or deletes a run, a validation or an evidence
link, and it contains no UPDATE or DELETE SQL statement.
"""

from __future__ import annotations

import json
import math
from typing import Any, Dict, List, Optional, Tuple

from .errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from .security import clean_text

METRIC_DIRECTIONS = ("higher_is_better", "lower_is_better")
CRITERIA_OPERATORS = (">=", "<=", ">", "<", "==", "within_tolerance")
EVIDENCE_RELATIONS = ("supports", "contradicts")


def _is_numeric(value: Any) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return math.isfinite(float(value))


def _json_text(value: Any) -> str:
    return json.dumps(
        value, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
        allow_nan=False)


def render_experiment_comparison_report(comparison: Dict[str, Any]) -> str:
    """Render a comparison as Markdown with one table per metric."""
    lines: List[str] = ["# Experiment comparison", ""]
    lines.append(
        "This comparison is computed from simulated or automated runs as "
        "labelled, never a real-world validation.")
    lines.append("")
    metrics = comparison.get("metrics") or []
    if not metrics:
        lines.append("No metrics were compared.")
        lines.append("")
    for metric in metrics:
        name = metric.get("name")
        unit = metric.get("unit")
        direction = metric.get("direction")
        lines.append("## Metric: " + str(name))
        lines.append("")
        lines.append("Direction: " + str(direction) + "; unit: " +
                     (str(unit) if unit is not None else "none"))
        lines.append("")
        lines.append("| Run | Experiment | Value |")
        lines.append("| --- | --- | --- |")
        for value in metric.get("values") or []:
            raw = value.get("value")
            shown = "missing" if raw is None else str(raw)
            lines.append("| %s | %s | %s |" % (
                value.get("run_id"), value.get("experiment_id"), shown))
        lines.append("")
        best = metric.get("best_run_id")
        lines.append("Best run: " +
                     (str(best) if best is not None
                      else "none (no comparable values)"))
        missing_runs = metric.get("missing") or []
        if missing_runs:
            lines.append("Missing runs: " +
                         ", ".join(str(r) for r in missing_runs))
        lines.append("")
    lines.append("## Missing data")
    lines.append("")
    missing_data = comparison.get("missing_data") or []
    if not missing_data:
        lines.append("No missing data.")
    else:
        lines.append("| Metric | Run | Experiment |")
        lines.append("| --- | --- | --- |")
        for entry in missing_data:
            if isinstance(entry, dict):
                lines.append("| %s | %s | %s |" % (
                    entry.get("metric"), entry.get("run_id"),
                    entry.get("experiment_id")))
            else:
                lines.append("| - | - | %s |" % entry)
    lines.append("")
    uncertainty = comparison.get("uncertainty") or {}
    lines.append("## Uncertainty")
    lines.append("")
    lines.append("Runs compared: " + str(uncertainty.get("runs_compared")))
    lines.append("Runs with missing data: " +
                 str(uncertainty.get("runs_with_missing_data")))
    spread = uncertainty.get("per_metric_spread") or {}
    for key in sorted(spread):
        lines.append("Spread for %s: %s" % (key, spread[key]))
    lines.append("")
    lines.append(
        "Note: This comparison is computed from simulated or automated runs "
        "as labelled, never a real-world validation.")
    lines.append("")
    return "\n".join(lines)


class ExperimentValidationMixin:
    """Comparison, criteria validation and evidence links.

    Execution success never means scientific validation. An overall value of
    "met" means only that the declared criteria were met by that run's recorded
    data.
    """

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    def _validation_row(self, conn: Any, validation_id: str) -> Any:
        return conn.execute(
            "SELECT * FROM experiment_validations WHERE id = ?",
            (validation_id,)).fetchone()

    def _validation_dict(self, row: Any) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "experiment_id": row["experiment_id"],
            "run_id": row["run_id"],
            "project_id": row["project_id"],
            "kind": row["kind"],
            "overall": row["overall"],
            "criteria": self._json_load(row["criteria_json"], []),
            "notes": row["notes"],
            "validated_by": row["validated_by"],
            "created_at": row["created_at"],
        }

    @staticmethod
    def _normalise_metric_entries(entries: Any,
                                  source: str) -> List[Dict[str, Any]]:
        if not isinstance(entries, list):
            raise ValidationError(source + " must be a list of metric entries")
        by_name: Dict[str, Dict[str, Any]] = {}
        for entry in entries:
            if not isinstance(entry, dict):
                raise ValidationError(
                    source + " metric entry must be an object")
            name = entry.get("name")
            if not isinstance(name, str) or not name.strip():
                raise ValidationError(
                    source + " metric entry requires a non-empty name")
            direction = entry.get("direction")
            if direction not in METRIC_DIRECTIONS:
                raise ValidationError(
                    "metric direction must be 'higher_is_better' or "
                    "'lower_is_better' for metric " + str(name))
            unit = entry.get("unit")
            if unit is not None and not isinstance(unit, str):
                raise ValidationError(
                    "metric unit must be a string or null for metric " +
                    str(name))
            normalised = {"name": name, "direction": direction,
                          "unit": unit}
            existing = by_name.get(name)
            if existing is not None and (
                    existing["direction"] != direction
                    or existing["unit"] != unit):
                raise ValidationError(
                    "conflicting metric definition for '" + name + "'")
            by_name[name] = normalised
        return [by_name[name] for name in sorted(by_name)]

    @staticmethod
    def _normalise_criterion(raw: Any) -> Dict[str, Any]:
        if not isinstance(raw, dict):
            raise ValidationError("criterion must be an object")
        name = raw.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValidationError("criterion name is required")
        metric = raw.get("metric")
        if not isinstance(metric, str) or not metric.strip():
            raise ValidationError("criterion metric is required")
        operator = raw.get("operator")
        if operator not in CRITERIA_OPERATORS:
            raise ValidationError(
                "criterion operator must be one of: " +
                ", ".join(CRITERIA_OPERATORS))
        if "value" not in raw:
            raise ValidationError("criterion value is required")
        expected = raw.get("value")
        if not _is_numeric(expected):
            raise ValidationError("criterion value must be a finite number")
        tolerance = raw.get("tolerance")
        if operator == "within_tolerance":
            if not _is_numeric(tolerance) or float(tolerance) < 0.0:
                raise ValidationError(
                    "within_tolerance requires a finite non-negative "
                    "tolerance")
        elif tolerance is not None and not _is_numeric(tolerance):
            raise ValidationError(
                "criterion tolerance must be a finite number")
        required = raw.get("required", True)
        if not isinstance(required, bool):
            raise ValidationError("criterion required must be a boolean")
        return {"name": name, "metric": metric, "operator": operator,
                "expected": expected, "tolerance": tolerance,
                "required": required}

    # ------------------------------------------------------------------
    # Comparison
    # ------------------------------------------------------------------
    def compare_experiment_runs(
            self, actor_id: Optional[str], project_id: str,
            run_ids: List[str],
            metrics: Optional[List[Dict[str, Any]]] = None
    ) -> Dict[str, Any]:
        if not isinstance(run_ids, (list, tuple)) or not run_ids:
            raise ValidationError("run_ids must be a non-empty list")
        for run_id in run_ids:
            if not isinstance(run_id, str) or not run_id.strip():
                raise ValidationError("run_ids must be non-empty strings")
        if len(set(run_ids)) != len(run_ids):
            raise ValidationError("run_ids must not contain duplicates")
        with self.db.transaction() as conn:
            project = self._require_project_role(
                conn, project_id, actor_id, "viewer")
            loaded: List[Tuple[Any, Any]] = []
            for run_id in run_ids:
                run = self._experiment_run_row(conn, run_id)
                if run is None:
                    raise NotFoundError("experiment run not found")
                exp = self._experiment_row(conn, run["experiment_id"])
                if exp is None:
                    raise NotFoundError("experiment run not found")
                if exp["project_id"] != project["id"]:
                    other_project = self._project_row(
                        conn, exp["project_id"])
                    if (other_project is None
                            or not self._can_view_project(
                                conn, other_project, actor_id)):
                        raise NotFoundError("experiment run not found")
                    raise ValidationError(
                        "comparison refused: all runs must be in the same "
                        "project; run %s belongs to a different project"
                        % run_id)
                loaded.append((run, exp))
            if metrics is None:
                metric_entries: List[Any] = []
                for run, exp in sorted(loaded,
                                       key=lambda pair: pair[1]["id"]):
                    entries = self._json_load(
                        exp["metrics_json"], [])
                    if not isinstance(entries, list):
                        raise ValidationError(
                            "experiment metrics must be a list of metric "
                            "entries")
                    metric_entries.extend(entries)
                metric_defs = self._normalise_metric_entries(
                    metric_entries, "experiment metrics")
            else:
                metric_defs = self._normalise_metric_entries(
                    metrics, "metrics")
            group_id = loaded[0][1]["group_id"]
            if group_id is None:
                raise ValidationError(
                    "comparison across groups is refused: experiments must "
                    "have a group_id before they can be compared")
            for run, exp in loaded:
                if exp["group_id"] != group_id:
                    raise ValidationError(
                        "comparison across groups is refused: all "
                        "experiments must share the same group_id "
                        "(found %r and %r); experiments in different groups "
                        "cannot be compared" % (group_id, exp["group_id"]))
            for run, exp in loaded:
                if run["status"] != "completed":
                    raise ValidationError(
                        "comparison refused: run %s has status '%s'; only "
                        "completed runs can be compared"
                        % (run["id"], run["status"]))
            loaded.sort(key=lambda pair: (
                int(pair[0]["run_number"]), pair[0]["id"]))
            outputs = []
            for run, exp in loaded:
                output = self._json_load(run["output_json"], {})
                if not isinstance(output, dict):
                    output = {}
                outputs.append((run, exp, output))
            metrics_out: List[Dict[str, Any]] = []
            missing_data: List[Dict[str, Any]] = []
            per_metric_spread: Dict[str, Any] = {}
            runs_with_missing = set()
            for definition in metric_defs:
                name = definition["name"]
                direction = definition["direction"]
                values: List[Dict[str, Any]] = []
                missing: List[str] = []
                numeric_values: List[Tuple[str, float]] = []
                for run, exp, output in outputs:
                    if name in output and output[name] is not None:
                        value = output[name]
                    else:
                        value = None
                    values.append({
                        "run_id": run["id"],
                        "experiment_id": exp["id"],
                        "value": value,
                    })
                    if value is None:
                        missing.append(run["id"])
                        runs_with_missing.add(run["id"])
                        missing_data.append({
                            "metric": name,
                            "run_id": run["id"],
                            "experiment_id": exp["id"],
                        })
                    elif _is_numeric(value):
                        numeric_values.append((run["id"], float(value)))
                best_run_id: Optional[str] = None
                if numeric_values:
                    if direction == "higher_is_better":
                        chosen = max(numeric_values, key=lambda pair: pair[1])
                    else:
                        chosen = min(numeric_values, key=lambda pair: pair[1])
                    best_run_id = chosen[0]
                if numeric_values:
                    numeric_only = [pair[1] for pair in numeric_values]
                    per_metric_spread[name] = (
                        max(numeric_only) - min(numeric_only))
                else:
                    per_metric_spread[name] = None
                metrics_out.append({
                    "name": name,
                    "unit": definition["unit"],
                    "direction": direction,
                    "values": values,
                    "best_run_id": best_run_id,
                    "missing": missing,
                })
            return {
                "metrics": metrics_out,
                "missing_data": missing_data,
                "uncertainty": {
                    "runs_compared": len(loaded),
                    "runs_with_missing_data": len(runs_with_missing),
                    "per_metric_spread": per_metric_spread,
                },
            }

    def render_experiment_comparison_report(
            self, comparison: Dict[str, Any]) -> str:
        return render_experiment_comparison_report(comparison)

    # ------------------------------------------------------------------
    # Criteria evaluation
    # ------------------------------------------------------------------
    def evaluate_experiment_run(
            self, actor_id: Optional[str], run_id: str,
            criteria: Optional[List[Dict[str, Any]]] = None
    ) -> Dict[str, Any]:
        """Evaluate declared criteria against one completed run.

        Execution success never means scientific validation. "met" means only
        that the declared criteria were met by that run's recorded data.
        This method always writes kind 'automated'.
        """
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            run = self._experiment_run_row(conn, run_id)
            if run is None:
                raise NotFoundError("experiment run not found")
            exp = self._experiment_row(conn, run["experiment_id"])
            if exp is None:
                raise NotFoundError("experiment run not found")
            project = self._require_project_role(
                conn, exp["project_id"], actor["id"], "contributor")
            if run["status"] != "completed":
                raise ValidationError(
                    "validation refused: run status is '%s'; only completed "
                    "runs can be evaluated" % run["status"])
            if criteria is None:
                raw_criteria = self._json_load(
                    exp["success_criteria_json"], [])
            else:
                raw_criteria = criteria
            if not isinstance(raw_criteria, list):
                raise ValidationError("criteria must be a list")
            normalised = [self._normalise_criterion(item)
                          for item in raw_criteria]
            output = self._json_load(run["output_json"], {})
            if not isinstance(output, dict):
                output = {}
            no_output = len(output) == 0
            results: List[Dict[str, Any]] = []
            for criterion in normalised:
                observed: Any = None
                met: Optional[bool] = None
                reason: Optional[str] = None
                if no_output:
                    reason = "no run output"
                elif (criterion["metric"] not in output
                      or output[criterion["metric"]] is None):
                    reason = "metric missing"
                else:
                    observed = output[criterion["metric"]]
                    if not _is_numeric(observed):
                        reason = "value not numeric"
                    else:
                        numeric_observed = float(observed)
                        numeric_expected = float(criterion["expected"])
                        operator = criterion["operator"]
                        if operator == ">=":
                            met = numeric_observed >= numeric_expected
                        elif operator == "<=":
                            met = numeric_observed <= numeric_expected
                        elif operator == ">":
                            met = numeric_observed > numeric_expected
                        elif operator == "<":
                            met = numeric_observed < numeric_expected
                        elif operator == "==":
                            met = numeric_observed == numeric_expected
                        elif operator == "within_tolerance":
                            met = (abs(numeric_observed - numeric_expected)
                                   <= float(criterion["tolerance"]))
                entry: Dict[str, Any] = {
                    "name": criterion["name"],
                    "metric": criterion["metric"],
                    "operator": criterion["operator"],
                    "expected": criterion["expected"],
                    "observed": observed,
                    "met": met,
                    "reason": reason,
                    "required": criterion["required"],
                }
                if criterion["operator"] == "within_tolerance":
                    entry["tolerance"] = criterion["tolerance"]
                results.append(entry)
            required_results = [r for r in results if r["required"]]
            if any(r["met"] is False for r in required_results):
                overall = "not_met"
            elif any(r["met"] is None for r in required_results):
                overall = "insufficient_data"
            else:
                overall = "met"
            validation_id = self.new_id()
            now = self.now_iso()
            conn.execute(
                "INSERT INTO experiment_validations (id, experiment_id, "
                "run_id, project_id, kind, overall, criteria_json, notes, "
                "validated_by, created_at) VALUES (?, ?, ?, ?, 'automated', "
                "?, ?, NULL, ?, ?)",
                (validation_id, exp["id"], run["id"], exp["project_id"],
                 overall, _json_text(results), actor["id"], now))
            self._activity(
                conn, actor["id"], "experiment.validation_recorded",
                project_id=project["id"], org_id=project["org_id"],
                target_type="experiment_validation",
                target_id=validation_id,
                summary="recorded automated experiment validation",
                metadata={"validation_id": validation_id,
                          "experiment_id": exp["id"], "run_id": run["id"],
                          "kind": "automated", "overall": overall})
            row = self._validation_row(conn, validation_id)
            return self._validation_dict(row)

    # ------------------------------------------------------------------
    # Validation reads
    # ------------------------------------------------------------------
    def list_experiment_validations(self, actor_id: Optional[str],
                                    experiment_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            exp = self._experiment_row(conn, experiment_id)
            if exp is None:
                raise NotFoundError("experiment not found")
            self._require_project_role(
                conn, exp["project_id"], actor_id, "viewer")
            rows = conn.execute(
                "SELECT * FROM experiment_validations WHERE experiment_id = ? "
                "ORDER BY created_at ASC, id ASC",
                (experiment_id,)).fetchall()
            items = [self._validation_dict(r) for r in rows]
            return {"experiment_id": experiment_id, "items": items,
                    "total": len(items)}

    def get_experiment_validation(self, actor_id: Optional[str],
                                  validation_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._validation_row(conn, validation_id)
            if row is None:
                raise NotFoundError("experiment validation not found")
            self._require_project_role(
                conn, row["project_id"], actor_id, "viewer")
            return self._validation_dict(row)

    # ------------------------------------------------------------------
    # Human review and independent verification (insert new rows only)
    # ------------------------------------------------------------------
    def record_human_review(self, actor_id: Optional[str],
                            validation_id: str,
                            notes: Optional[str] = None) -> Dict[str, Any]:
        if notes is not None:
            notes = clean_text(
                notes, "notes", max_length=4000, allow_empty=True) or None
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            base = self._validation_row(conn, validation_id)
            if base is None:
                raise NotFoundError("experiment validation not found")
            exp = self._experiment_row(conn, base["experiment_id"])
            if exp is None:
                raise NotFoundError("experiment validation not found")
            project = self._require_project_role(
                conn, base["project_id"], actor["id"], "admin")
            if base["kind"] != "automated":
                raise ValidationError(
                    "human review can only be recorded from an automated "
                    "validation")
            run = self._experiment_run_row(conn, base["run_id"])
            if actor["id"] == exp["created_by"]:
                raise ForbiddenError(
                    "human review must be recorded by an admin who is not "
                    "the experiment creator")
            if run is not None and actor["id"] == run["created_by"]:
                raise ForbiddenError(
                    "human review must be recorded by an admin who is not "
                    "the run starter")
            new_id = self.new_id()
            now = self.now_iso()
            conn.execute(
                "INSERT INTO experiment_validations (id, experiment_id, "
                "run_id, project_id, kind, overall, criteria_json, notes, "
                "validated_by, created_at) VALUES (?, ?, ?, ?, "
                "'human_review', ?, ?, ?, ?, ?)",
                (new_id, base["experiment_id"], base["run_id"],
                 base["project_id"], base["overall"], base["criteria_json"],
                 notes, actor["id"], now))
            self._activity(
                conn, actor["id"], "experiment.review_recorded",
                project_id=project["id"], org_id=project["org_id"],
                target_type="experiment_validation", target_id=new_id,
                summary="recorded human review for experiment validation",
                metadata={"validation_id": new_id,
                          "base_validation_id": validation_id,
                          "experiment_id": base["experiment_id"],
                          "run_id": base["run_id"], "kind": "human_review",
                          "overall": base["overall"]})
            return self._validation_dict(self._validation_row(conn, new_id))

    def record_independent_verification(
            self, actor_id: Optional[str], validation_id: str,
            notes: Optional[str] = None) -> Dict[str, Any]:
        if notes is not None:
            notes = clean_text(
                notes, "notes", max_length=4000, allow_empty=True) or None
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            base = self._validation_row(conn, validation_id)
            if base is None:
                raise NotFoundError("experiment validation not found")
            exp = self._experiment_row(conn, base["experiment_id"])
            if exp is None:
                raise NotFoundError("experiment validation not found")
            project = self._require_project_role(
                conn, base["project_id"], actor["id"], "admin")
            if base["kind"] == "independent_verification":
                raise ValidationError(
                    "independent verification cannot be recorded from "
                    "another independent verification")
            human_rows = conn.execute(
                "SELECT * FROM experiment_validations WHERE experiment_id = ? "
                "AND run_id = ? AND kind = 'human_review' "
                "ORDER BY created_at ASC, id ASC",
                (base["experiment_id"], base["run_id"])).fetchall()
            if actor["id"] == exp["created_by"]:
                raise ForbiddenError(
                    "independent verification must be recorded by an admin "
                    "who is not the experiment creator")
            reviewers = {r["validated_by"] for r in human_rows}
            if base["kind"] == "human_review":
                reviewers.add(base["validated_by"])
            if actor["id"] in reviewers:
                raise ForbiddenError(
                    "independent verification must be recorded by an admin "
                    "who is different from the person who recorded the "
                    "human review")
            new_id = self.new_id()
            now = self.now_iso()
            conn.execute(
                "INSERT INTO experiment_validations (id, experiment_id, "
                "run_id, project_id, kind, overall, criteria_json, notes, "
                "validated_by, created_at) VALUES (?, ?, ?, ?, "
                "'independent_verification', ?, ?, ?, ?, ?)",
                (new_id, base["experiment_id"], base["run_id"],
                 base["project_id"], base["overall"], base["criteria_json"],
                 notes, actor["id"], now))
            self._activity(
                conn, actor["id"], "experiment.verification_recorded",
                project_id=project["id"], org_id=project["org_id"],
                target_type="experiment_validation", target_id=new_id,
                summary="recorded independent verification",
                metadata={"validation_id": new_id,
                          "base_validation_id": validation_id,
                          "experiment_id": base["experiment_id"],
                          "run_id": base["run_id"],
                          "kind": "independent_verification",
                          "overall": base["overall"]})
            return self._validation_dict(self._validation_row(conn, new_id))

    # ------------------------------------------------------------------
    # Evidence links
    # ------------------------------------------------------------------
    def link_run_evidence(
            self, actor_id: Optional[str], run_id: str, hypothesis_id: str,
            relation: str, note: Optional[str] = None) -> Dict[str, Any]:
        if relation not in EVIDENCE_RELATIONS:
            raise ValidationError("relation must be supports or contradicts")
        if not isinstance(hypothesis_id, str) or not hypothesis_id.strip():
            raise ValidationError("hypothesis_id is required")
        hypothesis_id = clean_text(
            hypothesis_id, "hypothesis_id", max_length=2000)
        if note is not None:
            note = clean_text(
                note, "note", max_length=2000, allow_empty=True) or None
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            run = self._experiment_run_row(conn, run_id)
            if run is None:
                raise NotFoundError("experiment run not found")
            exp = self._experiment_row(conn, run["experiment_id"])
            if exp is None:
                raise NotFoundError("experiment run not found")
            project = self._require_project_role(
                conn, exp["project_id"], actor["id"], "contributor")
            if run["status"] != "completed":
                raise ValidationError(
                    "evidence link refused: run status is '%s'; only "
                    "completed runs can be linked" % run["status"])
            hypothesis = conn.execute(
                "SELECT id FROM investigation_refs WHERE investigation_id = ? "
                "AND target_type = 'hypothesis' AND target_id = ?",
                (exp["investigation_id"], hypothesis_id)).fetchone()
            if hypothesis is None:
                raise ValidationError(
                    "hypothesis reference not found in this investigation: "
                    + hypothesis_id)
            existing = conn.execute(
                "SELECT id FROM investigation_refs WHERE investigation_id = ? "
                "AND target_type = 'evidence' AND target_id = ?",
                (exp["investigation_id"], run_id)).fetchone()
            if existing is not None:
                raise ConflictError(
                    "an evidence link already exists for this run in this "
                    "investigation")
            ref_id = self.new_id()
            now = self.now_iso()
            conn.execute(
                "INSERT INTO investigation_refs (id, investigation_id, "
                "target_type, target_id, label, note, linked_by, created_at) "
                "VALUES (?, ?, 'evidence', ?, ?, ?, ?, ?)",
                (ref_id, exp["investigation_id"], run_id, relation, note,
                 actor["id"], now))
            row = conn.execute(
                "SELECT * FROM investigation_refs WHERE id = ?",
                (ref_id,)).fetchone()
            self._activity(
                conn, actor["id"], "experiment.evidence_linked",
                project_id=project["id"], org_id=project["org_id"],
                target_type="experiment_run", target_id=run_id,
                summary="linked evidence for experiment run",
                metadata={"evidence_ref_id": ref_id,
                          "hypothesis_id": hypothesis_id,
                          "relation": relation,
                          "investigation_id": exp["investigation_id"],
                          "run_id": run_id})
            return {
                "id": row["id"],
                "investigation_id": row["investigation_id"],
                "target_type": row["target_type"],
                "target_id": row["target_id"],
                "run_id": run_id,
                "hypothesis_id": hypothesis_id,
                "relation": row["label"],
                "label": row["label"],
                "note": row["note"],
                "linked_by": row["linked_by"],
                "created_at": row["created_at"],
            }

    def list_run_evidence(self, actor_id: Optional[str],
                          run_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            run = self._experiment_run_row(conn, run_id)
            if run is None:
                raise NotFoundError("experiment run not found")
            exp = self._experiment_row(conn, run["experiment_id"])
            if exp is None:
                raise NotFoundError("experiment run not found")
            self._require_project_role(
                conn, exp["project_id"], actor["id"], "viewer")
            if run["status"] != "completed":
                raise ValidationError(
                    "evidence list refused: run status is '%s'; only "
                    "completed runs have evidence links" % run["status"])
            rows = conn.execute(
                "SELECT * FROM investigation_refs WHERE investigation_id = ? "
                "AND target_type = 'evidence' AND target_id = ? "
                "ORDER BY created_at ASC, id ASC",
                (exp["investigation_id"], run_id)).fetchall()
            items = [{
                "id": row["id"],
                "investigation_id": row["investigation_id"],
                "target_type": row["target_type"],
                "target_id": row["target_id"],
                "run_id": run_id,
                "relation": row["label"],
                "label": row["label"],
                "note": row["note"],
                "linked_by": row["linked_by"],
                "created_at": row["created_at"],
            } for row in rows]
            return {"run_id": run_id, "items": items, "total": len(items)}
