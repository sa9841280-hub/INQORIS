"""Lead capture for the public INQORIS landing page."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from .base import PlatformBase
from .errors import PlatformError, ValidationError
from .security import validate_email

CONSENT_VERSION = "v1"
LEAD_RATE_LIMIT = 5
LEAD_RATE_WINDOW_SECONDS = 3600


class LeadMixin(PlatformBase):
    """Store public landing-page interest and let operators read it."""

    def _lead_now(self) -> datetime:
        return datetime.fromtimestamp(self.clock(), timezone.utc)

    def submit_lead(self, email: Any, consent_version: Optional[str] = None) -> Dict[str, Any]:
        clean_email = validate_email(email)
        version = (consent_version or CONSENT_VERSION).strip()
        if not version:
            version = CONSENT_VERSION
        now = self._lead_now()
        cutoff = (now - timedelta(seconds=LEAD_RATE_WINDOW_SECONDS)).isoformat()
        with self.db.transaction() as conn:
            recent = conn.execute(
                "SELECT COUNT(*) FROM lead_submissions WHERE email = ? AND created_at > ?",
                (clean_email, cutoff),
            ).fetchone()[0]
            if int(recent) >= LEAD_RATE_LIMIT:
                raise PlatformError(
                    "too many sign-up attempts for this email; try again later",
                    code="rate_limited",
                    status=429,
                )
            submission_id = self.new_id()
            conn.execute(
                "INSERT INTO lead_submissions(id, email, created_at) VALUES (?, ?, ?)",
                (submission_id, clean_email, now.isoformat()),
            )
            existing = conn.execute(
                "SELECT id, created_at, consent_version FROM leads WHERE email = ?",
                (clean_email,),
            ).fetchone()
            if existing is not None:
                return {
                    "email": clean_email,
                    "status": "already_on_list",
                    "created_at": existing["created_at"],
                    "consent_version": existing["consent_version"],
                }
            lead_id = self.new_id()
            conn.execute(
                "INSERT INTO leads(id, email, consent_version, created_at) VALUES (?, ?, ?, ?)",
                (lead_id, clean_email, version, now.isoformat()),
            )
            return {
                "email": clean_email,
                "status": "subscribed",
                "created_at": now.isoformat(),
                "consent_version": version,
            }

    def list_leads(self) -> List[Dict[str, Any]]:
        with self.db.transaction() as conn:
            rows = conn.execute(
                "SELECT email, created_at, consent_version FROM leads ORDER BY created_at"
            ).fetchall()
        return [
            {
                "email": row["email"],
                "created_at": row["created_at"],
                "consent_version": row["consent_version"],
            }
            for row in rows
        ]
