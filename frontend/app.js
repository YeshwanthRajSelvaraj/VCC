/* ═══════════════════════════════════════════════════════════
   IERMS — Frontend Application
   Single-page app with role-based dashboards
   ═══════════════════════════════════════════════════════════ */

// ─── State ──────────────────────────────────────────────
const State = {
    user: null,
    token: localStorage.getItem('ierms_token'),
    currentPage: 'dashboard',
    events: [],
    venues: [],
    resources: [],
    pendingApprovals: [],
    stats: {},
    sseConnection: null,
};

// ─── API Layer ──────────────────────────────────────────
const API = {
    base: '/api',
    async request(method, path, body = null) {
        const headers = { 'Content-Type': 'application/json' };
        if (State.token) headers['Authorization'] = `Bearer ${State.token}`;
        const opts = { method, headers };
        if (body) opts.body = JSON.stringify(body);
        const res = await fetch(`${this.base}${path}`, opts);
        const data = await res.json();
        if (res.status === 401) { logout(); throw new Error('Session expired'); }
        if (!res.ok) throw new Error(data.error || data.explanation || 'Request failed');
        return data;
    },
    get(p) { return this.request('GET', p); },
    post(p, b) { return this.request('POST', p, b); },
    put(p, b) { return this.request('PUT', p, b); },
};

// ─── Toast Notifications ────────────────────────────────
function showToast(type, title, message) {
    const icons = { success: '✓', error: '✕', warning: '⚠', info: 'ℹ' };
    const container = document.getElementById('toast-container');
    const toast = document.createElement('div');
    toast.className = `toast toast-${type}`;
    toast.innerHTML = `<span class="toast-icon">${icons[type] || 'ℹ'}</span>
        <div class="toast-content"><div class="toast-title">${title}</div>
        <div class="toast-message">${message}</div></div>`;
    container.appendChild(toast);
    setTimeout(() => { toast.style.opacity = '0'; toast.style.transform = 'translateX(40px)';
        setTimeout(() => toast.remove(), 300); }, 4000);
}

// ─── Auth ───────────────────────────────────────────────
async function login(username, password) {
    try {
        const data = await API.post('/auth/login', { username, password });
        State.token = data.token;
        State.user = data.user;
        localStorage.setItem('ierms_token', data.token);
        showToast('success', 'Welcome', `Logged in as ${data.user.full_name}`);
        await loadUserProfile();
        render();
        connectSSE();
    } catch (e) { showToast('error', 'Login Failed', e.message); }
}

function logout() {
    State.token = null; State.user = null;
    localStorage.removeItem('ierms_token');
    if (State.sseConnection) State.sseConnection.close();
    render();
}

async function loadUserProfile() {
    try { State.user = await API.get('/auth/me'); } catch (e) { logout(); }
}

// ─── SSE Real-time ──────────────────────────────────────
function connectSSE() {
    if (!State.token) return;
    try {
        const es = new EventSource(`/api/sse?token=${State.token}`);
        es.onmessage = () => {};
        es.addEventListener('event_submitted', () => refreshData());
        es.addEventListener('approval_decision', () => refreshData());
        es.addEventListener('event_started', () => refreshData());
        es.addEventListener('event_completed', () => refreshData());
        es.addEventListener('venue_update', () => refreshData());
        es.addEventListener('resource_update', () => refreshData());
        State.sseConnection = es;
    } catch (e) { console.log('SSE not available'); }
}

// ─── Data Loading ───────────────────────────────────────
async function refreshData() {
    await Promise.allSettled([loadStats(), loadEvents(),
        State.user?.role !== 'coordinator' ? loadPendingApprovals() : Promise.resolve()]);
    renderContent();
}

async function loadStats() {
    try { State.stats = await API.get('/dashboard/stats'); } catch (e) {}
}

async function loadEvents() {
    try { const d = await API.get('/events'); State.events = d.events || []; } catch (e) {}
}

async function loadPendingApprovals() {
    try { const d = await API.get('/approvals/pending'); State.pendingApprovals = d.pending || []; } catch (e) {}
}

async function loadVenues() {
    try { const d = await API.get('/venues'); State.venues = d.venues || []; } catch (e) {}
}

async function loadResources() {
    try { const d = await API.get('/resources'); State.resources = d.resources || []; } catch (e) {}
}

// ─── Formatting Helpers ─────────────────────────────────
function fmtDate(iso) {
    if (!iso) return '—';
    try { return new Date(iso).toLocaleString('en-IN', { dateStyle:'medium', timeStyle:'short' }); }
    catch { return iso; }
}

function fmtStatus(s) {
    const labels = { draft:'Draft', pending_hod:'Pending HOD', pending_dean:'Pending Dean',
        pending_head:'Pending Head', approved:'Approved', active:'Active',
        completed:'Completed', cancelled:'Cancelled', rejected:'Rejected',
        tentative:'Tentative', confirmed:'Confirmed', released:'Released',
        reserved:'Reserved', in_use:'In Use' };
    return `<span class="badge badge-${s}">${labels[s] || s}</span>`;
}

function fmtRole(r) {
    const labels = { coordinator:'Coordinator', hod:'HOD', dean:'Dean',
        inst_head:'Inst. Head', admin:'Admin' };
    return `<span class="badge badge-role-${r}">${labels[r] || r}</span>`;
}

function initials(name) {
    return (name || '?').split(' ').map(w => w[0]).join('').toUpperCase().slice(0, 2);
}

const roleColors = { coordinator:'#3b82f6', hod:'#8b5cf6', dean:'#ec4899',
    inst_head:'#fbbf24', admin:'#10b981' };

// ─── Router ─────────────────────────────────────────────
function navigate(page) { State.currentPage = page; renderContent(); }

// ─── Main Render ────────────────────────────────────────
function render() {
    const app = document.getElementById('app');
    if (!State.token || !State.user) { app.innerHTML = renderLogin(); return; }
    app.innerHTML = renderDashboardLayout();
    refreshData();
}

function renderContent() {
    const mc = document.getElementById('main-content');
    if (!mc) return;
    const pages = {
        dashboard: renderDashboardPage, events: renderEventsPage,
        approvals: renderApprovalsPage, venues: renderVenuesPage,
        resources: renderResourcesPage, audit: renderAuditPage,
    };
    mc.innerHTML = (pages[State.currentPage] || renderDashboardPage)();
    updateSidebarActive();
    updatePendingBadge();
}

function updateSidebarActive() {
    document.querySelectorAll('.nav-item').forEach(el => {
        el.classList.toggle('active', el.dataset.page === State.currentPage);
    });
}

function updatePendingBadge() {
    const badge = document.getElementById('pending-badge');
    if (badge) badge.textContent = State.pendingApprovals.length || '';
    if (badge && !State.pendingApprovals.length) badge.style.display = 'none';
    else if (badge) badge.style.display = '';
}

// ─── Login Page ─────────────────────────────────────────
function renderLogin() {
    const accounts = [
        { user:'coord_cs', label:'Arjun Mehta', role:'coordinator' },
        { user:'hod_cs', label:'Dr. Vikram Patel', role:'hod' },
        { user:'dean_eng', label:'Prof. Rajesh Iyer', role:'dean' },
        { user:'inst_head', label:'Dr. Amitabh Verma', role:'inst_head' },
        { user:'admin_itc', label:'Ramesh Joshi', role:'admin' },
    ];
    return `<div class="login-container"><div class="login-card">
        <div class="logo"><div class="logo-icon">🏛️</div>
        <h1>IERMS</h1><p class="subtitle">Institutional Event Resource Management</p></div>
        <div class="demo-accounts"><h4>Quick Login — Demo Accounts</h4>
        ${accounts.map(a => `<div class="account-row" onclick="login('${a.user}','pass123')">
            <span>${a.label}</span><span class="role-badge badge-role-${a.role}">${a.role}</span>
        </div>`).join('')}</div>
        <div class="form-group"><label>Username</label>
        <input id="login-user" type="text" placeholder="Enter username"></div>
        <div class="form-group"><label>Password</label>
        <input id="login-pass" type="password" placeholder="Enter password"
        onkeydown="if(event.key==='Enter')document.getElementById('login-btn').click()"></div>
        <button id="login-btn" class="btn btn-primary btn-block btn-lg"
        onclick="login(document.getElementById('login-user').value,document.getElementById('login-pass').value)">
        Sign In</button></div></div>`;
}

// ─── Dashboard Layout ───────────────────────────────────
function renderDashboardLayout() {
    const u = State.user;
    const role = u.role;
    const navItems = [];
    navItems.push({ icon:'📊', label:'Dashboard', page:'dashboard' });
    if (role === 'coordinator') navItems.push({ icon:'📅', label:'My Events', page:'events' });
    if (['hod','dean','inst_head'].includes(role)) {
        navItems.push({ icon:'📅', label:'Events', page:'events' });
        navItems.push({ icon:'✅', label:'Approvals', page:'approvals', badge:true });
    }
    if (role !== 'coordinator') navItems.push({ icon:'🏢', label:'Venues', page:'venues' });
    if (['inst_head','admin'].includes(role)) navItems.push({ icon:'📦', label:'Resources', page:'resources' });
    if (role === 'admin') {
        navItems.push({ icon:'🏢', label:'Venues', page:'venues' });
        navItems.push({ icon:'📦', label:'Resources', page:'resources' });
    }
    if (['inst_head','admin'].includes(role)) navItems.push({ icon:'📜', label:'Audit Log', page:'audit' });

    // Deduplicate
    const seen = new Set();
    const unique = navItems.filter(n => { if (seen.has(n.page)) return false; seen.add(n.page); return true; });

    return `<div class="dashboard"><aside class="sidebar">
        <div class="sidebar-header"><div class="s-logo">🏛️</div>
        <div class="s-title">IERMS<span>Event Management</span></div></div>
        <nav class="sidebar-nav"><div class="nav-section">
        <div class="nav-section-title">Navigation</div>
        ${unique.map(n => `<div class="nav-item ${n.page===State.currentPage?'active':''}"
            data-page="${n.page}" onclick="navigate('${n.page}')">
            <span class="nav-icon">${n.icon}</span>${n.label}
            ${n.badge?'<span class="nav-badge" id="pending-badge"></span>':''}
        </div>`).join('')}</div></nav>
        <div class="sidebar-footer"><div class="sidebar-user" onclick="logout()">
        <div class="user-avatar" style="background:${roleColors[role]||'#666'}">${initials(u.full_name)}</div>
        <div class="user-info"><div class="user-name">${u.full_name}</div>
        <div class="user-role">${u.role.replace('_',' ')}</div></div>
        <span style="color:var(--text-muted);font-size:0.8rem" title="Logout">⏻</span>
        </div></div></aside>
        <main class="main-content" id="main-content"></main></div>`;
}
