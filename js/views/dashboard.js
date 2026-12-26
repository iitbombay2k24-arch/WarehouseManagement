// Dashboard View

window.renderDashboard = function() {
    setTimeout(() => { if(window.initDashboard) window.initDashboard(); }, 100);
    return `
        <div class="fade-in">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:20px;">
                <h1 class="page-title" style="margin:0;">📦 Warehouse Dashboard</h1>
                <div style="display:flex;gap:8px;align-items:center;">
                    <button class="btn btn-outline" style="padding:4px 12px;font-size:0.75rem;" onclick="window.toggleKioskMode()"><i class='bx bx-fullscreen'></i> Kiosk</button>
                </div>
            </div>

            <!-- Role-Adaptive Quick Actions -->
            <div id="dashboardQuickActions" class="role-quick-actions"></div>

            <!-- KPI counters (animate on load) -->
            <div class="dashboard-grid" style="margin-bottom:24px;">
                <div class="card dashboard-widget">
                    <div class="widget-icon blue"><i class='bx bx-package'></i></div>
                    <div class="widget-value" id="kpi-stock" data-target="12450">0</div>
                    <div class="widget-title">Total Active Stock (Kg)</div>
                </div>
                <div class="card dashboard-widget">
                    <div class="widget-icon green"><i class='bx bx-down-arrow-circle'></i></div>
                    <div class="widget-value" id="kpi-inward" data-target="1250">0</div>
                    <div class="widget-title">Today's Inward (Kg)</div>
                </div>
                <div class="card dashboard-widget">
                    <div class="widget-icon orange"><i class='bx bx-up-arrow-circle'></i></div>
                    <div class="widget-value" id="kpi-outward" data-target="840">0</div>
                    <div class="widget-title">Today's Outward (Kg)</div>
                </div>
                <div class="card dashboard-widget">
                    <div class="widget-icon red"><i class='bx bx-error-circle'></i></div>
                    <div class="widget-value" id="kpi-lowstock" data-target="12">0</div>
                    <div class="widget-title">Low Stock SKUs</div>
                </div>
            </div>

            <div style="display:grid;grid-template-columns:2fr 1fr;gap:24px;margin-bottom:24px;">
                <!-- Recent movements -->
                <div class="card">
                    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:16px;">
                        <h2 class="section-title" style="margin:0;">Recent Movements</h2>
                        <button class="btn btn-outline" style="padding:4px 12px;font-size:0.8rem;" onclick="window.location.hash='#reports'">View All</button>
                    </div>
                    <div class="table-container">
                        <table class="table"><thead><tr><th>ID</th><th>Type</th><th>Item</th><th>Qty</th><th>Time</th></tr></thead>
                        <tbody>
                            <tr><td>#TRX-001</td><td><span class="status status-success">Inward</span></td><td>Aloo Bhujia (500g)</td><td>+500</td><td>10:24 AM</td></tr>
                            <tr><td>#TRX-002</td><td><span class="status status-warning">Outward</span></td><td>Moong Dal (1kg)</td><td>-200</td><td>09:45 AM</td></tr>
                            <tr><td>#TRX-003</td><td><span class="status status-success">Inward</span></td><td>Khatta Meetha (250g)</td><td>+1000</td><td>09:12 AM</td></tr>
                        </tbody></table>
                    </div>
                </div>

                <!-- Alerts panel + View All -->
                <div style="display:flex;flex-direction:column;gap:16px;">
                    <div class="card">
                        <h2 class="section-title">Alerts & Notifications</h2>
                        <div style="display:flex;flex-direction:column;gap:10px;" id="dashAlerts"></div>
                        <button class="btn btn-outline" style="width:100%;margin-top:12px;" onclick="window.location.hash='#alerts'">View All Alerts</button>
                    </div>
                </div>
            </div>
        </div>
    `;
};

window.renderDashboardQuickActions = function() {
    const container = document.getElementById('dashboardQuickActions');
    if (!container || typeof window.getRolePreset !== 'function') return;
    const preset = window.getRolePreset();
    container.innerHTML = preset.quickActions.map(item => `
        <button type="button" class="role-quick-btn" data-tone="${item.tone}" onclick="window.location.hash='#${item.route}'">
            <i class='bx ${item.icon}'></i>
            <span>${item.label}</span>
        </button>
    `).join('');
};

window.initDashboard = function() {
    window.renderDashboardQuickActions();

    // KPI counter animation
    document.querySelectorAll('.widget-value[data-target]').forEach(el => {
        const target = parseInt(el.dataset.target);
        let current = 0;
        const step = Math.ceil(target / 40);
        const timer = setInterval(() => {
            current = Math.min(current + step, target);
            el.textContent = current.toLocaleString('en-IN');
            if (current >= target) clearInterval(timer);
        }, 30);
    });

    // Alerts from DataManager
    const dashAlerts = document.getElementById('dashAlerts');
    if (dashAlerts) {
        const alerts = DataManager.getAlerts().filter(a => !a.acknowledged).slice(0,3);
        dashAlerts.innerHTML = alerts.map(a => `
            <div style="padding:10px;border-left:4px solid var(--${a.severity}-color);background:rgba(${a.severity==='danger'?'239,68,68':'245,158,11'},0.05);border-radius:4px;">
                <div style="font-weight:600;font-size:0.85rem;">${a.type}</div>
                <div style="font-size:0.78rem;color:var(--text-muted);">${a.message.substring(0,60)}...</div>
            </div>`).join('') || '<div style="color:var(--text-muted);font-size:0.85rem;">No active alerts</div>';
    }
};
