"""Optional dashboard login, RBAC and runtime-session foundation.

Phase 5 is intentionally dashboard-first and additive. Importing this package
must not start broker/Kite, trading scans, or live order flows.
"""
from .rbac import DashboardRole, ROLE_CAPABILITIES, can_access_admin_page, is_action_allowed
from .user_store import DashboardUser, UserStore, RegistrationRequest
from .safe_config_writer import SafeYamlConfigUpdater, ConfigUpdateResult, mask_secret
from .session_runtime_manager import SessionRuntimeManager, RuntimeSession, SessionAuditLogger
from .login_page import render_login_page
from .auth_config import DashboardAuthConfig, PasswordPolicyConfig, dashboard_auth_config_from_settings, dashboard_auth_access_state, dashboard_developer_compatibility_context
from .password_policy import PasswordPolicyResult, validate_password_policy
from .local_auth_session_store import LocalAuthSessionStore, LocalAuthSessionRecord, hash_session_token
from .cookie_helper import build_auth_cookie_header, build_clear_auth_cookie_header, read_cookie_value
from .login_attempt_guard import LoginAttemptGuard
from .user_rights_page import render_user_rights_page
from .session_identity import DashboardSessionIdentity, build_dashboard_session_identity, initials_for
from .audit_viewer import session_audit_rows, config_audit_rows, read_jsonl_events

from .credential_vault import (
    CredentialVaultConfig, CredentialReference, SecretVaultRecord, LocalSecretsVault,
    BrokerCredentialValidator, TelegramCredentialValidator, CredentialValidationResult,
    credential_vault_config_from_settings, protect_secret, unprotect_secret,
)
from .credential_audit_viewer import credential_audit_rows

from .runtime_binding import (
    RuntimeStartupPolicy, RuntimeBindingConfig, RuntimeStartupRequest, RuntimeStartupResult,
    RuntimeBindingRecord, RuntimeBindingStore, ControlledRuntimeAdapter,
    runtime_binding_config_from_settings, build_runtime_startup_request, normalize_runtime_policy,
)
from .runtime_control import (
    RuntimeLifecycleStatus, GracefulShutdownStage, RuntimeLifecycleStatusModel, RuntimeControlPayload,
    runtime_control_payload, role_can_view_runtime_control, role_can_stop_runtime, shutdown_stage_rows,
)

from .config_governance import (
    ConfigGovernanceConfig, ConfigChangeRequest, ConfigChangeRequestStore,
    ConfigChangeValidator, ConfigApprovalWorkflow, ConfigRiskLevel, ApprovalStatus,
    config_governance_config_from_settings, config_governance_payload,
    write_config_governance_audit, read_config_governance_audit, mask_config_value,
)

__all__ = [
    "DashboardRole",
    "ROLE_CAPABILITIES",
    "can_access_admin_page",
    "is_action_allowed",
    "DashboardUser",
    "UserStore",
    "RegistrationRequest",
    "SafeYamlConfigUpdater",
    "ConfigUpdateResult",
    "mask_secret",
    "SessionRuntimeManager",
    "RuntimeSession",
    "SessionAuditLogger",
    "render_login_page",
    "DashboardAuthConfig",
    "PasswordPolicyConfig",
    "dashboard_auth_config_from_settings",
    "dashboard_auth_access_state",
    "dashboard_developer_compatibility_context",
    "PasswordPolicyResult",
    "validate_password_policy",
    "LocalAuthSessionStore",
    "LocalAuthSessionRecord",
    "hash_session_token",
    "build_auth_cookie_header",
    "build_clear_auth_cookie_header",
    "read_cookie_value",
    "LoginAttemptGuard",
    "render_user_rights_page",
    "DashboardSessionIdentity", "build_dashboard_session_identity", "initials_for",
    "session_audit_rows",
    "config_audit_rows",
    "read_jsonl_events",
    "CredentialVaultConfig",
    "CredentialReference",
    "SecretVaultRecord",
    "LocalSecretsVault",
    "BrokerCredentialValidator",
    "TelegramCredentialValidator",
    "CredentialValidationResult",
    "credential_vault_config_from_settings",
    "protect_secret",
    "unprotect_secret",
    "credential_audit_rows",
    "RuntimeStartupPolicy",
    "RuntimeLifecycleStatus",
    "GracefulShutdownStage",
    "RuntimeLifecycleStatusModel",
    "RuntimeControlPayload",
    "runtime_control_payload",
    "role_can_view_runtime_control",
    "role_can_stop_runtime",
    "shutdown_stage_rows",
    "ConfigGovernanceConfig", "ConfigChangeRequest", "ConfigChangeRequestStore",
    "ConfigChangeValidator", "ConfigApprovalWorkflow", "ConfigRiskLevel", "ApprovalStatus",
    "config_governance_config_from_settings", "config_governance_payload",
    "write_config_governance_audit", "read_config_governance_audit", "mask_config_value",
]
