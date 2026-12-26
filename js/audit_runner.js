// Live Interactive Visual DOM Audit Runner for Namkeen WMS
// Highlights every element in the live DOM, clicks safely through routes, roles,
// controls, modals, and FABs, and reports errors, 404s, overflows, and touch issues.

(function () {
    'use strict';

    const DESTRUCTIVE_RE = /logout|delete|remove|reset|wipe|clear|print|download|export|backup|kiosk|voice|upload|invite|add new|create|save|post|confirm/i;
    const SAFE_SHOW_RE = /show|toggle|tab|filter|range|preview|scan|history|heatmap|snapshot|aging|matrix|calendar|compare|blanket|profile|config|allergen|recall|nutrition|trace/i;

    const state = {
        running: false,
        paused: false,
        stepResolve: null,
        abort: false,
        delayMs: 450,
        pass: 0,
        warn: 0,
        fail: 0,
        logs: [],
        stepIndex: 0,
        totalSteps: 0,
        stepErrors: [],
        stepHttpErrors: []
    };

    const orig = {
        fetch: window.fetch.bind(window),
        consoleError: console.error.bind(console),
        alert: window.alert.bind(window),
        confirm: window.confirm.bind(window),
        prompt: window.prompt.bind(window),
        onerror: null,
        onunhandledrejection: null
    };

    function sleep(ms) {
        return new Promise((resolve) => setTimeout(resolve, ms));
    }

    async function waitPace() {
        while (state.paused && !state.abort) {
            await new Promise((resolve) => {
                state.stepResolve = resolve;
                setTimeout(() => {
                    if (state.stepResolve === resolve) {
                        state.stepResolve = null;
                        resolve();
                    }
                }, 120);
            });
        }
        if (state.abort) throw new Error('AUDIT_ABORTED');
        await sleep(state.delayMs);
        if (state.abort) throw new Error('AUDIT_ABORTED');
    }

    function ensureUI() {
        if (!document.getElementById('auditSpotlight')) {
            const spot = document.createElement('div');
            spot.id = 'auditSpotlight';
            spot.setAttribute('aria-hidden', 'true');
            spot.innerHTML = '<div id="auditSpotlightLabel"></div>';
            document.body.appendChild(spot);
        }

        if (!document.getElementById('liveAuditHUD')) {
            const hud = document.createElement('aside');
            hud.id = 'liveAuditHUD';
            hud.setAttribute('aria-label', 'Live DOM Audit Inspector');
            hud.innerHTML = `
                <div class="audit-hud-header">
                    <div class="audit-hud-title">
                        <i class='bx bx-check-shield'></i>
                        <span>Live DOM Audit</span>
                        <span id="auditHudState" class="audit-pill idle">IDLE</span>
                    </div>
                    <div class="audit-hud-win-btns">
                        <button type="button" id="auditMinimizeBtn" title="Minimize/Expand"><i class='bx bx-minus'></i></button>
                        <button type="button" id="auditCloseBtn" title="Close HUD"><i class='bx bx-x'></i></button>
                    </div>
                </div>
                <div id="auditHudBody" class="audit-hud-body">
                    <div class="audit-metrics">
                        <div class="audit-metric"><span>Viewport</span><strong id="auditViewport">-</strong></div>
                        <div class="audit-metric"><span>Overflow</span><strong id="auditOverflow">0px</strong></div>
                        <div class="audit-metric pass"><span>Pass</span><strong id="auditPassCount">0</strong></div>
                        <div class="audit-metric warn"><span>Warn</span><strong id="auditWarnCount">0</strong></div>
                        <div class="audit-metric fail"><span>Fail</span><strong id="auditFailCount">0</strong></div>
                    </div>
                    <div class="audit-progress-row">
                        <div class="audit-progress-track"><div id="auditProgressBar" class="audit-progress-fill"></div></div>
                        <span id="auditStepCounter">0 / 0</span>
                    </div>
                    <div id="auditCurrentAction" class="audit-current-action">Ready to inspect live DOM controls across routes, roles, modals, and mobile bounds.</div>
                    <div class="audit-controls">
                        <button type="button" id="auditStartBtn" class="audit-btn primary"><i class='bx bx-play'></i> Start</button>
                        <button type="button" id="auditPauseBtn" class="audit-btn" disabled><i class='bx bx-pause'></i> Pause</button>
                        <button type="button" id="auditStepBtn" class="audit-btn" disabled><i class='bx bx-skip-next'></i> Step</button>
                        <button type="button" id="auditStopBtn" class="audit-btn danger" disabled><i class='bx bx-stop'></i> Stop</button>
                        <select id="auditSpeedSelect" class="audit-select" title="Step Speed">
                            <option value="150">Fast (150ms)</option>
                            <option value="450" selected>Normal (450ms)</option>
                            <option value="900">Slow (900ms)</option>
                        </select>
                        <button type="button" id="auditExportBtn" class="audit-btn" title="Download JSON Report"><i class='bx bx-download'></i> JSON</button>
                    </div>
                    <div id="auditLogList" class="audit-log-list"></div>
                </div>
            `;
            document.body.appendChild(hud);
            bindHUDControls();
        }
        updateMetrics();
    }

    function bindHUDControls() {
        document.getElementById('auditStartBtn')?.addEventListener('click', () => window.startLiveDOMAudit());
        document.getElementById('auditPauseBtn')?.addEventListener('click', () => {
            if (!state.running) return;
            state.paused = !state.paused;
            const btn = document.getElementById('auditPauseBtn');
            const stepBtn = document.getElementById('auditStepBtn');
            const pill = document.getElementById('auditHudState');
            if (btn) btn.innerHTML = state.paused ? "<i class='bx bx-play'></i> Resume" : "<i class='bx bx-pause'></i> Pause";
            if (stepBtn) stepBtn.disabled = !state.paused;
            if (pill) {
                pill.textContent = state.paused ? 'PAUSED' : 'RUNNING';
                pill.className = 'audit-pill ' + (state.paused ? 'warn' : 'running');
            }
        });
        document.getElementById('auditStepBtn')?.addEventListener('click', () => {
            if (state.paused && state.stepResolve) {
                const fn = state.stepResolve;
                state.stepResolve = null;
                fn();
            }
        });
        document.getElementById('auditStopBtn')?.addEventListener('click', () => {
            state.abort = true;
            state.paused = false;
            if (state.stepResolve) {
                const fn = state.stepResolve;
                state.stepResolve = null;
                fn();
            }
        });
        document.getElementById('auditSpeedSelect')?.addEventListener('change', (e) => {
            state.delayMs = parseInt(e.target.value, 10) || 450;
        });
        document.getElementById('auditExportBtn')?.addEventListener('click', exportReport);
        document.getElementById('auditMinimizeBtn')?.addEventListener('click', () => {
            const body = document.getElementById('auditHudBody');
            if (body) body.hidden = !body.hidden;
        });
        document.getElementById('auditCloseBtn')?.addEventListener('click', () => {
            if (state.running) state.abort = true;
            const hud = document.getElementById('liveAuditHUD');
            const spot = document.getElementById('auditSpotlight');
            if (hud) hud.style.display = 'none';
            if (spot) spot.style.display = 'none';
        });
    }

    function updateMetrics() {
        const vw = window.innerWidth;
        const vh = window.innerHeight;
        const overflow = Math.max(0, Math.round(document.documentElement.scrollWidth - vw));
        const vpEl = document.getElementById('auditViewport');
        const ovEl = document.getElementById('auditOverflow');
        const pEl = document.getElementById('auditPassCount');
        const wEl = document.getElementById('auditWarnCount');
        const fEl = document.getElementById('auditFailCount');
        const cEl = document.getElementById('auditStepCounter');
        const barEl = document.getElementById('auditProgressBar');
        if (vpEl) vpEl.textContent = `${vw}×${vh}`;
        if (ovEl) {
            ovEl.textContent = `${overflow}px`;
            ovEl.style.color = overflow > 1 ? '#ef4444' : '#10b981';
        }
        if (pEl) pEl.textContent = String(state.pass);
        if (wEl) wEl.textContent = String(state.warn);
        if (fEl) fEl.textContent = String(state.fail);
        if (cEl) cEl.textContent = `${state.stepIndex} / ${state.totalSteps}`;
        if (barEl) {
            const pct = state.totalSteps ? Math.min(100, Math.round((state.stepIndex / state.totalSteps) * 100)) : 0;
            barEl.style.width = pct + '%';
        }
    }

    function setButtonsRunning(running) {
        const start = document.getElementById('auditStartBtn');
        const pause = document.getElementById('auditPauseBtn');
        const step = document.getElementById('auditStepBtn');
        const stop = document.getElementById('auditStopBtn');
        const pill = document.getElementById('auditHudState');
        if (start) start.disabled = running;
        if (pause) pause.disabled = !running;
        if (step) step.disabled = !running || !state.paused;
        if (stop) stop.disabled = !running;
        if (pill) {
            pill.textContent = running ? 'RUNNING' : (state.fail > 0 ? 'ISSUES FOUND' : 'PASSED');
            pill.className = 'audit-pill ' + (running ? 'running' : (state.fail > 0 ? 'fail' : 'pass'));
        }
    }

    function spotlight(el, text) {
        const spot = document.getElementById('auditSpotlight');
        const label = document.getElementById('auditSpotlightLabel');
        const actEl = document.getElementById('auditCurrentAction');
        if (actEl) actEl.textContent = text;
        if (!spot || !label) return;
        if (!el || !el.getBoundingClientRect) {
            spot.style.display = 'none';
            return;
        }
        try {
            el.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' });
        } catch (e) {}
        const rect = el.getBoundingClientRect();
        if (rect.width === 0 && rect.height === 0) {
            spot.style.display = 'none';
            return;
        }
        spot.style.display = 'block';
        spot.style.top = Math.max(2, rect.top - 4) + 'px';
        spot.style.left = Math.max(2, rect.left - 4) + 'px';
        spot.style.width = Math.min(window.innerWidth - 4, rect.width + 8) + 'px';
        spot.style.height = (rect.height + 8) + 'px';
        label.textContent = text;
        label.style.top = rect.top > 40 ? '-28px' : (rect.height + 12) + 'px';
    }

    function addLog(status, title, detail) {
        if (status === 'PASS') state.pass++;
        else if (status === 'WARN') state.warn++;
        else state.fail++;

        const entry = {
            step: state.stepIndex,
            status,
            title,
            detail,
            route: window.location.hash || '#dashboard',
            viewport: `${window.innerWidth}x${window.innerHeight}`,
            scrollWidth: document.documentElement.scrollWidth,
            timestamp: new Date().toISOString()
        };
        state.logs.push(entry);

        const list = document.getElementById('auditLogList');
        if (list) {
            const row = document.createElement('div');
            row.className = `audit-log-row ${status.toLowerCase()}`;
            row.innerHTML = `<span class="audit-badge">${status}</span><div class="audit-log-text"><strong>${escapeHtml(title)}</strong>${detail ? `<div>${escapeHtml(detail)}</div>` : ''}</div>`;
            list.prepend(row);
        }
        updateMetrics();
    }

    function escapeHtml(str) {
        return String(str || '').replace(/[&<>"']/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
    }

    function installInterceptors() {
        orig.onerror = window.onerror;
        orig.onunhandledrejection = window.onunhandledrejection;

        window.onerror = function (msg, src, line) {
            state.stepErrors.push(`JS Error: ${msg} (${src || ''}:${line || 0})`);
            if (typeof orig.onerror === 'function') return orig.onerror.apply(this, arguments);
            return false;
        };

        window.onunhandledrejection = function (event) {
            state.stepErrors.push(`Unhandled Promise: ${event?.reason?.message || event?.reason || 'unknown'}`);
            if (typeof orig.onunhandledrejection === 'function') return orig.onunhandledrejection.apply(this, arguments);
        };

        console.error = function (...args) {
            const txt = args.map((a) => (a && a.message) ? a.message : String(a)).join(' ');
            state.stepErrors.push(`console.error: ${txt}`);
            return orig.consoleError(...args);
        };

        window.fetch = async function (...args) {
            const url = typeof args[0] === 'string' ? args[0] : (args[0]?.url || 'unknown');
            try {
                const res = await orig.fetch(...args);
                if (res.status >= 400) {
                    state.stepHttpErrors.push(`HTTP ${res.status} on ${url}`);
                }
                return res;
            } catch (err) {
                state.stepHttpErrors.push(`Network error on ${url}: ${err.message}`);
                throw err;
            }
        };

        window.alert = function (msg) {
            state.logs.push({ step: state.stepIndex, status: 'INFO', title: 'Dialog alert captured', detail: String(msg), route: window.location.hash || '#dashboard' });
        };
        window.confirm = function () { return false; };
        window.prompt = function () { return null; };
    }

    function restoreInterceptors() {
        window.onerror = orig.onerror;
        window.onunhandledrejection = orig.onunhandledrejection;
        console.error = orig.consoleError;
        window.fetch = orig.fetch;
        window.alert = orig.alert;
        window.confirm = orig.confirm;
        window.prompt = orig.prompt;
    }

    function closeTransientOverlays() {
        document.querySelectorAll('[id$="Modal"]').forEach((el) => el.remove());
        document.querySelectorAll('.modal.show').forEach((el) => el.classList.remove('show'));
        document.querySelectorAll('dialog[open]').forEach((el) => { try { el.close(); } catch (e) {} });
        const notif = document.getElementById('notificationsDropdown');
        if (notif) notif.style.display = 'none';
        const searchRes = document.getElementById('globalSearchResults');
        if (searchRes) searchRes.style.display = 'none';
        const chatWin = document.getElementById('aiChatWindow');
        if (chatWin) chatWin.style.display = 'none';
        const fabOpts = document.getElementById('fabOptions');
        if (fabOpts && fabOpts.style.display === 'flex' && typeof window.toggleFAB === 'function') {
            window.toggleFAB();
        }
        const pwa = document.getElementById('pwaBanner');
        if (pwa) pwa.remove();
    }

    function checkDOMHealth(label, opts = {}) {
        const issues = [];
        const warns = [];

        if (state.stepErrors.length) {
            issues.push(...state.stepErrors.splice(0));
        }
        if (state.stepHttpErrors.length) {
            issues.push(...state.stepHttpErrors.splice(0));
        }

        const overflow = Math.round(document.documentElement.scrollWidth - window.innerWidth);
        if (overflow > 1) {
            issues.push(`Horizontal overflow: scrollWidth ${document.documentElement.scrollWidth}px > innerWidth ${window.innerWidth}px (+${overflow}px)`);
        }

        if (opts.checkContent) {
            const appContent = document.getElementById('app-content');
            const text = appContent ? appContent.textContent.trim() : '';
            if (!text) issues.push('Empty #app-content rendered');
            if (text.includes('This module is currently under development')) {
                issues.push('Fallback "Coming Soon" route rendered');
            }
        }

        if (opts.checkModals) {
            const modals = [...document.querySelectorAll('[id$="Modal"] > div, .modal.show .modal-content, dialog[open]')];
            modals.forEach((m) => {
                const r = m.getBoundingClientRect();
                if (r.width > 0 && (r.left < -1 || r.right > window.innerWidth + 1 || r.width > window.innerWidth)) {
                    issues.push(`Modal exceeds viewport (${Math.round(r.width)}px in ${window.innerWidth}px)`);
                }
            });
        }

        if (window.innerWidth <= 768 && opts.checkTouchTargets) {
            const small = [];
            document.querySelectorAll('#app-content .btn, #mobileBottomNav .mobile-nav-item, .top-header .icon-btn').forEach((el) => {
                if (el.closest('#liveAuditHUD') || el.offsetParent === null) return;
                const r = el.getBoundingClientRect();
                if (r.width > 0 && r.height > 0 && r.height < 42) {
                    small.push(`${(el.textContent || el.getAttribute('aria-label') || 'btn').trim().slice(0, 18)}(${Math.round(r.height)}px)`);
                }
            });
            if (small.length) {
                warns.push(`Touch target <44px: ${small.slice(0, 4).join(', ')}${small.length > 4 ? ` (+${small.length - 4})` : ''}`);
            }
        }

        if (issues.length) {
            addLog('FAIL', label, issues.join(' | '));
        } else if (warns.length) {
            addLog('WARN', label, warns.join(' | '));
        } else {
            addLog('PASS', label, 'DOM OK, 0 errors, 0 overflow');
        }
    }

    function checkFABOverlap() {
        const ids = ['fabMain', 'featureLauncherFAB'];
        const rects = [];
        ids.forEach((id) => {
            const el = document.getElementById(id);
            if (el && el.offsetParent !== null) rects.push([id, el.getBoundingClientRect()]);
        });
        const chatFab = document.querySelector('.ai-chat-fab');
        if (chatFab && chatFab.offsetParent !== null) rects.push(['ai-chat-fab', chatFab.getBoundingClientRect()]);

        for (let i = 0; i < rects.length; i++) {
            for (let j = i + 1; j < rects.length; j++) {
                const [n1, a] = rects[i];
                const [n2, b] = rects[j];
                const overlap = !(a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top);
                if (overlap) {
                    addLog('FAIL', 'FAB Overlap Check', `${n1} overlaps ${n2}`);
                    return;
                }
            }
        }
        addLog('PASS', 'FAB Overlap Check', `${rects.length} floating buttons cleanly separated`);
    }

    function isSafeInViewButton(btn) {
        if (!btn || btn.offsetParent === null || btn.disabled) return false;
        if (btn.closest('#liveAuditHUD, #books, #factory')) return false;
        const txt = (btn.textContent || '').trim();
        const oc = btn.getAttribute('onclick') || '';
        if (DESTRUCTIVE_RE.test(txt) || DESTRUCTIVE_RE.test(oc)) return false;
        if (btn.tagName === 'A' && btn.getAttribute('href')?.startsWith('http')) return false;
        return SAFE_SHOW_RE.test(oc) || SAFE_SHOW_RE.test(txt) || btn.classList.contains('btn-outline') || btn.classList.contains('btn-primary');
    }

    async function runStep(el, label, actionFn, checkOpts = {}) {
        state.stepIndex++;
        state.stepErrors = [];
        state.stepHttpErrors = [];
        spotlight(el, `[${state.stepIndex}/${state.totalSteps}] ${label}`);
        await waitPace();
        try {
            if (typeof actionFn === 'function') await actionFn();
        } catch (err) {
            if (err.message === 'AUDIT_ABORTED') throw err;
            state.stepErrors.push(err.message || String(err));
        }
        await sleep(220);
        checkDOMHealth(label, checkOpts);
    }

    function exportReport() {
        const report = {
            generatedAt: new Date().toISOString(),
            viewport: `${window.innerWidth}x${window.innerHeight}`,
            summary: { pass: state.pass, warn: state.warn, fail: state.fail, totalSteps: state.stepIndex },
            logs: state.logs
        };
        const blob = new Blob([JSON.stringify(report, null, 2)], { type: 'application/json' });
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = `wms-dom-audit-${new Date().toISOString().slice(0, 19).replace(/:/g, '-')}.json`;
        a.click();
        URL.revokeObjectURL(a.href);
    }

    window.openLiveAuditHUD = function () {
        ensureUI();
        const hud = document.getElementById('liveAuditHUD');
        if (hud) hud.style.display = 'flex';
        const body = document.getElementById('auditHudBody');
        if (body) body.hidden = false;
    };

    window.startLiveDOMAudit = async function () {
        if (state.running) return;
        window.openLiveAuditHUD();

        state.running = true;
        state.paused = false;
        state.abort = false;
        state.pass = 0;
        state.warn = 0;
        state.fail = 0;
        state.logs = [];
        state.stepIndex = 0;
        const listEl = document.getElementById('auditLogList');
        if (listEl) listEl.innerHTML = '';

        const navLinks = [...document.querySelectorAll('.sidebar .nav-link[data-target]')];
        const roles = ['Operator', 'Manager', 'Super Admin'];
        state.totalSteps = 9 + roles.length + navLinks.length + (window.innerWidth <= 768 ? 5 : 0);

        setButtonsRunning(true);
        installInterceptors();
        closeTransientOverlays();

        try {
            // 1. Header Notification Dropdown
            const notifBtn = document.querySelector('.notification-btn');
            if (notifBtn) {
                await runStep(notifBtn, 'Toggle Notifications Dropdown', () => {
                    notifBtn.click();
                    const dd = document.getElementById('notificationsDropdown');
                    if (dd && dd.style.display === 'none') throw new Error('Notifications dropdown did not open');
                }, { checkModals: true });
                closeTransientOverlays();
            }

            // 2. Global Search
            const mobileSearchBtn = document.getElementById('mobileSearchToggle');
            const searchInput = document.getElementById('globalSearchInput');
            if (mobileSearchBtn && mobileSearchBtn.offsetParent !== null) {
                await runStep(mobileSearchBtn, 'Open Mobile Search Bar', () => mobileSearchBtn.click());
            }
            if (searchInput) {
                await runStep(searchInput, 'Global Search ("Aloo")', () => {
                    searchInput.value = 'Aloo';
                    searchInput.dispatchEvent(new KeyboardEvent('keyup', { bubbles: true }));
                    const res = document.getElementById('globalSearchResults');
                    if (!res || res.style.display === 'none') throw new Error('Search dropdown stayed hidden');
                });
                searchInput.value = '';
                closeTransientOverlays();
            }

            // 3. Role Switcher Cycle
            for (const role of roles) {
                const pill = document.getElementById('headerRolePill');
                await runStep(pill, `Switch Role -> ${role}`, () => {
                    window.setWorkspaceRole(role);
                    if (document.body.dataset.workspaceRole !== role) throw new Error(`Role did not switch to ${role}`);
                }, { checkTouchTargets: true });
            }

            // 4. Future Enhancements Toggle
            const feBtn = document.getElementById('futureEnhancementsToggleBtn');
            const feMenu = document.getElementById('futureEnhancementsMenu');
            if (feBtn && feMenu) {
                const sidebar = document.getElementById('sidebar');
                if (window.innerWidth <= 1024 && sidebar && !sidebar.classList.contains('mobile-open')) {
                    document.getElementById('toggleSidebar')?.click();
                    await sleep(250);
                }
                await runStep(feBtn, 'Start Future Enhancements Toggle', () => {
                    if (feMenu.hidden) feBtn.click();
                    if (feMenu.hidden) throw new Error('Future Enhancements menu stayed hidden');
                });
                await runStep(feBtn, 'Close Future Enhancements Toggle', () => {
                    if (!feMenu.hidden) feBtn.click();
                    if (!feMenu.hidden) throw new Error('Future Enhancements menu did not close');
                });
                if (window.innerWidth <= 1024) {
                    document.getElementById('closeMobileSidebarBtn')?.click();
                }
            }

            // 5. Mobile Bottom Navigation (<= 768px)
            if (window.innerWidth <= 768) {
                const mTabs = [...document.querySelectorAll('#mobileBottomNav .mobile-nav-item')];
                for (const tab of mTabs) {
                    const label = `Mobile Bottom Tab: ${tab.textContent.trim()}`;
                    await runStep(tab, label, () => tab.click(), { checkContent: true, checkTouchTargets: true });
                    if (tab.id === 'mobileMoreNavBtn') {
                        await sleep(200);
                        document.getElementById('closeMobileSidebarBtn')?.click();
                    }
                }
            }

            // 6. All Sidebar Routes + Safe In-View Buttons/Modals
            for (const link of navLinks) {
                const target = link.dataset.target;
                const name = link.querySelector('.nav-text')?.textContent.trim() || target;

                // Ensure mobile drawer or Future Enhancements is open if needed
                const sidebar = document.getElementById('sidebar');
                if (window.innerWidth <= 1024 && sidebar && !sidebar.classList.contains('mobile-open')) {
                    document.getElementById('toggleSidebar')?.click();
                    await sleep(180);
                }
                if (link.closest('#futureEnhancementsMenu') && feMenu?.hidden) {
                    feBtn?.click();
                    await sleep(150);
                }

                await runStep(link, `Route: ${name} (#${target})`, () => {
                    link.click();
                    window.location.hash = '#' + target;
                }, { checkContent: true, checkTouchTargets: true });

                await sleep(250);

                // Discover up to 3 safe buttons inside the view (open/verify modal or tab, then close)
                const viewBtns = [...document.querySelectorAll('#app-content button, #app-content .btn')]
                    .filter(isSafeInViewButton)
                    .slice(0, 3);
                state.totalSteps += viewBtns.length;
                updateMetrics();

                for (const vb of viewBtns) {
                    const bLabel = (vb.textContent || vb.title || 'Button').trim().slice(0, 32);
                    await runStep(vb, `${name} -> Click "${bLabel}"`, () => vb.click(), { checkModals: true });
                    closeTransientOverlays();
                }
            }

            // 7. Floating Action Stack + Overlap Check
            const fabMain = document.getElementById('fabMain');
            if (fabMain) {
                await runStep(fabMain, 'Toggle Quick-Add FAB', () => fabMain.click());
                closeTransientOverlays();
            }
            const rocketFab = document.getElementById('featureLauncherFAB');
            if (rocketFab) {
                await runStep(rocketFab, 'Open 150+ Feature Launcher Modal', () => rocketFab.click(), { checkModals: true });
                closeTransientOverlays();
            }
            const chatFab = document.querySelector('.ai-chat-fab');
            if (chatFab) {
                await runStep(chatFab, 'Toggle Namkeen AI Chat Window', () => chatFab.click(), { checkModals: true });
                closeTransientOverlays();
            }
            checkFABOverlap();

            // Return to dashboard cleanly
            window.location.hash = '#dashboard';
        } catch (err) {
            if (err.message === 'AUDIT_ABORTED') {
                addLog('WARN', 'Audit Stopped', 'Audit cancelled by user.');
            } else {
                addLog('FAIL', 'Audit Engine Exception', err.message || String(err));
            }
        } finally {
            closeTransientOverlays();
            restoreInterceptors();
            state.stepIndex = state.totalSteps = state.pass + state.warn + state.fail;
            updateMetrics();
            spotlight(null, `Audit finished — ${state.pass} passed, ${state.warn} warnings, ${state.fail} failed.`);
            state.running = false;
            state.paused = false;
            setButtonsRunning(false);
        }
    };

    document.addEventListener('DOMContentLoaded', () => {
        const params = new URLSearchParams(window.location.search);
        if (params.get('audit') === '1') {
            setTimeout(() => window.startLiveDOMAudit(), 700);
        }
    });
})();
