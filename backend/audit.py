"""
IERMS — Audit Logger
Append-only audit trail for every system action.
Provides full explainability and forensic traceability.
"""
import json
from .database import get_db, gen_id, now_iso


class AuditLogger:
    """Immutable audit log — no update or delete operations available."""

    @staticmethod
    def log(actor_id, action, entity_type, entity_id, explanation,
            before_state=None, after_state=None):
        """
        Record an audit entry. This is the ONLY write operation.
        """
        conn = get_db()
        try:
            conn.execute(
                """INSERT INTO audit_log (id, actor_id, action, entity_type, entity_id,
                   before_state, after_state, explanation, timestamp)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    gen_id(), actor_id, action, entity_type, entity_id,
                    json.dumps(before_state) if before_state else None,
                    json.dumps(after_state) if after_state else None,
                    explanation, now_iso()
                )
            )
            conn.commit()
        except Exception as e:
            print(f"[AUDIT ERROR] Failed to write audit log: {e}")
        finally:
            conn.close()

    @staticmethod
    def get_logs(entity_type=None, entity_id=None, actor_id=None,
                 limit=50, offset=0):
        """
        Query audit logs with optional filters.
        Returns list of audit entries, newest first.
        """
        conn = get_db()
        cur = conn.cursor()

        query = "SELECT * FROM audit_log WHERE 1=1"
        params = []

        if entity_type:
            query += " AND entity_type = ?"
            params.append(entity_type)
        if entity_id:
            query += " AND entity_id = ?"
            params.append(entity_id)
        if actor_id:
            query += " AND actor_id = ?"
            params.append(actor_id)

        query += " ORDER BY timestamp DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])

        cur.execute(query, params)
        logs = [dict(r) for r in cur.fetchall()]
        conn.close()
        return logs

    @staticmethod
    def get_event_trail(event_id):
        """Get complete audit trail for an event — full lifecycle."""
        conn = get_db()
        cur = conn.cursor()
        cur.execute(
            """SELECT al.*, u.full_name AS actor_name, u.role AS actor_role
               FROM audit_log al
               LEFT JOIN users u ON al.actor_id = u.id
               WHERE al.entity_id = ?
               ORDER BY al.timestamp ASC""",
            (event_id,)
        )
        trail = [dict(r) for r in cur.fetchall()]
        conn.close()
        return trail
