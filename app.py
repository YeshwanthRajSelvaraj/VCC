"""
IERMS — Main Application Server
Flask API with JWT authentication, RBAC middleware, and SSE real-time updates.
"""
import os
import json
from datetime import timedelta
from functools import wraps

from flask import Flask, request, jsonify, g, Response, stream_with_context, send_from_directory
from flask_cors import CORS
from flask_jwt_extended import (
    JWTManager, create_access_token, get_jwt_identity,
    jwt_required, get_jwt
)
import bcrypt

from backend.database import get_db, gen_id, now_iso, init_db, seed_data, ensure_db
from backend.rbac import (
    has_permission, get_event_visibility_filter, get_venue_visibility_filter,
    get_approval_visibility_filter, can_approve_event, get_next_approval_status,
    get_approval_level_for_status, PERMISSIONS
)
from backend.allocation_engine import AllocationEngine
from backend.audit import AuditLogger

# ─── App Setup ──────────────────────────────────────────────
app = Flask(__name__, static_folder="frontend", static_url_path="")
app.config["JWT_SECRET_KEY"] = os.environ.get("JWT_SECRET", "ierms-super-secret-key-change-in-prod")
app.config["JWT_ACCESS_TOKEN_EXPIRES"] = timedelta(hours=4)
CORS(app, resources={r"/api/*": {"origins": "*"}})
jwt = JWTManager(app)

# SSE subscribers
sse_subscribers = []

# Auto-init DB on serverless cold starts
@app.before_request
def _ensure_db():
    ensure_db()


# ─── Middleware ──────────────────────────────────────────────
def get_current_user():
    """Fetch full user object from JWT identity."""
    user_id = get_jwt_identity()
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE id = ? AND is_active = 1", (user_id,))
    user = cur.fetchone()
    conn.close()
    if user:
        return dict(user)
    return None


def role_required(*roles):
    """Decorator: Restrict endpoint to specific roles."""
    def wrapper(fn):
        @wraps(fn)
        @jwt_required()
        def decorated(*args, **kwargs):
            user = get_current_user()
            if not user:
                return jsonify({"error": "User not found or inactive"}), 401
            if user["role"] not in roles:
                AuditLogger.log(
                    user["id"], "ACCESS_DENIED", "api", request.path,
                    f"User '{user['username']}' (role: {user['role']}) attempted to access "
                    f"'{request.path}' which requires role(s): {', '.join(roles)}"
                )
                return jsonify({
                    "error": "Insufficient permissions",
                    "explanation": f"Your role '{user['role']}' does not have access to this resource. "
                                   f"Required: {', '.join(roles)}"
                }), 403
            g.user = user
            return fn(*args, **kwargs)
        return decorated
    return wrapper


def broadcast_sse(event_type, data):
    """Push real-time update to all SSE subscribers."""
    msg = f"event: {event_type}\ndata: {json.dumps(data)}\n\n"
    dead = []
    for i, sub in enumerate(sse_subscribers):
        try:
            sub.append(msg)
        except Exception:
            dead.append(i)
    for i in reversed(dead):
        sse_subscribers.pop(i)


# ─── Static Files ───────────────────────────────────────────
@app.route("/")
def serve_frontend():
    return send_from_directory(app.static_folder, "index.html")


@app.route("/<path:path>")
def serve_static(path):
    file_path = os.path.join(app.static_folder, path)
    if os.path.isfile(file_path):
        return send_from_directory(app.static_folder, path)
    return send_from_directory(app.static_folder, "index.html")


# ─── SSE Endpoint ───────────────────────────────────────────
@app.route("/api/sse")
@jwt_required()
def sse_stream():
    """Real-time event stream for dashboard updates."""
    # SSE not supported on serverless — return a simple connected response
    if os.environ.get("VERCEL"):
        return jsonify({"type": "connected", "note": "SSE not available in serverless mode"})

    messages = []
    sse_subscribers.append(messages)

    def generate():
        yield "data: {\"type\": \"connected\"}\n\n"
        idx = 0
        import time
        while True:
            while idx < len(messages):
                yield messages[idx]
                idx += 1
            time.sleep(0.5)

    return Response(
        stream_with_context(generate()),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )


# ═══════════════════════════════════════════════════════════
# AUTH ENDPOINTS
# ═══════════════════════════════════════════════════════════

@app.route("/api/auth/login", methods=["POST"])
def login():
    data = request.get_json()
    username = data.get("username", "").strip()
    password = data.get("password", "")

    if not username or not password:
        return jsonify({"error": "Username and password required"}), 400

    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE username = ? AND is_active = 1", (username,))
    user = cur.fetchone()
    conn.close()

    if not user or not bcrypt.checkpw(password.encode(), user["password_hash"].encode()):
        return jsonify({"error": "Invalid credentials"}), 401

    user_dict = dict(user)
    token = create_access_token(
        identity=user_dict["id"],
        additional_claims={"role": user_dict["role"], "username": user_dict["username"]}
    )

    AuditLogger.log(
        user_dict["id"], "LOGIN", "user", user_dict["id"],
        f"User '{username}' logged in successfully."
    )

    return jsonify({
        "token": token,
        "user": {
            "id": user_dict["id"],
            "username": user_dict["username"],
            "full_name": user_dict["full_name"],
            "email": user_dict["email"],
            "role": user_dict["role"],
            "department_id": user_dict["department_id"],
            "school_id": user_dict["school_id"],
        }
    })


@app.route("/api/auth/me", methods=["GET"])
@jwt_required()
def get_me():
    user = get_current_user()
    if not user:
        return jsonify({"error": "User not found"}), 404

    # Enrich with org info
    conn = get_db()
    cur = conn.cursor()
    dept_name = school_name = None
    if user["department_id"]:
        cur.execute("SELECT name FROM departments WHERE id = ?", (user["department_id"],))
        row = cur.fetchone()
        dept_name = row["name"] if row else None
    if user["school_id"]:
        cur.execute("SELECT name FROM schools WHERE id = ?", (user["school_id"],))
        row = cur.fetchone()
        school_name = row["name"] if row else None
    conn.close()

    return jsonify({
        "id": user["id"],
        "username": user["username"],
        "full_name": user["full_name"],
        "email": user["email"],
        "role": user["role"],
        "department_id": user["department_id"],
        "school_id": user["school_id"],
        "department_name": dept_name,
        "school_name": school_name,
        "permissions": PERMISSIONS.get(user["role"], {}),
    })


# ═══════════════════════════════════════════════════════════
# EVENT ENDPOINTS
# ═══════════════════════════════════════════════════════════

@app.route("/api/events", methods=["GET"])
@jwt_required()
def list_events():
    """List events filtered by role-based visibility."""
    user = get_current_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401

    where, params = get_event_visibility_filter(user)
    status_filter = request.args.get("status")

    conn = get_db()
    cur = conn.cursor()

    query = f"""
        SELECT e.*, u.full_name AS coordinator_name, d.name AS department_name, s.name AS school_name
        FROM events e
        JOIN users u ON e.coordinator_id = u.id
        JOIN departments d ON e.department_id = d.id
        JOIN schools s ON e.school_id = s.id
        WHERE {where}
    """
    if status_filter:
        query += " AND e.status = ?"
        params.append(status_filter)
    query += " ORDER BY e.created_at DESC"

    cur.execute(query, params)
    events = [dict(r) for r in cur.fetchall()]
    conn.close()

    return jsonify({"events": events, "total": len(events)})


@app.route("/api/events", methods=["POST"])
@role_required("coordinator")
def create_event():
    """Create a new event (draft)."""
    user = g.user
    data = request.get_json()

    required = ["title", "event_type", "start_time", "end_time", "expected_attendees"]
    missing = [f for f in required if not data.get(f)]
    if missing:
        return jsonify({"error": f"Missing required fields: {', '.join(missing)}"}), 400

    event_id = gen_id()
    ts = now_iso()

    conn = get_db()
    try:
        conn.execute(
            """INSERT INTO events (id, title, description, event_type, coordinator_id,
               department_id, school_id, priority, start_time, end_time,
               expected_attendees, status, version, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', 1, ?, ?)""",
            (event_id, data["title"], data.get("description", ""),
             data["event_type"], user["id"], user["department_id"], user["school_id"],
             data.get("priority", 5), data["start_time"], data["end_time"],
             data["expected_attendees"], ts, ts)
        )
        conn.commit()

        AuditLogger.log(
            user["id"], "EVENT_CREATED", "event", event_id,
            f"Event '{data['title']}' created as draft by {user['full_name']}.",
            after_state={"title": data["title"], "status": "draft"}
        )

        return jsonify({"id": event_id, "message": "Event created successfully.", "status": "draft"}), 201
    except Exception as e:
        conn.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()


@app.route("/api/events/<event_id>", methods=["GET"])
@jwt_required()
def get_event(event_id):
    """Get event details (with role-based visibility check)."""
    user = get_current_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401

    where, params = get_event_visibility_filter(user)
    conn = get_db()
    cur = conn.cursor()

    cur.execute(f"""
        SELECT e.*, u.full_name AS coordinator_name, d.name AS department_name, s.name AS school_name
        FROM events e
        JOIN users u ON e.coordinator_id = u.id
        JOIN departments d ON e.department_id = d.id
        JOIN schools s ON e.school_id = s.id
        WHERE e.id = ? AND {where}
    """, [event_id] + params)

    event = cur.fetchone()
    conn.close()

    if not event:
        return jsonify({"error": "Event not found or access denied"}), 404

    event_dict = dict(event)
    # Attach allocations
    event_dict["allocations"] = AllocationEngine.get_event_allocations(event_id)

    # Attach approval history
    conn2 = get_db()
    cur2 = conn2.cursor()
    cur2.execute("""
        SELECT ar.*, u.full_name AS approver_name, u.role AS approver_role
        FROM approval_records ar
        JOIN users u ON ar.approver_id = u.id
        WHERE ar.event_id = ?
        ORDER BY ar.decided_at ASC
    """, (event_id,))
    event_dict["approval_history"] = [dict(r) for r in cur2.fetchall()]
    conn2.close()

    return jsonify(event_dict)


@app.route("/api/events/<event_id>", methods=["PUT"])
@role_required("coordinator")
def update_event(event_id):
    """Update a draft event."""
    user = g.user
    data = request.get_json()

    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM events WHERE id = ? AND coordinator_id = ?", (event_id, user["id"]))
    event = cur.fetchone()

    if not event:
        conn.close()
        return jsonify({"error": "Event not found or not yours"}), 404

    if event["status"] not in ("draft",):
        conn.close()
        return jsonify({
            "error": "Can only update draft events",
            "explanation": f"Event is currently in '{event['status']}' status. "
                           "Withdraw it first to make changes."
        }), 400

    before = dict(event)
    ts = now_iso()

    updatable = ["title", "description", "event_type", "priority",
                 "start_time", "end_time", "expected_attendees"]
    sets = []
    vals = []
    for field in updatable:
        if field in data:
            sets.append(f"{field} = ?")
            vals.append(data[field])

    if not sets:
        conn.close()
        return jsonify({"error": "No valid fields to update"}), 400

    sets.append("version = version + 1")
    sets.append("updated_at = ?")
    vals.append(ts)
    vals.append(event_id)

    try:
        conn.execute(f"UPDATE events SET {', '.join(sets)} WHERE id = ?", vals)
        conn.commit()

        AuditLogger.log(
            user["id"], "EVENT_UPDATED", "event", event_id,
            f"Event '{event['title']}' updated by {user['full_name']}.",
            before_state={"title": before["title"], "version": before["version"]},
            after_state=data
        )

        return jsonify({"message": "Event updated.", "version": event["version"] + 1})
    except Exception as e:
        conn.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()


@app.route("/api/events/<event_id>/submit", methods=["POST"])
@role_required("coordinator")
def submit_event(event_id):
    """Submit event for approval (moves to pending_hod)."""
    user = g.user

    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM events WHERE id = ? AND coordinator_id = ?", (event_id, user["id"]))
    event = cur.fetchone()

    if not event:
        conn.close()
        return jsonify({"error": "Event not found or not yours"}), 404

    if event["status"] != "draft":
        conn.close()
        return jsonify({
            "error": "Can only submit draft events",
            "explanation": f"Event is in '{event['status']}' status."
        }), 400

    # Validate allocations exist
    allocations = AllocationEngine.get_event_allocations(event_id)
    if not allocations["venues"]:
        conn.close()
        return jsonify({
            "error": "Event must have at least one venue booking before submission",
            "explanation": "Please add a venue to your event before submitting for approval."
        }), 400

    try:
        conn.execute(
            "UPDATE events SET status = 'pending_hod', updated_at = ? WHERE id = ?",
            (now_iso(), event_id)
        )
        conn.commit()

        AuditLogger.log(
            user["id"], "EVENT_SUBMITTED", "event", event_id,
            f"Event '{event['title']}' submitted for approval by {user['full_name']}. "
            f"Now pending HOD review.",
            before_state={"status": "draft"},
            after_state={"status": "pending_hod"}
        )

        broadcast_sse("event_submitted", {
            "event_id": event_id,
            "title": event["title"],
            "department_id": event["department_id"],
            "school_id": event["school_id"],
        })

        return jsonify({"message": "Event submitted for approval.", "status": "pending_hod"})
    except Exception as e:
        conn.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()


@app.route("/api/events/<event_id>/start", methods=["POST"])
@role_required("coordinator")
def start_event(event_id):
    """Mark an approved event as active."""
    user = g.user

    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM events WHERE id = ? AND coordinator_id = ?", (event_id, user["id"]))
    event = cur.fetchone()

    if not event:
        conn.close()
        return jsonify({"error": "Event not found or not yours"}), 404

    if event["status"] != "approved":
        conn.close()
        return jsonify({"error": "Can only start approved events"}), 400

    try:
        conn.execute(
            "UPDATE events SET status = 'active', updated_at = ? WHERE id = ?",
            (now_iso(), event_id)
        )
        conn.commit()

        AuditLogger.log(
            user["id"], "EVENT_STARTED", "event", event_id,
            f"Event '{event['title']}' is now ACTIVE.",
            before_state={"status": "approved"},
            after_state={"status": "active"}
        )

        broadcast_sse("event_started", {"event_id": event_id, "title": event["title"]})
        return jsonify({"message": "Event is now active.", "status": "active"})
    except Exception as e:
        conn.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()


@app.route("/api/events/<event_id>/complete", methods=["POST"])
@role_required("coordinator")
def complete_event(event_id):
    """Mark an active event as completed — releases all resources."""
    user = g.user

    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM events WHERE id = ? AND coordinator_id = ?", (event_id, user["id"]))
    event = cur.fetchone()

    if not event:
        conn.close()
        return jsonify({"error": "Event not found or not yours"}), 404

    if event["status"] != "active":
        conn.close()
        return jsonify({"error": "Can only complete active events"}), 400

    try:
        conn.execute(
            "UPDATE events SET status = 'completed', updated_at = ? WHERE id = ?",
            (now_iso(), event_id)
        )
        conn.commit()

        # Release all allocations
        count, explanation = AllocationEngine.release_event_allocations(
            event_id, reason="Event completed successfully"
        )

        AuditLogger.log(
            user["id"], "EVENT_COMPLETED", "event", event_id,
            f"Event '{event['title']}' completed. {explanation}",
            before_state={"status": "active"},
            after_state={"status": "completed", "released_allocations": count}
        )

        broadcast_sse("event_completed", {"event_id": event_id, "title": event["title"]})
        return jsonify({"message": "Event completed.", "status": "completed", "released": count})
    except Exception as e:
        conn.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()


# ═══════════════════════════════════════════════════════════
# APPROVAL ENDPOINTS
# ═══════════════════════════════════════════════════════════

@app.route("/api/approvals/pending", methods=["GET"])
@role_required("hod", "dean", "inst_head")
def get_pending_approvals():
    """Get events pending the current user's approval level."""
    user = g.user
    role = user["role"]

    status_map = {"hod": "pending_hod", "dean": "pending_dean", "inst_head": "pending_head"}
    target_status = status_map.get(role)

    conn = get_db()
    cur = conn.cursor()

    where_parts = [f"e.status = ?"]
    params = [target_status]

    # Scope to user's org unit
    if role == "hod":
        where_parts.append("e.department_id = ?")
        params.append(user["department_id"])
    elif role == "dean":
        where_parts.append("e.school_id = ?")
        params.append(user["school_id"])

    cur.execute(f"""
        SELECT e.*, u.full_name AS coordinator_name, d.name AS department_name, s.name AS school_name
        FROM events e
        JOIN users u ON e.coordinator_id = u.id
        JOIN departments d ON e.department_id = d.id
        JOIN schools s ON e.school_id = s.id
        WHERE {' AND '.join(where_parts)}
        ORDER BY e.priority DESC, e.created_at ASC
    """, params)

    events = [dict(r) for r in cur.fetchall()]
    conn.close()

    return jsonify({"pending": events, "total": len(events)})


@app.route("/api/approvals/<event_id>/decide", methods=["POST"])
@role_required("hod", "dean", "inst_head")
def decide_approval(event_id):
    """Approve, reject, or request modification for an event."""
    user = g.user
    data = request.get_json()

    decision = data.get("decision")
    reason = data.get("reason", "").strip()

    if decision not in ("approved", "rejected", "modification_requested"):
        return jsonify({"error": "Decision must be 'approved', 'rejected', or 'modification_requested'"}), 400
    if not reason:
        return jsonify({"error": "A reason must be provided for every decision (explainability requirement)"}), 400

    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT e.*, d.name AS department_name, s.name AS school_name
        FROM events e
        JOIN departments d ON e.department_id = d.id
        JOIN schools s ON e.school_id = s.id
        WHERE e.id = ?
    """, (event_id,))
    event = cur.fetchone()

    if not event:
        conn.close()
        return jsonify({"error": "Event not found"}), 404

    event_dict = dict(event)
    if not can_approve_event(user, event_dict):
        conn.close()
        return jsonify({
            "error": "You cannot approve this event",
            "explanation": f"Your role '{user['role']}' cannot act on events in '{event['status']}' status, "
                           f"or this event is outside your organizational scope."
        }), 403

    approval_level = get_approval_level_for_status(event["status"])
    ts = now_iso()

    try:
        # Record the decision
        conn.execute(
            """INSERT INTO approval_records (id, event_id, approver_id, approval_level, decision, reason, conditions, decided_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (gen_id(), event_id, user["id"], approval_level, decision, reason,
             data.get("conditions"), ts)
        )

        if decision == "approved":
            next_status = get_next_approval_status(event["status"])
            conn.execute(
                "UPDATE events SET status = ?, updated_at = ? WHERE id = ?",
                (next_status, ts, event_id)
            )

            # If fully approved, confirm allocations
            if next_status == "approved":
                AllocationEngine.confirm_event_allocations(event_id)

            explanation = (
                f"Event '{event['title']}' approved at {approval_level} level by {user['full_name']}. "
                f"Reason: {reason}. New status: {next_status}."
            )
        elif decision == "rejected":
            conn.execute(
                "UPDATE events SET status = 'rejected', rejection_feedback = ?, updated_at = ? WHERE id = ?",
                (reason, ts, event_id)
            )
            # Release all tentative allocations
            AllocationEngine.release_event_allocations(event_id, reason=f"Rejected by {user['full_name']}: {reason}")
            explanation = (
                f"Event '{event['title']}' REJECTED at {approval_level} level by {user['full_name']}. "
                f"Reason: {reason}. All tentative allocations released."
            )
        else:  # modification_requested
            conn.execute(
                "UPDATE events SET status = 'draft', rejection_feedback = ?, updated_at = ? WHERE id = ?",
                (reason, ts, event_id)
            )
            explanation = (
                f"Modification requested for '{event['title']}' at {approval_level} level by {user['full_name']}. "
                f"Feedback: {reason}. Event returned to draft for coordinator revision."
            )

        conn.commit()

        AuditLogger.log(
            user["id"], f"APPROVAL_{decision.upper()}", "event", event_id,
            explanation,
            before_state={"status": event["status"]},
            after_state={"status": next_status if decision == "approved" else
                         ("rejected" if decision == "rejected" else "draft")}
        )

        broadcast_sse("approval_decision", {
            "event_id": event_id,
            "decision": decision,
            "approver": user["full_name"],
            "level": approval_level
        })

        return jsonify({"message": explanation, "decision": decision})
    except Exception as e:
        conn.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()


# ═══════════════════════════════════════════════════════════
# VENUE ENDPOINTS
# ═══════════════════════════════════════════════════════════

@app.route("/api/venues", methods=["GET"])
@jwt_required()
def list_venues():
    """List venues (basic info available to coordinators for booking)."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT id, name, building, capacity, amenities, is_available FROM venues ORDER BY name")
    venues = [dict(r) for r in cur.fetchall()]
    conn.close()

    # Parse amenities JSON
    for v in venues:
        try:
            v["amenities"] = json.loads(v["amenities"]) if v["amenities"] else []
        except json.JSONDecodeError:
            v["amenities"] = []

    return jsonify({"venues": venues})


@app.route("/api/venues/occupancy", methods=["GET"])
@role_required("hod", "dean", "inst_head", "admin")
def venue_occupancy():
    """Get venue occupancy data — filtered by role visibility."""
    user = g.user
    where, params = get_venue_visibility_filter(user)

    if where is None:
        return jsonify({"error": "You do not have access to venue occupancy data"}), 403

    conn = get_db()
    cur = conn.cursor()
    cur.execute(f"""
        SELECT v.id, v.name, v.building, v.capacity, v.is_available,
               vb.id AS booking_id, vb.start_time, vb.end_time, vb.attendees, vb.status AS booking_status,
               e.title AS event_title, e.status AS event_status, e.priority
        FROM venues v
        LEFT JOIN venue_bookings vb ON v.id = vb.venue_id AND vb.status IN ('tentative', 'confirmed')
        LEFT JOIN events e ON vb.event_id = e.id
        WHERE {where} OR vb.id IS NULL
        ORDER BY v.name, vb.start_time
    """, params)

    rows = [dict(r) for r in cur.fetchall()]
    conn.close()

    # Group by venue
    venue_map = {}
    for row in rows:
        vid = row["id"]
        if vid not in venue_map:
            venue_map[vid] = {
                "id": vid, "name": row["name"], "building": row["building"],
                "capacity": row["capacity"], "is_available": row["is_available"],
                "bookings": []
            }
        if row["booking_id"]:
            venue_map[vid]["bookings"].append({
                "booking_id": row["booking_id"],
                "event_title": row["event_title"],
                "event_status": row["event_status"],
                "priority": row["priority"],
                "start_time": row["start_time"],
                "end_time": row["end_time"],
                "attendees": row["attendees"],
                "booking_status": row["booking_status"],
            })

    return jsonify({"venues": list(venue_map.values())})


@app.route("/api/venues/<venue_id>/book", methods=["POST"])
@role_required("coordinator")
def book_venue(venue_id):
    """Book a venue for an event."""
    user = g.user
    data = request.get_json()

    event_id = data.get("event_id")
    start_time = data.get("start_time")
    end_time = data.get("end_time")
    attendees = data.get("attendees")

    if not all([event_id, start_time, end_time, attendees]):
        return jsonify({"error": "event_id, start_time, end_time, and attendees are required"}), 400

    # Verify event belongs to user and is in draft
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM events WHERE id = ? AND coordinator_id = ?", (event_id, user["id"]))
    event = cur.fetchone()
    conn.close()

    if not event:
        return jsonify({"error": "Event not found or not yours"}), 404
    if event["status"] not in ("draft", "active"):
        return jsonify({"error": "Can only add venues to draft or active events"}), 400

    success, booking_id, explanation = AllocationEngine.allocate_venue(
        event_id, venue_id, start_time, end_time, attendees
    )

    if success:
        AuditLogger.log(
            user["id"], "VENUE_BOOKED", "venue_booking", booking_id,
            explanation,
            after_state={"venue_id": venue_id, "event_id": event_id, "attendees": attendees}
        )

    return jsonify({
        "success": success,
        "booking_id": booking_id,
        "explanation": explanation
    }), 201 if success else 409


@app.route("/api/venues", methods=["POST"])
@role_required("admin")
def create_venue():
    """Admin: Create a new venue."""
    user = g.user
    data = request.get_json()

    required = ["name", "building", "capacity"]
    missing = [f for f in required if not data.get(f)]
    if missing:
        return jsonify({"error": f"Missing: {', '.join(missing)}"}), 400

    venue_id = gen_id()
    ts = now_iso()

    conn = get_db()
    try:
        conn.execute(
            """INSERT INTO venues (id, name, building, capacity, amenities, is_available, managed_by, created_at)
               VALUES (?, ?, ?, ?, ?, 1, ?, ?)""",
            (venue_id, data["name"], data["building"], data["capacity"],
             json.dumps(data.get("amenities", [])), user["id"], ts)
        )
        conn.commit()
        AuditLogger.log(user["id"], "VENUE_CREATED", "venue", venue_id,
                        f"Venue '{data['name']}' created by {user['full_name']}.")
        return jsonify({"id": venue_id, "message": "Venue created."}), 201
    except Exception as e:
        conn.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()


@app.route("/api/venues/<venue_id>/availability", methods=["PUT"])
@role_required("admin")
def update_venue_availability(venue_id):
    """Admin: Toggle venue availability (maintenance/closure)."""
    user = g.user
    data = request.get_json()
    is_available = data.get("is_available")

    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM venues WHERE id = ?", (venue_id,))
    venue = cur.fetchone()
    if not venue:
        conn.close()
        return jsonify({"error": "Venue not found"}), 404

    try:
        conn.execute("UPDATE venues SET is_available = ? WHERE id = ?",
                      (1 if is_available else 0, venue_id))
        conn.commit()

        action = "enabled" if is_available else "disabled"
        AuditLogger.log(user["id"], f"VENUE_{action.upper()}", "venue", venue_id,
                        f"Venue '{venue['name']}' {action} by {user['full_name']}.")

        broadcast_sse("venue_update", {
            "venue_id": venue_id,
            "name": venue["name"],
            "is_available": is_available
        })

        return jsonify({"message": f"Venue {action}.", "is_available": is_available})
    except Exception as e:
        conn.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()


# ═══════════════════════════════════════════════════════════
# RESOURCE ENDPOINTS
# ═══════════════════════════════════════════════════════════

@app.route("/api/resources", methods=["GET"])
@jwt_required()
def list_resources():
    """List all resources (basic info)."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT id, name, category, total_quantity, unit, is_operational, maintenance_note
        FROM resources
        ORDER BY category, name
    """)
    resources = [dict(r) for r in cur.fetchall()]
    conn.close()
    return jsonify({"resources": resources})


@app.route("/api/resources/<resource_id>/allocate", methods=["POST"])
@role_required("coordinator")
def allocate_resource(resource_id):
    """Allocate a resource to an event."""
    user = g.user
    data = request.get_json()

    event_id = data.get("event_id")
    quantity = data.get("quantity")
    start_time = data.get("start_time")
    end_time = data.get("end_time")

    if not all([event_id, quantity, start_time, end_time]):
        return jsonify({"error": "event_id, quantity, start_time, end_time required"}), 400

    # Verify event access
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM events WHERE id = ? AND coordinator_id = ?", (event_id, user["id"]))
    event = cur.fetchone()
    conn.close()

    if not event:
        return jsonify({"error": "Event not found or not yours"}), 404
    if event["status"] not in ("draft", "active"):
        return jsonify({"error": "Can only allocate resources to draft or active events"}), 400

    success, alloc_id, explanation = AllocationEngine.allocate_resource(
        event_id, resource_id, quantity, start_time, end_time
    )

    if success:
        AuditLogger.log(
            user["id"], "RESOURCE_ALLOCATED", "resource_allocation", alloc_id,
            explanation,
            after_state={"resource_id": resource_id, "event_id": event_id, "quantity": quantity}
        )

    return jsonify({
        "success": success,
        "allocation_id": alloc_id,
        "explanation": explanation
    }), 201 if success else 409


@app.route("/api/resources", methods=["POST"])
@role_required("admin")
def create_resource():
    """Admin: Create a new resource."""
    user = g.user
    data = request.get_json()

    required = ["name", "category", "total_quantity"]
    missing = [f for f in required if not data.get(f)]
    if missing:
        return jsonify({"error": f"Missing: {', '.join(missing)}"}), 400

    resource_id = gen_id()
    ts = now_iso()

    conn = get_db()
    try:
        conn.execute(
            """INSERT INTO resources (id, name, category, total_quantity, unit, managed_by, is_operational, maintenance_note, created_at)
               VALUES (?, ?, ?, ?, ?, ?, 1, NULL, ?)""",
            (resource_id, data["name"], data["category"], data["total_quantity"],
             data.get("unit", "units"), user["id"], ts)
        )
        conn.commit()
        AuditLogger.log(user["id"], "RESOURCE_CREATED", "resource", resource_id,
                        f"Resource '{data['name']}' created by {user['full_name']}.")
        return jsonify({"id": resource_id, "message": "Resource created."}), 201
    except Exception as e:
        conn.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()


@app.route("/api/resources/<resource_id>/availability", methods=["PUT"])
@role_required("admin")
def update_resource_availability(resource_id):
    """Admin: Update resource operational status."""
    user = g.user
    data = request.get_json()

    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM resources WHERE id = ?", (resource_id,))
    resource = cur.fetchone()
    if not resource:
        conn.close()
        return jsonify({"error": "Resource not found"}), 404

    try:
        conn.execute(
            "UPDATE resources SET is_operational = ?, maintenance_note = ? WHERE id = ?",
            (1 if data.get("is_operational") else 0, data.get("maintenance_note"), resource_id)
        )
        conn.commit()

        AuditLogger.log(user["id"], "RESOURCE_STATUS_UPDATE", "resource", resource_id,
                        f"Resource '{resource['name']}' status updated by {user['full_name']}. "
                        f"Operational: {data.get('is_operational')}. Note: {data.get('maintenance_note')}")

        broadcast_sse("resource_update", {
            "resource_id": resource_id,
            "name": resource["name"],
            "is_operational": data.get("is_operational")
        })

        return jsonify({"message": "Resource status updated."})
    except Exception as e:
        conn.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()


# ═══════════════════════════════════════════════════════════
# DASHBOARD / ANALYTICS ENDPOINTS
# ═══════════════════════════════════════════════════════════

@app.route("/api/dashboard/stats", methods=["GET"])
@jwt_required()
def dashboard_stats():
    """Role-scoped dashboard statistics."""
    user = get_current_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401

    where, params = get_event_visibility_filter(user)
    conn = get_db()
    cur = conn.cursor()

    # Event counts by status
    cur.execute(f"""
        SELECT e.status, COUNT(*) AS count
        FROM events e
        WHERE {where}
        GROUP BY e.status
    """, params)
    status_counts = {r["status"]: r["count"] for r in cur.fetchall()}

    # Total events
    cur.execute(f"SELECT COUNT(*) AS total FROM events e WHERE {where}", params)
    total = cur.fetchone()["total"]

    # Pending approvals for this user
    pending_count = 0
    if user["role"] in ("hod", "dean", "inst_head"):
        status_map = {"hod": "pending_hod", "dean": "pending_dean", "inst_head": "pending_head"}
        target = status_map[user["role"]]
        pquery = "SELECT COUNT(*) AS cnt FROM events e WHERE e.status = ?"
        pparams = [target]
        if user["role"] == "hod":
            pquery += " AND e.department_id = ?"
            pparams.append(user["department_id"])
        elif user["role"] == "dean":
            pquery += " AND e.school_id = ?"
            pparams.append(user["school_id"])
        cur.execute(pquery, pparams)
        pending_count = cur.fetchone()["cnt"]

    # Active events count
    active_count = status_counts.get("active", 0)

    # Venue stats (for roles with access)
    venue_stats = None
    if user["role"] in ("hod", "dean", "inst_head", "admin"):
        cur.execute("SELECT COUNT(*) AS total, SUM(CASE WHEN is_available = 1 THEN 1 ELSE 0 END) AS available FROM venues")
        row = cur.fetchone()
        venue_stats = {"total": row["total"], "available": row["available"]}

    conn.close()

    return jsonify({
        "total_events": total,
        "status_breakdown": status_counts,
        "pending_approvals": pending_count,
        "active_events": active_count,
        "venue_stats": venue_stats,
        "user_role": user["role"],
    })


# ═══════════════════════════════════════════════════════════
# AUDIT ENDPOINTS
# ═══════════════════════════════════════════════════════════

@app.route("/api/audit", methods=["GET"])
@role_required("inst_head", "admin")
def get_audit_logs():
    """Get audit logs (inst_head and admin only)."""
    entity_type = request.args.get("entity_type")
    entity_id = request.args.get("entity_id")
    limit = int(request.args.get("limit", 50))
    offset = int(request.args.get("offset", 0))

    logs = AuditLogger.get_logs(
        entity_type=entity_type,
        entity_id=entity_id,
        limit=limit,
        offset=offset
    )
    return jsonify({"logs": logs, "count": len(logs)})


@app.route("/api/audit/event/<event_id>", methods=["GET"])
@jwt_required()
def get_event_audit_trail(event_id):
    """Get audit trail for a specific event (scoped by visibility)."""
    user = get_current_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401

    # Verify event access
    where, params = get_event_visibility_filter(user)
    conn = get_db()
    cur = conn.cursor()
    cur.execute(f"SELECT id FROM events e WHERE e.id = ? AND {where}", [event_id] + params)
    if not cur.fetchone():
        conn.close()
        return jsonify({"error": "Event not found or access denied"}), 404
    conn.close()

    trail = AuditLogger.get_event_trail(event_id)
    return jsonify({"trail": trail})


# ═══════════════════════════════════════════════════════════
# CONFLICTS ENDPOINT
# ═══════════════════════════════════════════════════════════

@app.route("/api/conflicts", methods=["GET"])
@role_required("dean", "inst_head", "admin")
def get_conflicts():
    """Detect and report current conflicts."""
    start = request.args.get("start_time", "2020-01-01T00:00:00Z")
    end = request.args.get("end_time", "2030-12-31T23:59:59Z")

    conflicts = AllocationEngine.detect_conflicts_for_time_range(start, end)
    return jsonify(conflicts)


# ═══════════════════════════════════════════════════════════
# ORG STRUCTURE ENDPOINTS
# ═══════════════════════════════════════════════════════════

@app.route("/api/org/schools", methods=["GET"])
@jwt_required()
def list_schools():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM schools ORDER BY name")
    data = [dict(r) for r in cur.fetchall()]
    conn.close()
    return jsonify({"schools": data})


@app.route("/api/org/departments", methods=["GET"])
@jwt_required()
def list_departments():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT d.*, s.name AS school_name
        FROM departments d
        JOIN schools s ON d.school_id = s.id
        ORDER BY s.name, d.name
    """)
    data = [dict(r) for r in cur.fetchall()]
    conn.close()
    return jsonify({"departments": data})


# ═══════════════════════════════════════════════════════════
# APP INITIALIZATION
# ═══════════════════════════════════════════════════════════

if __name__ == "__main__":
    print("=" * 60)
    print("  IERMS — Institutional Event Resource Management System")
    print("=" * 60)
    init_db()
    seed_data()
    print("[SERVER] Starting on http://localhost:5000")
    app.run(debug=True, port=5000, threaded=True)
