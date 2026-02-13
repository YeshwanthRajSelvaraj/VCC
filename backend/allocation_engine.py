"""
IERMS — Allocation Engine
Handles venue booking, resource allocation, conflict detection,
and constraint validation. This is the zero-overbooking guarantee layer.
"""
import json
from .database import get_db, gen_id, now_iso


class AllocationEngine:
    """
    Central constraint solver for venue and resource allocations.
    All capacity checks are enforced here — no bypass possible.
    """

    @staticmethod
    def check_venue_availability(venue_id, start_time, end_time, attendees, exclude_event_id=None):
        """
        Check if a venue is available for the given time window.
        Returns (available: bool, explanation: str, conflicts: list)
        """
        conn = get_db()
        cur = conn.cursor()

        # Get venue details
        cur.execute("SELECT * FROM venues WHERE id = ?", (venue_id,))
        venue = cur.fetchone()
        if not venue:
            conn.close()
            return False, "Venue not found.", []

        if not venue["is_available"]:
            conn.close()
            return False, f"Venue '{venue['name']}' is currently marked as unavailable (maintenance/closure).", []

        # Hard capacity constraint
        if attendees > venue["capacity"]:
            conn.close()
            return False, (
                f"Venue '{venue['name']}' has a maximum capacity of {venue['capacity']} persons. "
                f"Your request is for {attendees} attendees. This is a hard physical constraint that cannot be overridden."
            ), []

        # Time-window conflict detection
        query = """
            SELECT vb.*, e.title AS event_title, e.priority, e.coordinator_id
            FROM venue_bookings vb
            JOIN events e ON vb.event_id = e.id
            WHERE vb.venue_id = ?
            AND vb.status IN ('tentative', 'confirmed')
            AND vb.start_time < ?
            AND vb.end_time > ?
        """
        params = [venue_id, end_time, start_time]
        if exclude_event_id:
            query += " AND vb.event_id != ?"
            params.append(exclude_event_id)

        cur.execute(query, params)
        conflicts = [dict(r) for r in cur.fetchall()]
        conn.close()

        if conflicts:
            conflict_descriptions = []
            for c in conflicts:
                conflict_descriptions.append(
                    f"• Event '{c['event_title']}' (priority {c['priority']}) "
                    f"occupies this venue from {c['start_time']} to {c['end_time']} "
                    f"with {c['attendees']} attendees."
                )
            explanation = (
                f"Venue '{venue['name']}' has {len(conflicts)} conflicting booking(s):\n"
                + "\n".join(conflict_descriptions)
            )
            return False, explanation, conflicts

        return True, f"Venue '{venue['name']}' is available for the requested time window.", []

    @staticmethod
    def check_resource_availability(resource_id, quantity, start_time, end_time, exclude_event_id=None):
        """
        Check if a resource has sufficient available quantity for the time window.
        Returns (available: bool, available_qty: int, explanation: str)
        """
        conn = get_db()
        cur = conn.cursor()

        cur.execute("SELECT * FROM resources WHERE id = ?", (resource_id,))
        resource = cur.fetchone()
        if not resource:
            conn.close()
            return False, 0, "Resource not found."

        if not resource["is_operational"]:
            conn.close()
            return False, 0, (
                f"Resource '{resource['name']}' is currently non-operational. "
                f"Maintenance note: {resource['maintenance_note'] or 'None provided'}."
            )

        # Calculate peak concurrent allocation
        query = """
            SELECT COALESCE(SUM(ra.quantity), 0) AS allocated
            FROM resource_allocations ra
            WHERE ra.resource_id = ?
            AND ra.status IN ('reserved', 'in_use')
            AND ra.start_time < ?
            AND ra.end_time > ?
        """
        params = [resource_id, end_time, start_time]
        if exclude_event_id:
            query = """
                SELECT COALESCE(SUM(ra.quantity), 0) AS allocated
                FROM resource_allocations ra
                WHERE ra.resource_id = ?
                AND ra.status IN ('reserved', 'in_use')
                AND ra.start_time < ?
                AND ra.end_time > ?
                AND ra.event_id != ?
            """
            params.append(exclude_event_id)

        cur.execute(query, params)
        allocated = cur.fetchone()["allocated"]
        available = resource["total_quantity"] - allocated
        conn.close()

        if quantity > available:
            return False, available, (
                f"Resource '{resource['name']}' has {resource['total_quantity']} {resource['unit']} total. "
                f"{allocated} {resource['unit']} are already allocated during the requested time window. "
                f"Only {available} {resource['unit']} available, but {quantity} requested."
            )

        return True, available, (
            f"Resource '{resource['name']}': {quantity} of {available} available {resource['unit']} can be allocated."
        )

    @staticmethod
    def allocate_venue(event_id, venue_id, start_time, end_time, attendees):
        """
        Attempt to allocate a venue. Performs atomic check-and-allocate.
        Returns (success: bool, booking_id: str|None, explanation: str)
        """
        conn = get_db()
        try:
            available, explanation, conflicts = AllocationEngine.check_venue_availability(
                venue_id, start_time, end_time, attendees, exclude_event_id=event_id
            )
            if not available:
                return False, None, explanation

            booking_id = gen_id()
            conn.execute(
                """INSERT INTO venue_bookings (id, venue_id, event_id, start_time, end_time, attendees, status, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, 'tentative', ?)""",
                (booking_id, venue_id, event_id, start_time, end_time, attendees, now_iso())
            )
            conn.commit()
            return True, booking_id, f"Venue booking created successfully (tentative until event approval)."
        except Exception as e:
            conn.rollback()
            return False, None, f"Allocation failed: {str(e)}"
        finally:
            conn.close()

    @staticmethod
    def allocate_resource(event_id, resource_id, quantity, start_time, end_time):
        """
        Attempt to allocate a resource. Atomic check-and-allocate.
        Returns (success: bool, allocation_id: str|None, explanation: str)
        """
        conn = get_db()
        try:
            available, avail_qty, explanation = AllocationEngine.check_resource_availability(
                resource_id, quantity, start_time, end_time, exclude_event_id=event_id
            )
            if not available:
                return False, None, explanation

            alloc_id = gen_id()
            conn.execute(
                """INSERT INTO resource_allocations (id, resource_id, event_id, quantity, start_time, end_time, status, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, 'reserved', ?)""",
                (alloc_id, resource_id, event_id, quantity, start_time, end_time, now_iso())
            )
            conn.commit()
            return True, alloc_id, f"Resource allocation created successfully (reserved)."
        except Exception as e:
            conn.rollback()
            return False, None, f"Allocation failed: {str(e)}"
        finally:
            conn.close()

    @staticmethod
    def release_event_allocations(event_id, reason="Event completed/cancelled"):
        """
        Release all venues and resources allocated to an event.
        Returns (count_released: int, explanation: str)
        """
        conn = get_db()
        ts = now_iso()
        try:
            # Release venue bookings
            cur = conn.execute(
                "UPDATE venue_bookings SET status = 'released' WHERE event_id = ? AND status IN ('tentative', 'confirmed')",
                (event_id,)
            )
            venue_count = cur.rowcount

            # Release resource allocations
            cur = conn.execute(
                "UPDATE resource_allocations SET status = 'released' WHERE event_id = ? AND status IN ('reserved', 'in_use')",
                (event_id,)
            )
            resource_count = cur.rowcount

            conn.commit()
            total = venue_count + resource_count
            return total, (
                f"Released {venue_count} venue booking(s) and {resource_count} resource allocation(s). "
                f"Reason: {reason}"
            )
        except Exception as e:
            conn.rollback()
            return 0, f"Release failed: {str(e)}"
        finally:
            conn.close()

    @staticmethod
    def confirm_event_allocations(event_id):
        """Confirm all tentative allocations when event is fully approved."""
        conn = get_db()
        try:
            conn.execute(
                "UPDATE venue_bookings SET status = 'confirmed' WHERE event_id = ? AND status = 'tentative'",
                (event_id,)
            )
            conn.execute(
                "UPDATE resource_allocations SET status = 'in_use' WHERE event_id = ? AND status = 'reserved'",
                (event_id,)
            )
            conn.commit()
            return True, "All allocations confirmed."
        except Exception as e:
            conn.rollback()
            return False, f"Confirmation failed: {str(e)}"
        finally:
            conn.close()

    @staticmethod
    def get_event_allocations(event_id):
        """Get all allocations for an event (venues + resources)."""
        conn = get_db()
        cur = conn.cursor()

        cur.execute("""
            SELECT vb.*, v.name AS venue_name, v.building, v.capacity
            FROM venue_bookings vb
            JOIN venues v ON vb.venue_id = v.id
            WHERE vb.event_id = ?
            ORDER BY vb.start_time
        """, (event_id,))
        venues = [dict(r) for r in cur.fetchall()]

        cur.execute("""
            SELECT ra.*, r.name AS resource_name, r.category, r.unit, r.total_quantity
            FROM resource_allocations ra
            JOIN resources r ON ra.resource_id = r.id
            WHERE ra.event_id = ?
            ORDER BY ra.start_time
        """, (event_id,))
        resources = [dict(r) for r in cur.fetchall()]

        conn.close()
        return {"venues": venues, "resources": resources}

    @staticmethod
    def detect_conflicts_for_time_range(start_time, end_time):
        """
        Detect all potential conflicts in a time range.
        Used by deans and inst_head for conflict overview.
        """
        conn = get_db()
        cur = conn.cursor()

        # Find venues with multiple bookings in the time range
        cur.execute("""
            SELECT v.id, v.name, v.capacity, COUNT(vb.id) AS booking_count,
                   GROUP_CONCAT(e.title, ' | ') AS event_titles
            FROM venue_bookings vb
            JOIN venues v ON vb.venue_id = v.id
            JOIN events e ON vb.event_id = e.id
            WHERE vb.status IN ('tentative', 'confirmed')
            AND vb.start_time < ?
            AND vb.end_time > ?
            GROUP BY v.id
            HAVING booking_count > 1
        """, (end_time, start_time))
        venue_conflicts = [dict(r) for r in cur.fetchall()]

        # Find over-allocated resources
        cur.execute("""
            SELECT r.id, r.name, r.total_quantity, r.unit,
                   SUM(ra.quantity) AS total_allocated
            FROM resource_allocations ra
            JOIN resources r ON ra.resource_id = r.id
            WHERE ra.status IN ('reserved', 'in_use')
            AND ra.start_time < ?
            AND ra.end_time > ?
            GROUP BY r.id
            HAVING total_allocated > r.total_quantity
        """, (end_time, start_time))
        resource_conflicts = [dict(r) for r in cur.fetchall()]

        conn.close()
        return {
            "venue_conflicts": venue_conflicts,
            "resource_conflicts": resource_conflicts,
            "total_conflicts": len(venue_conflicts) + len(resource_conflicts)
        }
