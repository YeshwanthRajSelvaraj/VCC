"""
IERMS — Database Layer
Manages SQLite schema, connection pooling, and migration.
All tables enforce referential integrity and hard constraints.
"""
import sqlite3
import os
import uuid
from datetime import datetime

# On Vercel serverless, only /tmp is writable
if os.environ.get("VERCEL"):
    DB_PATH = "/tmp/ierms.db"
else:
    DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "ierms.db")

_db_initialized = False


def get_db():
    """Get a thread-local database connection with WAL mode and FK enforcement."""
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def gen_id():
    return str(uuid.uuid4())


def now_iso():
    return datetime.utcnow().isoformat() + "Z"


def init_db():
    """Initialize the database schema. Idempotent."""
    conn = get_db()
    cur = conn.cursor()

    cur.executescript("""
    -- Schools
    CREATE TABLE IF NOT EXISTS schools (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL UNIQUE,
        created_at TEXT NOT NULL
    );

    -- Departments
    CREATE TABLE IF NOT EXISTS departments (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        school_id TEXT NOT NULL REFERENCES schools(id),
        created_at TEXT NOT NULL,
        UNIQUE(name, school_id)
    );

    -- Users
    CREATE TABLE IF NOT EXISTS users (
        id TEXT PRIMARY KEY,
        username TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL,
        full_name TEXT NOT NULL,
        email TEXT NOT NULL UNIQUE,
        role TEXT NOT NULL CHECK(role IN ('coordinator','hod','dean','inst_head','admin')),
        department_id TEXT REFERENCES departments(id),
        school_id TEXT REFERENCES schools(id),
        is_active INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL
    );

    -- Venues
    CREATE TABLE IF NOT EXISTS venues (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        building TEXT NOT NULL,
        capacity INTEGER NOT NULL CHECK(capacity > 0),
        amenities TEXT DEFAULT '[]',
        is_available INTEGER NOT NULL DEFAULT 1,
        managed_by TEXT REFERENCES users(id),
        created_at TEXT NOT NULL
    );

    -- Resources
    CREATE TABLE IF NOT EXISTS resources (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        category TEXT NOT NULL CHECK(category IN ('food','equipment','facility','itc_service','accommodation')),
        total_quantity INTEGER NOT NULL CHECK(total_quantity >= 0),
        unit TEXT NOT NULL DEFAULT 'units',
        managed_by TEXT REFERENCES users(id),
        is_operational INTEGER NOT NULL DEFAULT 1,
        maintenance_note TEXT,
        created_at TEXT NOT NULL
    );

    -- Events
    CREATE TABLE IF NOT EXISTS events (
        id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        description TEXT,
        event_type TEXT NOT NULL CHECK(event_type IN ('academic','cultural','sports','seminar','workshop','conference')),
        coordinator_id TEXT NOT NULL REFERENCES users(id),
        department_id TEXT NOT NULL REFERENCES departments(id),
        school_id TEXT NOT NULL REFERENCES schools(id),
        priority INTEGER NOT NULL DEFAULT 5 CHECK(priority BETWEEN 1 AND 10),
        start_time TEXT NOT NULL,
        end_time TEXT NOT NULL,
        expected_attendees INTEGER NOT NULL CHECK(expected_attendees > 0),
        status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN (
            'draft','pending_hod','pending_dean','pending_head',
            'approved','active','completed','cancelled','rejected'
        )),
        version INTEGER NOT NULL DEFAULT 1,
        rejection_feedback TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );

    -- Venue Bookings
    CREATE TABLE IF NOT EXISTS venue_bookings (
        id TEXT PRIMARY KEY,
        venue_id TEXT NOT NULL REFERENCES venues(id),
        event_id TEXT NOT NULL REFERENCES events(id),
        start_time TEXT NOT NULL,
        end_time TEXT NOT NULL,
        attendees INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'tentative' CHECK(status IN ('tentative','confirmed','released','cancelled')),
        created_at TEXT NOT NULL
    );

    -- Resource Allocations
    CREATE TABLE IF NOT EXISTS resource_allocations (
        id TEXT PRIMARY KEY,
        resource_id TEXT NOT NULL REFERENCES resources(id),
        event_id TEXT NOT NULL REFERENCES events(id),
        quantity INTEGER NOT NULL CHECK(quantity > 0),
        start_time TEXT NOT NULL,
        end_time TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'reserved' CHECK(status IN ('reserved','in_use','released','cancelled')),
        created_at TEXT NOT NULL
    );

    -- Approval Records
    CREATE TABLE IF NOT EXISTS approval_records (
        id TEXT PRIMARY KEY,
        event_id TEXT NOT NULL REFERENCES events(id),
        approver_id TEXT NOT NULL REFERENCES users(id),
        approval_level TEXT NOT NULL CHECK(approval_level IN ('hod','dean','inst_head')),
        decision TEXT NOT NULL CHECK(decision IN ('approved','rejected','modification_requested')),
        reason TEXT NOT NULL,
        conditions TEXT,
        decided_at TEXT NOT NULL
    );

    -- Audit Log (append-only)
    CREATE TABLE IF NOT EXISTS audit_log (
        id TEXT PRIMARY KEY,
        actor_id TEXT NOT NULL,
        action TEXT NOT NULL,
        entity_type TEXT NOT NULL,
        entity_id TEXT,
        before_state TEXT,
        after_state TEXT,
        explanation TEXT NOT NULL,
        timestamp TEXT NOT NULL
    );

    -- Indices for performance
    CREATE INDEX IF NOT EXISTS idx_events_coordinator ON events(coordinator_id);
    CREATE INDEX IF NOT EXISTS idx_events_department ON events(department_id);
    CREATE INDEX IF NOT EXISTS idx_events_school ON events(school_id);
    CREATE INDEX IF NOT EXISTS idx_events_status ON events(status);
    CREATE INDEX IF NOT EXISTS idx_venue_bookings_venue ON venue_bookings(venue_id);
    CREATE INDEX IF NOT EXISTS idx_venue_bookings_time ON venue_bookings(start_time, end_time);
    CREATE INDEX IF NOT EXISTS idx_resource_alloc_resource ON resource_allocations(resource_id);
    CREATE INDEX IF NOT EXISTS idx_resource_alloc_time ON resource_allocations(start_time, end_time);
    CREATE INDEX IF NOT EXISTS idx_approval_event ON approval_records(event_id);
    CREATE INDEX IF NOT EXISTS idx_audit_entity ON audit_log(entity_type, entity_id);
    CREATE INDEX IF NOT EXISTS idx_audit_actor ON audit_log(actor_id);
    CREATE INDEX IF NOT EXISTS idx_audit_timestamp ON audit_log(timestamp);
    """)

    conn.commit()
    conn.close()


def seed_data():
    """Seed initial institutional hierarchy and demo data."""
    conn = get_db()
    cur = conn.cursor()

    # Check if already seeded
    cur.execute("SELECT COUNT(*) FROM schools")
    if cur.fetchone()[0] > 0:
        conn.close()
        return

    import bcrypt
    ts = now_iso()

    # Schools
    schools = [
        (gen_id(), "School of Engineering", ts),
        (gen_id(), "School of Sciences", ts),
        (gen_id(), "School of Management", ts),
    ]
    cur.executemany("INSERT INTO schools VALUES (?,?,?)", schools)

    # Departments
    depts = [
        (gen_id(), "Computer Science", schools[0][0], ts),
        (gen_id(), "Electrical Engineering", schools[0][0], ts),
        (gen_id(), "Mechanical Engineering", schools[0][0], ts),
        (gen_id(), "Physics", schools[1][0], ts),
        (gen_id(), "Chemistry", schools[1][0], ts),
        (gen_id(), "Business Administration", schools[2][0], ts),
        (gen_id(), "Finance", schools[2][0], ts),
    ]
    cur.executemany("INSERT INTO departments VALUES (?,?,?,?)", depts)

    def hash_pw(pw):
        return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()

    # Users — one of each role with realistic mappings
    users = [
        # Coordinators (CS, EE, Physics, BA)
        (gen_id(), "coord_cs", hash_pw("pass123"), "Arjun Mehta", "arjun@univ.edu", "coordinator", depts[0][0], schools[0][0], 1, ts),
        (gen_id(), "coord_ee", hash_pw("pass123"), "Priya Sharma", "priya@univ.edu", "coordinator", depts[1][0], schools[0][0], 1, ts),
        (gen_id(), "coord_phy", hash_pw("pass123"), "Rahul Gupta", "rahul@univ.edu", "coordinator", depts[3][0], schools[1][0], 1, ts),
        (gen_id(), "coord_ba", hash_pw("pass123"), "Sneha Kapoor", "sneha@univ.edu", "coordinator", depts[5][0], schools[2][0], 1, ts),
        # HODs
        (gen_id(), "hod_cs", hash_pw("pass123"), "Dr. Vikram Patel", "vikram@univ.edu", "hod", depts[0][0], schools[0][0], 1, ts),
        (gen_id(), "hod_ee", hash_pw("pass123"), "Dr. Ananya Singh", "ananya@univ.edu", "hod", depts[1][0], schools[0][0], 1, ts),
        (gen_id(), "hod_phy", hash_pw("pass123"), "Dr. Sunil Kumar", "sunil@univ.edu", "hod", depts[3][0], schools[1][0], 1, ts),
        (gen_id(), "hod_ba", hash_pw("pass123"), "Dr. Meera Reddy", "meera@univ.edu", "hod", depts[5][0], schools[2][0], 1, ts),
        # Deans
        (gen_id(), "dean_eng", hash_pw("pass123"), "Prof. Rajesh Iyer", "rajesh@univ.edu", "dean", depts[0][0], schools[0][0], 1, ts),
        (gen_id(), "dean_sci", hash_pw("pass123"), "Prof. Kavita Nair", "kavita@univ.edu", "dean", depts[3][0], schools[1][0], 1, ts),
        (gen_id(), "dean_mgmt", hash_pw("pass123"), "Prof. Sanjay Das", "sanjay@univ.edu", "dean", depts[5][0], schools[2][0], 1, ts),
        # Institutional Head
        (gen_id(), "inst_head", hash_pw("pass123"), "Dr. Amitabh Verma", "amitabh@univ.edu", "inst_head", None, None, 1, ts),
        # Admin / ITC
        (gen_id(), "admin_itc", hash_pw("pass123"), "Ramesh Joshi", "ramesh@univ.edu", "admin", None, None, 1, ts),
    ]
    cur.executemany("INSERT INTO users VALUES (?,?,?,?,?,?,?,?,?,?)", users)

    admin_id = users[-1][0]

    # Venues
    venues = [
        (gen_id(), "Main Auditorium", "Central Block", 500, '["projector","sound_system","ac","lighting"]', 1, admin_id, ts),
        (gen_id(), "Seminar Hall A", "Engineering Block", 120, '["projector","whiteboard","ac"]', 1, admin_id, ts),
        (gen_id(), "Seminar Hall B", "Engineering Block", 80, '["projector","whiteboard","ac"]', 1, admin_id, ts),
        (gen_id(), "Conference Room 1", "Admin Block", 30, '["projector","video_conf","ac"]', 1, admin_id, ts),
        (gen_id(), "Open Air Theatre", "Campus Ground", 1000, '["stage","sound_system","lighting"]', 1, admin_id, ts),
        (gen_id(), "Computer Lab 1", "IT Block", 60, '["computers","projector","ac"]', 1, admin_id, ts),
        (gen_id(), "Sports Complex", "Sports Block", 2000, '["field","track","seating"]', 1, admin_id, ts),
        (gen_id(), "Library Conference Room", "Library Block", 25, '["projector","whiteboard","ac"]', 1, admin_id, ts),
    ]
    cur.executemany("INSERT INTO venues VALUES (?,?,?,?,?,?,?,?)", venues)

    # Resources
    resources = [
        (gen_id(), "Portable Projectors", "equipment", 15, "units", admin_id, 1, None, ts),
        (gen_id(), "PA System", "equipment", 5, "units", admin_id, 1, None, ts),
        (gen_id(), "Folding Tables", "equipment", 50, "units", admin_id, 1, None, ts),
        (gen_id(), "Chairs (Extra)", "equipment", 200, "units", admin_id, 1, None, ts),
        (gen_id(), "Lunch Packets", "food", 1000, "packets", admin_id, 1, None, ts),
        (gen_id(), "Tea/Coffee Service", "food", 500, "servings", admin_id, 1, None, ts),
        (gen_id(), "Water Bottles", "food", 2000, "bottles", admin_id, 1, None, ts),
        (gen_id(), "Wi-Fi Hotspots", "itc_service", 10, "units", admin_id, 1, None, ts),
        (gen_id(), "Video Recording Setup", "itc_service", 3, "units", admin_id, 1, None, ts),
        (gen_id(), "Live Streaming Kit", "itc_service", 2, "units", admin_id, 1, None, ts),
        (gen_id(), "Guest House Rooms", "accommodation", 20, "rooms", admin_id, 1, None, ts),
        (gen_id(), "Hostel Rooms (Temp)", "accommodation", 50, "rooms", admin_id, 1, None, ts),
        (gen_id(), "Generator Backup", "facility", 3, "units", admin_id, 1, None, ts),
        (gen_id(), "Security Personnel", "facility", 30, "personnel", admin_id, 1, None, ts),
        (gen_id(), "Cleaning Crew", "facility", 15, "personnel", admin_id, 1, None, ts),
    ]
    cur.executemany("INSERT INTO resources VALUES (?,?,?,?,?,?,?,?,?)", resources)

    conn.commit()
    conn.close()
    print("[SEED] Database seeded with institutional hierarchy and demo data.")


def ensure_db():
    """Ensure DB is initialized (for serverless cold starts)."""
    global _db_initialized
    if not _db_initialized:
        init_db()
        seed_data()
        _db_initialized = True

