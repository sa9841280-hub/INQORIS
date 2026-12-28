"""Authoritative paid-plan definition stored in SQLite."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from .errors import ValidationError

VALID_BILLING_PERIODS = ("month", "year")
DEFAULT_PLAN_ID = "starter"


def _row_to_plan(row: Any) -> Dict[str, Any]:
    limits_raw = row["limits_json"] if "limits_json" in row.keys() else "{}"
    try:
        limits = json.loads(limits_raw or "{}")
    except (TypeError, ValueError):
        limits = {}
    if not isinstance(limits, dict):
        limits = {}
    limits.setdefault("max_api_keys", 10)
    limits.setdefault("api_keys", limits.get("max_api_keys", 10))
    limits.setdefault("max_seats", 5)
    limits.setdefault("seats", limits.get("max_seats", 5))
    limits.setdefault("max_operations_per_month", 100)
    limits.setdefault("operations_per_month", limits.get("max_operations_per_month", 100))
    return {
        "id": row["id"],
        "name": row["name"],
        "description": row["description"],
        "price_amount": float(row["price_amount"]),
        "currency": str(row["currency"]).upper(),
        "billing_period": row["billing_period"],
        "introductory": bool(row["introductory"]),
        "limits": limits,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def list_plans(db: Any) -> List[Dict[str, Any]]:
    conn = db.connect()
    rows = conn.execute(
        "SELECT id, name, description, price_amount, currency, billing_period, "
        "introductory, limits_json, created_at, updated_at FROM plans "
        "ORDER BY id"
    ).fetchall()
    return [_row_to_plan(row) for row in rows]


def get_plan(db: Any, plan_id: str = DEFAULT_PLAN_ID) -> Dict[str, Any]:
    conn = db.connect()
    row = conn.execute(
        "SELECT id, name, description, price_amount, currency, billing_period, "
        "introductory, limits_json, created_at, updated_at FROM plans WHERE id = ?",
        (plan_id,),
    ).fetchone()
    if row is None:
        raise ValidationError("plan not found: %s" % plan_id)
    return _row_to_plan(row)


def _validate_currency(value: str) -> str:
    value = (value or "").strip().upper()
    if len(value) != 3 or not value.isalpha():
        raise ValidationError("currency must be a three-letter code")
    return value


def _validate_price(value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValidationError("price must be a positive number")
    if number <= 0:
        raise ValidationError("price must be a positive number")
    return number


def _validate_period(value: str) -> str:
    value = (value or "").strip().lower()
    if value not in VALID_BILLING_PERIODS:
        raise ValidationError(
            "billing period must be one of: " + ", ".join(VALID_BILLING_PERIODS)
        )
    return value


def _validate_max_api_keys(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValidationError("max api keys must be a positive integer")
    return value


def _validate_max_seats(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValidationError("max seats must be a positive integer")
    return value


def _validate_max_operations_per_month(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValidationError("max operations per month must be a positive integer")
    return value


def update_plan(
    db: Any,
    plan_id: str = DEFAULT_PLAN_ID,
    *,
    name: Any = None,
    description: Any = None,
    price_amount: Any = None,
    currency: Any = None,
    billing_period: Any = None,
    introductory: Any = None,
    max_api_keys: Any = None,
    max_seats: Any = None,
    max_operations_per_month: Any = None,
    max_operations: Any = None,
) -> Dict[str, Any]:
    conn = db.connect()
    row = conn.execute(
        "SELECT id, limits_json FROM plans WHERE id = ?", (plan_id,)
    ).fetchone()
    if row is None:
        raise ValidationError("plan not found: %s" % plan_id)

    assignments = []
    params: List[Any] = []
    if name is not None:
        clean = str(name).strip()
        if not clean:
            raise ValidationError("name is required")
        assignments.append("name = ?")
        params.append(clean)
    if description is not None:
        clean = str(description).strip()
        if not clean:
            raise ValidationError("description is required")
        assignments.append("description = ?")
        params.append(clean)
    if price_amount is not None:
        value = _validate_price(price_amount)
        assignments.append("price_amount = ?")
        params.append(value)
    if currency is not None:
        value = _validate_currency(currency)
        assignments.append("currency = ?")
        params.append(value)
    if billing_period is not None:
        value = _validate_period(billing_period)
        assignments.append("billing_period = ?")
        params.append(value)
    if introductory is not None:
        assignments.append("introductory = ?")
        params.append(1 if bool(introductory) else 0)
    limit_changes = False
    try:
        limits = json.loads(row["limits_json"] or "{}")
    except (TypeError, ValueError):
        limits = {}
    if not isinstance(limits, dict):
        limits = {}
    if max_api_keys is not None:
        value = _validate_max_api_keys(max_api_keys)
        limits["max_api_keys"] = value
        limits["api_keys"] = value
        limit_changes = True
    if max_seats is not None:
        value = _validate_max_seats(max_seats)
        limits["max_seats"] = value
        limits["seats"] = value
        limit_changes = True
    resolved_operations = max_operations_per_month
    if resolved_operations is None and max_operations is not None:
        resolved_operations = max_operations
    if resolved_operations is not None:
        value = _validate_max_operations_per_month(resolved_operations)
        limits["max_operations_per_month"] = value
        limits["operations_per_month"] = value
        limit_changes = True
    if limit_changes:
        assignments.append("limits_json = ?")
        params.append(json.dumps(limits, sort_keys=True))

    if not assignments:
        raise ValidationError("no changes provided")

    assignments.append("updated_at = ?")
    params.append(datetime.now(timezone.utc).isoformat())
    params.append(plan_id)
    with db.transaction() as conn:
        conn.execute(
            "UPDATE plans SET " + ", ".join(assignments) + " WHERE id = ?",
            params,
        )
    return get_plan(db, plan_id)
