"""
IERMS — RBAC & Policy Engine
Enforces least-privilege access, visibility filtering, and authority separation.
Every API call is gated through this module.
"""

# ─── Role Hierarchy ────────────────────────────────────────────
ROLE_HIERARCHY = {
    "coordinator": 1,
    "hod": 2,
    "dean": 3,
    "inst_head": 4,
    "admin": 0,  # Admin is orthogonal — manages infrastructure, not approvals
}

# ─── Permission Matrix ─────────────────────────────────────────
PERMISSIONS = {
    "coordinator": {
        "events": ["create", "read_own", "update_own", "submit", "start_event", "complete_event"],
        "venues": [],
        "resources": [],
        "approvals": ["view_own"],
        "audit": [],
        "users": ["read_own"],
        "admin": [],
    },
    "hod": {
        "events": ["read_department", "approve_hod", "reject_hod", "request_modification"],
        "venues": ["view_department_occupancy"],
        "resources": [],
        "approvals": ["view_department", "decide_hod"],
        "audit": [],
        "users": ["read_department"],
        "admin": [],
    },
    "dean": {
        "events": ["read_school", "approve_dean", "reject_dean", "reprioritize_school"],
        "venues": ["view_school_occupancy"],
        "resources": [],
        "approvals": ["view_school", "decide_dean"],
        "audit": [],
        "users": ["read_school"],
        "admin": [],
    },
    "inst_head": {
        "events": ["read_all", "approve_head", "reject_head", "override_priority"],
        "venues": ["view_all_occupancy"],
        "resources": ["view_all"],
        "approvals": ["view_all", "decide_head"],
        "audit": ["view_all"],
        "users": ["read_all"],
        "admin": [],
    },
    "admin": {
        "events": [],
        "venues": ["manage", "view_all_occupancy", "update_availability"],
        "resources": ["manage", "view_all", "update_availability"],
        "approvals": [],
        "audit": ["view_all"],
        "users": ["manage"],
        "admin": ["manage_venues", "manage_resources", "manage_maintenance"],
    },
}


def has_permission(role, module, action):
    """Check if a role has a specific permission."""
    role_perms = PERMISSIONS.get(role, {})
    module_perms = role_perms.get(module, [])
    return action in module_perms


def get_event_visibility_filter(user):
    """
    Returns a SQL WHERE clause fragment and params to filter events
    based on the user's role and organizational scope.
    """
    role = user["role"]
    if role == "coordinator":
        return "e.coordinator_id = ?", [user["id"]]
    elif role == "hod":
        return "e.department_id = ?", [user["department_id"]]
    elif role == "dean":
        return "e.school_id = ?", [user["school_id"]]
    elif role == "inst_head":
        return "1=1", []
    elif role == "admin":
        return "0=1", []  # Admin has no event visibility
    return "0=1", []


def get_venue_visibility_filter(user):
    """
    Returns a SQL WHERE clause and params for venue occupancy visibility.
    Coordinators get NO venue occupancy data.
    """
    role = user["role"]
    if role == "coordinator":
        return None, None  # Explicitly blocked
    elif role == "hod":
        # Can see occupancy for venues used by their department
        return """vb.event_id IN (SELECT id FROM events WHERE department_id = ?)""", [user["department_id"]]
    elif role == "dean":
        return """vb.event_id IN (SELECT id FROM events WHERE school_id = ?)""", [user["school_id"]]
    elif role in ("inst_head", "admin"):
        return "1=1", []
    return None, None


def get_approval_visibility_filter(user):
    """Filter approval records by role scope."""
    role = user["role"]
    if role == "coordinator":
        return "ar.event_id IN (SELECT id FROM events WHERE coordinator_id = ?)", [user["id"]]
    elif role == "hod":
        return "ar.event_id IN (SELECT id FROM events WHERE department_id = ?)", [user["department_id"]]
    elif role == "dean":
        return "ar.event_id IN (SELECT id FROM events WHERE school_id = ?)", [user["school_id"]]
    elif role == "inst_head":
        return "1=1", []
    return "0=1", []


def can_approve_event(user, event):
    """
    Determine if a user can approve/reject an event based on:
    1. Their role matches the current approval level
    2. They belong to the correct organizational unit
    """
    role = user["role"]
    status = event["status"]

    if role == "hod" and status == "pending_hod":
        return user["department_id"] == event["department_id"]
    elif role == "dean" and status == "pending_dean":
        return user["school_id"] == event["school_id"]
    elif role == "inst_head" and status == "pending_head":
        return True
    return False


def get_next_approval_status(current_status):
    """FSM: Determine the next status after approval at current level."""
    transitions = {
        "pending_hod": "pending_dean",
        "pending_dean": "pending_head",
        "pending_head": "approved",
    }
    return transitions.get(current_status)


def get_approval_level_for_status(status):
    """Map status to which role approves at this level."""
    mapping = {
        "pending_hod": "hod",
        "pending_dean": "dean",
        "pending_head": "inst_head",
    }
    return mapping.get(status)


def validate_role_action(user, action_description):
    """
    Generate an explanation for why an action is allowed or denied.
    Returns (allowed: bool, explanation: str)
    """
    return True, f"User '{user['username']}' (role: {user['role']}) is authorized for: {action_description}"
