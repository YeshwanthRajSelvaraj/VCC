# IERMS — Institutional Event Resource Management System

A production-ready, browser-based web application for managing institutional events, venue occupancy, shared resources, and multi-level approvals across university hierarchies.

## 🚀 Features

- ✅ **Zero resource/venue overbooking** — Hard physical constraints enforced at the allocation layer
- ✅ **Strict role-based visibility and authority** — Least-privilege RBAC with query-level filtering
- ✅ **Real-time consistency** — Server-Sent Events for live dashboard updates
- ✅ **Full explainability** — Human-readable explanations for every decision
- ✅ **Clean lifecycle management** — Request → approval → execution → closure with audit trail

## 🏗️ Architecture

### Technology Stack

- **Frontend**: Vanilla HTML/CSS/JS (Zero-dependency SPA)
- **Backend**: Python 3 + Flask
- **Authentication**: JWT (flask-jwt-extended) + bcrypt
- **Database**: SQLite with WAL mode
- **Real-time**: Server-Sent Events (SSE)

### Project Structure

```
VCC/
├── ARCHITECTURE.md          # Detailed system architecture documentation
├── README.md                # This file
├── requirements.txt         # Python dependencies
├── app.py                   # Flask server (25+ API endpoints, SSE, auth)
├── backend/
│   ├── __init__.py
│   ├── database.py          # Schema, migrations, seed data
│   ├── rbac.py              # RBAC policy engine & visibility filters
│   ├── allocation_engine.py # Constraint solver & conflict detection
│   └── audit.py             # Append-only audit logger
└── frontend/
    ├── index.html           # SPA entry point
    ├── styles.css           # Design system (glassmorphism, responsive)
    ├── app.js               # Core app: state, API, auth, router
    ├── pages.js             # Dashboard page renderers
    └── actions.js           # Modals, CRUD, lifecycle operations
```

## 🚀 Quick Start

### Prerequisites

- Python 3.7+
- pip

### Installation

1. Clone the repository:
```bash
git clone <your-repo-url>
cd VCC
```

2. Install dependencies:
```bash
pip install -r requirements.txt
```

3. Run the application:
```bash
python app.py
```

4. Open your browser and navigate to:
```
http://localhost:5000
```

## 👥 Demo Accounts

All demo accounts use password: `pass123`

| Username | Role | Scope |
|----------|------|-------|
| `coord_cs` | Event Coordinator | CS Department |
| `coord_ee` | Event Coordinator | EE Department |
| `hod_cs` | Head of Department | CS Department |
| `hod_ee` | Head of Department | EE Department |
| `dean_eng` | Dean of School | Engineering |
| `dean_sci` | Dean of School | Sciences |
| `inst_head` | Institutional Head | Institution-wide |
| `admin_itc` | Admin / ITC Team | Infrastructure |

## 📋 Key Features

### Role-Based Access Control (RBAC)

- **Coordinator**: Create and manage own events
- **HOD**: Approve department events, view department venue occupancy
- **Dean**: Approve school events, view school-wide occupancy
- **Institutional Head**: Final approval, view all events and audit logs
- **Admin**: Manage venues, resources, and system configuration

### Event Lifecycle

```
DRAFT → PENDING_HOD → PENDING_DEAN → PENDING_HEAD → APPROVED → ACTIVE → COMPLETED
```

### Conflict Detection

- Automatic venue conflict detection with priority-based resolution
- Resource over-allocation prevention
- Hard capacity constraints (never overridable)

## 📚 Documentation

For detailed architecture, API reference, and design decisions, see [ARCHITECTURE.md](./ARCHITECTURE.md).

## 🔒 Security

- JWT-based authentication with 4-hour token expiry
- bcrypt password hashing
- SQL-level query filters for data visibility
- Parameterized queries to prevent SQL injection
- Append-only audit trail for compliance

## 📄 License

This project is licensed under the MIT License.

## 👨‍💻 Author

Created as a production-ready institutional event management system.
