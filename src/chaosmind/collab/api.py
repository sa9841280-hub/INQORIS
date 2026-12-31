"""Stdlib HTTP API for the collaborative INQORIS platform."""

from __future__ import annotations

import base64
import inspect
import json
import os
import re
import sqlite3
import urllib.parse
from typing import Any, Callable, Dict, List, Optional, Tuple

from .security import public_user, redact_text
from . import settings_handlers as _sh
from .public_api import (
    API_VERSION,
    VERSION_HEADER,
    openapi_document,
    resolve_version_path,
    unsupported_version_error,
    version_document,
    UNIMPLEMENTED_OPERATIONS,
)
from .errors import (
    NotFoundError,
    PlatformError,
    TooLargeError,
    UnauthorizedError,
    ValidationError,
)
from .failure_codes import resolve_code
from .workflow_execution import (
    reconcile_execution,
    recover_executions,
    retry_execution,
    get_retry_count,
    get_retry_records,
    ReconciliationError,
    RetryLimitExceeded,
)
from .execution_lifecycle import (
    create_execution,
    get_execution,
    list_execution_children,
    list_executions,
    run_execution,
    retry_run,
    _require_project_contributor,
    _resolve_project_id,
)
from .operation_workflows import list_execution_steps
from chaosmind.unified.registry import list_domains
from chaosmind.core.workflow import WorkflowError, run_domain_workflow
from chaosmind.models.registry import list_adapters

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "geolocation=(), microphone=(), camera=()",
    "Content-Security-Policy": (
        "default-src 'self'; frame-ancestors 'none'; base-uri 'self'; "
        "form-action 'self'"
    ),
    "Cache-Control": "no-store",
}


DEFAULT_JSON_MAX_DEPTH = 32
DEFAULT_JSON_MAX_ITEMS = 10000
DEFAULT_MAX_REQUEST_BYTES = 2 * 1024 * 1024
AUTH_ROUTE_MAX_REQUEST_BYTES = 64 * 1024


def _env_int(name, default):
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        return int(str(raw).strip())
    except (TypeError, ValueError):
        return default


def _json_max_depth():
    return _env_int("CHAOSMIND_JSON_MAX_DEPTH", DEFAULT_JSON_MAX_DEPTH)


def _json_max_items():
    return _env_int("CHAOSMIND_JSON_MAX_ITEMS", DEFAULT_JSON_MAX_ITEMS)


def _max_request_bytes():
    value = _env_int("CHAOSMIND_MAX_REQUEST_BYTES", DEFAULT_MAX_REQUEST_BYTES)
    if value < 1:
        return DEFAULT_MAX_REQUEST_BYTES
    return value


JSON_MAX_DEPTH = _json_max_depth()
JSON_MAX_ITEMS = _json_max_items()
MAX_REQUEST_BYTES = _max_request_bytes()


def _is_auth_route(path):
    return "/auth/" in (path or "")


def _request_body_cap(path):
    if _is_auth_route(path):
        return AUTH_ROUTE_MAX_REQUEST_BYTES
    return _max_request_bytes()


def _validate_json_body(value):
    """Iteratively bound JSON depth and total item count."""
    stack = [(value, 0)]
    total = 0
    while stack:
        obj, depth = stack.pop()
        if depth > _json_max_depth():
            raise ValueError("json_too_deep")
        if isinstance(obj, dict):
            if len(obj) > _json_max_items():
                raise ValueError("json_too_many_elements")
            total += len(obj)
            if total > _json_max_items():
                raise ValueError("json_too_many_elements")
            for v in obj.values():
                stack.append((v, depth + 1))
        elif isinstance(obj, list):
            if len(obj) > _json_max_items():
                raise ValueError("json_too_many_elements")
            total += len(obj)
            if total > _json_max_items():
                raise ValueError("json_too_many_elements")
            for v in obj:
                stack.append((v, depth + 1))
        else:
            total += 1
            if total > _json_max_items():
                raise ValueError("json_too_many_elements")


class RawResponse:
    def __init__(self, body: bytes, content_type: str,
                 headers: Optional[Dict[str, str]] = None,
                 status: int = 200):
        self.body = body
        self.content_type = content_type
        self.headers = headers or {}
        self.status = status


def _safe_filename_header(filename: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", filename)[:200] or "download"


def _execution_error_text(error_json) -> Optional[str]:
    if not error_json:
        return None
    data = error_json
    if isinstance(error_json, str):
        try:
            data = json.loads(error_json)
        except (TypeError, ValueError):
            data = error_json
    if isinstance(data, dict):
        message = data.get("message") or data.get("reason")
        error_type = data.get("type")
        if message and error_type:
            text = "%s: %s" % (error_type, message)
        elif message:
            text = str(message)
        elif error_type:
            text = str(error_type)
        else:
            text = json.dumps(data, sort_keys=True, default=str)
    elif isinstance(data, str):
        text = data
    else:
        text = json.dumps(data, sort_keys=True, default=str)
    text = " ".join(str(text).split())
    if not text:
        return None
    if len(text) > 300:
        text = text[:297] + "..."
    return text


# handler_name -> (service_method, status_code)
HANDLER_MAP: Dict[str, Tuple[Optional[str], int]] = {
    "register": ("register", 201),
    "login": ("login", 200),
    "logout": ("logout", 200),
    "logout_all": ("logout_all", 200),
    "update_me": ("update_profile", 200),
    "change_password": ("change_password", 200),
    "reset_password": ("reset_password", 200),
    "sessions": ("list_sessions", 200),
    "revoke_session": ("revoke_session", 200),
    "list_api_keys": ("list_api_keys_for_actor", 200),
    "create_api_key": ("create_api_key_for_actor", 201),
    "revoke_api_key": ("revoke_api_key_for_actor", 200),
    "user_profile": ("get_user_profile", 200),
    "create_org": ("create_organization", 201),
    "list_orgs": ("list_organizations", 200),
    "get_org": ("get_organization", 200),
    "update_org": ("update_organization", 200),
    "org_members": ("get_organization", 200),
    "invite_org": ("invite_org_member", 201),
    "list_org_invites": ("list_org_invitations", 200),
    "change_org_role": ("change_org_member_role", 200),
    "remove_org_member": ("remove_org_member", 200),
    "transfer_org": ("transfer_org_ownership", 200),
    "create_team": ("create_team", 201),
    "list_teams": ("list_teams", 200),
    "get_team": ("get_team", 200),
    "update_team": ("update_team", 200),
    "team_members": ("get_team", 200),
    "invite_team": ("invite_team_member", 201),
    "list_team_invites": ("list_team_invitations", 200),
    "change_team_role": ("change_team_member_role", 200),
    "remove_team_member": ("remove_team_member", 200),
    "transfer_team": ("transfer_team_ownership", 200),
    "my_invites": ("list_my_invitations", 200),
    "accept_invite": ("accept_invitation", 200),
    "reject_invite": ("reject_invitation", 200),
    "cancel_invite": ("revoke_invitation", 200),
    "create_project": ("create_project", 201),
    "list_projects": ("list_projects", 200),
    "discover_projects": ("discover_projects", 200),
    "get_project": ("get_project", 200),
    "update_project": ("update_project", 200),
    "delete_project": ("archive_project", 200),
    "project_members": ("get_project_members", 200),
    "add_project_member": ("invite_project_member", 201),
    "change_project_member": ("change_project_member_role", 200),
    "remove_project_member": ("remove_project_member", 200),
    "transfer_project": ("transfer_project_ownership", 200),
    "invite_project": ("invite_project_member", 201),
    "list_project_invites": ("list_project_invitations", 200),
    "fork_project": ("fork_project", 201),
    "project_lineage": ("get_project_lineage", 200),
    "project_activity": ("get_project_activity", 200),
    "project_profile": ("get_project_profile", 200),
    "project_public_activity": ("get_project_public_activity", 200),
    "related_projects": ("get_related_projects", 200),
    "list_tasks": ("list_tasks", 200),
    "create_task": ("create_task", 201),
    "update_task": ("update_task", 200),
    "delete_task": ("delete_task", 200),
    "add_task_comment": ("add_comment", 201),
    "list_task_comments": ("list_comments", 200),
    "list_investigations": ("list_investigations", 200),
    "share_investigation": ("share_investigation", 200),
    "get_public_investigation": ("get_public_investigation", 200),
    "create_investigation": ("run_investigation", 201),
    "get_investigation": ("get_investigation", 200),
    "update_investigation": ("share_investigation", 200),
    "delete_investigation": ("archive_project", 200),
    "add_evidence": ("add_evidence", 201),
    "list_evidence": ("list_evidence", 200),
    "add_finding": ("add_finding", 201),
    "list_findings": ("list_findings", 200),
    "add_review": ("request_review", 201),
    "list_reviews": ("list_reviews", 200),
    "add_review": ("request_review", 201),
    "decide_review": ("decide_review", 200),
    "decide_contribution": ("decide_contribution", 200),
    "revise_contribution": ("revise_contribution", 200),
    "submit_contribution": ("create_contribution", 201),
    "list_contributions": ("list_contributions", 200),
    "publish_knowledge": ("publish_knowledge", 201),
    "list_knowledge": ("list_knowledge", 200),
    "search_knowledge_evolution": ("search_knowledge_evolution", 200),
    "retrieve_relevant_knowledge": ("retrieve_relevant_knowledge", 200),
    "detect_knowledge_patterns": ("detect_knowledge_patterns", 200),
    "link_knowledge_to_investigation": ("link_knowledge_to_investigation", 201),
    "list_investigation_knowledge": ("list_investigation_knowledge", 200),
    "enrich_autonomous_plan_with_knowledge": ("enrich_autonomous_plan_with_knowledge", 200),
    "add_knowledge_relationship": ("add_knowledge_relationship", 201),
    "list_knowledge_relationships": ("list_knowledge_relationships", 200),
    "remove_knowledge_relationship": ("remove_knowledge_relationship", 200),
    "propose_knowledge_evolution": ("propose_knowledge_evolution", 200),
    "submit_knowledge_for_review": ("submit_knowledge_for_review", 200),
    "mark_knowledge_evidence_supported": ("mark_knowledge_evidence_supported", 200),
    "validate_knowledge_independently": ("validate_knowledge_independently", 200),
    "mark_knowledge_contradicted": ("mark_knowledge_contradicted", 200),
    "mark_knowledge_outdated": ("mark_knowledge_outdated", 200),
    "withdraw_knowledge": ("withdraw_knowledge", 200),
    "list_knowledge_versions": ("list_knowledge_versions", 200),
    "create_artifact": ("create_artifact", 201),
    "list_artifacts": ("list_artifacts", 200),
    "list_artifact_versions": ("list_artifact_versions", 200),
    "compare_artifact_versions": ("compare_artifact_versions", 200),
    # Phase 6 autonomous investigations
    "create_autonomous": ("create_autonomous_investigation", 201),
    "list_autonomous": ("list_autonomous_investigations", 200),
    "get_autonomous": ("get_autonomous_investigation", 200),
    "formalize_autonomous": ("formalize_problem", 200),
    "generate_autonomous_hypotheses": ("generate_hypotheses", 200),
    "analyze_autonomous_gaps": ("analyze_evidence_gaps", 200),
    "plan_autonomous": ("plan_investigation", 200),
    "start_autonomous": ("start_investigation", 200),
    "pause_autonomous": ("pause_investigation", 200),
    "resume_autonomous": ("resume_investigation", 200),
    "cancel_autonomous": ("cancel_investigation", 200),
    "execute_autonomous_step": ("execute_step", 200),
    "request_autonomous_approval": ("request_approval", 201),
    "list_autonomous_approvals": ("list_approvals", 200),
    "approve_autonomous": ("approve_action", 200),
    "reject_autonomous": ("reject_action", 200),
    "autonomous_report": ("build_report", 200),
    "autonomous_model_assist": ("model_assist", 200),
    "get_artifact": ("get_artifact", 200),
    "update_artifact": ("update_artifact", 200),
    "delete_artifact": ("delete_artifact", 200),
    "download_file": ("download_file", 200),
    "get_knowledge": ("get_knowledge", 200),
    "update_knowledge": ("update_knowledge", 200),
    # Phase 5
    "create_programme": ("create_research_programme", 201),
    "list_programmes": ("list_research_programmes", 200),
    "get_programme": ("get_research_programme", 200),
    "update_programme": ("update_research_programme", 200),
    "org_research": ("get_org_research_workspace", 200),
    "org_dashboard": ("get_org_dashboard", 200),
    "org_knowledge": ("list_organization_knowledge", 200),
    "create_project_relationship": ("create_project_relationship", 201),
    "list_project_relationships": ("list_project_relationships", 200),
    "assign_project_programme": ("assign_project_programme", 200),
    "create_milestone_project": ("create_milestone", 201),
    "list_project_milestones": ("list_milestones", 200),
    "create_milestone_org": ("create_milestone", 201),
    "list_org_milestones": ("list_milestones", 200),
    "update_milestone": ("update_milestone", 200),
    "add_task_dependency": ("add_task_dependency", 201),
    "remove_task_dependency": ("remove_task_dependency", 200),
    "list_task_dependencies": ("list_task_dependencies", 200),
    "link_investigations": ("link_investigations", 201),
    "list_investigation_links": ("list_investigation_links", 200),
    "recommend_investigations": ("recommend_related_investigations", 200),
    "consolidate_investigations": ("consolidate_investigations", 200),
    "get_review": ("get_review", 200),
    "decide_review": ("decide_review", 200),
    "get_contribution": ("get_contribution", 200),
    "revise_contribution": ("revise_contribution", 200),
    "withdraw_contribution": ("withdraw_contribution", 200),
    "decide_contribution": ("decide_contribution", 200),
    "get_discussion": ("get_discussion", 200),
    "edit_comment": ("edit_comment", 200),
    "delete_comment": ("delete_comment", 200),
    "restore_artifact_version": ("restore_artifact_version", 200),
    "create_discussion": ("create_discussion", 201),
    "list_discussions": ("list_discussions", 200),
    "get_discussion": ("get_discussion", 200),
    "add_comment": ("add_comment", 201),
    "list_comments": ("list_comments", 200),
    "edit_comment": ("edit_comment", 200),
    "delete_comment": ("delete_comment", 200),
    "list_notifications": ("list_notifications", 200),
    "compare_artifact_versions": ("compare_artifact_versions", 200),
    "create_discussion": ("create_discussion", 201),
    "list_discussions": ("list_discussions", 200),
    "request_review": ("request_review", 201),
    "restore_project": ("restore_project", 200),
    "archive_project": ("archive_project", 200),
    "get_artifact": ("get_artifact", 200),
    "list_artifact_versions": ("list_artifact_versions", 200),
    "create_artifact": ("create_artifact", 201),
    "update_artifact": ("update_artifact", 200),
    "delete_artifact": ("delete_artifact", 200),
    "get_contribution": ("get_contribution", 200),
    "list_reviews": ("list_reviews", 200),
    "add_review": ("request_review", 201),
    "decide_review": ("decide_review", 200),
    "decide_contribution": ("decide_contribution", 200),
    "revise_contribution": ("revise_contribution", 200),
    "mark_notification_read": ("mark_notification_read", 200),
    "mark_all_notifications_read": ("mark_all_notifications_read", 200),
    "create_template": ("create_investigation_template", 201),
    "list_templates": ("list_investigation_templates", 200),
    "get_template": ("get_investigation_template", 200),
    "update_template": ("update_investigation_template", 200),
    "publish_template": ("publish_investigation_template", 200),
    "archive_template": ("archive_investigation_template", 200),
    "list_template_versions": ("list_template_versions", 200),
    "instantiate_template": ("instantiate_investigation_template", 201),
    "reference_knowledge": ("reference_knowledge", 201),
    "list_knowledge_references": ("list_knowledge_references", 200),
    "remove_knowledge_reference": ("remove_knowledge_reference", 200),
    "get_knowledge_provenance": ("get_knowledge_provenance", 200),
    "create_entity_relationship": ("create_entity_relationship", 201),
    "list_entity_relationships": ("list_entity_relationships", 200),
    "remove_entity_relationship": ("remove_entity_relationship", 200),
    "get_relationship_graph": ("get_relationship_graph", 200),
    "discover_knowledge": ("discover_knowledge", 200),
    "submit_knowledge_review": ("submit_knowledge_review", 201),
    "list_knowledge_reviews": ("list_knowledge_reviews", 200),
    "get_knowledge_review": ("get_knowledge_review", 200),
    "respond_to_knowledge_review": ("add_review_response", 200),
    "add_review_evidence": ("add_review_evidence", 201),
    "escalate_knowledge_review": ("escalate_review", 200),
    "resolve_knowledge_review": ("resolve_review", 200),
    "record_governance_decision": ("record_governance_decision", 201),
    "list_governance_decisions": ("list_governance_decisions", 200),
    "list_review_events": ("list_review_events", 200),
    "analyze_knowledge_network": ("analyze_knowledge_network", 200),
    "get_knowledge_trust_indicators": ("get_knowledge_trust_indicators", 200),
    "detect_knowledge_gaps": ("detect_knowledge_gaps", 200),
    "get_cross_project_insights": ("get_cross_project_insights", 200),
    "get_federation_identity": ("get_federation_identity", 200),
    "initialize_federation_identity": ("initialize_federation_identity", 200),
    "list_federation_peers": ("list_federation_peers", 200),
    "get_federation_peer": ("get_federation_peer", 200),
    "register_federation_peer": ("register_federation_peer", 201),
    "approve_federation_peer": ("approve_federation_peer", 200),
    "revoke_federation_peer": ("revoke_federation_peer", 200),
    "create_federation_challenge": ("create_federation_challenge", 201),
    "respond_federation_challenge": ("respond_federation_challenge", 200),
    "verify_federation_challenge": ("verify_federation_challenge", 200),
    "rotate_federation_key": ("rotate_federation_key", 200),
    "recover_federation_key": ("recover_federation_key", 200),
    "list_federation_key_history": ("list_federation_key_history", 200),
    "list_federation_trust_events": ("list_federation_trust_events", 200),
    "export_federation_knowledge": ("export_federation_knowledge", 201),
    "submit_federation_import": ("submit_federation_import", 201),
    "list_federation_imports": ("list_federation_imports", 200),
    "get_federation_import": ("get_federation_import", 200),
    "approve_federation_import": ("approve_federation_import", 200),
    "reject_federation_import": ("reject_federation_import", 200),
    "list_federation_administrators": ("list_federation_administrators", 200),
    "grant_federation_admin": ("grant_federation_admin", 200),
    "revoke_federation_admin": ("revoke_federation_admin", 200),
    "list_federation_import_audit_events": ("list_federation_import_audit_events", 200),
    "submit_job": ("submit_job", 201),
    "get_job": ("get_job", 200),
    "list_jobs": ("list_jobs", 200),
    "cancel_job": ("cancel_job", 200),
    # Phase 15 multi-agent orchestration
    "agent_adapters": ("list_agent_adapters", 200),
    "register_agent": ("register_agent", 201),
    "list_agents": ("list_agents", 200),
    "get_agent": ("get_agent", 200),
    "deactivate_agent": ("deactivate_agent", 200),
    "activate_agent": ("activate_agent", 200),
    "match_agents": ("match_agents", 200),
    "create_orchestration": ("create_orchestration", 201),
    "list_orchestrations": ("list_orchestrations", 200),
    "get_orchestration": ("get_orchestration", 200),
    "list_orchestration_tasks": ("list_orchestration_tasks", 200),
    "orchestration_events": ("orchestration_events", 200),
    "run_orchestration": ("run_orchestration", 200),
    "step_orchestration": ("step_orchestration", 200),
    "cancel_orchestration": ("cancel_orchestration", 200),
    "resume_orchestration": ("resume_orchestration", 200),
    "post_agent_message": ("post_agent_message", 201),
    "list_agent_messages": ("list_agent_messages", 200),
    "list_run_findings": ("list_run_findings", 200),
    "list_run_challenges": ("list_run_challenges", 200),
    "resolve_challenge": ("resolve_challenge", 200),
    "synthesize_orchestration": ("synthesize_orchestration", 200),
    "get_orchestration_result": ("get_orchestration_result", 200),
    "orchestration_report": ("orchestration_report", 200),
}


class PlatformAPI:
    def __init__(self, service: Any, rate_limiter: Any = None):
        self.service = service
        self.rate_limiter = rate_limiter
        self.housekeeping_state = {
            "enabled": False, "last_run_at": None,
            "last_deleted_total": 0, "last_error": None}
        self._routes: List[Tuple[str, re.Pattern, str, Callable]] = []
        self._register_routes()
        self.max_body_bytes = max(12_000_000, service.max_upload_bytes * 2 + 1_048_576)

    def _route(self, method: str, pattern: str, auth_mode: str,
               handler: Callable) -> None:
        self._routes.append((method.upper(), re.compile("^" + pattern + "$"),
                             auth_mode, handler))

    def _h_peer_discovery(self, ctx):
        params = ctx.get("params") or {}
        peer_id = params.get("peer")
        query = (ctx.get("query") or {}).get("query")
        cursor = (ctx.get("query") or {}).get("cursor")
        limit = (ctx.get("query") or {}).get("limit")
        result = self.service.fetch_peer_discovery(
            ctx["actor_id"], peer_id,
            query=query, cursor=cursor, limit=limit,
        )
        return 200, result

    def _h_peer_export(self, ctx):
        params = ctx.get("params") or {}
        peer_id = params.get("peer")
        result = self.service.fetch_peer_export(ctx["actor_id"], peer_id)
        return 200, result

    def _h_list_quarantine_pending(self, ctx):
        result = self.service.list_quarantine_pending(ctx["actor_id"])
        return 200, result

    def _register_routes(self) -> None:
        r = self._route
        r("GET", r"/api/health", "none", self._h_health)
        r("GET", r"/api/ready", "none", self._h_ready)
        r("GET", r"/api/metrics", "required", self._h_metrics)
        r("GET", r"/api/search", "required", self._h_workspace_search)
        r("GET", r"/api/paths/allowed-roots", "required", self._h_paths_allowed_roots)
        r("POST", r"/api/paths/validate", "required", self._h_paths_validate)
        r("GET", r"/api/domains", "none", self._h_domains)
        r("GET", r"/api/plans", "none", self._h_list_plans)
        r("GET", r"/api/setup", "none", self._h_setup)
        r("GET", r"/api/setup/status", "none", self._h_setup)
        r("GET", r"/api/usage", "required", self._h_usage)
        r("GET", r"/api/onboarding", "required", self._h_onboarding)
        r("POST", r"/api/leads", "none", self._h_submit_lead)
        r("GET", r"/api/models", "none", self._h_models)
        r("POST", r"/api/auth/register", "none", self._h_register)
        r("POST", r"/api/auth/login", "none", self._h_login)
        r("POST", r"/api/auth/logout", "required", self._h_logout)
        r("POST", r"/api/auth/logout-all", "required", self._h_logout_all)
        r("GET", r"/api/auth/me", "required", self._h_me)
        r("PATCH", r"/api/auth/me", "required", self._h_update_me)
        r("POST", r"/api/auth/change-password", "required", self._h_change_password)
        r("POST", r"/api/auth/reset-password", "none", self._h_reset_password)
        r("POST", r"/api/auth/email/verification/request", "required", self._h_request_email_verification)
        r("POST", r"/api/auth/email/verification/confirm", "none", self._h_confirm_email_verification)
        r("POST", r"/api/auth/mfa/enroll", "required", self._h_mfa_enroll)
        r("POST", r"/api/auth/mfa/enroll/confirm", "required", self._h_mfa_enroll_confirm)
        r("POST", r"/api/auth/mfa/verify", "none", self._h_mfa_verify)
        r("POST", r"/api/auth/mfa/disable", "required", self._h_mfa_disable)
        r("GET", r"/api/auth/sessions", "required", self._h_sessions)
        r("DELETE", r"/api/auth/sessions/(?P<session_id>[^/]+)", "required", self._h_revoke_session)
        r("GET", r"/api/auth/api-keys", "required", self._h_list_api_keys)
        r("POST", r"/api/auth/api-keys", "required", self._h_create_api_key)
        r("DELETE", r"/api/auth/api-keys/(?P<prefix>[^/]+)", "required", self._h_revoke_api_key)
        r("GET", r"/api/users/(?P<username>[^/]+)", "optional", self._h_user_profile)
        r("POST", r"/api/organizations", "required", self._h_create_org)
        r("GET", r"/api/organizations", "required", self._h_list_orgs)
        r("GET", r"/api/organizations/(?P<org>[^/]+)", "required", self._h_get_org)
        r("PATCH", r"/api/organizations/(?P<org>[^/]+)", "required", self._h_update_org)
        r("GET", r"/api/organizations/(?P<org>[^/]+)/members", "required", self._h_org_members)
        r("POST", r"/api/organizations/(?P<org>[^/]+)/invitations", "required", self._h_invite_org)
        r("GET", r"/api/organizations/(?P<org>[^/]+)/invitations", "required", self._h_list_org_invites)
        r("PATCH", r"/api/organizations/(?P<org>[^/]+)/members/(?P<user_id>[^/]+)", "required", self._h_change_org_role)
        r("DELETE", r"/api/organizations/(?P<org>[^/]+)/members/(?P<user_id>[^/]+)", "required", self._h_remove_org_member)
        r("POST", r"/api/organizations/(?P<org>[^/]+)/transfer-ownership", "required", self._h_transfer_org)
        r("POST", r"/api/organizations/(?P<org>[^/]+)/teams", "required", self._h_create_team)
        r("GET", r"/api/organizations/(?P<org>[^/]+)/teams", "required", self._h_list_teams)
        r("POST", r"/api/organizations/(?P<organization_id>[^/]+)/workspaces", "required", self._h_create_workspace)
        r("GET", r"/api/organizations/(?P<organization_id>[^/]+)/workspaces", "required", self._h_list_workspaces)
        r("GET", r"/api/workspaces/(?P<workspace_id>[^/]+)", "required", self._h_get_workspace)
        r("PATCH", r"/api/workspaces/(?P<workspace_id>[^/]+)", "required", self._h_update_workspace)
        r("POST", r"/api/workspaces/(?P<workspace_id>[^/]+)/archive", "required", self._h_archive_workspace)
        r("GET", r"/api/workspaces/(?P<workspace_id>[^/]+)/projects", "required", self._h_list_workspace_projects)
        r("POST", r"/api/workspaces/(?P<workspace_id>[^/]+)/projects", "required", self._h_add_workspace_project)
        r("DELETE", r"/api/workspaces/(?P<workspace_id>[^/]+)/projects/(?P<project_id>[^/]+)", "required", self._h_remove_workspace_project)
        r("GET", r"/api/workspaces/(?P<workspace_id>[^/]+)/overview", "required", self._h_workspace_overview)
        r("POST", r"/api/projects/(?P<project_id>[^/]+)/investigation-records", "required", self._h_create_investigation_record)
        r("GET", r"/api/projects/(?P<project_id>[^/]+)/investigation-records", "required", self._h_list_investigation_records)
        r("GET", r"/api/investigation-records/(?P<record_id>[^/]+)", "required", self._h_get_investigation_record)
        r("PATCH", r"/api/investigation-records/(?P<record_id>[^/]+)", "required", self._h_update_investigation_record)
        r("POST", r"/api/investigation-records/(?P<record_id>[^/]+)/archive", "required", self._h_archive_investigation_record)
        r("GET", r"/api/investigation-records/(?P<record_id>[^/]+)/members", "required", self._h_list_investigation_members)
        r("POST", r"/api/investigation-records/(?P<record_id>[^/]+)/members", "required", self._h_add_investigation_member)
        r("DELETE", r"/api/investigation-records/(?P<record_id>[^/]+)/members/(?P<user_id>[^/]+)", "required", self._h_remove_investigation_member)
        r("GET", r"/api/investigation-records/(?P<record_id>[^/]+)/decisions", "required", self._h_list_investigation_decisions)
        r("POST", r"/api/investigation-records/(?P<record_id>[^/]+)/decisions", "required", self._h_record_investigation_decision)
        r("GET", r"/api/investigation-records/(?P<record_id>[^/]+)/decisions/(?P<decision_id>[^/]+)", "required", self._h_get_investigation_decision)
        r("GET", r"/api/investigation-records/(?P<record_id>[^/]+)/refs", "required", self._h_list_investigation_refs)
        r("POST", r"/api/investigation-records/(?P<record_id>[^/]+)/refs", "required", self._h_add_investigation_ref)
        r("DELETE", r"/api/investigation-records/(?P<record_id>[^/]+)/refs/(?P<ref_id>[^/]+)", "required", self._h_remove_investigation_ref)
        r("POST", r"/api/investigation-records/(?P<record_id>[^/]+)/promote", "required", self._h_promote_investigation_finding)
        r("GET", r"/api/investigation-records/(?P<record_id>[^/]+)/knowledge", "required", self._h_list_promoted_investigation_knowledge)
        r("POST", r"/api/projects/(?P<project_id>[^/]+)/investigation-records/(?P<investigation_id>[^/]+)/transition", "required", self._h_transition_investigation_record)
        r("GET", r"/api/investigation-records/(?P<investigation_id>[^/]+)/lifecycle-events", "required", self._h_list_investigation_lifecycle_events)
        r("POST", r"/api/experiments/(?P<experiment_id>[^/]+)/runs", "required", self._h_start_experiment_run)
        r("GET", r"/api/experiments/(?P<experiment_id>[^/]+)/runs", "required", self._h_list_experiment_runs)
        r("GET", r"/api/experiment-runs/(?P<run_id>[^/]+)", "required", self._h_get_experiment_run)
        r("POST", r"/api/projects/(?P<project_id>[^/]+)/experiments", "required", self._h_create_experiment)
        r("GET", r"/api/projects/(?P<project_id>[^/]+)/experiments", "required", self._h_list_experiments)
        r("POST", r"/api/projects/(?P<project_id>[^/]+)/experiment-comparisons", "required", self._h_compare_experiment_runs)
        r("GET", r"/api/experiments/(?P<experiment_id>[^/]+)", "required", self._h_get_experiment)
        r("PATCH", r"/api/experiments/(?P<experiment_id>[^/]+)", "required", self._h_update_experiment)
        r("POST", r"/api/experiments/(?P<experiment_id>[^/]+)/transition", "required", self._h_transition_experiment)
        r("POST", r"/api/experiments/(?P<experiment_id>[^/]+)/archive", "required", self._h_archive_experiment)
        r("GET", r"/api/experiments/(?P<experiment_id>[^/]+)/state-events", "required", self._h_list_experiment_state_events)
        r("POST", r"/api/experiments/(?P<experiment_id>[^/]+)/dependencies", "required", self._h_add_experiment_dependency)
        r("DELETE", r"/api/experiments/(?P<experiment_id>[^/]+)/dependencies/(?P<depends_on_id>[^/]+)", "required", self._h_remove_experiment_dependency)
        r("GET", r"/api/experiments/(?P<experiment_id>[^/]+)/dependencies", "required", self._h_list_experiment_dependencies)
        r("GET", r"/api/experiments/(?P<experiment_id>[^/]+)/validations", "required", self._h_list_experiment_validations)
        r("GET", r"/api/experiment-validations/(?P<validation_id>[^/]+)", "required", self._h_get_experiment_validation)
        r("POST", r"/api/experiment-validations/(?P<validation_id>[^/]+)/human-review", "required", self._h_record_human_review)
        r("POST", r"/api/experiment-validations/(?P<validation_id>[^/]+)/independent-verification", "required", self._h_record_independent_verification)
        r("POST", r"/api/experiment-runs/(?P<run_id>[^/]+)/evidence", "required", self._h_link_run_evidence)
        r("GET", r"/api/experiment-runs/(?P<run_id>[^/]+)/evidence", "required", self._h_list_run_evidence)
        r("GET", r"/api/teams/(?P<team_id>[^/]+)", "required", self._h_get_team)
        r("PATCH", r"/api/teams/(?P<team_id>[^/]+)", "required", self._h_update_team)
        r("GET", r"/api/teams/(?P<team_id>[^/]+)/members", "required", self._h_team_members)
        r("POST", r"/api/teams/(?P<team_id>[^/]+)/invitations", "required", self._h_invite_team)
        r("GET", r"/api/teams/(?P<team_id>[^/]+)/invitations", "required", self._h_list_team_invites)
        r("PATCH", r"/api/teams/(?P<team_id>[^/]+)/members/(?P<user_id>[^/]+)", "required", self._h_change_team_role)
        r("DELETE", r"/api/teams/(?P<team_id>[^/]+)/members/(?P<user_id>[^/]+)", "required", self._h_remove_team_member)
        r("POST", r"/api/teams/(?P<team_id>[^/]+)/transfer-ownership", "required", self._h_transfer_team)
        r("GET", r"/api/invitations/me", "required", self._h_my_invites)
        r("POST", r"/api/invitations/accept", "required", self._h_accept_invite)
        r("POST", r"/api/invitations/reject", "required", self._h_reject_invite)
        r("DELETE", r"/api/invitations/(?P<invite_id>[^/]+)", "required", self._h_cancel_invite)
        r("POST", r"/api/projects", "required", self._h_create_project)
        r("GET", r"/api/projects", "required", self._h_list_projects)
        r("GET", r"/api/dashboard", "required", self._h_dashboard)
        r("GET", r"/api/settings", "required", self._h_settings_get)
        r("POST", r"/api/settings/profile", "required", self._h_settings_profile)
        r("POST", r"/api/settings/password", "required", self._h_settings_password)
        r("POST", r"/api/settings/two_factor", "required", self._h_settings_two_factor)
        r("POST", r"/api/settings/api_keys", "required", self._h_settings_api_key_create)
        r("POST", r"/api/settings/api_keys/(?P<prefix>[^/]+)/revoke", "required", self._h_settings_api_key_revoke)
        r("POST", r"/api/settings/members/(?P<member>[^/]+)/remove", "required", self._h_settings_member_remove)
        r("POST", r"/api/settings/data/location", "required", self._h_settings_data_location)
        r("POST", r"/api/settings/appearance", "required", self._h_settings_appearance)
        r("GET", r"/api/settings/export", "required", self._h_settings_export)
        r("POST", r"/api/settings/concurrency", "required", self._h_settings_concurrency)
        r("GET", r"/api/discover/projects", "optional", self._h_discover_projects)
        r("POST", r"/api/templates", "required", self._h_create_template)
        r("GET", r"/api/templates", "optional", self._h_list_templates)
        r("GET", r"/api/templates/(?P<template>[^/]+)", "optional", self._h_get_template)
        r("PATCH", r"/api/templates/(?P<template>[^/]+)", "required", self._h_update_template)
        r("POST", r"/api/templates/(?P<template>[^/]+)/publish", "required", self._h_publish_template)
        r("POST", r"/api/templates/(?P<template>[^/]+)/archive", "required", self._h_archive_template)
        r("GET", r"/api/templates/(?P<template>[^/]+)/versions", "optional", self._h_list_template_versions)
        r("POST", r"/api/templates/(?P<template>[^/]+)/instantiate", "required", self._h_instantiate_template)
        r("POST", r"/api/knowledge/(?P<knowledge>[^/]+)/reuse", "required", self._h_reference_knowledge)
        r("GET", r"/api/knowledge-references", "optional", self._h_list_knowledge_references)
        r("DELETE", r"/api/knowledge-references/(?P<reference>[^/]+)", "required", self._h_remove_knowledge_reference)
        r("GET", r"/api/knowledge/(?P<knowledge>[^/]+)/provenance", "optional", self._h_get_knowledge_provenance)
        r("POST", r"/api/entity-relationships", "required", self._h_create_entity_relationship)
        r("GET", r"/api/entity-relationships", "optional", self._h_list_entity_relationships)
        r("DELETE", r"/api/entity-relationships/(?P<relationship>[^/]+)", "required", self._h_remove_entity_relationship)
        r("GET", r"/api/graph", "optional", self._h_get_relationship_graph)
        r("GET", r"/api/knowledge/discover", "optional", self._h_discover_knowledge)
        r("POST", r"/api/knowledge/(?P<knowledge>[^/]+)/reviews", "required", self._h_submit_knowledge_review)
        r("GET", r"/api/knowledge-reviews", "optional", self._h_list_knowledge_reviews)
        r("GET", r"/api/knowledge-reviews/(?P<review>[^/]+)", "optional", self._h_get_knowledge_review)
        r("POST", r"/api/knowledge-reviews/(?P<review>[^/]+)/respond", "required", self._h_respond_to_knowledge_review)
        r("POST", r"/api/knowledge-reviews/(?P<review>[^/]+)/evidence", "required", self._h_add_review_evidence)
        r("POST", r"/api/knowledge-reviews/(?P<review>[^/]+)/escalate", "required", self._h_escalate_knowledge_review)
        r("POST", r"/api/knowledge-reviews/(?P<review>[^/]+)/resolve", "required", self._h_resolve_knowledge_review)
        r("POST", r"/api/knowledge-governance-decisions", "required", self._h_record_governance_decision)
        r("GET", r"/api/knowledge-governance-decisions", "optional", self._h_list_governance_decisions)
        r("GET", r"/api/knowledge-reviews/(?P<review>[^/]+)/events", "optional", self._h_list_review_events)
        r("GET", r"/api/knowledge-network", "optional", self._h_analyze_knowledge_network)
        r("GET", r"/api/knowledge/(?P<knowledge>[^/]+)/trust", "optional", self._h_get_knowledge_trust_indicators)
        r("GET", r"/api/knowledge-gaps", "optional", self._h_detect_knowledge_gaps)
        r("GET", r"/api/knowledge-insights", "optional", self._h_get_cross_project_insights)
        r("GET", r"/api/federation/identity", "optional", self._h_get_federation_identity)
        r("POST", r"/api/federation/identity/initialize", "required", self._h_initialize_federation_identity)
        r("GET", r"/api/federation/peers", "required", self._h_list_federation_peers)
        r("GET", r"/api/federation/peers/(?P<peer>[^/]+)", "required", self._h_get_federation_peer)
        r("GET", r"/api/federation/peers/(?P<peer>[^/]+)/discovery", "required", self._h_peer_discovery)
        r("GET", r"/api/federation/peers/(?P<peer>[^/]+)/export", "required", self._h_peer_export)
        r("GET", r"/api/federation/transport/quarantine", "required", self._h_list_quarantine_pending)
        r("POST", r"/api/federation/peers", "required", self._h_register_federation_peer)
        r("POST", r"/api/federation/peers/(?P<peer>[^/]+)/approve", "required", self._h_approve_federation_peer)
        r("POST", r"/api/federation/peers/(?P<peer>[^/]+)/revoke", "required", self._h_revoke_federation_peer)
        r("POST", r"/api/federation/challenges", "required", self._h_create_federation_challenge)
        r("POST", r"/api/federation/challenges/respond", "none", self._h_respond_federation_challenge)
        r("POST", r"/api/federation/challenges/(?P<challenge>[^/]+)/verify", "required", self._h_verify_federation_challenge)
        r("POST", r"/api/federation/keys/rotate", "required", self._h_rotate_federation_key)
        r("POST", r"/api/federation/keys/recover", "required", self._h_recover_federation_key)
        r("GET", r"/api/federation/keys/history", "required", self._h_list_federation_key_history)
        r("GET", r"/api/federation/trust-events", "required", self._h_list_federation_trust_events)
        r("POST", r"/api/federation/knowledge/export", "required", self._h_export_federation_knowledge)
        r("POST", r"/api/federation/imports", "required", self._h_submit_federation_import)
        r("GET", r"/api/federation/imports", "required", self._h_list_federation_imports)
        r("GET", r"/api/federation/imports/(?P<import_id>[^/]+)", "required", self._h_get_federation_import)
        r("POST", r"/api/federation/imports/(?P<import_id>[^/]+)/approve", "required", self._h_approve_federation_import)
        r("POST", r"/api/federation/imports/(?P<import_id>[^/]+)/reject", "required", self._h_reject_federation_import)
        r("GET", r"/api/federation/imports/(?P<import_id>[^/]+)/audit", "required", self._h_list_federation_import_audit_events)
        r("GET", r"/api/federation/administrators", "required", self._h_list_federation_administrators)
        r("POST", r"/api/federation/administrators/grant", "required", self._h_grant_federation_admin)
        r("POST", r"/api/federation/administrators/revoke", "required", self._h_revoke_federation_admin)
        r("GET", r"/api/projects/(?P<project>[^/]+)", "optional", self._h_get_project)
        r("PATCH", r"/api/projects/(?P<project>[^/]+)", "required", self._h_update_project)
        r("DELETE", r"/api/projects/(?P<project>[^/]+)", "required", self._h_delete_project)
        r("GET", r"/api/projects/(?P<project>[^/]+)/members", "required", self._h_project_members)
        r("POST", r"/api/projects/(?P<project>[^/]+)/members", "required", self._h_add_project_member)
        r("PATCH", r"/api/projects/(?P<project>[^/]+)/members/(?P<user_id>[^/]+)", "required", self._h_change_project_member)
        r("DELETE", r"/api/projects/(?P<project>[^/]+)/members/(?P<user_id>[^/]+)", "required", self._h_remove_project_member)
        r("POST", r"/api/projects/(?P<project>[^/]+)/transfer-ownership", "required", self._h_transfer_project)
        r("POST", r"/api/projects/(?P<project>[^/]+)/invitations", "required", self._h_invite_project)
        r("GET", r"/api/projects/(?P<project>[^/]+)/invitations", "required", self._h_list_project_invites)
        r("POST", r"/api/projects/(?P<project>[^/]+)/fork", "required", self._h_fork_project)
        r("POST", r"/api/projects/(?P<project>[^/]+)/lineage", "required", self._h_project_lineage)
        r("GET", r"/api/projects/(?P<project>[^/]+)/lineage", "required", self._h_project_lineage)
        r("GET", r"/api/projects/(?P<project>[^/]+)/activity", "required", self._h_project_activity)
        r("POST", r"/api/projects/(?P<project>[^/]+)/archive", "required", self._h_archive_project)
        r("POST", r"/api/projects/(?P<project>[^/]+)/restore", "required", self._h_restore_project)
        r("GET", r"/api/projects/(?P<project>[^/]+)/profile", "optional", self._h_project_profile)
        r("GET", r"/api/projects/(?P<project>[^/]+)/public-activity", "optional", self._h_project_public_activity)
        r("GET", r"/api/projects/(?P<project>[^/]+)/related", "optional", self._h_related_projects)
        r("GET", r"/api/projects/(?P<project>[^/]+)/tasks", "optional", self._h_list_tasks)
        r("POST", r"/api/projects/(?P<project>[^/]+)/tasks", "required", self._h_create_task)
        r("PATCH", r"/api/tasks/(?P<task_id>[^/]+)", "required", self._h_update_task)
        r("DELETE", r"/api/tasks/(?P<task_id>[^/]+)", "required", self._h_delete_task)
        r("POST", r"/api/tasks/(?P<task_id>[^/]+)/comments", "required", self._h_add_task_comment)
        r("GET", r"/api/tasks/(?P<task_id>[^/]+)/comments", "optional", self._h_list_task_comments)
        r("GET", r"/api/investigations", "required", self._h_list_investigations)
        r("POST", r"/api/projects/(?P<project>[^/]+)/reviews", "required", self._h_add_review)
        r("GET", r"/api/projects/(?P<project>[^/]+)/reviews", "required", self._h_list_reviews)
        r("POST", r"/api/projects/(?P<project>[^/]+)/investigations", "required", self._h_create_investigation)
        r("POST", r"/api/projects/(?P<project>[^/]+)/workflows", "required", self._h_run_workflow)
        r("POST", r"/api/workflows/(?P<workflow_id>[^/]+)/shares", "required", self._h_share_problem_workflow)
        r("GET", r"/api/workflows/(?P<workflow_id>[^/]+)/shares", "required", self._h_list_problem_workflow_shares)
        r("DELETE", r"/api/workflows/(?P<workflow_id>[^/]+)/shares/(?P<user_id>[^/]+)", "required", self._h_remove_problem_workflow_share)
        r("POST", r"/api/workflows/(?P<workflow_id>[^/]+)/publish", "required", self._h_publish_problem_workflow)
        r("PATCH", r"/api/workflows/(?P<workflow_id>[^/]+)", "required", self._h_update_problem_workflow)
        r("GET", r"/api/workflows/(?P<workflow_id>[^/]+)", "required", self._h_get_workflow)
        r("POST", r"/api/investigations", "required", self._h_create_investigation)
        r("GET", r"/api/investigations/(?P<investigation_id>[^/]+)", "required", self._h_get_investigation)
        r("POST", r"/api/investigations/(?P<investigation_id>[^/]+)/share", "required", self._h_share_investigation)
        r("GET", r"/api/public/investigations/(?P<investigation_id>[^/]+)", "none", self._h_get_public_investigation)
        r("PATCH", r"/api/investigations/(?P<investigation_id>[^/]+)", "required", self._h_update_investigation)
        r("DELETE", r"/api/investigations/(?P<investigation_id>[^/]+)", "required", self._h_delete_investigation)
        r("POST", r"/api/investigations/(?P<investigation_id>[^/]+)/evidence", "required", self._h_add_evidence)
        r("GET", r"/api/investigations/(?P<investigation_id>[^/]+)/evidence", "required", self._h_list_evidence)
        r("POST", r"/api/investigations/(?P<investigation_id>[^/]+)/findings", "required", self._h_add_finding)
        r("GET", r"/api/investigations/(?P<investigation_id>[^/]+)/findings", "required", self._h_list_findings)
        r("POST", r"/api/investigations/(?P<investigation_id>[^/]+)/reviews", "required", self._h_add_review)
        r("GET", r"/api/investigations/(?P<investigation_id>[^/]+)/reviews", "required", self._h_list_reviews)
        r("POST", r"/api/investigations/(?P<investigation_id>[^/]+)/contributions", "required", self._h_submit_contribution)
        r("GET", r"/api/investigations/(?P<investigation_id>[^/]+)/contributions", "required", self._h_list_contributions)
        r("POST", r"/api/reviews/(?P<review_id>[^/]+)/decision", "required", self._h_decide_review)
        r("POST", r"/api/contributions/(?P<contribution_id>[^/]+)/decision", "required", self._h_decide_contribution)
        r("POST", r"/api/contributions/(?P<contribution_id>[^/]+)/withdraw", "required", self._h_withdraw_contribution)
        r("PATCH", r"/api/contributions/(?P<contribution_id>[^/]+)", "required", self._h_revise_contribution)
        r("POST", r"/api/knowledge", "required", self._h_publish_knowledge)
        r("POST", r"/api/projects/(?P<project>[^/]+)/knowledge", "required", self._h_publish_knowledge)
        r("GET", r"/api/knowledge", "optional", self._h_list_knowledge)
        # Phase 7 knowledge evolution (specific routes before generic asset route)
        r("GET", r"/api/knowledge/search", "optional", self._h_search_knowledge_evolution)
        r("POST", r"/api/knowledge/retrieve", "required", self._h_retrieve_relevant_knowledge)
        r("GET", r"/api/knowledge/patterns", "required", self._h_detect_knowledge_patterns)
        r("GET", r"/api/knowledge/(?P<asset_id>[^/]+)/relationships", "required", self._h_list_knowledge_relationships)
        r("POST", r"/api/knowledge/(?P<asset_id>[^/]+)/relationships", "required", self._h_add_knowledge_relationship)
        r("POST", r"/api/knowledge/(?P<asset_id>[^/]+)/propose", "required", self._h_propose_knowledge_evolution)
        r("POST", r"/api/knowledge/(?P<asset_id>[^/]+)/review", "required", self._h_submit_knowledge_for_review)
        r("POST", r"/api/knowledge/(?P<asset_id>[^/]+)/evidence-support", "required", self._h_mark_knowledge_evidence_supported)
        r("POST", r"/api/knowledge/(?P<asset_id>[^/]+)/validate", "required", self._h_validate_knowledge_independently)
        r("POST", r"/api/knowledge/(?P<asset_id>[^/]+)/contradict", "required", self._h_mark_knowledge_contradicted)
        r("POST", r"/api/knowledge/(?P<asset_id>[^/]+)/outdated", "required", self._h_mark_knowledge_outdated)
        r("POST", r"/api/knowledge/(?P<asset_id>[^/]+)/withdraw", "required", self._h_withdraw_knowledge)
        r("GET", r"/api/knowledge/(?P<asset_id>[^/]+)/versions", "required", self._h_list_knowledge_versions)
        r("GET", r"/api/knowledge/(?P<asset_id>[^/]+)", "required", self._h_get_knowledge)
        r("PATCH", r"/api/knowledge/(?P<asset_id>[^/]+)", "required", self._h_update_knowledge)
        r("DELETE", r"/api/knowledge-relationships/(?P<relationship_id>[^/]+)", "required", self._h_remove_knowledge_relationship)
        r("POST", r"/api/investigations/(?P<investigation_id>[^/]+)/knowledge", "required", self._h_link_knowledge_to_investigation)
        r("GET", r"/api/investigations/(?P<investigation_id>[^/]+)/knowledge", "required", self._h_list_investigation_knowledge)
        r("POST", r"/api/autonomous-investigations/(?P<investigation_id>[^/]+)/knowledge-enrich", "required", self._h_enrich_autonomous_plan_with_knowledge)
        # Artifacts
        r("POST", r"/api/projects/(?P<project>[^/]+)/artifacts", "required", self._h_create_artifact)
        r("GET", r"/api/projects/(?P<project>[^/]+)/artifacts", "optional", self._h_list_artifacts)
        r("GET", r"/api/artifacts/(?P<artifact_id>[^/]+)", "optional", self._h_get_artifact)
        r("POST", r"/api/artifacts/(?P<artifact_id>[^/]+)/restore", "required", self._h_restore_artifact_version)
        r("POST", r"/api/projects/(?P<project>[^/]+)/discussions", "required", self._h_create_discussion)
        r("GET", r"/api/projects/(?P<project>[^/]+)/discussions", "optional", self._h_list_discussions)
        r("GET", r"/api/discussions/(?P<discussion_id>[^/]+)", "optional", self._h_get_discussion)
        r("POST", r"/api/comments", "required", self._h_add_comment)
        r("GET", r"/api/comments", "optional", self._h_list_comments)
        r("PATCH", r"/api/comments/(?P<comment_id>[^/]+)", "required", self._h_edit_comment)
        r("DELETE", r"/api/comments/(?P<comment_id>[^/]+)", "required", self._h_delete_comment)
        r("GET", r"/api/notifications", "required", self._h_list_notifications)
        r("GET", r"/api/artifacts/(?P<artifact_id>[^/]+)/versions", "optional", self._h_list_artifact_versions)
        r("GET", r"/api/artifacts/(?P<artifact_id>[^/]+)/versions/compare", "optional", self._h_compare_artifact_versions)
        r("PATCH", r"/api/artifacts/(?P<artifact_id>[^/]+)", "required", self._h_update_artifact)
        r("DELETE", r"/api/artifacts/(?P<artifact_id>[^/]+)", "required", self._h_delete_artifact)
        # Contributions (project-scoped)
        r("POST", r"/api/projects/(?P<project>[^/]+)/contributions", "required", self._h_submit_contribution)
        r("GET", r"/api/projects/(?P<project>[^/]+)/contributions", "required", self._h_list_contributions)
        # Files
        r("GET", r"/api/files/(?P<file_id>[^/]+)/download", "optional", self._h_download_file)
        r("POST", r"/api/organizations/(?P<org>[^/]+)/programmes", "required", self._h_create_programme)
        r("GET", r"/api/organizations/(?P<org>[^/]+)/programmes", "required", self._h_list_programmes)
        r("GET", r"/api/organizations/(?P<org>[^/]+)/programmes/(?P<programme>[^/]+)", "required", self._h_get_programme)
        r("PATCH", r"/api/organizations/(?P<org>[^/]+)/programmes/(?P<programme>[^/]+)", "required", self._h_update_programme)
        r("GET", r"/api/organizations/(?P<org>[^/]+)/research", "required", self._h_org_research)
        r("GET", r"/api/organizations/(?P<org>[^/]+)/dashboard", "required", self._h_org_dashboard)
        r("GET", r"/api/organizations/(?P<org>[^/]+)/knowledge", "required", self._h_org_knowledge)
        r("POST", r"/api/projects/(?P<project>[^/]+)/relationships", "required", self._h_create_project_relationship)
        r("GET", r"/api/projects/(?P<project>[^/]+)/relationships", "optional", self._h_list_project_relationships)
        r("POST", r"/api/projects/(?P<project>[^/]+)/programme", "required", self._h_assign_project_programme)
        r("POST", r"/api/projects/(?P<project>[^/]+)/milestones", "required", self._h_create_milestone_project)
        r("GET", r"/api/projects/(?P<project>[^/]+)/milestones", "optional", self._h_list_project_milestones)
        r("POST", r"/api/organizations/(?P<org>[^/]+)/milestones", "required", self._h_create_milestone_org)
        r("GET", r"/api/organizations/(?P<org>[^/]+)/milestones", "required", self._h_list_org_milestones)
        r("PATCH", r"/api/milestones/(?P<milestone_id>[^/]+)", "required", self._h_update_milestone)
        r("POST", r"/api/tasks/(?P<task_id>[^/]+)/dependencies", "required", self._h_add_task_dependency)
        r("DELETE", r"/api/tasks/(?P<task_id>[^/]+)/dependencies/(?P<dep_id>[^/]+)", "required", self._h_remove_task_dependency)
        r("GET", r"/api/tasks/(?P<task_id>[^/]+)/dependencies", "optional", self._h_list_task_dependencies)
        r("POST", r"/api/investigations/(?P<investigation_id>[^/]+)/links", "required", self._h_link_investigations)
        r("GET", r"/api/investigations/(?P<investigation_id>[^/]+)/links", "required", self._h_list_investigation_links)
        r("GET", r"/api/investigations/(?P<investigation_id>[^/]+)/related", "required", self._h_recommend_investigations)
        r("POST", r"/api/investigations/consolidate", "required", self._h_consolidate_investigations)
        r("POST", r"/api/projects/(?P<project>[^/]+)/autonomous-investigations", "required", self._h_create_autonomous)
        r("GET", r"/api/projects/(?P<project>[^/]+)/autonomous-investigations", "required", self._h_list_autonomous)
        r("POST", r"/api/organizations/(?P<org>[^/]+)/autonomous-investigations", "required", self._h_create_autonomous)
        r("GET", r"/api/organizations/(?P<org>[^/]+)/autonomous-investigations", "required", self._h_list_autonomous)
        r("GET", r"/api/autonomous-investigations/(?P<investigation_id>[^/]+)", "required", self._h_get_autonomous)
        r("POST", r"/api/autonomous-investigations/(?P<investigation_id>[^/]+)/formalize", "required", self._h_formalize_autonomous)
        r("POST", r"/api/autonomous-investigations/(?P<investigation_id>[^/]+)/hypotheses", "required", self._h_generate_autonomous_hypotheses)
        r("POST", r"/api/autonomous-investigations/(?P<investigation_id>[^/]+)/gaps", "required", self._h_analyze_autonomous_gaps)
        r("POST", r"/api/autonomous-investigations/(?P<investigation_id>[^/]+)/plan", "required", self._h_plan_autonomous)
        r("POST", r"/api/autonomous-investigations/(?P<investigation_id>[^/]+)/start", "required", self._h_start_autonomous)
        r("POST", r"/api/autonomous-investigations/(?P<investigation_id>[^/]+)/pause", "required", self._h_pause_autonomous)
        r("POST", r"/api/autonomous-investigations/(?P<investigation_id>[^/]+)/resume", "required", self._h_resume_autonomous)
        r("POST", r"/api/autonomous-investigations/(?P<investigation_id>[^/]+)/cancel", "required", self._h_cancel_autonomous)
        r("POST", r"/api/autonomous-investigations/(?P<investigation_id>[^/]+)/execute", "required", self._h_execute_autonomous_step)
        r("POST", r"/api/autonomous-investigations/(?P<investigation_id>[^/]+)/approvals", "required", self._h_request_autonomous_approval)
        r("GET", r"/api/autonomous-investigations/(?P<investigation_id>[^/]+)/approvals", "required", self._h_list_autonomous_approvals)
        r("POST", r"/api/autonomous-approvals/(?P<approval_id>[^/]+)/approve", "required", self._h_approve_autonomous)
        r("POST", r"/api/autonomous-approvals/(?P<approval_id>[^/]+)/reject", "required", self._h_reject_autonomous)
        r("GET", r"/api/autonomous-investigations/(?P<investigation_id>[^/]+)/report", "required", self._h_autonomous_report)
        r("POST", r"/api/autonomous-investigations/(?P<investigation_id>[^/]+)/model-assist", "required", self._h_autonomous_model_assist)
        # Phase 9 jobs
        r("POST", r"/api/jobs", "required", self._h_submit_job)
        r("GET", r"/api/jobs", "required", self._h_list_jobs)
        r("GET", r"/api/jobs/(?P<job_id>[^/]+)", "required", self._h_get_job)
        r("POST", r"/api/jobs/(?P<job_id>[^/]+)/cancel", "required", self._h_cancel_job)
        # Phase 15 multi-agent orchestration
        r("GET", r"/api/agents/adapters", "required", self._h_agent_adapters)
        r("POST", r"/api/agents", "required", self._h_register_agent)
        r("GET", r"/api/agents", "required", self._h_list_agents)
        r("GET", r"/api/agents/match", "required", self._h_match_agents)
        r("GET", r"/api/agents/(?P<agent_id>[^/]+)", "required", self._h_get_agent)
        r("POST", r"/api/agents/(?P<agent_id>[^/]+)/deactivate", "required", self._h_deactivate_agent)
        r("POST", r"/api/agents/(?P<agent_id>[^/]+)/activate", "required", self._h_activate_agent)
        r("POST", r"/api/projects/(?P<project>[^/]+)/orchestrations", "required", self._h_create_orchestration)
        r("GET", r"/api/projects/(?P<project>[^/]+)/orchestrations", "required", self._h_list_orchestrations)
        r("GET", r"/api/orchestrations", "required", self._h_list_orchestrations)
        r("GET", r"/api/orchestrations/(?P<run_id>[^/]+)", "required", self._h_get_orchestration)
        r("GET", r"/api/orchestrations/(?P<run_id>[^/]+)/tasks", "required", self._h_list_orchestration_tasks)
        r("GET", r"/api/orchestrations/(?P<run_id>[^/]+)/events", "required", self._h_orchestration_events)
        r("POST", r"/api/orchestrations/(?P<run_id>[^/]+)/run", "required", self._h_run_orchestration)
        r("POST", r"/api/orchestrations/(?P<run_id>[^/]+)/step", "required", self._h_step_orchestration)
        r("POST", r"/api/orchestrations/(?P<run_id>[^/]+)/cancel", "required", self._h_cancel_orchestration)
        r("POST", r"/api/orchestrations/(?P<run_id>[^/]+)/resume", "required", self._h_resume_orchestration)
        r("POST", r"/api/orchestrations/(?P<run_id>[^/]+)/messages", "required", self._h_post_agent_message)
        r("GET", r"/api/orchestrations/(?P<run_id>[^/]+)/messages", "required", self._h_list_agent_messages)
        r("GET", r"/api/orchestrations/(?P<run_id>[^/]+)/findings", "required", self._h_list_run_findings)
        r("GET", r"/api/orchestrations/(?P<run_id>[^/]+)/challenges", "required", self._h_list_run_challenges)
        r("POST", r"/api/orchestrations/(?P<run_id>[^/]+)/challenges/(?P<challenge_id>[^/]+)/resolve",
          "required", self._h_resolve_challenge)
        r("POST", r"/api/orchestrations/(?P<run_id>[^/]+)/synthesize", "required", self._h_synthesize_orchestration)
        r("GET", r"/api/orchestrations/(?P<run_id>[^/]+)/result", "required", self._h_get_orchestration_result)
        r("GET", r"/api/orchestrations/(?P<run_id>[^/]+)/report", "required", self._h_orchestration_report)
        # Phase 16 developer platform: public API metadata and extensions
        r("GET", r"/api/version", "none", self._h_api_version)
        r("GET", r"/api/openapi.json", "none", self._h_openapi)
        r("POST", r"/api/organizations/(?P<org>[^/]+)/extensions", "required", self._h_register_extension)
        r("GET", r"/api/organizations/(?P<org>[^/]+)/extensions", "required", self._h_list_org_extensions)
        r("GET", r"/api/extensions/(?P<extension_id>[^/]+)", "required", self._h_get_extension)
        r("POST", r"/api/extensions/(?P<extension_id>[^/]+)/activate", "required", self._h_activate_extension)
        r("POST", r"/api/extensions/(?P<extension_id>[^/]+)/deactivate", "required", self._h_deactivate_extension)
        r("POST", r"/api/extensions/(?P<extension_id>[^/]+)/execute", "required", self._h_execute_extension)
        r("GET", r"/api/extensions/(?P<extension_id>[^/]+)/executions", "required", self._h_list_extension_executions)
        r("GET", r"/api/extension-executions/(?P<execution_id>[^/]+)", "required", self._h_get_extension_execution)
        r("GET", r"/api/organizations/(?P<org>[^/]+)/extension-quota", "required", self._h_get_extension_quota)
        r("PATCH", r"/api/organizations/(?P<org>[^/]+)/extension-quota", "required", self._h_set_extension_quota)

        # Phase 19.4 execution reliability
        r("POST", r"/api/workflow-executions/reconcile", "required", self._h_reconcile_execution)
        r("POST", r"/api/workflow-executions/recover", "required", self._h_run_recovery)
        r("POST", r"/api/workflow-executions/retry", "required", self._h_retry_execution)
        # Phase 19.5.1 execution lifecycle
        r("POST", r"/api/projects/(?P<project>[^/]+)/executions", "required", self._h_create_execution)
        r("POST", r"/api/executions/(?P<execution_id>[^/]+)/run", "required", self._h_run_execution)
        r("GET", r"/api/executions/(?P<execution_id>[^/]+)", "required", self._h_get_execution)
        r("GET", r"/api/executions/(?P<execution_id>[^/]+)/steps", "required", self._h_list_execution_steps)
        r("GET", r"/api/executions/(?P<execution_id>[^/]+)/children", "required", self._h_list_execution_children)
        r("GET", r"/api/operations", "required", self._h_list_operations)
        r("GET", r"/api/projects/(?P<project>[^/]+)/executions", "required", self._h_list_project_executions)
        r("POST", r"/api/executions/(?P<execution_id>[^/]+)/retry", "required", self._h_retry_execution_lifecycle)
        r("POST", r"/api/projects/(?P<project>[^/]+)/executions/reconcile", "required", self._h_lifecycle_reconcile)
        r("POST", r"/api/projects/(?P<project>[^/]+)/executions/recover", "required", self._h_lifecycle_recover)

    def __getattr__(self, name: str):
        if name.startswith("_h_"):
            handler_name = name[3:]
            spec = HANDLER_MAP.get(handler_name)
            status = spec[1] if spec else 200
            service_method = spec[0] if spec else None

            def handler(ctx):
                if service_method is None:
                    if handler_name == "health":
                        return 200, {"status": "ok",
                                     "schema_version": self.service.db.schema_version()}
                    if handler_name == "ready":
                        try:
                            self.service.db.schema_version()
                            db_ok = True
                        except Exception:
                            db_ok = False
                        ready_status = 200 if db_ok else 503
                        return ready_status, {"status": "ready" if db_ok else "not_ready",
                                       "database": db_ok,
                                       "jobs": True}
                    if handler_name == "metrics":
                        return 200, {"uptime_seconds": None,
                                     "schema_version": self.service.db.schema_version()}
                    if handler_name == "domains":
                        from chaosmind.unified.registry import list_domains
                        return 200, {"domains": list_domains()}
                    if handler_name == "models":
                        return 200, {"adapters": list_adapters()}
                    if handler_name == "me":
                        user = self.service.authenticate(ctx["actor_id"] and __import__("chaosmind.collab.security", fromlist=["x"]).hash_token and None)
                        return 200, {"user": user}
                    reason = UNIMPLEMENTED_OPERATIONS.get(handler_name)
                    if reason is not None:
                        raise PlatformError(
                            reason, code="not_implemented", status=501)
                    raise NotFoundError("unknown endpoint")
                if not hasattr(self.service, service_method):
                    reason = UNIMPLEMENTED_OPERATIONS.get(handler_name)
                    if reason is None:
                        reason = ("this endpoint has no service method in "
                                  "this build")
                    raise PlatformError(reason, code="not_implemented",
                                        status=501)
                method = getattr(self.service, service_method)
                sig = inspect.signature(method)
                pool: Dict[str, Any] = {}
                for k, v in (ctx.get("params") or {}).items():
                    pool[k] = v
                params = ctx.get("params") or {}
                if "org" in params:
                    pool.setdefault("org_reference", params["org"])
                if "project" in params:
                    pool.setdefault("project_reference", params["project"])
                if "template" in params:
                    pool.setdefault("template_reference", params["template"])
                if "team_id" in params:
                    pool.setdefault("team_id", params["team_id"])
                if "user_id" in params:
                    pool.setdefault("user_id", params["user_id"])
                if "task_id" in params:
                    pool.setdefault("task_id", params["task_id"])
                if "investigation_id" in params:
                    pool.setdefault("investigation_id", params["investigation_id"])
                if "asset_id" in params:
                    pool.setdefault("asset_id", params["asset_id"])
                if "relationship_id" in params:
                    pool.setdefault("relationship_id", params["relationship_id"])
                if "relationship" in params:
                    pool.setdefault("relationship_id", params["relationship"])
                if "milestone_id" in params:
                    pool.setdefault("milestone_id", params["milestone_id"])
                if "session_id" in params:
                    pool.setdefault("session_id", params["session_id"])
                if "invite_id" in params:
                    pool.setdefault("invite_id", params["invite_id"])
                if "job_id" in params:
                    pool.setdefault("job_id", params["job_id"])
                if "programme" in params:
                    pool.setdefault("programme", params["programme"])
                    pool.setdefault("programme_reference", params["programme"])
                q = ctx.get("query") or {}
                if isinstance(q, dict):
                    for k, v in q.items():
                        pool.setdefault(k, v)
                data = ctx.get("data")
                if isinstance(data, dict):
                    for k, v in data.items():
                        pool.setdefault(k, v)
                pool.setdefault("actor_id", ctx.get("actor_id"))

                # special aliases
                if service_method == "get_user_profile":
                    if "username" in params:
                        pool.setdefault("username", params["username"])
                if service_method == "list_organization_knowledge":
                    # positional org_reference? method signature (actor_id, org_reference, ...)
                    pool.setdefault("org_reference", params.get("org"))
                if service_method in ("create_milestone",):
                    if "org" in params:
                        pool.setdefault("org_reference", params["org"])
                if service_method in ("list_milestones",):
                    if "org" in params:
                        pool.setdefault("org_reference", params["org"])
                    if "project" in params:
                        pool.setdefault("project_reference", params["project"])
                if service_method in ("create_research_programme", "list_research_programmes", "get_research_programme", "update_research_programme", "get_org_research_workspace", "get_org_dashboard"):
                    pool.setdefault("org_reference", params.get("org"))
                if service_method == "get_research_programme":
                    pool.setdefault("programme_reference", params.get("programme"))
                if service_method == "update_research_programme":
                    pool.setdefault("programme_reference", params.get("programme"))
                if service_method == "assign_project_programme":
                    pool.setdefault("project_reference", params.get("project"))
                if service_method == "create_project_relationship":
                    pool.setdefault("project_reference", params.get("project"))
                if service_method == "list_project_relationships":
                    pool.setdefault("project_reference", params.get("project"))
                if service_method in ("link_investigations", "list_investigation_links", "recommend_related_investigations"):
                    pool.setdefault("investigation_reference", params.get("investigation_id"))
                if service_method == "instantiate_investigation_template":
                    if "project" in pool:
                        pool.setdefault("project_reference", pool.get("project"))
                    if "version" in pool:
                        pool.setdefault("version", pool.get("version"))
                if service_method == "reference_knowledge":
                    if "knowledge" in params:
                        pool.setdefault("source_knowledge_id", params.get("knowledge"))
                    if "project" in pool:
                        pool.setdefault("receiving_project_reference", pool.get("project"))
                    if "investigation" in pool:
                        pool.setdefault("receiving_investigation_reference", pool.get("investigation"))
                if service_method in ("list_knowledge_references",):
                    if "project" in params:
                        pool.setdefault("project_reference", params.get("project"))
                    if "knowledge" in params:
                        pool.setdefault("knowledge_id", params.get("knowledge"))
                if service_method == "get_knowledge_provenance":
                    if "knowledge" in params:
                        pool.setdefault("asset_id", params.get("knowledge"))
                if service_method == "submit_knowledge_review":
                    if "knowledge" in params:
                        pool.setdefault("knowledge_id", params.get("knowledge"))
                    if "project" in pool:
                        pool.setdefault("receiving_project_reference", pool.get("project"))
                    if "investigation" in pool:
                        pool.setdefault("receiving_investigation_reference", pool.get("investigation"))
                if service_method in ("list_knowledge_reviews",):
                    if "knowledge" in params:
                        pool.setdefault("knowledge_id", params.get("knowledge"))
                    if "project" in params:
                        pool.setdefault("project_reference", params.get("project"))
                if service_method in ("get_knowledge_review", "add_review_response", "add_review_evidence",
                                     "escalate_review", "resolve_review", "list_review_events"):
                    if "review" in params:
                        pool.setdefault("review_id", params.get("review"))
                if service_method == "record_governance_decision":
                    if "knowledge" in pool:
                        pool.setdefault("knowledge_id", pool.get("knowledge"))
                    if "review" in pool:
                        pool.setdefault("review_id", pool.get("review"))
                if service_method == "list_governance_decisions":
                    if "knowledge" in params:
                        pool.setdefault("knowledge_id", params.get("knowledge"))
                    if "review" in params:
                        pool.setdefault("review_id", params.get("review"))
                if service_method == "get_knowledge_trust_indicators":
                    if "knowledge" in params:
                        pool.setdefault("asset_id", params.get("knowledge"))
                if service_method == "analyze_knowledge_network":
                    if "project" in params:
                        pool.setdefault("project_reference", params.get("project"))
                if service_method == "detect_knowledge_gaps":
                    if "project" in params:
                        pool.setdefault("project_reference", params.get("project"))
                if service_method == "create_federation_challenge":
                    if "peer" in params:
                        pool.setdefault("peer_id", params.get("peer"))
                if service_method == "get_federation_peer":
                    if "peer" in params:
                        pool.setdefault("peer_id", params.get("peer"))
                if service_method == "approve_federation_peer":
                    if "peer" in params:
                        pool.setdefault("peer_id", params.get("peer"))
                if service_method == "revoke_federation_peer":
                    if "peer" in params:
                        pool.setdefault("peer_id", params.get("peer"))
                if service_method == "register_federation_peer":
                    if "public_key" in pool:
                        pool.setdefault("public_key_hex", pool.get("public_key"))
                if service_method == "verify_federation_challenge":
                    if "challenge" in params:
                        pool.setdefault("challenge_id", params.get("challenge"))
                if service_method == "respond_federation_challenge":
                    data = ctx.get("data")
                    if isinstance(data, dict):
                        pool.setdefault("challenge", data)
                if service_method == "verify_federation_challenge":
                    data = ctx.get("data")
                    if isinstance(data, dict):
                        pool.setdefault("response", data)
                if service_method == "create_entity_relationship":
                    if "origin_project" in pool:
                        pool.setdefault("origin_project_reference", pool.get("origin_project"))
                if service_method in ("list_entity_relationships", "get_relationship_graph"):
                    if "type" in q:
                        pass

                # late aliases
                if service_method == "publish_knowledge" and "project" in params:
                    pool.setdefault("source_project_reference", params.get("project"))
                if service_method == "add_knowledge_relationship" and "asset_id" in params:
                    pool.setdefault("source_id", params.get("asset_id"))
                if service_method == "add_knowledge_relationship":
                    if "target_knowledge_id" in pool:
                        pool.setdefault("target_id", pool.get("target_knowledge_id"))
                    if "target" in pool:
                        pool.setdefault("target_id", pool.get("target"))
                if service_method == "enrich_autonomous_plan_with_knowledge":
                    pass
                if service_method in ("create_discussion", "list_discussions") and "project" in params:
                    pool.setdefault("project_reference", params.get("project"))
                if service_method == "fork_project" and "project" in params:
                    pool.setdefault("source_reference", params.get("project"))
                if service_method == "run_investigation" and "project" in params:
                    pool.setdefault("project_reference", params.get("project"))
                if service_method in ("request_review", "list_reviews") and "project" in params:
                    pool.setdefault("project_reference", params.get("project"))
                if service_method == "list_notifications":
                    q = ctx.get("query") or {}
                    if "unread" in q:
                        pool.setdefault("unread_only", str(q.get("unread")).lower() in ("1", "true", "yes"))
                if service_method == "compare_artifact_versions":
                    qq = ctx.get("query") or {}
                    if "v1" in qq:
                        pool.setdefault("version_a", qq.get("v1"))
                    if "v2" in qq:
                        pool.setdefault("version_b", qq.get("v2"))
                kwargs: Dict[str, Any] = {}
                for pname, param in sig.parameters.items():
                    if pname == "self":
                        continue
                    if pname in pool:
                        val = pool[pname]
                        # pass if provided or required
                        if val is not None or param.default is inspect.Parameter.empty:
                            kwargs[pname] = val
                # Ellipsis defaults handling
                if service_method == "update_task":
                    if "assignee_id" not in (ctx.get("data") or {}) and "assignee_id" not in (ctx.get("query") or {}):
                        kwargs.pop("assignee_id", None)
                    if "milestone_id" not in (ctx.get("data") or {}) and "milestone_id" not in (ctx.get("query") or {}):
                        kwargs.pop("milestone_id", None)
                if service_method == "update_knowledge":
                    pass
                if service_method == "publish_knowledge":
                    if "project" in params:
                        pool.setdefault("source_project_reference", params.get("project"))
                if service_method == "compare_artifact_versions":
                    q = ctx.get("query") or {}
                    if "v1" in q:
                        pool.setdefault("version_a", q.get("v1"))
                    if "v2" in q:
                        pool.setdefault("version_b", q.get("v2"))
                # booleans from query strings
                for bkey in ("include_archived", "unread_only", "clear", "clear_team", "clear_programme"):
                    if bkey in kwargs and isinstance(kwargs[bkey], str):
                        kwargs[bkey] = kwargs[bkey].lower() in ("1", "true", "yes")
                result = method(**kwargs)
                # download normalization
                if isinstance(result, dict) and "content" in result and isinstance(result["content"], (bytes, bytearray)):
                    raw = RawResponse(body=bytes(result["content"]),
                                      content_type=result.get("content_type", "application/octet-stream"),
                                      status=200)
                    raw.headers["Content-Disposition"] = (
                        "attachment; filename=\"%s\"" % _safe_filename_header(result.get("filename", "download")))
                    return raw
                return status, result

            return handler

        # cache
        setattr(self, name, handler)
        return handler
        raise AttributeError(name)

    def _actor_id(self, ctx):
        return ctx.get("actor_id")

    def _q(self, q, key):
        if isinstance(q, dict):
            v = q.get(key)
            if isinstance(v, list):
                return v[0] if v else None
            return v
        return None

    def _qint(self, q, key, default):
        v = self._q(q, key)
        try:
            return int(v) if v is not None else default
        except (TypeError, ValueError):
            return default

    def _h_health(self, ctx):
        from .. import __version__
        return 200, {"status": "ok", "version": __version__, "schema_version": self.service.db.schema_version()}

    def _h_workspace_search(self, ctx):
        from .search_service import permission_aware_search
        query = (ctx.get("query") or {}).get("q", [""])
        q = query[0] if isinstance(query, list) else str(query)
        raw_limit = (ctx.get("query") or {}).get("limit", ["30"])
        lim = raw_limit[0] if isinstance(raw_limit, list) else raw_limit
        return 200, permission_aware_search(self.service, ctx["actor_id"], q, limit=lim)

    def _h_paths_allowed_roots(self, ctx):
        from .path_validation import allowed_roots_info
        return 200, allowed_roots_info()

    def _h_paths_validate(self, ctx):
        from .path_validation import validate_relative_files, validate_selected_path
        body = ctx.get("data") if ctx.get("data") is not None else (ctx.get("body") or {})
        if not isinstance(body, dict):
            return 400, {"ok": False, "error": "invalid_body", "message": "Request body must be an object."}
        kind = str(body.get("kind") or "folder").lower()
        if kind == "files":
            res = validate_relative_files(body.get("root"), body.get("files"))
            return (200 if res.get("ok") else 400), res
        res = validate_selected_path(kind, body.get("path"))
        return (200 if res.get("ok") else 400), res

    def _h_metrics(self, ctx):
        import os
        import time

        import chaosmind
        from chaosmind.collab.server import _SERVER_START_TIME

        conn = self.service.db.connect()
        try:
            def table_exists(name):
                row = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' "
                    "AND name = ?", (name,)).fetchone()
                return row is not None

            def count_table(name):
                if not table_exists(name):
                    return 0
                row = conn.execute(
                    "SELECT COUNT(*) FROM %s" % name).fetchone()
                return int(row[0]) if row else 0

            database = {
                "users": count_table("users"),
                "organizations": count_table("organizations"),
                "projects": count_table("projects"),
                "workspaces": count_table("workspaces"),
            }

            executions = {}
            if table_exists("workflow_executions"):
                for row in conn.execute(
                        "SELECT status, COUNT(*) FROM workflow_executions "
                        "GROUP BY status"):
                    executions[str(row[0])] = int(row[1])
            database["executions"] = executions

            if table_exists("email_verification_tokens"):
                row = conn.execute(
                    "SELECT COUNT(*) FROM email_verification_tokens "
                    "WHERE used_at IS NULL").fetchone()
                database["verification_tokens_pending"] = (
                    int(row[0]) if row else 0)
            if table_exists("user_mfa"):
                row = conn.execute(
                    "SELECT COUNT(*) FROM user_mfa "
                    "WHERE secret IS NOT NULL AND secret <> ''").fetchone()
                database["mfa_enrolled_users"] = int(row[0]) if row else 0
        finally:
            pass

        rate_limiter = self.rate_limiter
        backend = "sqlite" if type(rate_limiter).__name__ == "SQLiteRateLimiter" else "memory"
        if backend == "sqlite":
            try:
                rl_conn = rate_limiter.db.connect() if hasattr(rate_limiter, "db") else None
                if rl_conn is not None:
                    row = rl_conn.execute(
                        "SELECT COUNT(*) FROM http_rate_limit_buckets"
                    ).fetchone()
                    bucket_count = int(row[0]) if row else 0
                else:
                    bucket_count = 0
            except Exception:
                bucket_count = 0
        else:
            bucket_count = len(getattr(rate_limiter, "_buckets", {}) or {})

        transport = os.environ.get("CHAOSMIND_MAIL_TRANSPORT", "outbox").strip().lower()
        if not transport:
            transport = "outbox"

        return 200, {
            "schema_version": self.service.db.schema_version(),
            "package_version": chaosmind.__version__,
            "uptime_seconds": round(time.time() - _SERVER_START_TIME, 3),
            "database": database,
            "rate_limiter": {
                "backend": backend,
                "bucket_count": bucket_count,
            },
            "sandbox": {"enabled": False},
            "email": {"transport": transport},
            "housekeeping": getattr(self, "housekeeping_state", {
                "enabled": False, "last_run_at": None,
                "last_deleted_total": 0, "last_error": None}),
        }

    def _h_domains(self, ctx):
        return 200, {"domains": list_domains()}

    def _h_list_plans(self, ctx):
        from .plans import list_plans
        from .execution_lifecycle import local_unlimited_operations_enabled
        return 200, {"plans": list_plans(self.service.db),
                     "local_unlimited_operations": local_unlimited_operations_enabled()}

    def _h_setup(self, ctx):
        return 200, self.service.get_setup_state(ctx.get("actor_id"))

    def _h_usage(self, ctx):
        return 200, self.service.get_usage(ctx.get("actor_id"))

    def _h_onboarding(self, ctx):
        return 200, self.service.get_onboarding(ctx.get("actor_id"))

    def _h_submit_lead(self, ctx):
        d = ctx.get("data") or {}
        result = self.service.submit_lead(
            d.get("email"), consent_version=d.get("consent_version"))
        status = 200 if result.get("status") == "already_on_list" else 201
        return status, result

    def _h_models(self, ctx):
        return 200, {"adapters": list_adapters()}


    def _h_update_me(self, ctx):
        d = ctx.get("data") or {}
        return self.service.update_profile(ctx.get("actor_id"), d.get("display_name"), d.get("bio"))

    def _h_list_api_keys(self, ctx):
        return 200, {"keys": self.service.list_api_keys_for_actor(ctx.get("actor_id"))}

    def _h_create_api_key(self, ctx):
        d = ctx.get("data") or {}
        name = d.get("name") or "key"
        scope = d.get("scope") or "read"
        expires_days = d.get("expires_days")
        return 201, self.service.create_api_key_for_actor(
            ctx.get("actor_id"), name, scope, expires_days)

    def _h_revoke_api_key(self, ctx):
        params = ctx.get("params") or {}
        prefix = params.get("prefix")
        count = self.service.revoke_api_key_for_actor(ctx.get("actor_id"), prefix)
        return 200, {"revoked": count}

    # ------------------------------------------------------------------
    # Phase 16 developer platform
    # ------------------------------------------------------------------
    def _h_api_version(self, ctx):
        return 200, version_document()

    def _h_openapi(self, ctx):
        return 200, openapi_document(self)

    def _h_list_investigations(self, ctx):
        q = ctx.get("query") or {}
        project = self._q(q, "project") or self._q(q, "project_reference")
        if not project:
            raise ValidationError("the project query parameter is required")
        return 200, self.service.list_investigations(
            ctx.get("actor_id"), project,
            limit=self._qint(q, "limit", 50),
            offset=self._qint(q, "offset", 0))

    def _h_register_extension(self, ctx):
        org = (ctx.get("params") or {}).get("org")
        return 201, self.service.register_extension(
            ctx.get("actor_id"), org, ctx.get("data") or {})

    def _h_list_org_extensions(self, ctx):
        org = (ctx.get("params") or {}).get("org")
        q = ctx.get("query") or {}
        return 200, self.service.list_extensions(
            ctx.get("actor_id"), org, capability=self._q(q, "capability"),
            status=self._q(q, "status"))

    def _h_get_extension(self, ctx):
        extension_id = (ctx.get("params") or {}).get("extension_id")
        return 200, self.service.get_extension(ctx.get("actor_id"), extension_id)

    def _h_activate_extension(self, ctx):
        extension_id = (ctx.get("params") or {}).get("extension_id")
        return 200, self.service.set_extension_status(
            ctx.get("actor_id"), extension_id, "active")

    def _h_deactivate_extension(self, ctx):
        extension_id = (ctx.get("params") or {}).get("extension_id")
        return 200, self.service.set_extension_status(
            ctx.get("actor_id"), extension_id, "inactive")

    def _h_execute_extension(self, ctx):
        params = ctx.get("params") or {}
        extension_id = params.get("extension_id")
        body = ctx.get("data") or {}
        if not isinstance(body, dict):
            body = {}
        capability = body.get("capability")
        permission = body.get("permission")
        if not isinstance(capability, str) or not capability:
            raise ValidationError("capability is required")
        if not isinstance(permission, str) or not permission:
            raise ValidationError("permission is required")
        result = self.service.execute_extension(
            ctx.get("actor_id"), extension_id, capability, permission,
            inputs=body.get("inputs"),
            required_version=body.get("required_version"),
            timeout_seconds=body.get("timeout_seconds"),
            correlation_id=body.get("correlation_id"),
            idempotency_key=body.get("idempotency_key"),
        )
        return 200, result

    def _h_list_extension_executions(self, ctx):
        params = ctx.get("params") or {}
        extension_id = params.get("extension_id")
        query = ctx.get("query") or {}
        limit = query.get("limit")
        try:
            limit = int(limit) if limit is not None else 50
        except (TypeError, ValueError):
            limit = 50
        return 200, self.service.list_extension_executions(
            ctx.get("actor_id"), extension_id, limit=limit)

    def _h_get_extension_execution(self, ctx):
        params = ctx.get("params") or {}
        execution_id = params.get("execution_id")
        return 200, self.service.get_extension_execution(
            ctx.get("actor_id"), execution_id)

    def _h_get_extension_quota(self, ctx):
        params = ctx.get("params") or {}
        org = params.get("org")
        return 200, self.service.get_extension_quota(ctx.get("actor_id"), org)

    def _h_set_extension_quota(self, ctx):
        params = ctx.get("params") or {}
        org = params.get("org")
        body = ctx.get("data") or {}
        if not isinstance(body, dict):
            body = {}
        return 200, self.service.set_extension_quota(
            ctx.get("actor_id"), org, **body)

    def _audit_execution(self, actor_id, action, *, project_id=None,
                         target_type="execution", target_id="",
                         summary="", metadata=None):
        """Write the one audit row for a successful execution route.

        This reuses the existing ``activity_events`` writer. The actor is the
        session user. The summary and the metadata carry no token, no password
        and no file path.
        """
        with self.service.db.transaction() as conn:
            self.service._activity(
                conn, actor_id, action, project_id=project_id,
                target_type=target_type, target_id=target_id or "",
                summary=summary, metadata=metadata or {})

    def _scope_project_id(self, scope_id):
        """Return the project id when *scope_id* names a real project."""
        if not isinstance(scope_id, str) or not scope_id:
            return None
        with self.service.db.transaction() as conn:
            project = self.service._project_row(conn, scope_id)
        return project["id"] if project is not None else None

    def _require_scope_access(self, scope_id, actor_id):
        """A body scope that names a real project needs contributor rights.

        Scopes that are not a project are idempotency scopes only, so they
        keep working. A scope that names a project can never act on it
        without membership.
        """
        if not isinstance(scope_id, str) or not scope_id:
            return
        with self.service.db.transaction() as conn:
            project = self.service._project_row(conn, scope_id)
        if project is None:
            return
        _require_project_contributor(self.service.db, project["id"], actor_id)

    def _recoverable_scopes(self, actor_id):
        """Return the in-progress scopes this actor may recover.

        A scope that is not a project can be recovered by any signed-in user.
        A scope that names a project needs the contributor role on it.
        """
        with self.service.db.transaction() as conn:
            try:
                rows = conn.execute(
                    "SELECT DISTINCT scope_id FROM workflow_execution_keys "
                    "WHERE status = 'in_progress'").fetchall()
            except Exception:
                return set()
            allowed = set()
            for row in rows:
                scope = row["scope_id"]
                project = self.service._project_row(conn, scope)
                if project is None:
                    allowed.add(scope)
                    continue
                if self.service._project_role(conn, project, actor_id) in (
                        "owner", "admin", "contributor"):
                    allowed.add(scope)
        return allowed

    def _h_reconcile_execution(self, ctx):
        """Reconcile a workflow execution with a known outcome."""
        params = ctx.get("params") or {}
        body = ctx.get("data") or {}
        if not isinstance(body, dict):
            body = {}
        scope_id = body.get("scope_id")
        execution_type = body.get("execution_type")
        key = body.get("key")
        outcome = body.get("outcome")
        if not all([scope_id, execution_type, key, outcome]):
            from .errors import ValidationError
            raise ValidationError("scope_id, execution_type, key and outcome are required")
        # The actor comes from the session. The body value is never trusted.
        reconciled_by = ctx.get("actor_id") or "api"
        self._require_scope_access(scope_id, ctx.get("actor_id"))
        try:
            result = reconcile_execution(
                db=self.service.db,
                scope_id=scope_id,
                execution_type=execution_type,
                key=key,
                outcome=outcome,
                reconciled_by=reconciled_by,
            )
        except ReconciliationError as exc:
            from .errors import PlatformError
            fr = resolve_code(exc.code if hasattr(exc, 'code') else "ERR_INTERNAL")
            body_err = {"error": {"code": exc.code if hasattr(exc, 'code') else "reconciliation_error",
                                  "failure_code": fr["code"] if fr else "ERR_INTERNAL",
                                  "message": redact_text(str(exc)), "retryable": fr.get("retryable", False)}}
            return exc.status if hasattr(exc, 'status') else 400, body_err
        except Exception:
            fr = resolve_code("ERR_INTERNAL")
            body_err = {"error": {"code": "internal_error", "failure_code": fr["code"],
                                  "message": "internal error", "retryable": fr.get("retryable", False)}}
            return 500, body_err
        self._audit_execution(
            ctx.get("actor_id"), "execution.reconciled",
            project_id=self._scope_project_id(scope_id),
            target_type="execution_key",
            target_id="%s:%s:%s" % (scope_id, execution_type, key),
            summary="reconciled execution key",
            metadata={"outcome": result, "scope_id": scope_id})
        # Return the new status
        return 200, {"status": result}

    def _h_run_recovery(self, ctx):
        """Run recovery on stuck workflow executions."""
        params = ctx.get("params") or {}
        body = ctx.get("data") or {}
        if not isinstance(body, dict):
            body = {}
        timeout_seconds = body.get("timeout_seconds", 300.0)
        now = body.get("now", None)
        scopes = self._recoverable_scopes(ctx.get("actor_id"))
        try:
            count = recover_executions(
                db=self.service.db,
                timeout_seconds=timeout_seconds,
                now=now,
                scopes=scopes,
            )
        except Exception:
            fr = resolve_code("ERR_INTERNAL")
            body_err = {"error": {"code": "internal_error", "failure_code": fr["code"],
                                  "message": "internal error", "retryable": fr.get("retryable", False)}}
            return 500, body_err
        self._audit_execution(
            ctx.get("actor_id"), "execution.recovered", project_id=None,
            target_type="execution_key", target_id="",
            summary="recovered stale execution keys",
            metadata={"outcome": "recovered", "count": count,
                      "scope_ids": sorted(scopes)})
        # Return the count of recovered executions
        return 200, {"count": count, "detail": "executions recovered"}

    def _h_retry_execution(self, ctx):
        """Attempt a retry for a workflow execution, enforcing the limit."""
        params = ctx.get("params") or {}
        body = ctx.get("data") or {}
        if not isinstance(body, dict):
            body = {}
        scope_id = body.get("scope_id")
        execution_type = body.get("execution_type")
        key = body.get("key")
        max_attempts = body.get("max_attempts", 3)
        if not all([scope_id, execution_type, key]):
            from .errors import ValidationError
            raise ValidationError("scope_id, execution_type and key are required")
        self._require_scope_access(scope_id, ctx.get("actor_id"))
        try:
            attempt = retry_execution(
                db=self.service.db,
                scope_id=scope_id,
                execution_type=execution_type,
                key=key,
                max_attempts=max_attempts,
            )
        except RetryLimitExceeded as exc:
            from .errors import PlatformError
            fr = resolve_code(exc.code if hasattr(exc, 'code') else "ERR_RETRY_LIMIT")
            body_err = {"error": {"code": exc.code if hasattr(exc, 'code') else "retry_limit_exceeded",
                                  "failure_code": fr["code"] if fr else "ERR_RETRY_LIMIT",
                                  "message": redact_text(str(exc)), "retryable": fr.get("retryable", False)}}
            return exc.status if hasattr(exc, 'status') else 400, body_err
        except Exception:
            fr = resolve_code("ERR_INTERNAL")
            body_err = {"error": {"code": "internal_error", "failure_code": fr["code"],
                                  "message": "internal error", "retryable": fr.get("retryable", False)}}
            return 500, body_err
        self._audit_execution(
            ctx.get("actor_id"), "execution.retried",
            project_id=self._scope_project_id(scope_id),
            target_type="execution_key",
            target_id="%s:%s:%s" % (scope_id, execution_type, key),
            summary="retried execution key",
            metadata={"outcome": "retried", "attempt": attempt,
                      "max_attempts": max_attempts, "scope_id": scope_id})
        # Return the new attempt number
        return 200, {"attempt": attempt, "max_attempts": max_attempts, "detail": "retry executed"}


    def _h_create_execution(self, ctx):
        from .errors import ValidationError
        params = ctx.get("params") or {}
        data = ctx.get("data") or {}
        actor_id = ctx.get("actor_id")
        project = params.get("project")
        if not project:
            from .errors import ValidationError
            raise ValidationError("project parameter required")
        allowed_fields = {"domain", "Domain", "request", "Request",
                          "idempotency_key", "IdempotencyKey",
                          "max_attempts", "MaxAttempts",
                          "operation", "Operation", "async", "Async",
                          "parent_execution_id", "ParentExecutionID"}
        unexpected = sorted(set(data) - allowed_fields)
        if unexpected:
            raise ValidationError("unexpected field: %s" % unexpected[0])
        domain = data.get("domain") or data.get("Domain")
        request = data.get("request") or data.get("Request") or {}
        idempotency_key = data.get("idempotency_key") or data.get("IdempotencyKey") or ""
        max_attempts = data.get("max_attempts") or data.get("MaxAttempts") or 3
        async_mode = data.get("async") if "async" in data else data.get("Async", False)
        if async_mode is None:
            async_mode = False
        if not isinstance(async_mode, bool):
            from .errors import ValidationError
            raise ValidationError("async must be a boolean")
        if "operation" in data:
            operation = data["operation"]
        elif "Operation" in data:
            operation = data["Operation"]
        else:
            operation = "workflow.execution"
        if operation is None:
            operation = "workflow.execution"
        parent_execution_id = data.get("parent_execution_id")
        if parent_execution_id is None:
            parent_execution_id = data.get("ParentExecutionID")
        if parent_execution_id is not None and not isinstance(parent_execution_id, str):
            raise ValidationError("parent_execution_id must be a string")
        if not isinstance(domain, str) or not domain:
            from .errors import ValidationError
            raise ValidationError("domain required")
        if isinstance(max_attempts, bool) or not isinstance(max_attempts, int) or max_attempts < 1:
            from .errors import ValidationError
            raise ValidationError("max_attempts must be a positive integer")
        headers = ctx.get("headers") or {}
        desktop_session = None
        for key, value in headers.items():
            if key.lower() in ("x-inqoris-desktop-session", "x-desktop-session"):
                desktop_session = value
                break
        if desktop_session is None:
            cookie_header = ""
            for key, value in headers.items():
                if key.lower() == "cookie":
                    cookie_header = value
                    break
            for part in cookie_header.split(";"):
                part = part.strip()
                if part.startswith("inqoris_desktop_session="):
                    desktop_session = part.split("=", 1)[1]
                    break
        row = create_execution(
            self.service.db,
            project_reference=project,
            actor_id=actor_id,
            domain=domain,
            request=request,
            idempotency_key=idempotency_key,
            max_attempts=max_attempts,
            operation=operation,
            parent_execution_id=parent_execution_id,
            client_ip=ctx.get("client_ip"),
            desktop_session=desktop_session,
        )
        is_replay = row.pop("_replay", False)
        if not is_replay:
            self._audit_execution(
                actor_id, "execution.created",
                project_id=_resolve_project_id(self.service.db, project),
                target_id=row["id"], summary="created execution",
                metadata={"outcome": "created", "operation": row["operation"]})
        status_code = 200 if is_replay else (202 if async_mode else 201)
        return status_code, {"id": row["id"], "status": row["status"], "created_at": row["created_at"], "attempt_count": row["attempt_count"], "operation": row["operation"], "parent_execution_id": row.get("parent_execution_id")}

    def _h_run_execution(self, ctx):
        params = ctx.get("params") or {}
        data = ctx.get("data") or {}
        actor_id = ctx.get("actor_id")
        execution_id = params.get("execution_id")
        if not execution_id:
            from .errors import ValidationError
            raise ValidationError("execution_id parameter required")
        row = get_execution(self.service.db, execution_id=execution_id)
        if row is None:
            from .errors import NotFoundError
            raise NotFoundError("execution not found")
        _require_project_contributor(self.service.db, row["project_id"], actor_id)
        if row["status"] != "queued":
            from .errors import ConflictError
            raise ConflictError("execution not in queued status")
        project = row["project_id"]
        try:
            result = run_execution(self.service.db, execution_id=execution_id)
            self._audit_execution(
                actor_id, "execution.run", project_id=row["project_id"],
                target_id=execution_id, summary="ran execution",
                metadata={"outcome": result["status"],
                          "attempt_count": result["attempt_count"]})
            return 200, {"status": result["status"], "attempt_count": result["attempt_count"], "id": result["id"]}
        except Exception as e:
            from .errors import PlatformError
            raise

    def _h_get_execution(self, ctx):
        params = ctx.get("params") or {}
        execution_id = params.get("execution_id")
        if not execution_id:
            from .errors import ValidationError
            raise ValidationError("execution_id parameter required")
        row = get_execution(self.service.db, execution_id=execution_id)
        if row is None:
            from .errors import NotFoundError
            raise NotFoundError("execution not found")
        from .errors import ForbiddenError
        with self.service.db.transaction() as conn:
            project_row = self.service._project_row(conn, row["project_id"])
            if project_row is None:
                raise NotFoundError("project not found")
            if not self.service._can_view_project(conn, project_row, ctx.get("actor_id")):
                raise ForbiddenError("insufficient project permission")
        result_payload = None
        if row.get("result_json"):
            try:
                parsed_result = json.loads(row["result_json"])
                if isinstance(parsed_result, dict):
                    result_payload = parsed_result
            except (TypeError, ValueError):
                result_payload = None
        report_text = None
        if result_payload:
            report_path = result_payload.get("report_path")
            if isinstance(report_path, str) and report_path:
                try:
                    import os
                    from .operations_code_review import _within_allowed_base
                    if (_within_allowed_base(report_path)
                            and os.path.isfile(report_path)
                            and os.path.getsize(report_path) <= 1_000_000):
                        with open(report_path, "r", encoding="utf-8",
                                  errors="replace") as handle:
                            report_text = handle.read()
                except OSError:
                    report_text = None
        return 200, {
            "id": row["id"],
            "status": row["status"],
            "attempt_count": row["attempt_count"],
            "project_id": row["project_id"],
            "domain": row["domain"],
            "operation": row["operation"],
            "parent_execution_id": row.get("parent_execution_id"),
            "created_at": row["created_at"],
            "failure_code": row["failure_code"],
            "max_attempts": row["max_attempts"],
            "error": _execution_error_text(row.get("error_json")),
            "output": result_payload,
            "report_text": report_text,
        }

    def _h_list_execution_steps(self, ctx):
        params = ctx.get("params") or {}
        execution_id = params.get("execution_id")
        if not execution_id:
            from .errors import ValidationError
            raise ValidationError("execution_id parameter required")
        row = get_execution(self.service.db, execution_id=execution_id)
        if row is None:
            from .errors import NotFoundError
            raise NotFoundError("execution not found")
        from .errors import ForbiddenError
        with self.service.db.transaction() as conn:
            project_row = self.service._project_row(conn, row["project_id"])
            if project_row is None:
                raise NotFoundError("project not found")
            if not self.service._can_view_project(conn, project_row, ctx.get("actor_id")):
                raise ForbiddenError("insufficient project permission")
        steps = list_execution_steps(self.service.db, execution_id)
        return 200, {"execution_id": execution_id, "steps": steps,
                     "count": len(steps)}

    def _h_list_operations(self, ctx):
        """Return the operation names the registry exposes plus plain-language catalogue metadata."""
        from .operations import names as operation_names
        from .operation_catalogue import for_names as catalogue_for_names
        registered = list(operation_names())
        return 200, {"operations": registered, "catalogue": catalogue_for_names(registered)}

    def _h_list_execution_children(self, ctx):
        params = ctx.get("params") or {}
        execution_id = params.get("execution_id")
        if not execution_id:
            from .errors import ValidationError
            raise ValidationError("execution_id parameter required")
        from .errors import ForbiddenError
        row = get_execution(self.service.db, execution_id=execution_id)
        with self.service.db.transaction() as conn:
            project_row = self.service._project_row(conn, row["project_id"])
            if project_row is None:
                from .errors import NotFoundError
                raise NotFoundError("project not found")
            if not self.service._can_view_project(conn, project_row, ctx.get("actor_id")):
                raise ForbiddenError("insufficient project permission")
        children = list_execution_children(self.service.db, execution_id=execution_id)
        return 200, {"execution_id": execution_id, "children": children,
                     "count": len(children)}

    def _h_list_project_executions(self, ctx):
        params = ctx.get("params") or {}
        query = ctx.get("query") or {}
        project = params.get("project")
        status_filter = query.get("status")
        limit = int(query.get("limit") or params.get("limit") or 50)
        if limit > 200:
            limit = 200
        if limit < 1:
            limit = 1
        valid_statuses = ("queued", "running", "succeeded", "failed", "unknown", "cancelled", "")
        if status_filter and status_filter not in valid_statuses:
            from .errors import ValidationError
            raise ValidationError("invalid status value")
        project_id = _resolve_project_id(self.service.db, project)
        from .errors import ForbiddenError
        with self.service.db.transaction() as conn:
            project_row = self.service._project_row(conn, project_id)
            if not self.service._can_view_project(conn, project_row, ctx.get("actor_id")):
                raise ForbiddenError("insufficient project permission")
        rows = list_executions(self.service.db, project_reference=project_id, status=status_filter, limit=limit, offset=0)
        result = []
        for row in rows:
            result.append({
                "id": row["id"],
                "status": row["status"],
                "attempt_count": row["attempt_count"],
                "created_at": row["created_at"],
                "operation": row["operation"],
                "parent_execution_id": row.get("parent_execution_id"),
                "failure_code": row["failure_code"],
                "max_attempts": row["max_attempts"],
                "error": _execution_error_text(row.get("error_json")),
            })
        return 200, {"results": result, "count": len(result)}

    def _h_retry_execution_lifecycle(self, ctx):
        params = ctx.get("params") or {}
        data = ctx.get("data") or {}
        actor_id = ctx.get("actor_id")
        execution_id = params.get("execution_id")
        if not execution_id:
            from .errors import ValidationError
            raise ValidationError("execution_id parameter required")
        from .errors import PlatformError, ForbiddenError
        from .execution_lifecycle import retry_unknown_execution, require_project_admin
        row = get_execution(self.service.db, execution_id=execution_id)
        project = row["project_id"]
        # Owner or admin only: retrying (especially an unknown outcome) is an
        # operator action, not a contributor action.
        require_project_admin(self.service.db, project, actor_id)
        confirm = bool(data.get("confirm", False)) if isinstance(data, dict) else False
        try:
            if row["status"] == "unknown":
                if not confirm:
                    result = retry_run(
                        self.service.db, execution_id=execution_id, actor_id=actor_id)
                else:
                    result = retry_unknown_execution(
                        self.service.db, execution_id=execution_id, actor_id=actor_id,
                        confirm=True)
            else:
                result = retry_run(
                    self.service.db, execution_id=execution_id, actor_id=actor_id)
            self._audit_execution(
                actor_id, "execution.unknown_retried" if row["status"] == "unknown"
                else "execution.retried", project_id=project,
                target_id=execution_id, summary="retried execution",
                metadata={"outcome": result["status"],
                          "attempt_count": result["attempt_count"],
                          "confirmed": confirm})
            return 200, {"status": result["status"], "attempt_count": result["attempt_count"], "id": result["id"]}
        except ForbiddenError as e:
            return 403, {"error": {"message": str(e)}}
        except PlatformError as e:
            return 409, {"error": {"message": str(e)}, "status": row["status"]}
        except Exception:
            return 500, {"error": {"message": "internal error"}}

    def _h_lifecycle_reconcile(self, ctx, action="execution.reconciled",
                               summary="reconciled stale executions"):
        params = ctx.get("params") or {}
        data = ctx.get("data") or {}
        actor_id = ctx.get("actor_id")
        project = params.get("project")
        if not project:
            from .errors import ValidationError
            raise ValidationError("project parameter required")
        project_id = _require_project_contributor(self.service.db, project, actor_id)
        timeout_seconds = data.get("older_than_seconds", 300.0)
        now = data.get("now", None)
        from .execution_lifecycle import recover_stale_executions
        count = recover_stale_executions(self.service.db, timeout_seconds=timeout_seconds, now=now, project_id=project_id)
        recovered_count = len(count) if isinstance(count, list) else count
        self._audit_execution(
            actor_id, action, project_id=project_id, target_type="project",
            target_id=project_id, summary=summary,
            metadata={"outcome": action.split(".")[-1],
                      "count": recovered_count})
        return 200, {"count": recovered_count, "detail": "executions recovered"}

    def _h_lifecycle_recover(self, ctx):
        return self._h_lifecycle_reconcile(
            ctx, action="execution.recovered",
            summary="recovered stale executions")
    def dispatch(self, method, path, headers=None, body=None, client_ip=None):
        """Serve a request, resolving the optional public API version prefix.

        ``/api/v1/...`` resolves to ``/api/...`` and the response carries the
        version header. Legacy paths are unchanged. An unknown version is
        rejected explicitly so a client cannot mistake it for a missing route.
        """
        parsed = urllib.parse.urlsplit(path)
        resolution = resolve_version_path(parsed.path)
        if resolution.unsupported:
            out = json.dumps(unsupported_version_error(resolution.version)).encode()
            hdrs = self._json_headers()
            hdrs[VERSION_HEADER] = API_VERSION
            hdrs["Content-Length"] = str(len(out))
            return 404, hdrs, out
        target = path
        if resolution.versioned:
            target = urllib.parse.urlunsplit(
                ("", "", resolution.path, parsed.query, ""))
        status, out_headers, out_body = self._dispatch(
            method, target, headers=headers, body=body, client_ip=client_ip,
            original_path=path)
        out_headers[VERSION_HEADER] = API_VERSION
        return status, out_headers, out_body

    def _dispatch(self, method, path, headers=None, body=None, client_ip=None, original_path=None):
        headers = headers or {}
        raw_body = body or b""
        if len(raw_body) > _request_body_cap(path):
            return 413, self._json_headers(), json.dumps(
                {"error": {"code": "payload_too_large",
                           "message": "request body exceeds maximum size"}}).encode()
        # token (parsed early so rate limiting can be keyed per credential)
        auth_header = None
        for key, val in headers.items():
            if key.lower() == "authorization":
                auth_header = val
                break
        token = None
        if isinstance(auth_header, str) and auth_header.lower().startswith("bearer "):
            token = auth_header[7:].strip()
        if self.rate_limiter is not None:
            ident = (client_ip or "unknown")
            if token:
                ident = ident + ":" +  __import__('hashlib').sha256(token.encode()).hexdigest()[:16]
            key = ident + ":" + method.upper() + ":" + path.split("?")[0]
            # stricter for auth endpoints
            if not self.rate_limiter.allow(key):
                return 429, self._json_headers(), json.dumps({"error": {"code": "rate_limited", "message": "too many requests"}}).encode()
        parsed = urllib.parse.urlsplit(path)
        route_path = parsed.path
        # flatten query
        qs = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
        query = {}
        for k, v in qs.items():
            query[k] = v[0] if v else ""
        # token
        auth_header = None
        for key, val in headers.items():
            if key.lower() == "authorization":
                auth_header = val
                break
        # body
        data = {}
        content_type = ""
        for key, val in headers.items():
            if key.lower() == "content-type":
                content_type = val
                break
        raw_body = body or b""
        if raw_body:
            if ("application/json" in content_type or
                    raw_body.lstrip().startswith((b"{", b"["))):
                try:
                    parsed_body = json.loads(raw_body.decode("utf-8"))
                    if isinstance(parsed_body, dict):
                        try:
                            _validate_json_body(parsed_body)
                        except ValueError as exc:
                            code = str(exc)
                            return 400, self._json_headers(), json.dumps({"error": {"code": code, "message": "request body exceeds JSON limits"}}).encode()
                        data = parsed_body
                    else:
                        return 400, self._json_headers(), json.dumps({"error": {"code": "validation_error", "message": "request body must be an object"}}).encode()
                except Exception:
                    return 400, self._json_headers(), json.dumps({"error": {"code": "validation_error", "message": "invalid JSON body"}}).encode()
            elif "application/x-www-form-urlencoded" in content_type:
                try:
                    qs2 = urllib.parse.parse_qs(raw_body.decode("utf-8"))
                    for k, v in qs2.items():
                        data[k] = v[0] if v else ""
                except Exception:
                    pass
        # route match
        for (m, pattern, auth_mode, handler) in self._routes:
            if m != method.upper():
                continue
            match = pattern.match(route_path)
            if not match:
                continue
            params = match.groupdict()
            # auth
            actor_id = None
            user = None
            try:
                if auth_mode == "required":
                    u = self.service.authenticate(token)
                    actor_id = u["id"]
                    user = u
                elif auth_mode == "optional":
                    u = self.service.optional_user(token)
                    if u is not None:
                        actor_id = u["id"]
                        user = u
            except PlatformError as exc:
                body = exc.to_dict()
                body["error"]["message"] = redact_text(
                    body["error"].get("message", ""))
                fr = resolve_code(exc.code)
                if fr and "retryable" in fr:
                    body["error"]["retryable"] = fr["retryable"]
                if fr:
                    body["error"]["failure_code"] = fr["code"]
                return exc.status, self._json_headers(), json.dumps(body).encode()
            except Exception as exc:
                fr = resolve_code("ERR_INTERNAL")
                body = {"error": {"code": "unauthorized", "failure_code": fr["code"], "message": "authentication failed"}}
                return 401, self._json_headers(), json.dumps(body).encode()
            # API key scope enforcement
            if user is not None and isinstance(user.get("_api_key_scope"), str):
                scope = user["_api_key_scope"]
                if scope == "read" and method.upper() not in ("GET", "HEAD", "OPTIONS"):
                    body = {"error": {"code": "forbidden", "message": "api key scope 'read' cannot perform write operations"}}
                    return 403, self._json_headers(), json.dumps(body).encode()
            ctx = {
                "params": params,
                "query": query,
                "data": data,
                "actor_id": actor_id,
                "user": user,
                "headers": headers,
                "body": raw_body,
                "content_type": content_type,
                "token": token,
                "client_ip": client_ip,
                "path": original_path if original_path is not None else path,
            }
            try:
                result = handler(ctx)
            except PlatformError as exc:
                body = exc.to_dict()
                body["error"]["message"] = redact_text(
                    body["error"].get("message", ""))
                fr = resolve_code(exc.code)
                if fr and "retryable" in fr:
                    body["error"]["retryable"] = fr["retryable"]
                if fr:
                    body["error"]["failure_code"] = fr["code"]
                return exc.status, self._json_headers(), json.dumps(body).encode()
            except Exception as exc:
                fr = resolve_code("ERR_INTERNAL")
                body = {"error": {"code": "internal_error", "failure_code": fr["code"], "message": "internal error", "retryable": fr["retryable"]}}
                return 500, self._json_headers(), json.dumps(body).encode()
            # normalize
            if isinstance(result, RawResponse):
                hdrs = dict(SECURITY_HEADERS)
                hdrs.update(result.headers)
                hdrs["Content-Type"] = result.content_type
                hdrs["Content-Length"] = str(len(result.body))
                return result.status, hdrs, result.body
            if isinstance(result, tuple):
                if len(result) == 2 and isinstance(result[0], int):
                    status_code, body_obj = result
                elif len(result) == 1:
                    status_code, body_obj = 200, result[0]
                else:
                    status_code, body_obj = 200, result
            else:
                status_code, body_obj = 200, result
            if isinstance(body_obj, (bytes, bytearray)):
                hdrs = dict(SECURITY_HEADERS)
                hdrs["Content-Type"] = "application/octet-stream"
                hdrs["Content-Length"] = str(len(body_obj))
                return status_code, hdrs, bytes(body_obj)
            if isinstance(body_obj, str):
                body_obj = body_obj.encode("utf-8")
                hdrs = dict(SECURITY_HEADERS)
                hdrs["Content-Type"] = "text/plain; charset=utf-8"
                hdrs["Content-Length"] = str(len(body_obj))
                return status_code, hdrs, body_obj
            # default json
            try:
                out = json.dumps(body_obj).encode("utf-8")
            except Exception:
                out = json.dumps({"error": {"code": "serialization_error", "message": "could not serialize response"}}).encode()
                status_code = 500
            hdrs = self._json_headers()
            hdrs["Content-Length"] = str(len(out))
            return status_code, hdrs, out
        # method not allowed?
        # if path matched but method not, return 405
        for (m, pattern, auth_mode, handler) in self._routes:
            if pattern.match(route_path):
                return 405, self._json_headers(), json.dumps({"error": {"code": "method_not_allowed", "message": "method not allowed"}}).encode()
        return 404, self._json_headers(), json.dumps({"error": {"code": "not_found", "message": "not found"}}).encode()

    def _json_headers(self):
        hdrs = dict(SECURITY_HEADERS)
        hdrs["Content-Type"] = "application/json; charset=utf-8"
        return hdrs

    # Phase 5 explicit handlers (override generic)
    def _h_create_programme(self, ctx):
        d = ctx["data"] or {}
        return 201, self.service.create_research_programme(
            ctx["actor_id"], (ctx["params"] or {}).get("org"), d.get("name"),
            d.get("slug"), d.get("description", ""), d.get("discipline"),
            d.get("objective"), d.get("status", "active"))

    def _h_list_programmes(self, ctx):
        return self.service.list_research_programmes(ctx["actor_id"], (ctx["params"] or {}).get("org"))

    def _h_get_programme(self, ctx):
        p = ctx["params"] or {}
        return self.service.get_research_programme(ctx["actor_id"], p.get("org"), p.get("programme"))

    def _h_update_programme(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        kwargs = {}
        for key in ("name", "description", "discipline", "objective", "status"):
            if key in d:
                kwargs[key] = d[key]
        return self.service.update_research_programme(ctx["actor_id"], p.get("org"), p.get("programme"), **kwargs)

    def _h_org_research(self, ctx):
        return self.service.get_org_research_workspace(ctx["actor_id"], (ctx["params"] or {}).get("org"))

    def _h_org_dashboard(self, ctx):
        return self.service.get_org_dashboard(ctx["actor_id"], (ctx["params"] or {}).get("org"))

    def _h_org_knowledge(self, ctx):
        p = ctx["params"] or {}
        q = ctx["query"] or {}
        return self.service.list_organization_knowledge(
            ctx["actor_id"], p.get("org"),
            self._q(q, "q"), self._q(q, "asset_type"),
            self._q(q, "validation_status"),
            self._qint(q, "limit", 20), self._qint(q, "offset", 0))

    def _h_create_project_relationship(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        return 201, self.service.create_project_relationship(
            ctx["actor_id"], p.get("project"), d.get("target_project"),
            d.get("relation_type", "related"))

    def _h_list_project_relationships(self, ctx):
        return self.service.list_project_relationships(ctx["actor_id"], (ctx["params"] or {}).get("project"))

    def _h_assign_project_programme(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        if d.get("clear"):
            return self.service.assign_project_programme(ctx["actor_id"], p.get("project"), None)
        return self.service.assign_project_programme(ctx["actor_id"], p.get("project"), d.get("programme_id"))

    def _h_create_milestone_project(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        return 201, self.service.create_milestone(
            ctx["actor_id"], d.get("title"), d.get("description", ""),
            project_reference=p.get("project"),
            status=d.get("status", "open"), due_date=d.get("due_date"),
            assignee_id=d.get("assignee_id"))

    def _h_list_project_milestones(self, ctx):
        p = ctx["params"] or {}
        q = ctx["query"] or {}
        return self.service.list_milestones(
            ctx["actor_id"], project_reference=p.get("project"),
            status=self._q(q, "status"))

    def _h_create_milestone_org(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        return 201, self.service.create_milestone(
            ctx["actor_id"], d.get("title"), d.get("description", ""),
            org_reference=p.get("org"),
            status=d.get("status", "open"), due_date=d.get("due_date"),
            assignee_id=d.get("assignee_id"))

    def _h_list_org_milestones(self, ctx):
        p = ctx["params"] or {}
        q = ctx["query"] or {}
        return self.service.list_milestones(
            ctx["actor_id"], org_reference=p.get("org"),
            status=self._q(q, "status"))

    def _h_update_milestone(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        kwargs = {}
        for key in ("title", "description", "status", "due_date"):
            if key in d:
                kwargs[key] = d[key]
        if "assignee_id" in d:
            kwargs["assignee_id"] = d["assignee_id"]
        return self.service.update_milestone(ctx["actor_id"], p.get("milestone_id"), **kwargs)

    def _h_add_task_dependency(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        return 201, self.service.add_task_dependency(
            ctx["actor_id"], p.get("task_id"), d.get("depends_on_task_id"))

    def _h_remove_task_dependency(self, ctx):
        p = ctx["params"] or {}
        return self.service.remove_task_dependency(
            ctx["actor_id"], p.get("task_id"), p.get("dep_id"))

    def _h_list_task_dependencies(self, ctx):
        return self.service.list_task_dependencies(ctx["actor_id"], (ctx["params"] or {}).get("task_id"))

    def _h_link_investigations(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        return 201, self.service.link_investigations(
            ctx["actor_id"], p.get("investigation_id"),
            d.get("target_investigation_id"), d.get("relation_type", "related"))

    def _h_list_investigation_links(self, ctx):
        return self.service.list_investigation_links(ctx["actor_id"], (ctx["params"] or {}).get("investigation_id"))

    def _h_recommend_investigations(self, ctx):
        return self.service.recommend_related_investigations(ctx["actor_id"], (ctx["params"] or {}).get("investigation_id"))

    def _h_download_file(self, ctx):
        p = ctx["params"] or {}
        result = self.service.download_file(ctx["actor_id"], p.get("file_id"))
        if isinstance(result, dict) and "content" in result and isinstance(result["content"], (bytes, bytearray)):
            raw = RawResponse(body=bytes(result["content"]),
                              content_type=result.get("content_type", "application/octet-stream"),
                              status=200)
            raw.headers["Content-Disposition"] = (
                "attachment; filename=\"%s\"" % _safe_filename_header(result.get("filename", "download")))
            return raw
        return 200, result

    def _h_create_artifact(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        content_bytes = None
        content_type = d.get("content_type")
        if d.get("content_base64"):
            import base64 as _b64
            try:
                content_bytes = _b64.b64decode(d["content_base64"], validate=True)
            except Exception:
                raise ValidationError("invalid base64 content")
        return 201, self.service.create_artifact(
            ctx["actor_id"], p.get("project"), d.get("artifact_type"),
            d.get("title"), d.get("description", ""),
            content_text=d.get("content_text"), filename=d.get("filename"),
            content_bytes=content_bytes, content_type=content_type,
            metadata=d.get("metadata"), change_message=d.get("change_message", ""))

    def _h_consolidate_investigations(self, ctx):
        d = ctx["data"] or {}
        return self.service.consolidate_investigations(ctx["actor_id"], d.get("investigation_ids", []))

    # Special handlers to pass programme_id and milestone_id
    def _h_create_project(self, ctx):
        d = ctx["data"] or {}
        kwargs = dict(
            name=d.get("name"), description=d.get("description", ""),
            visibility=d.get("visibility", "private"), org_id=d.get("org_id"),
            team_id=d.get("team_id"), category=d.get("category"),
            tags=d.get("tags"), slug=d.get("slug"))
        if "programme_id" in d:
            kwargs["programme_id"] = d.get("programme_id")
        return 201, self.service.create_project(ctx["actor_id"], **kwargs)

    def _h_run_workflow(self, ctx):
        d = ctx["data"] or {}
        domain = d.get("domain")
        if not isinstance(domain, str) or not domain:
            raise ValidationError("domain is required")
        seed = d.get("seed", 0)
        strategy = d.get("strategy", "all")
        n_candidates = d.get("n_candidates")
        budget = d.get("budget")
        tolerance = d.get("tolerance")
        parts = d.get("parts")
        try:
            result = run_domain_workflow(
                domain, parts=parts, seed=seed, n_candidates=n_candidates,
                budget=budget, tolerance=tolerance, strategy=strategy)
        except WorkflowError as exc:
            return 400, {"error": redact_text(str(exc))}
        project_reference = ctx["params"].get("project")
        config = {"seed": seed, "strategy": strategy}
        for key in ("n_candidates", "budget", "tolerance", "parts"):
            if d.get(key) is not None:
                config[key] = d[key]
        saved = self.service.save_problem_workflow(
            ctx["actor_id"], project_reference, result,
            domain=domain, config=config)
        stages = [
            {"id": s["id"], "title": s["title"], "status": s["status"],
             "best_candidate": s["best_candidate"]}
            for s in result["stages"]
        ]
        return 201, {
            "id": saved["id"],
            "workflow_id": result["workflow_id"],
            "validation": result["validation"],
            "stages": stages,
            "problem_name": result["problem_name"],
        }

    def _h_get_workflow(self, ctx):
        workflow_id = ctx["params"].get("workflow_id")
        row = self.service.get_problem_workflow(ctx["actor_id"], workflow_id)
        return 200, row

    def _h_share_problem_workflow(self, ctx):
        d = ctx["data"] or {}
        workflow_id = ctx["params"].get("workflow_id")
        user_id = d.get("user_id")
        if not isinstance(user_id, str) or not user_id:
            raise ValidationError("user_id is required")
        share = self.service.share_problem_workflow(
            ctx["actor_id"], workflow_id, user_id)
        return 201, share

    def _h_list_problem_workflow_shares(self, ctx):
        workflow_id = ctx["params"].get("workflow_id")
        shares = self.service.list_problem_workflow_shares(
            ctx["actor_id"], workflow_id)
        return 200, {"shares": shares}

    def _h_remove_problem_workflow_share(self, ctx):
        workflow_id = ctx["params"].get("workflow_id")
        user_id = ctx["params"].get("user_id")
        result = self.service.revoke_problem_workflow_share(
            ctx["actor_id"], workflow_id, user_id)
        return 200, result

    def _h_update_problem_workflow(self, ctx):
        d = ctx["data"] or {}
        p = ctx["params"] or {}
        workflow = self.service.set_problem_workflow_visibility(
            ctx["actor_id"], p.get("workflow_id"), d.get("visibility"))
        return 200, workflow

    def _h_publish_problem_workflow(self, ctx):
        d = ctx["data"] or {}
        workflow_id = ctx["params"].get("workflow_id")
        visibility = d.get("visibility")
        asset = self.service.publish_problem_workflow(
            ctx["actor_id"], workflow_id, visibility)
        return 201, asset

    def _h_create_workspace(self, ctx):
        d = ctx["data"] or {}
        p = ctx["params"] or {}
        organization_id = p.get("organization_id")
        name = d.get("name")
        if not isinstance(name, str) or not name:
            raise ValidationError("name is required")
        result = self.service.create_workspace(
            ctx["actor_id"], organization_id, name,
            d.get("description"), d.get("slug"))
        return 201, result

    def _h_list_workspaces(self, ctx):
        p = ctx["params"] or {}
        result = self.service.list_workspaces(
            ctx["actor_id"], p.get("organization_id"))
        return 200, result

    def _h_get_workspace(self, ctx):
        p = ctx["params"] or {}
        result = self.service.get_workspace(
            ctx["actor_id"], p.get("workspace_id"))
        return 200, result

    def _h_update_workspace(self, ctx):
        d = ctx["data"] or {}
        p = ctx["params"] or {}
        result = self.service.update_workspace(
            ctx["actor_id"], p.get("workspace_id"),
            d.get("name"), d.get("description"))
        return 200, result

    def _h_archive_workspace(self, ctx):
        p = ctx["params"] or {}
        self.service.archive_workspace(ctx["actor_id"], p.get("workspace_id"))
        return 200, {"archived": True}

    def _h_list_workspace_projects(self, ctx):
        p = ctx["params"] or {}
        result = self.service.list_workspace_projects(
            ctx["actor_id"], p.get("workspace_id"))
        return 200, result

    def _h_workspace_overview(self, ctx):
        p = ctx["params"] or {}
        result = self.service.workspace_overview(
            ctx["actor_id"], p.get("workspace_id"))
        return 200, result

    def _h_add_workspace_project(self, ctx):
        d = ctx["data"] or {}
        p = ctx["params"] or {}
        workspace_id = p.get("workspace_id")
        project_id = d.get("project_id")
        if not isinstance(project_id, str) or not project_id:
            raise ValidationError("project_id is required")
        result = self.service.add_workspace_project(
            ctx["actor_id"], workspace_id, project_id)
        return 201, result

    def _h_remove_workspace_project(self, ctx):
        p = ctx["params"] or {}
        result = self.service.remove_workspace_project(
            ctx["actor_id"], p.get("workspace_id"), p.get("project_id"))
        return 200, result

    def _h_create_investigation_record(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        result = self.service.create_investigation_record(
            ctx["actor_id"], p.get("project_id"),
            d.get("title"), d.get("question"),
            domain=d.get("domain"), description=d.get("description"),
            objectives=d.get("objectives"),
            lifecycle_state=d.get("lifecycle_state"))
        return 201, result

    def _h_list_investigation_records(self, ctx):
        p = ctx["params"] or {}
        q = ctx["query"] or {}
        result = self.service.list_investigation_records(
            ctx["actor_id"], p.get("project_id"),
            lifecycle_state=self._q(q, "lifecycle_state"),
            limit=self._qint(q, "limit", 20),
            offset=self._qint(q, "offset", 0))
        return 200, result

    def _h_get_investigation_record(self, ctx):
        p = ctx["params"] or {}
        result = self.service.get_investigation_record(
            ctx["actor_id"], p.get("record_id"))
        return 200, result

    def _h_update_investigation_record(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        kwargs = {}
        for key in ("title", "question", "domain", "description",
                    "objectives", "lifecycle_state"):
            if key in d:
                kwargs[key] = d[key]
        result = self.service.update_investigation_record(
            ctx["actor_id"], p.get("record_id"), **kwargs)
        return 200, result

    def _h_archive_investigation_record(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        result = self.service.archive_investigation_record(
            ctx["actor_id"], p.get("record_id"), reason=d.get("reason"))
        return 200, result

    def _h_transition_investigation_record(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        result = self.service.transition_investigation_record(
            p.get("investigation_id"), p.get("project_id"), ctx["actor_id"],
            d.get("to_state"), reason=d.get("reason"))
        return 200, result

    def _h_list_investigation_lifecycle_events(self, ctx):
        p = ctx["params"] or {}
        result = self.service.list_investigation_lifecycle_events(
            ctx["actor_id"], p.get("investigation_id"))
        return 200, result

    def _h_start_experiment_run(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        result = self.service.start_experiment_run(
            ctx["actor_id"], p.get("experiment_id"),
            adapter_id=d.get("adapter_id"),
            timeout_seconds=d.get("timeout_seconds"),
            parent_run_id=d.get("parent_run_id"))
        return 201, result

    def _h_list_experiment_runs(self, ctx):
        p = ctx["params"] or {}
        result = self.service.list_experiment_runs(
            ctx["actor_id"], p.get("experiment_id"))
        return 200, result

    def _h_get_experiment_run(self, ctx):
        p = ctx["params"] or {}
        result = self.service.get_experiment_run(
            ctx["actor_id"], p.get("run_id"))
        return 200, result

    @staticmethod
    def _validate_body(data, required=(), optional=()):
        if data is None:
            data = {}
        if not isinstance(data, dict):
            raise ValidationError("request body must be an object")
        allowed = set(required) | set(optional)
        unknown = sorted(k for k in data if k not in allowed)
        if unknown:
            raise ValidationError(
                "unknown body field: " + ", ".join(unknown))
        missing = [k for k in required if k not in data]
        if missing:
            raise ValidationError(
                "missing required body field: " + ", ".join(missing))
        return data

    def _qbool(self, q, key):
        value = self._q(q, key)
        if value is None:
            return False
        return str(value).strip().lower() in ("1", "true", "yes", "on")

    def _h_create_experiment(self, ctx):
        p = ctx["params"] or {}
        d = self._validate_body(
            ctx["data"],
            required=("investigation_id", "title"),
            optional=("objective", "hypothesis_id", "group_id",
                      "strategy", "execution_mode", "inputs", "parameters",
                      "constraints", "success_criteria", "metrics"))
        result = self.service.create_experiment(
            ctx["actor_id"], p.get("project_id"), d["investigation_id"],
            d["title"], objective=d.get("objective"),
            hypothesis_id=d.get("hypothesis_id"),
            group_id=d.get("group_id"),
            strategy=d.get("strategy", "manual"),
            execution_mode=d.get("execution_mode", "simulated"),
            inputs=d.get("inputs"), parameters=d.get("parameters"),
            constraints=d.get("constraints"),
            success_criteria=d.get("success_criteria"),
            metrics=d.get("metrics"))
        return 201, result

    def _h_list_experiments(self, ctx):
        p = ctx["params"] or {}
        q = ctx["query"] or {}
        result = self.service.list_experiments(
            ctx["actor_id"], p.get("project_id"),
            investigation_id=self._q(q, "investigation_id"),
            group_id=self._q(q, "group_id"),
            state=self._q(q, "state"),
            include_archived=self._qbool(q, "include_archived"))
        return 200, result

    def _h_get_experiment(self, ctx):
        p = ctx["params"] or {}
        result = self.service.get_experiment(
            ctx["actor_id"], p.get("experiment_id"))
        return 200, result

    def _h_update_experiment(self, ctx):
        p = ctx["params"] or {}
        allowed = ("title", "objective", "hypothesis_id", "group_id",
                   "strategy", "inputs", "parameters", "constraints",
                   "success_criteria", "metrics", "base_version")
        d = self._validate_body(ctx["data"], optional=allowed)
        kwargs = {k: v for k, v in d.items()}
        result = self.service.update_experiment(
            ctx["actor_id"], p.get("experiment_id"), **kwargs)
        return 200, result

    def _h_transition_experiment(self, ctx):
        p = ctx["params"] or {}
        d = self._validate_body(
            ctx["data"], required=("to_state",), optional=("reason",))
        result = self.service.transition_experiment(
            ctx["actor_id"], p.get("experiment_id"), d["to_state"],
            reason=d.get("reason"))
        return 200, result

    def _h_archive_experiment(self, ctx):
        p = ctx["params"] or {}
        d = self._validate_body(ctx["data"], required=("reason",))
        result = self.service.archive_experiment(
            ctx["actor_id"], p.get("experiment_id"), d["reason"])
        return 200, result

    def _h_list_experiment_state_events(self, ctx):
        p = ctx["params"] or {}
        result = self.service.list_experiment_state_events(
            ctx["actor_id"], p.get("experiment_id"))
        return 200, result

    def _h_add_experiment_dependency(self, ctx):
        p = ctx["params"] or {}
        d = self._validate_body(
            ctx["data"], required=("depends_on_id",))
        result = self.service.add_experiment_dependency(
            ctx["actor_id"], p.get("experiment_id"), d["depends_on_id"])
        return 201, result

    def _h_remove_experiment_dependency(self, ctx):
        p = ctx["params"] or {}
        result = self.service.remove_experiment_dependency(
            ctx["actor_id"], p.get("experiment_id"),
            p.get("depends_on_id"))
        return 200, result

    def _h_list_experiment_dependencies(self, ctx):
        p = ctx["params"] or {}
        result = self.service.list_experiment_dependencies(
            ctx["actor_id"], p.get("experiment_id"))
        return 200, result

    def _h_compare_experiment_runs(self, ctx):
        p = ctx["params"] or {}
        d = self._validate_body(
            ctx["data"], required=("run_ids",), optional=("metrics",))
        comparison = self.service.compare_experiment_runs(
            ctx["actor_id"], p.get("project_id"), d["run_ids"],
            metrics=d.get("metrics"))
        payload = dict(comparison)
        payload["report_markdown"] = \
            self.service.render_experiment_comparison_report(comparison)
        return 200, payload

    def _h_list_experiment_validations(self, ctx):
        p = ctx["params"] or {}
        result = self.service.list_experiment_validations(
            ctx["actor_id"], p.get("experiment_id"))
        return 200, result

    def _h_get_experiment_validation(self, ctx):
        p = ctx["params"] or {}
        result = self.service.get_experiment_validation(
            ctx["actor_id"], p.get("validation_id"))
        return 200, result

    def _h_record_human_review(self, ctx):
        p = ctx["params"] or {}
        d = self._validate_body(ctx["data"], optional=("notes",))
        result = self.service.record_human_review(
            ctx["actor_id"], p.get("validation_id"), notes=d.get("notes"))
        return 201, result

    def _h_record_independent_verification(self, ctx):
        p = ctx["params"] or {}
        d = self._validate_body(ctx["data"], optional=("notes",))
        result = self.service.record_independent_verification(
            ctx["actor_id"], p.get("validation_id"), notes=d.get("notes"))
        return 201, result

    def _h_link_run_evidence(self, ctx):
        p = ctx["params"] or {}
        d = self._validate_body(
            ctx["data"], required=("hypothesis_id", "relation"),
            optional=("note",))
        result = self.service.link_run_evidence(
            ctx["actor_id"], p.get("run_id"), d["hypothesis_id"],
            d["relation"], note=d.get("note"))
        return 201, result

    def _h_list_run_evidence(self, ctx):
        p = ctx["params"] or {}
        result = self.service.list_run_evidence(
            ctx["actor_id"], p.get("run_id"))
        return 200, result

    def _h_list_investigation_members(self, ctx):
        p = ctx["params"] or {}
        result = self.service.list_investigation_members(
            ctx["actor_id"], p.get("record_id"))
        return 200, result

    def _h_add_investigation_member(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        result = self.service.add_investigation_member(
            ctx["actor_id"], p.get("record_id"), d.get("user_id"),
            d.get("role", "contributor"))
        return 201, result

    def _h_remove_investigation_member(self, ctx):
        p = ctx["params"] or {}
        result = self.service.remove_investigation_member(
            ctx["actor_id"], p.get("record_id"), p.get("user_id"))
        return 200, result

    def _h_list_investigation_decisions(self, ctx):
        p = ctx["params"] or {}
        result = self.service.list_investigation_decisions(
            ctx["actor_id"], p.get("record_id"))
        return 200, result

    def _h_record_investigation_decision(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        result = self.service.record_investigation_decision(
            ctx["actor_id"], p.get("record_id"), d.get("summary"),
            d.get("rationale"))
        return 201, result

    def _h_get_investigation_decision(self, ctx):
        p = ctx["params"] or {}
        result = self.service.get_investigation_decision(
            ctx["actor_id"], p.get("record_id"), p.get("decision_id"))
        return 200, result

    def _h_list_investigation_refs(self, ctx):
        p = ctx["params"] or {}
        q = ctx["query"] or {}
        result = self.service.list_investigation_refs(
            ctx["actor_id"], p.get("record_id"),
            target_type=self._q(q, "target_type"))
        return 200, result

    def _h_add_investigation_ref(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        result = self.service.add_investigation_ref(
            ctx["actor_id"], p.get("record_id"), d.get("target_type"),
            d.get("target_id"), label=d.get("label"), note=d.get("note"))
        return 201, result

    def _h_remove_investigation_ref(self, ctx):
        p = ctx["params"] or {}
        result = self.service.remove_investigation_ref(
            ctx["actor_id"], p.get("record_id"), p.get("ref_id"))
        return 200, result

    def _h_promote_investigation_finding(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        result = self.service.promote_investigation_finding(
            ctx["actor_id"], p.get("record_id"), d.get("title"),
            asset_type=d.get("asset_type") or "research_finding",
            description=d.get("description") or "",
            content_text=d.get("content_text"),
            finding_id=d.get("finding_id"))
        return 201, result

    def _h_list_promoted_investigation_knowledge(self, ctx):
        p = ctx["params"] or {}
        result = self.service.list_promoted_investigation_knowledge(
            ctx["actor_id"], p.get("record_id"))
        return 200, result

    def _h_update_project(self, ctx):
        d = ctx["data"] or {}
        p = ctx["params"] or {}
        kwargs = {}
        for key in ("name", "description", "visibility", "category"):
            if key in d:
                kwargs[key] = d[key]
        if "tags" in d:
            kwargs["tags"] = d["tags"]
        if "team_id" in d:
            if d["team_id"] is None:
                kwargs["clear_team"] = True
            else:
                kwargs["team_id"] = d["team_id"]
        if "programme_id" in d:
            if d["programme_id"] is None:
                kwargs["clear_programme"] = True
            else:
                kwargs["programme_id"] = d["programme_id"]
        return self.service.update_project(ctx["actor_id"], p.get("project"), **kwargs)

    def _h_create_task(self, ctx):
        d = ctx["data"] or {}
        p = ctx["params"] or {}
        return 201, self.service.create_task(
            ctx["actor_id"], p.get("project"), d.get("title"),
            d.get("description", ""), d.get("assignee_id"),
            d.get("milestone_id"))

    def _h_update_task(self, ctx):
        d = ctx["data"] or {}
        p = ctx["params"] or {}
        kwargs = {}
        for key in ("title", "description", "status"):
            if key in d:
                kwargs[key] = d[key]
        if "assignee_id" in d:
            kwargs["assignee_id"] = d["assignee_id"]
        if "milestone_id" in d:
            kwargs["milestone_id"] = d["milestone_id"]
        return self.service.update_task(ctx["actor_id"], p.get("task_id"), **kwargs)

    def _h_mfa_enroll(self, ctx):
        return 200, self.service.mfa_enroll_start(ctx.get("actor_id"))

    def _h_mfa_enroll_confirm(self, ctx):
        d = ctx.get("data") or {}
        return 200, self.service.mfa_enroll_confirm(
            ctx.get("actor_id"), d.get("code"))

    def _h_mfa_verify(self, ctx):
        d = ctx.get("data") or {}
        return 200, self.service.verify_mfa_challenge(
            d.get("challenge"), d.get("code"))

    def _h_mfa_disable(self, ctx):
        d = ctx.get("data") or {}
        return 200, self.service.disable_mfa(
            ctx.get("actor_id"), d.get("password"), d.get("code"))

    def _h_request_email_verification(self, ctx):
        return 200, self.service.request_email_verification(ctx.get("actor_id"))

    def _h_confirm_email_verification(self, ctx):
        d = ctx.get("data") or {}
        return 200, self.service.verify_email(d.get("token"))

    def _h_logout(self, ctx):
        headers = ctx.get("headers") or {}
        token = None
        for key, val in headers.items():
            if key.lower() == "authorization" and isinstance(val, str) and val.lower().startswith("bearer "):
                token = val[7:].strip()
        return self.service.logout(token)

    def _h_me(self, ctx):
        headers = ctx.get("headers") or {}
        token = None
        for key, val in headers.items():
            if key.lower() == "authorization" and isinstance(val, str) and val.lower().startswith("bearer "):
                token = val[7:].strip()
        user = self.service.authenticate(token)
        data = public_user(user)
        data["is_self"] = True
        return 200, {"user": data}

    def _h_org_dashboard(self, ctx):
        return self.service.get_org_dashboard(ctx["actor_id"], (ctx["params"] or {}).get("org"))

    def _h_org_knowledge(self, ctx):
        p = ctx["params"] or {}
        q = ctx["query"] or {}
        return self.service.list_organization_knowledge(
            ctx["actor_id"], p.get("org"),
            self._q(q, "q"), self._q(q, "asset_type"),
            self._q(q, "validation_status"),
            self._qint(q, "limit", 20), self._qint(q, "offset", 0))

    def _h_create_project_relationship(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        return 201, self.service.create_project_relationship(
            ctx["actor_id"], p.get("project"), d.get("target_project"),
            d.get("relation_type", "related"))

    def _h_list_project_relationships(self, ctx):
        return self.service.list_project_relationships(ctx["actor_id"], (ctx["params"] or {}).get("project"))

    def _h_assign_project_programme(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        if d.get("clear"):
            return self.service.assign_project_programme(ctx["actor_id"], p.get("project"), None)
        return self.service.assign_project_programme(ctx["actor_id"], p.get("project"), d.get("programme_id"))

    def _h_create_milestone_project(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        return 201, self.service.create_milestone(
            ctx["actor_id"], d.get("title"), d.get("description", ""),
            project_reference=p.get("project"),
            status=d.get("status", "open"), due_date=d.get("due_date"),
            assignee_id=d.get("assignee_id"))

    def _h_list_project_milestones(self, ctx):
        p = ctx["params"] or {}
        q = ctx["query"] or {}
        return self.service.list_milestones(
            ctx["actor_id"], project_reference=p.get("project"),
            status=self._q(q, "status"))

    def _h_create_milestone_org(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        return 201, self.service.create_milestone(
            ctx["actor_id"], d.get("title"), d.get("description", ""),
            org_reference=p.get("org"),
            status=d.get("status", "open"), due_date=d.get("due_date"),
            assignee_id=d.get("assignee_id"))

    def _h_list_org_milestones(self, ctx):
        p = ctx["params"] or {}
        q = ctx["query"] or {}
        return self.service.list_milestones(
            ctx["actor_id"], org_reference=p.get("org"),
            status=self._q(q, "status"))

    def _h_update_milestone(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        kwargs = {}
        for key in ("title", "description", "status", "due_date"):
            if key in d:
                kwargs[key] = d[key]
        if "assignee_id" in d:
            kwargs["assignee_id"] = d["assignee_id"]
        return self.service.update_milestone(ctx["actor_id"], p.get("milestone_id"), **kwargs)

    def _h_add_task_dependency(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        return 201, self.service.add_task_dependency(
            ctx["actor_id"], p.get("task_id"), d.get("depends_on_task_id"))

    def _h_remove_task_dependency(self, ctx):
        p = ctx["params"] or {}
        return self.service.remove_task_dependency(
            ctx["actor_id"], p.get("task_id"), p.get("dep_id"))

    def _h_list_task_dependencies(self, ctx):
        return self.service.list_task_dependencies(ctx["actor_id"], (ctx["params"] or {}).get("task_id"))

    def _h_link_investigations(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        return 201, self.service.link_investigations(
            ctx["actor_id"], p.get("investigation_id"),
            d.get("target_investigation_id"), d.get("relation_type", "related"))

    def _h_list_investigation_links(self, ctx):
        return self.service.list_investigation_links(ctx["actor_id"], (ctx["params"] or {}).get("investigation_id"))

    def _h_recommend_investigations(self, ctx):
        return self.service.recommend_related_investigations(ctx["actor_id"], (ctx["params"] or {}).get("investigation_id"))

    def _h_download_file(self, ctx):
        p = ctx["params"] or {}
        result = self.service.download_file(ctx["actor_id"], p.get("file_id"))
        if isinstance(result, dict) and "content" in result and isinstance(result["content"], (bytes, bytearray)):
            raw = RawResponse(body=bytes(result["content"]),
                              content_type=result.get("content_type", "application/octet-stream"),
                              status=200)
            raw.headers["Content-Disposition"] = (
                "attachment; filename=\"%s\"" % _safe_filename_header(result.get("filename", "download")))
            return raw
        return 200, result

    def _h_create_artifact(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        content_bytes = None
        content_type = d.get("content_type")
        if d.get("content_base64"):
            import base64 as _b64
            try:
                content_bytes = _b64.b64decode(d["content_base64"], validate=True)
            except Exception:
                raise ValidationError("invalid base64 content")
        return 201, self.service.create_artifact(
            ctx["actor_id"], p.get("project"), d.get("artifact_type"),
            d.get("title"), d.get("description", ""),
            content_text=d.get("content_text"), filename=d.get("filename"),
            content_bytes=content_bytes, content_type=content_type,
            metadata=d.get("metadata"), change_message=d.get("change_message", ""))

    def _h_consolidate_investigations(self, ctx):
        d = ctx["data"] or {}
        return self.service.consolidate_investigations(ctx["actor_id"], d.get("investigation_ids", []))

    # Special handlers to pass programme_id and milestone_id
    def _h_create_project(self, ctx):
        d = ctx["data"] or {}
        kwargs = dict(
            name=d.get("name"), description=d.get("description", ""),
            visibility=d.get("visibility", "private"), org_id=d.get("org_id"),
            team_id=d.get("team_id"), category=d.get("category"),
            tags=d.get("tags"), slug=d.get("slug"))
        if "programme_id" in d:
            kwargs["programme_id"] = d.get("programme_id")
        return 201, self.service.create_project(ctx["actor_id"], **kwargs)

    def _h_run_workflow(self, ctx):
        d = ctx["data"] or {}
        domain = d.get("domain")
        if not isinstance(domain, str) or not domain:
            raise ValidationError("domain is required")
        seed = d.get("seed", 0)
        strategy = d.get("strategy", "all")
        n_candidates = d.get("n_candidates")
        budget = d.get("budget")
        tolerance = d.get("tolerance")
        parts = d.get("parts")
        try:
            result = run_domain_workflow(
                domain, parts=parts, seed=seed, n_candidates=n_candidates,
                budget=budget, tolerance=tolerance, strategy=strategy)
        except WorkflowError as exc:
            return 400, {"error": redact_text(str(exc))}
        project_reference = ctx["params"].get("project")
        config = {"seed": seed, "strategy": strategy}
        for key in ("n_candidates", "budget", "tolerance", "parts"):
            if d.get(key) is not None:
                config[key] = d[key]
        saved = self.service.save_problem_workflow(
            ctx["actor_id"], project_reference, result,
            domain=domain, config=config)
        stages = [
            {"id": s["id"], "title": s["title"], "status": s["status"],
             "best_candidate": s["best_candidate"]}
            for s in result["stages"]
        ]
        return 201, {
            "id": saved["id"],
            "workflow_id": result["workflow_id"],
            "validation": result["validation"],
            "stages": stages,
            "problem_name": result["problem_name"],
        }

    def _h_get_workflow(self, ctx):
        workflow_id = ctx["params"].get("workflow_id")
        row = self.service.get_problem_workflow(ctx["actor_id"], workflow_id)
        return 200, row

    def _h_share_problem_workflow(self, ctx):
        d = ctx["data"] or {}
        workflow_id = ctx["params"].get("workflow_id")
        user_id = d.get("user_id")
        if not isinstance(user_id, str) or not user_id:
            raise ValidationError("user_id is required")
        share = self.service.share_problem_workflow(
            ctx["actor_id"], workflow_id, user_id)
        return 201, share

    def _h_list_problem_workflow_shares(self, ctx):
        workflow_id = ctx["params"].get("workflow_id")
        shares = self.service.list_problem_workflow_shares(
            ctx["actor_id"], workflow_id)
        return 200, {"shares": shares}

    def _h_remove_problem_workflow_share(self, ctx):
        workflow_id = ctx["params"].get("workflow_id")
        user_id = ctx["params"].get("user_id")
        result = self.service.revoke_problem_workflow_share(
            ctx["actor_id"], workflow_id, user_id)
        return 200, result

    def _h_update_problem_workflow(self, ctx):
        d = ctx["data"] or {}
        p = ctx["params"] or {}
        workflow = self.service.set_problem_workflow_visibility(
            ctx["actor_id"], p.get("workflow_id"), d.get("visibility"))
        return 200, workflow

    def _h_publish_problem_workflow(self, ctx):
        d = ctx["data"] or {}
        workflow_id = ctx["params"].get("workflow_id")
        visibility = d.get("visibility")
        asset = self.service.publish_problem_workflow(
            ctx["actor_id"], workflow_id, visibility)
        return 201, asset

    def _h_create_workspace(self, ctx):
        d = ctx["data"] or {}
        p = ctx["params"] or {}
        organization_id = p.get("organization_id")
        name = d.get("name")
        if not isinstance(name, str) or not name:
            raise ValidationError("name is required")
        result = self.service.create_workspace(
            ctx["actor_id"], organization_id, name,
            d.get("description"), d.get("slug"))
        return 201, result

    def _h_list_workspaces(self, ctx):
        p = ctx["params"] or {}
        result = self.service.list_workspaces(
            ctx["actor_id"], p.get("organization_id"))
        return 200, result

    def _h_get_workspace(self, ctx):
        p = ctx["params"] or {}
        result = self.service.get_workspace(
            ctx["actor_id"], p.get("workspace_id"))
        return 200, result

    def _h_update_workspace(self, ctx):
        d = ctx["data"] or {}
        p = ctx["params"] or {}
        result = self.service.update_workspace(
            ctx["actor_id"], p.get("workspace_id"),
            d.get("name"), d.get("description"))
        return 200, result

    def _h_archive_workspace(self, ctx):
        p = ctx["params"] or {}
        self.service.archive_workspace(ctx["actor_id"], p.get("workspace_id"))
        return 200, {"archived": True}

    def _h_list_workspace_projects(self, ctx):
        p = ctx["params"] or {}
        result = self.service.list_workspace_projects(
            ctx["actor_id"], p.get("workspace_id"))
        return 200, result

    def _h_workspace_overview(self, ctx):
        p = ctx["params"] or {}
        result = self.service.workspace_overview(
            ctx["actor_id"], p.get("workspace_id"))
        return 200, result

    def _h_add_workspace_project(self, ctx):
        d = ctx["data"] or {}
        p = ctx["params"] or {}
        workspace_id = p.get("workspace_id")
        project_id = d.get("project_id")
        if not isinstance(project_id, str) or not project_id:
            raise ValidationError("project_id is required")
        result = self.service.add_workspace_project(
            ctx["actor_id"], workspace_id, project_id)
        return 201, result

    def _h_remove_workspace_project(self, ctx):
        p = ctx["params"] or {}
        result = self.service.remove_workspace_project(
            ctx["actor_id"], p.get("workspace_id"), p.get("project_id"))
        return 200, result

    def _h_create_investigation_record(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        result = self.service.create_investigation_record(
            ctx["actor_id"], p.get("project_id"),
            d.get("title"), d.get("question"),
            domain=d.get("domain"), description=d.get("description"),
            objectives=d.get("objectives"),
            lifecycle_state=d.get("lifecycle_state"))
        return 201, result

    def _h_list_investigation_records(self, ctx):
        p = ctx["params"] or {}
        q = ctx["query"] or {}
        result = self.service.list_investigation_records(
            ctx["actor_id"], p.get("project_id"),
            lifecycle_state=self._q(q, "lifecycle_state"),
            limit=self._qint(q, "limit", 20),
            offset=self._qint(q, "offset", 0))
        return 200, result

    def _h_get_investigation_record(self, ctx):
        p = ctx["params"] or {}
        result = self.service.get_investigation_record(
            ctx["actor_id"], p.get("record_id"))
        return 200, result

    def _h_update_investigation_record(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        kwargs = {}
        for key in ("title", "question", "domain", "description",
                    "objectives", "lifecycle_state"):
            if key in d:
                kwargs[key] = d[key]
        result = self.service.update_investigation_record(
            ctx["actor_id"], p.get("record_id"), **kwargs)
        return 200, result

    def _h_archive_investigation_record(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        result = self.service.archive_investigation_record(
            ctx["actor_id"], p.get("record_id"), reason=d.get("reason"))
        return 200, result

    def _h_transition_investigation_record(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        result = self.service.transition_investigation_record(
            p.get("investigation_id"), p.get("project_id"), ctx["actor_id"],
            d.get("to_state"), reason=d.get("reason"))
        return 200, result

    def _h_list_investigation_lifecycle_events(self, ctx):
        p = ctx["params"] or {}
        result = self.service.list_investigation_lifecycle_events(
            ctx["actor_id"], p.get("investigation_id"))
        return 200, result

    def _h_start_experiment_run(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        result = self.service.start_experiment_run(
            ctx["actor_id"], p.get("experiment_id"),
            adapter_id=d.get("adapter_id"),
            timeout_seconds=d.get("timeout_seconds"),
            parent_run_id=d.get("parent_run_id"))
        return 201, result

    def _h_list_experiment_runs(self, ctx):
        p = ctx["params"] or {}
        result = self.service.list_experiment_runs(
            ctx["actor_id"], p.get("experiment_id"))
        return 200, result

    def _h_get_experiment_run(self, ctx):
        p = ctx["params"] or {}
        result = self.service.get_experiment_run(
            ctx["actor_id"], p.get("run_id"))
        return 200, result

    @staticmethod
    def _validate_body(data, required=(), optional=()):
        if data is None:
            data = {}
        if not isinstance(data, dict):
            raise ValidationError("request body must be an object")
        allowed = set(required) | set(optional)
        unknown = sorted(k for k in data if k not in allowed)
        if unknown:
            raise ValidationError(
                "unknown body field: " + ", ".join(unknown))
        missing = [k for k in required if k not in data]
        if missing:
            raise ValidationError(
                "missing required body field: " + ", ".join(missing))
        return data

    def _qbool(self, q, key):
        value = self._q(q, key)
        if value is None:
            return False
        return str(value).strip().lower() in ("1", "true", "yes", "on")

    def _h_create_experiment(self, ctx):
        p = ctx["params"] or {}
        d = self._validate_body(
            ctx["data"],
            required=("investigation_id", "title"),
            optional=("objective", "hypothesis_id", "group_id",
                      "strategy", "execution_mode", "inputs", "parameters",
                      "constraints", "success_criteria", "metrics"))
        result = self.service.create_experiment(
            ctx["actor_id"], p.get("project_id"), d["investigation_id"],
            d["title"], objective=d.get("objective"),
            hypothesis_id=d.get("hypothesis_id"),
            group_id=d.get("group_id"),
            strategy=d.get("strategy", "manual"),
            execution_mode=d.get("execution_mode", "simulated"),
            inputs=d.get("inputs"), parameters=d.get("parameters"),
            constraints=d.get("constraints"),
            success_criteria=d.get("success_criteria"),
            metrics=d.get("metrics"))
        return 201, result

    def _h_list_experiments(self, ctx):
        p = ctx["params"] or {}
        q = ctx["query"] or {}
        result = self.service.list_experiments(
            ctx["actor_id"], p.get("project_id"),
            investigation_id=self._q(q, "investigation_id"),
            group_id=self._q(q, "group_id"),
            state=self._q(q, "state"),
            include_archived=self._qbool(q, "include_archived"))
        return 200, result

    def _h_get_experiment(self, ctx):
        p = ctx["params"] or {}
        result = self.service.get_experiment(
            ctx["actor_id"], p.get("experiment_id"))
        return 200, result

    def _h_update_experiment(self, ctx):
        p = ctx["params"] or {}
        allowed = ("title", "objective", "hypothesis_id", "group_id",
                   "strategy", "inputs", "parameters", "constraints",
                   "success_criteria", "metrics", "base_version")
        d = self._validate_body(ctx["data"], optional=allowed)
        kwargs = {k: v for k, v in d.items()}
        result = self.service.update_experiment(
            ctx["actor_id"], p.get("experiment_id"), **kwargs)
        return 200, result

    def _h_transition_experiment(self, ctx):
        p = ctx["params"] or {}
        d = self._validate_body(
            ctx["data"], required=("to_state",), optional=("reason",))
        result = self.service.transition_experiment(
            ctx["actor_id"], p.get("experiment_id"), d["to_state"],
            reason=d.get("reason"))
        return 200, result

    def _h_archive_experiment(self, ctx):
        p = ctx["params"] or {}
        d = self._validate_body(ctx["data"], required=("reason",))
        result = self.service.archive_experiment(
            ctx["actor_id"], p.get("experiment_id"), d["reason"])
        return 200, result

    def _h_list_experiment_state_events(self, ctx):
        p = ctx["params"] or {}
        result = self.service.list_experiment_state_events(
            ctx["actor_id"], p.get("experiment_id"))
        return 200, result

    def _h_add_experiment_dependency(self, ctx):
        p = ctx["params"] or {}
        d = self._validate_body(
            ctx["data"], required=("depends_on_id",))
        result = self.service.add_experiment_dependency(
            ctx["actor_id"], p.get("experiment_id"), d["depends_on_id"])
        return 201, result

    def _h_remove_experiment_dependency(self, ctx):
        p = ctx["params"] or {}
        result = self.service.remove_experiment_dependency(
            ctx["actor_id"], p.get("experiment_id"),
            p.get("depends_on_id"))
        return 200, result

    def _h_list_experiment_dependencies(self, ctx):
        p = ctx["params"] or {}
        result = self.service.list_experiment_dependencies(
            ctx["actor_id"], p.get("experiment_id"))
        return 200, result

    def _h_compare_experiment_runs(self, ctx):
        p = ctx["params"] or {}
        d = self._validate_body(
            ctx["data"], required=("run_ids",), optional=("metrics",))
        comparison = self.service.compare_experiment_runs(
            ctx["actor_id"], p.get("project_id"), d["run_ids"],
            metrics=d.get("metrics"))
        payload = dict(comparison)
        payload["report_markdown"] = \
            self.service.render_experiment_comparison_report(comparison)
        return 200, payload

    def _h_list_experiment_validations(self, ctx):
        p = ctx["params"] or {}
        result = self.service.list_experiment_validations(
            ctx["actor_id"], p.get("experiment_id"))
        return 200, result

    def _h_get_experiment_validation(self, ctx):
        p = ctx["params"] or {}
        result = self.service.get_experiment_validation(
            ctx["actor_id"], p.get("validation_id"))
        return 200, result

    def _h_record_human_review(self, ctx):
        p = ctx["params"] or {}
        d = self._validate_body(ctx["data"], optional=("notes",))
        result = self.service.record_human_review(
            ctx["actor_id"], p.get("validation_id"), notes=d.get("notes"))
        return 201, result

    def _h_record_independent_verification(self, ctx):
        p = ctx["params"] or {}
        d = self._validate_body(ctx["data"], optional=("notes",))
        result = self.service.record_independent_verification(
            ctx["actor_id"], p.get("validation_id"), notes=d.get("notes"))
        return 201, result

    def _h_link_run_evidence(self, ctx):
        p = ctx["params"] or {}
        d = self._validate_body(
            ctx["data"], required=("hypothesis_id", "relation"),
            optional=("note",))
        result = self.service.link_run_evidence(
            ctx["actor_id"], p.get("run_id"), d["hypothesis_id"],
            d["relation"], note=d.get("note"))
        return 201, result

    def _h_list_run_evidence(self, ctx):
        p = ctx["params"] or {}
        result = self.service.list_run_evidence(
            ctx["actor_id"], p.get("run_id"))
        return 200, result

    def _h_list_investigation_members(self, ctx):
        p = ctx["params"] or {}
        result = self.service.list_investigation_members(
            ctx["actor_id"], p.get("record_id"))
        return 200, result

    def _h_add_investigation_member(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        result = self.service.add_investigation_member(
            ctx["actor_id"], p.get("record_id"), d.get("user_id"),
            d.get("role", "contributor"))
        return 201, result

    def _h_remove_investigation_member(self, ctx):
        p = ctx["params"] or {}
        result = self.service.remove_investigation_member(
            ctx["actor_id"], p.get("record_id"), p.get("user_id"))
        return 200, result

    def _h_list_investigation_decisions(self, ctx):
        p = ctx["params"] or {}
        result = self.service.list_investigation_decisions(
            ctx["actor_id"], p.get("record_id"))
        return 200, result

    def _h_record_investigation_decision(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        result = self.service.record_investigation_decision(
            ctx["actor_id"], p.get("record_id"), d.get("summary"),
            d.get("rationale"))
        return 201, result

    def _h_get_investigation_decision(self, ctx):
        p = ctx["params"] or {}
        result = self.service.get_investigation_decision(
            ctx["actor_id"], p.get("record_id"), p.get("decision_id"))
        return 200, result

    def _h_list_investigation_refs(self, ctx):
        p = ctx["params"] or {}
        q = ctx["query"] or {}
        result = self.service.list_investigation_refs(
            ctx["actor_id"], p.get("record_id"),
            target_type=self._q(q, "target_type"))
        return 200, result

    def _h_add_investigation_ref(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        result = self.service.add_investigation_ref(
            ctx["actor_id"], p.get("record_id"), d.get("target_type"),
            d.get("target_id"), label=d.get("label"), note=d.get("note"))
        return 201, result

    def _h_remove_investigation_ref(self, ctx):
        p = ctx["params"] or {}
        result = self.service.remove_investigation_ref(
            ctx["actor_id"], p.get("record_id"), p.get("ref_id"))
        return 200, result

    def _h_promote_investigation_finding(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        result = self.service.promote_investigation_finding(
            ctx["actor_id"], p.get("record_id"), d.get("title"),
            asset_type=d.get("asset_type") or "research_finding",
            description=d.get("description") or "",
            content_text=d.get("content_text"),
            finding_id=d.get("finding_id"))
        return 201, result

    def _h_list_promoted_investigation_knowledge(self, ctx):
        p = ctx["params"] or {}
        result = self.service.list_promoted_investigation_knowledge(
            ctx["actor_id"], p.get("record_id"))
        return 200, result

    def _h_update_project(self, ctx):
        d = ctx["data"] or {}
        p = ctx["params"] or {}
        kwargs = {}
        for key in ("name", "description", "visibility", "category"):
            if key in d:
                kwargs[key] = d[key]
        if "tags" in d:
            kwargs["tags"] = d["tags"]
        if "team_id" in d:
            if d["team_id"] is None:
                kwargs["clear_team"] = True
            else:
                kwargs["team_id"] = d["team_id"]
        if "programme_id" in d:
            if d["programme_id"] is None:
                kwargs["clear_programme"] = True
            else:
                kwargs["programme_id"] = d["programme_id"]
        return self.service.update_project(ctx["actor_id"], p.get("project"), **kwargs)

    def _h_create_task(self, ctx):
        d = ctx["data"] or {}
        p = ctx["params"] or {}
        return 201, self.service.create_task(
            ctx["actor_id"], p.get("project"), d.get("title"),
            d.get("description", ""), d.get("assignee_id"),
            d.get("milestone_id"))

    def _h_update_task(self, ctx):
        d = ctx["data"] or {}
        p = ctx["params"] or {}
        kwargs = {}
        for key in ("title", "description", "status"):
            if key in d:
                kwargs[key] = d[key]
        if "assignee_id" in d:
            kwargs["assignee_id"] = d["assignee_id"]
        if "milestone_id" in d:
            kwargs["milestone_id"] = d["milestone_id"]
        return self.service.update_task(ctx["actor_id"], p.get("task_id"), **kwargs)

    def _h_mfa_enroll(self, ctx):
        return 200, self.service.mfa_enroll_start(ctx.get("actor_id"))

    def _h_mfa_enroll_confirm(self, ctx):
        d = ctx.get("data") or {}
        return 200, self.service.mfa_enroll_confirm(
            ctx.get("actor_id"), d.get("code"))

    def _h_mfa_verify(self, ctx):
        d = ctx.get("data") or {}
        return 200, self.service.verify_mfa_challenge(
            d.get("challenge"), d.get("code"))

    def _h_mfa_disable(self, ctx):
        d = ctx.get("data") or {}
        return 200, self.service.disable_mfa(
            ctx.get("actor_id"), d.get("password"), d.get("code"))

    def _h_request_email_verification(self, ctx):
        return 200, self.service.request_email_verification(ctx.get("actor_id"))

    def _h_confirm_email_verification(self, ctx):
        d = ctx.get("data") or {}
        return 200, self.service.verify_email(d.get("token"))

    def _h_logout(self, ctx):
        headers = ctx.get("headers") or {}
        token = None
        for key, val in headers.items():
            if key.lower() == "authorization" and isinstance(val, str) and val.lower().startswith("bearer "):
                token = val[7:].strip()
        return self.service.logout(token)

    def _h_me(self, ctx):
        headers = ctx.get("headers") or {}
        token = None
        for key, val in headers.items():
            if key.lower() == "authorization" and isinstance(val, str) and val.lower().startswith("bearer "):
                token = val[7:].strip()
        user = self.service.authenticate(token)
        data = public_user(user)
        data["is_self"] = True
        return 200, {"user": data}

    def _h_dashboard(self, ctx):
        actor_id = ctx["actor_id"]
        errors = []
        q = ctx.get("query") or {}
        rng = (q.get("range") or "7d").lower()
        if rng not in ("24h", "7d", "30d"):
            return 400, {"error": {"code": "validation_error", "message": "invalid range"}}
        import time
        now = time.time()
        if rng == "24h":
            since = now - 24 * 3600
        elif rng == "30d":
            since = now - 30 * 24 * 3600
        else:
            since = now - 7 * 24 * 3600
        since_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(since))
        with self.service.db.transaction() as conn:
            # projects visible to this user (owned)
            projects = conn.execute(
                "SELECT COUNT(*) AS n FROM projects WHERE owner_id = ?",
                (actor_id,)).fetchone()["n"]
            # organisations and members
            orgs = conn.execute(
                "SELECT COUNT(*) AS n FROM organizations WHERE owner_id = ?",
                (actor_id,)).fetchone()["n"]
            members = conn.execute(
                "SELECT COUNT(*) AS n FROM organization_members WHERE user_id = ?",
                (actor_id,)).fetchone()["n"]
            # executions in range
            execs = conn.execute(
                "SELECT we.status, we.started_at, we.finished_at FROM workflow_executions we "
                "JOIN projects p ON p.id = we.project_id "
                "WHERE p.owner_id = ? AND we.created_at >= ?",
                (actor_id, since_iso)).fetchall()
            by_status = {}
            durations = []
            for row in execs:
                st = row["status"]
                by_status[st] = by_status.get(st, 0) + 1
                if row["started_at"] and row["finished_at"]:
                    try:
                        import datetime
                        s = datetime.datetime.fromisoformat(row["started_at"].replace("Z", "+00:00"))
                        f = datetime.datetime.fromisoformat(row["finished_at"].replace("Z", "+00:00"))
                        durations.append((f - s).total_seconds())
                    except (sqlite3.Error, KeyError):
                        pass
            total_exec = len(execs)
            failed = by_status.get("failed", 0)
            failure_rate = (failed / total_exec) if total_exec else 0.0
            if durations:
                durations_sorted = sorted(durations)
                median = durations_sorted[len(durations_sorted) // 2]
                p95_idx = max(0, int(len(durations_sorted) * 0.95) - 1)
                p95 = durations_sorted[p95_idx]
                duration_reason = None
            else:
                median = None
                p95 = None
                duration_reason = "no duration rows"
            # last 20 audit events
            audit_error = None
            try:
                audits = conn.execute(
                    "SELECT id, actor_id, action, created_at, summary FROM activity_events "
                    "ORDER BY created_at DESC LIMIT 20").fetchall()
                audit_list = [dict(r) for r in audits]
            except (sqlite3.Error, KeyError) as e:
                audit_list = []
                audit_error = str(e)
                errors.append("activity_events: " + str(e))
            # pending items
            failed_execs = conn.execute(
                "SELECT we.id FROM workflow_executions we JOIN projects p ON p.id = we.project_id "
                "WHERE p.owner_id = ? AND we.status = 'failed' LIMIT 20", (actor_id,)).fetchall()
            try:
                urow = conn.execute("SELECT email_verified FROM users WHERE id = ?", (actor_id,)).fetchone()
                unverified = (urow is None) or (not urow["email_verified"])
            except (sqlite3.Error, KeyError):
                unverified = False
            pending = {
                "failed_executions": [r["id"] for r in failed_execs],
                "unverified_email": bool(unverified),
            }
        # plan usage
        try:
            op_used = conn.execute(
                "SELECT COUNT(*) AS n FROM workflow_executions we JOIN projects p ON p.id = we.project_id "
                "WHERE p.owner_id = ? AND we.created_at >= ?", (actor_id, time.strftime("%Y-%m-01T00:00:00Z", time.gmtime()))).fetchone()["n"]
        except (sqlite3.Error, KeyError) as e:
            op_used = 0
            errors.append("workflow_executions: " + str(e))
        try:
            ak_used = conn.execute(
                "SELECT COUNT(*) AS n FROM api_keys WHERE user_id = ?", (actor_id,)).fetchone()["n"]
        except (sqlite3.Error, KeyError) as e:
            ak_used = 0
            errors.append("api_keys: " + str(e))
        try:
            seat_used = conn.execute(
                "SELECT COUNT(*) AS n FROM organization_members WHERE user_id = ?", (actor_id,)).fetchone()["n"]
        except (sqlite3.Error, KeyError) as e:
            seat_used = 0
            errors.append("organization_members: " + str(e))
        # storage and db size
        storage_size = 0
        storage_dir = getattr(self.service, "storage_dir", None)
        if storage_dir:
            for root, _, files in os.walk(storage_dir):
                for fn in files:
                    try:
                        storage_size += os.path.getsize(os.path.join(root, fn))
                    except OSError:
                        pass
        db_size = 0
        try:
            db_size = os.path.getsize(self.service.db.path)
        except OSError:
            pass
        # plan usage
        plan = None
        try:
            from chaosmind.collab import plans as _plans
            plan = _plans.get_plan(self.service.db)
        except (sqlite3.Error, KeyError):
            plan = None
        limits = (plan or {}).get("limits", {}) if plan else {}
        plan_usage = {
            "operations_used": op_used if "op_used" in locals() else 0,
            "operations_limit": limits.get("operations_per_month") or limits.get("max_operations_per_month"),
            "seats_used": (seat_used if "seat_used" in locals() else 0) + 1,
            "seats_limit": limits.get("seats") or limits.get("max_seats"),
            "api_keys_used": ak_used if "ak_used" in locals() else 0,
            "api_keys_limit": limits.get("api_keys") or limits.get("max_api_keys"),
        }
        # plan limit reached check
        try:
            plan_limit_reached = False
            if plan:
                usage = plan.get("usage", {})
                limits = plan.get("limits", {})
                if limits.get("operations_per_month") and usage.get("operations_this_month", 0) >= limits["operations_per_month"]:
                    plan_limit_reached = True
            pending["plan_limit_reached"] = plan_limit_reached
        except (sqlite3.Error, KeyError):
            pending["plan_limit_reached"] = False
        return 200, {
            "range": rng,
            "counts": {
                "projects": projects,
                "executions": total_exec,
                "organisations": orgs,
                "members": members,
            },
            "executions_by_status": by_status,
            "failure_rate": failure_rate,
            "duration_ms": {
                "median": median,
                "p95": p95,
                "measured": bool(durations),
                "reason": duration_reason,
            },
            "storage_bytes": storage_size,
            "database_bytes": db_size,
            "plan": plan,
            "plan_usage": plan_usage,
            "audit_events": audit_list,
            "audit_error": audit_error,
            "errors": errors,
            "pending": pending,
        }

    def _h_list_task_comments(self, ctx):
        p = ctx["params"] or {}
        return self.service.list_comments(ctx["actor_id"], "task", p.get("task_id"))

    def _h_add_task_comment(self, ctx):
        p = ctx["params"] or {}
        d = ctx["data"] or {}
        return 201, self.service.add_comment(ctx["actor_id"], "task", p.get("task_id"), d.get("body"), d.get("parent_id"))

    def _h_list_evidence(self, ctx):
        # service list_evidence signature?
        return self._generic_call("list_evidence", ctx)

    def _generic_call(self, service_method, ctx):
        method = getattr(self.service, service_method)
        sig = inspect.signature(method)
        pool = {}
        params = ctx.get("params") or {}
        for k, v in params.items():
            pool[k] = v
        if "org" in params:
            pool.setdefault("org_reference", params["org"])
        if "project" in params:
            pool.setdefault("project_reference", params["project"])
        if "investigation_id" in params:
            pool.setdefault("investigation_id", params["investigation_id"])
        q = ctx.get("query") or {}
        for k, v in q.items():
            pool[k] = v
        data = ctx.get("data") or {}
        for k, v in data.items():
            pool[k] = v
        pool.setdefault("actor_id", ctx.get("actor_id"))
        kwargs = {}
        for pname, param in sig.parameters.items():
            if pname == "self":
                continue
            if pname in pool:
                kwargs[pname] = pool[pname]
        return method(**kwargs)

# attach settings handlers
for _name in [n for n in dir(_sh) if n.startswith('_h_settings') or n.startswith('_ensure_prefs') or n.startswith('_prefs_')]:
    setattr(PlatformAPI, _name, getattr(_sh, _name))
