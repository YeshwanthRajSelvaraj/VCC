/* ═══════════════════════════════════════════════════════════
   IERMS — Modals & Actions (Part 3)
   Event creation, detail view, approval, venue/resource mgmt
   ═══════════════════════════════════════════════════════════ */

// ─── Modal Helpers ──────────────────────────────────────
function openModal(html) {
    const overlay = document.createElement('div');
    overlay.className = 'modal-overlay';
    overlay.id = 'modal-overlay';
    overlay.onclick = (e) => { if (e.target === overlay) closeModal(); };
    overlay.innerHTML = html;
    document.body.appendChild(overlay);
}

function closeModal() {
    const m = document.getElementById('modal-overlay');
    if (m) m.remove();
}

// ─── Create Event Modal ─────────────────────────────────
function showCreateEventModal() {
    openModal(`<div class="modal modal-lg"><div class="modal-header">
        <h3>📅 Create New Event</h3><button class="modal-close" onclick="closeModal()">✕</button></div>
        <div class="modal-body">
        <div class="detail-grid">
            <div class="form-group"><label>Event Title *</label>
            <input id="new-title" placeholder="Annual Tech Symposium"></div>
            <div class="form-group"><label>Event Type *</label>
            <select id="new-type"><option value="academic">Academic</option><option value="cultural">Cultural</option>
            <option value="sports">Sports</option><option value="seminar">Seminar</option>
            <option value="workshop">Workshop</option><option value="conference">Conference</option></select></div>
        </div>
        <div class="form-group"><label>Description</label>
        <textarea id="new-desc" placeholder="Describe the event purpose and agenda..."></textarea></div>
        <div class="detail-grid">
            <div class="form-group"><label>Start Time *</label><input id="new-start" type="datetime-local"></div>
            <div class="form-group"><label>End Time *</label><input id="new-end" type="datetime-local"></div>
            <div class="form-group"><label>Expected Attendees *</label><input id="new-attendees" type="number" min="1" value="50"></div>
            <div class="form-group"><label>Priority (1-10)</label><input id="new-priority" type="number" min="1" max="10" value="5"></div>
        </div></div>
        <div class="modal-footer"><button class="btn btn-secondary" onclick="closeModal()">Cancel</button>
        <button class="btn btn-primary" onclick="createEvent()">Create Event</button></div></div>`);
}

async function createEvent() {
    const data = {
        title: document.getElementById('new-title').value,
        event_type: document.getElementById('new-type').value,
        description: document.getElementById('new-desc').value,
        start_time: document.getElementById('new-start').value,
        end_time: document.getElementById('new-end').value,
        expected_attendees: parseInt(document.getElementById('new-attendees').value),
        priority: parseInt(document.getElementById('new-priority').value) || 5,
    };
    if (!data.title || !data.start_time || !data.end_time || !data.expected_attendees) {
        showToast('warning', 'Missing Fields', 'Please fill all required fields.'); return;
    }
    try {
        const res = await API.post('/events', data);
        showToast('success', 'Event Created', `"${data.title}" saved as draft. Add venue & resources, then submit for approval.`);
        closeModal();
        await loadEvents();
        renderContent();
        showEventDetail(res.id);
    } catch (e) { showToast('error', 'Error', e.message); }
}

// ─── Event Detail View ──────────────────────────────────
async function showEventDetail(eventId) {
    try {
        const e = await API.get(`/events/${eventId}`);
        const allocs = e.allocations || { venues: [], resources: [] };
        const history = e.approval_history || [];
        const canEdit = State.user?.role === 'coordinator' && e.coordinator_id === State.user?.id;
        const isDraft = e.status === 'draft';
        const isActive = e.status === 'active';

        let venueHtml = allocs.venues.length ?
            allocs.venues.map(v => `<div class="resource-card"><div class="rc-header">
                <span class="rc-name">${v.venue_name}</span>${fmtStatus(v.status)}</div>
                <div class="text-muted" style="font-size:0.78rem">📍 ${v.building} • Cap: ${v.capacity}</div>
                <div class="text-muted" style="font-size:0.75rem">👥 ${v.attendees} attendees • ${fmtDate(v.start_time)} → ${fmtDate(v.end_time)}</div>
            </div>`).join('') :
            '<div class="text-muted">No venues booked yet.</div>';

        let resourceHtml = allocs.resources.length ?
            allocs.resources.map(r => `<div class="resource-card"><div class="rc-header">
                <span class="rc-name">${r.resource_name}</span>${fmtStatus(r.status)}</div>
                <div class="text-muted" style="font-size:0.78rem">${r.quantity} ${r.unit} of ${r.total_quantity} total</div>
                <div class="text-muted" style="font-size:0.75rem">${fmtDate(r.start_time)} → ${fmtDate(r.end_time)}</div>
            </div>`).join('') :
            '<div class="text-muted">No resources allocated yet.</div>';

        let timelineHtml = history.length ? `<div class="timeline">${history.map(h =>
            `<div class="timeline-item ${h.decision}"><div class="timeline-header">
                <span class="approver">${h.approver_name}</span>${fmtRole(h.approver_role)}
                ${fmtStatus(h.decision)}</div>
                <div class="timeline-time">${fmtDate(h.decided_at)}</div>
                <div class="timeline-reason">${h.reason}</div></div>`).join('')}</div>` :
            '<div class="text-muted">No approval decisions yet.</div>';

        let actionsHtml = '';
        if (canEdit && isDraft) {
            actionsHtml = `<button class="btn btn-primary" onclick="closeModal();showAddVenueModal('${e.id}')">+ Add Venue</button>
                <button class="btn btn-secondary" onclick="closeModal();showAddResourceModal('${e.id}')">+ Add Resource</button>
                <button class="btn btn-success" onclick="closeModal();submitEvent('${e.id}')">Submit for Approval</button>`;
        }
        if (canEdit && isActive) {
            actionsHtml = `<button class="btn btn-secondary" onclick="closeModal();showAddResourceModal('${e.id}')">+ Add Resource</button>`;
        }

        openModal(`<div class="modal modal-lg"><div class="modal-header">
            <h3>📅 ${e.title}</h3><button class="modal-close" onclick="closeModal()">✕</button></div>
            <div class="modal-body">
            <div class="detail-grid">
                <div class="detail-item"><div class="detail-label">Status</div><div class="detail-value">${fmtStatus(e.status)}</div></div>
                <div class="detail-item"><div class="detail-label">Type</div><div class="detail-value">${e.event_type}</div></div>
                <div class="detail-item"><div class="detail-label">Coordinator</div><div class="detail-value">${e.coordinator_name}</div></div>
                <div class="detail-item"><div class="detail-label">Department</div><div class="detail-value">${e.department_name}</div></div>
                <div class="detail-item"><div class="detail-label">School</div><div class="detail-value">${e.school_name}</div></div>
                <div class="detail-item"><div class="detail-label">Priority</div><div class="detail-value">⭐ ${e.priority}/10</div></div>
                <div class="detail-item"><div class="detail-label">Attendees</div><div class="detail-value">${e.expected_attendees}</div></div>
                <div class="detail-item"><div class="detail-label">Version</div><div class="detail-value">v${e.version}</div></div>
                <div class="detail-item"><div class="detail-label">Start</div><div class="detail-value font-mono">${fmtDate(e.start_time)}</div></div>
                <div class="detail-item"><div class="detail-label">End</div><div class="detail-value font-mono">${fmtDate(e.end_time)}</div></div>
            </div>
            ${e.description ? `<div class="mb-2"><strong>Description:</strong><br><span class="text-muted">${e.description}</span></div>` : ''}
            ${e.rejection_feedback ? `<div class="mb-2" style="padding:0.75rem;background:var(--danger-bg);border-radius:var(--radius-md);border-left:3px solid var(--danger)">
                <strong class="text-danger">Feedback:</strong> ${e.rejection_feedback}</div>` : ''}
            <h4 class="mb-1 mt-2">🏢 Venue Bookings</h4><div class="resource-grid mb-2">${venueHtml}</div>
            <h4 class="mb-1 mt-2">📦 Resource Allocations</h4><div class="resource-grid mb-2">${resourceHtml}</div>
            <h4 class="mb-1 mt-2">📋 Approval History</h4>${timelineHtml}</div>
            ${actionsHtml ? `<div class="modal-footer">${actionsHtml}</div>` : ''}</div>`);
    } catch (e) { showToast('error', 'Error', e.message); }
}

// ─── Add Venue Modal ────────────────────────────────────
async function showAddVenueModal(eventId) {
    await loadVenues();
    const opts = State.venues.filter(v => v.is_available).map(v =>
        `<option value="${v.id}">${v.name} (${v.building}, cap: ${v.capacity})</option>`).join('');
    openModal(`<div class="modal"><div class="modal-header">
        <h3>🏢 Book Venue</h3><button class="modal-close" onclick="closeModal()">✕</button></div>
        <div class="modal-body">
        <div class="form-group"><label>Venue</label><select id="book-venue">${opts}</select></div>
        <div class="detail-grid">
            <div class="form-group"><label>Start Time</label><input id="book-start" type="datetime-local"></div>
            <div class="form-group"><label>End Time</label><input id="book-end" type="datetime-local"></div>
        </div>
        <div class="form-group"><label>Attendees</label><input id="book-attendees" type="number" min="1" value="50"></div>
        </div><div class="modal-footer"><button class="btn btn-secondary" onclick="closeModal()">Cancel</button>
        <button class="btn btn-primary" onclick="bookVenue('${eventId}')">Book Venue</button></div></div>`);
}

async function bookVenue(eventId) {
    try {
        const res = await API.post(`/venues/${document.getElementById('book-venue').value}/book`, {
            event_id: eventId, start_time: document.getElementById('book-start').value,
            end_time: document.getElementById('book-end').value,
            attendees: parseInt(document.getElementById('book-attendees').value)
        });
        showToast(res.success ? 'success' : 'error', res.success ? 'Booked' : 'Conflict', res.explanation);
        closeModal(); showEventDetail(eventId);
    } catch (e) { showToast('error', 'Booking Failed', e.message); }
}

// ─── Add Resource Modal ─────────────────────────────────
async function showAddResourceModal(eventId) {
    await loadResources();
    const opts = State.resources.filter(r => r.is_operational).map(r =>
        `<option value="${r.id}">${r.name} (${r.total_quantity} ${r.unit})</option>`).join('');
    openModal(`<div class="modal"><div class="modal-header">
        <h3>📦 Allocate Resource</h3><button class="modal-close" onclick="closeModal()">✕</button></div>
        <div class="modal-body">
        <div class="form-group"><label>Resource</label><select id="alloc-resource">${opts}</select></div>
        <div class="form-group"><label>Quantity</label><input id="alloc-qty" type="number" min="1" value="1"></div>
        <div class="detail-grid">
            <div class="form-group"><label>Start Time</label><input id="alloc-start" type="datetime-local"></div>
            <div class="form-group"><label>End Time</label><input id="alloc-end" type="datetime-local"></div>
        </div></div>
        <div class="modal-footer"><button class="btn btn-secondary" onclick="closeModal()">Cancel</button>
        <button class="btn btn-primary" onclick="allocateResource('${eventId}')">Allocate</button></div></div>`);
}

async function allocateResource(eventId) {
    try {
        const res = await API.post(`/resources/${document.getElementById('alloc-resource').value}/allocate`, {
            event_id: eventId, quantity: parseInt(document.getElementById('alloc-qty').value),
            start_time: document.getElementById('alloc-start').value,
            end_time: document.getElementById('alloc-end').value
        });
        showToast(res.success ? 'success' : 'error', res.success ? 'Allocated' : 'Conflict', res.explanation);
        closeModal(); showEventDetail(eventId);
    } catch (e) { showToast('error', 'Allocation Failed', e.message); }
}

// ─── Approval Modal ─────────────────────────────────────
function showApprovalModal(eventId, decision) {
    const titles = { approved: 'Approve Event', rejected: 'Reject Event', modification_requested: 'Request Modification' };
    const colors = { approved: 'btn-success', rejected: 'btn-danger', modification_requested: 'btn-warning' };
    openModal(`<div class="modal"><div class="modal-header">
        <h3>${titles[decision]}</h3><button class="modal-close" onclick="closeModal()">✕</button></div>
        <div class="modal-body">
        <div class="form-group"><label>Reason / Justification *</label>
        <textarea id="approval-reason" placeholder="Provide a detailed reason for this decision (required for audit trail)..."></textarea></div>
        <div class="form-group"><label>Conditions (optional)</label>
        <input id="approval-conditions" placeholder="Any conditions for approval..."></div></div>
        <div class="modal-footer"><button class="btn btn-secondary" onclick="closeModal()">Cancel</button>
        <button class="btn ${colors[decision]}" onclick="submitDecision('${eventId}','${decision}')">Confirm ${titles[decision]}</button></div></div>`);
}

async function submitDecision(eventId, decision) {
    const reason = document.getElementById('approval-reason').value.trim();
    if (!reason) { showToast('warning', 'Required', 'A reason is mandatory for every decision.'); return; }
    try {
        const res = await API.post(`/approvals/${eventId}/decide`, {
            decision, reason, conditions: document.getElementById('approval-conditions').value
        });
        showToast('success', 'Decision Recorded', res.message);
        closeModal(); await refreshData();
    } catch (e) { showToast('error', 'Error', e.message); }
}

// ─── Event Lifecycle Actions ────────────────────────────
async function submitEvent(id) {
    try {
        const r = await API.post(`/events/${id}/submit`);
        showToast('success', 'Submitted', r.message); await refreshData();
    } catch (e) { showToast('error', 'Error', e.message); }
}

async function startEvent(id) {
    try {
        const r = await API.post(`/events/${id}/start`);
        showToast('success', 'Started', r.message); await refreshData();
    } catch (e) { showToast('error', 'Error', e.message); }
}

async function completeEvent(id) {
    try {
        const r = await API.post(`/events/${id}/complete`);
        showToast('success', 'Completed', r.message); await refreshData();
    } catch (e) { showToast('error', 'Error', e.message); }
}

// ─── Admin Actions ──────────────────────────────────────
async function toggleVenueAvailability(id, avail) {
    try {
        await API.put(`/venues/${id}/availability`, { is_available: avail === 'true' });
        showToast('success', 'Updated', 'Venue availability changed.'); await loadVenues(); renderContent();
    } catch (e) { showToast('error', 'Error', e.message); }
}

async function toggleResourceStatus(id, op) {
    try {
        await API.put(`/resources/${id}/availability`, { is_operational: op === 'true', maintenance_note: op === 'true' ? null : 'Under maintenance' });
        showToast('success', 'Updated', 'Resource status changed.'); await loadResources(); renderContent();
    } catch (e) { showToast('error', 'Error', e.message); }
}

function showCreateVenueModal() {
    openModal(`<div class="modal"><div class="modal-header"><h3>🏢 Add Venue</h3>
        <button class="modal-close" onclick="closeModal()">✕</button></div><div class="modal-body">
        <div class="form-group"><label>Name</label><input id="nv-name" placeholder="Seminar Hall C"></div>
        <div class="form-group"><label>Building</label><input id="nv-building" placeholder="Science Block"></div>
        <div class="form-group"><label>Capacity</label><input id="nv-cap" type="number" min="1" value="100"></div></div>
        <div class="modal-footer"><button class="btn btn-secondary" onclick="closeModal()">Cancel</button>
        <button class="btn btn-primary" onclick="createVenue()">Create</button></div></div>`);
}

async function createVenue() {
    try {
        await API.post('/venues', {
            name: document.getElementById('nv-name').value,
            building: document.getElementById('nv-building').value,
            capacity: parseInt(document.getElementById('nv-cap').value)
        });
        showToast('success', 'Created', 'Venue added.'); closeModal(); await loadVenues(); renderContent();
    } catch (e) { showToast('error', 'Error', e.message); }
}

function showCreateResourceModal() {
    openModal(`<div class="modal"><div class="modal-header"><h3>📦 Add Resource</h3>
        <button class="modal-close" onclick="closeModal()">✕</button></div><div class="modal-body">
        <div class="form-group"><label>Name</label><input id="nr-name" placeholder="Laptop Stands"></div>
        <div class="form-group"><label>Category</label><select id="nr-cat">
        <option value="equipment">Equipment</option><option value="food">Food</option>
        <option value="facility">Facility</option><option value="itc_service">ITC Service</option>
        <option value="accommodation">Accommodation</option></select></div>
        <div class="detail-grid"><div class="form-group"><label>Quantity</label><input id="nr-qty" type="number" min="1" value="10"></div>
        <div class="form-group"><label>Unit</label><input id="nr-unit" value="units"></div></div></div>
        <div class="modal-footer"><button class="btn btn-secondary" onclick="closeModal()">Cancel</button>
        <button class="btn btn-primary" onclick="createResource()">Create</button></div></div>`);
}

async function createResource() {
    try {
        await API.post('/resources', {
            name: document.getElementById('nr-name').value,
            category: document.getElementById('nr-cat').value,
            total_quantity: parseInt(document.getElementById('nr-qty').value),
            unit: document.getElementById('nr-unit').value
        });
        showToast('success', 'Created', 'Resource added.'); closeModal(); await loadResources(); renderContent();
    } catch (e) { showToast('error', 'Error', e.message); }
}

// ─── App Init ───────────────────────────────────────────
(async function init() {
    if (State.token) {
        await loadUserProfile();
        if (State.user) connectSSE();
    }
    render();
})();
