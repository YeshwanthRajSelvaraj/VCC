/* ═══════════════════════════════════════════════════════════
   IERMS — Page Renderers (Part 2)
   Dashboard, Events, Approvals, Venues, Resources, Audit
   ═══════════════════════════════════════════════════════════ */

// ─── Dashboard Page ─────────────────────────────────────
function renderDashboardPage() {
    const s = State.stats;
    const sb = s.status_breakdown || {};
    const role = State.user?.role;
    let cards = `<div class="stat-card accent"><div class="stat-icon">📅</div>
        <div class="stat-value">${s.total_events || 0}</div><div class="stat-label">Total Events</div></div>`;
    cards += `<div class="stat-card success"><div class="stat-icon">🟢</div>
        <div class="stat-value">${s.active_events || 0}</div><div class="stat-label">Active Events</div></div>`;
    if (s.pending_approvals !== undefined && role !== 'coordinator')
        cards += `<div class="stat-card purple"><div class="stat-icon">⏳</div>
            <div class="stat-value">${s.pending_approvals}</div><div class="stat-label">Pending Approvals</div></div>`;
    cards += `<div class="stat-card info"><div class="stat-icon">✅</div>
        <div class="stat-value">${sb.approved || 0}</div><div class="stat-label">Approved</div></div>`;
    cards += `<div class="stat-card warning"><div class="stat-icon">📝</div>
        <div class="stat-value">${sb.draft || 0}</div><div class="stat-label">Drafts</div></div>`;
    if (s.venue_stats)
        cards += `<div class="stat-card danger"><div class="stat-icon">🏢</div>
            <div class="stat-value">${s.venue_stats.available || 0}/${s.venue_stats.total || 0}</div>
            <div class="stat-label">Venues Available</div></div>`;

    let recentHtml = '';
    if (State.events.length) {
        const recent = State.events.slice(0, 8);
        recentHtml = `<div class="card mt-3"><div class="card-header"><h3>📋 Recent Events</h3></div>
        <div class="table-wrapper"><table><thead><tr>
        <th>Title</th><th>Type</th><th>Date</th><th>Attendees</th><th>Status</th></tr></thead><tbody>
        ${recent.map(e => `<tr style="cursor:pointer" onclick="showEventDetail('${e.id}')">
            <td><strong>${e.title}</strong></td><td>${e.event_type}</td>
            <td class="font-mono" style="font-size:0.78rem">${fmtDate(e.start_time)}</td>
            <td>${e.expected_attendees}</td><td>${fmtStatus(e.status)}</td></tr>`).join('')}
        </tbody></table></div></div>`;
    }

    return `<div class="page-header"><h2>📊 Dashboard</h2>
        <div class="header-actions">${fmtRole(role)}</div></div>
        <div class="stats-grid">${cards}</div>${recentHtml}`;
}

// ─── Events Page ────────────────────────────────────────
function renderEventsPage() {
    const role = State.user?.role;
    const canCreate = role === 'coordinator';
    let html = `<div class="page-header"><h2>📅 ${canCreate ? 'My ' : ''}Events</h2>
        <div class="header-actions">${canCreate ? '<button class="btn btn-primary" onclick="showCreateEventModal()">+ New Event</button>' : ''}</div></div>`;

    if (!State.events.length) {
        html += `<div class="card"><div class="empty-state"><div class="empty-icon">📅</div>
            <h4>No Events Yet</h4><p>${canCreate ? 'Create your first event to get started.' : 'No events found in your scope.'}</p></div></div>`;
    } else {
        html += `<div class="card"><div class="table-wrapper"><table><thead><tr>
            <th>Title</th><th>Type</th><th>Coordinator</th><th>Department</th>
            <th>Start</th><th>Attendees</th><th>Priority</th><th>Status</th><th>Actions</th>
            </tr></thead><tbody>`;
        State.events.forEach(e => {
            let actions = `<button class="btn btn-sm btn-secondary" onclick="showEventDetail('${e.id}')">View</button>`;
            if (canCreate && e.status === 'draft') {
                actions += ` <button class="btn btn-sm btn-primary" onclick="submitEvent('${e.id}')">Submit</button>`;
            }
            if (canCreate && e.status === 'approved') {
                actions += ` <button class="btn btn-sm btn-success" onclick="startEvent('${e.id}')">Start</button>`;
            }
            if (canCreate && e.status === 'active') {
                actions += ` <button class="btn btn-sm btn-warning" onclick="completeEvent('${e.id}')">Complete</button>`;
            }
            html += `<tr><td><strong>${e.title}</strong></td><td>${e.event_type}</td>
                <td>${e.coordinator_name || '—'}</td><td>${e.department_name || '—'}</td>
                <td class="font-mono" style="font-size:0.78rem">${fmtDate(e.start_time)}</td>
                <td>${e.expected_attendees}</td><td>⭐ ${e.priority}</td>
                <td>${fmtStatus(e.status)}</td><td><div class="btn-group">${actions}</div></td></tr>`;
        });
        html += `</tbody></table></div></div>`;
    }
    return html;
}

// ─── Approvals Page ─────────────────────────────────────
function renderApprovalsPage() {
    let html = `<div class="page-header"><h2>✅ Pending Approvals</h2></div>`;
    if (!State.pendingApprovals.length) {
        html += `<div class="card"><div class="empty-state"><div class="empty-icon">✅</div>
            <h4>All Caught Up!</h4><p>No events are pending your approval.</p></div></div>`;
    } else {
        html += `<div class="card"><div class="table-wrapper"><table><thead><tr>
            <th>Title</th><th>Coordinator</th><th>Department</th><th>School</th>
            <th>Start</th><th>Priority</th><th>Attendees</th><th>Actions</th>
            </tr></thead><tbody>`;
        State.pendingApprovals.forEach(e => {
            html += `<tr><td><strong>${e.title}</strong></td><td>${e.coordinator_name || '—'}</td>
                <td>${e.department_name || '—'}</td><td>${e.school_name || '—'}</td>
                <td class="font-mono" style="font-size:0.78rem">${fmtDate(e.start_time)}</td>
                <td>⭐ ${e.priority}</td><td>${e.expected_attendees}</td>
                <td><div class="btn-group">
                <button class="btn btn-sm btn-secondary" onclick="showEventDetail('${e.id}')">View</button>
                <button class="btn btn-sm btn-success" onclick="showApprovalModal('${e.id}','approved')">Approve</button>
                <button class="btn btn-sm btn-danger" onclick="showApprovalModal('${e.id}','rejected')">Reject</button>
                <button class="btn btn-sm btn-warning" onclick="showApprovalModal('${e.id}','modification_requested')">Modify</button>
                </div></td></tr>`;
        });
        html += `</tbody></table></div></div>`;
    }
    return html;
}

// ─── Venues Page ────────────────────────────────────────
function renderVenuesPage() {
    loadVenues();
    let html = `<div class="page-header"><h2>🏢 Venues</h2>
        ${State.user?.role === 'admin' ? '<button class="btn btn-primary" onclick="showCreateVenueModal()">+ Add Venue</button>' : ''}</div>`;
    if (!State.venues.length) {
        html += `<div class="card"><div class="loading-overlay"><div class="spinner"></div>Loading venues...</div></div>`;
    } else {
        html += `<div class="resource-grid">`;
        State.venues.forEach(v => {
            const avail = v.is_available ? '<span class="badge badge-active">Available</span>' : '<span class="badge badge-rejected">Unavailable</span>';
            let amenities = '';
            try { amenities = (typeof v.amenities === 'string' ? JSON.parse(v.amenities) : v.amenities || []).join(', '); } catch (e) { }
            html += `<div class="resource-card"><div class="rc-header"><span class="rc-name">${v.name}</span>${avail}</div>
                <div class="rc-qty"><strong>${v.capacity}</strong> capacity</div>
                <div class="text-muted mt-1" style="font-size:0.78rem">📍 ${v.building}</div>
                ${amenities ? `<div class="text-muted mt-1" style="font-size:0.75rem">🔧 ${amenities}</div>` : ''}
                ${State.user?.role === 'admin' ? `<div class="mt-2"><button class="btn btn-sm btn-secondary"
                    onclick="toggleVenueAvailability('${v.id}',${v.is_available ? 'false' : 'true'})">${v.is_available ? 'Disable' : 'Enable'}</button></div>` : ''}
            </div>`;
        });
        html += `</div>`;
    }
    return html;
}

// ─── Resources Page ─────────────────────────────────────
function renderResourcesPage() {
    loadResources();
    let html = `<div class="page-header"><h2>📦 Resources</h2>
        ${State.user?.role === 'admin' ? '<button class="btn btn-primary" onclick="showCreateResourceModal()">+ Add Resource</button>' : ''}</div>`;
    if (!State.resources.length) {
        html += `<div class="card"><div class="loading-overlay"><div class="spinner"></div>Loading resources...</div></div>`;
    } else {
        const grouped = {};
        State.resources.forEach(r => { (grouped[r.category] = grouped[r.category] || []).push(r); });
        Object.entries(grouped).forEach(([cat, items]) => {
            html += `<h3 class="mb-1 mt-3" style="text-transform:capitalize">🏷️ ${cat.replace('_', ' ')}</h3>
                <div class="resource-grid mb-2">`;
            items.forEach(r => {
                const status = r.is_operational ? '<span class="badge badge-active">Operational</span>' : '<span class="badge badge-rejected">Down</span>';
                html += `<div class="resource-card"><div class="rc-header"><span class="rc-name">${r.name}</span>${status}</div>
                    <div class="rc-qty"><strong>${r.total_quantity}</strong> ${r.unit}</div>
                    ${r.maintenance_note ? `<div class="text-muted mt-1" style="font-size:0.75rem">⚠️ ${r.maintenance_note}</div>` : ''}
                    ${State.user?.role === 'admin' ? `<div class="mt-2"><button class="btn btn-sm btn-secondary"
                        onclick="toggleResourceStatus('${r.id}',${r.is_operational ? 'false' : 'true'})">
                        ${r.is_operational ? 'Mark Down' : 'Mark Operational'}</button></div>` : ''}
                </div>`;
            });
            html += `</div>`;
        });
    }
    return html;
}

// ─── Audit Page ─────────────────────────────────────────
function renderAuditPage() {
    loadAuditLogs();
    return `<div class="page-header"><h2>📜 Audit Trail</h2></div>
        <div class="card" id="audit-card"><div class="loading-overlay"><div class="spinner"></div>Loading audit logs...</div></div>`;
}

async function loadAuditLogs() {
    try {
        const d = await API.get('/audit?limit=100');
        const card = document.getElementById('audit-card');
        if (!card) return;
        if (!d.logs.length) {
            card.innerHTML = `<div class="empty-state"><div class="empty-icon">📜</div><h4>No Audit Entries</h4></div>`;
            return;
        }
        card.innerHTML = d.logs.map(l => `<div class="audit-entry">
            <div class="audit-header"><span class="audit-action">${l.action}</span>
            <span class="text-muted" style="font-size:0.75rem">${l.entity_type} • ${(l.entity_id || '').slice(0, 8)}</span>
            <span class="audit-time">${fmtDate(l.timestamp)}</span></div>
            <div class="audit-explanation">${l.explanation}</div></div>`).join('');
    } catch (e) { showToast('error', 'Error', e.message); }
}
