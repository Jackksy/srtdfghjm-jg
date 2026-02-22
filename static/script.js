document.addEventListener('DOMContentLoaded', () => {
    const navItems = document.querySelectorAll('.nav-item');
    const tabContents = document.querySelectorAll('.tab-content');
    const pageTitle = document.getElementById('page-title');
    const pageSubtitle = document.getElementById('page-subtitle');

    const titles = {
        'dashboard': { title: 'Dashboard Overview', sub: 'Control and monitor your bot engine' },
        'config': { title: 'Engine Configuration', sub: 'Advanced JSON editor for system parameters' },
        'logs': { title: 'Terminal Output', sub: 'Live streaming logs from background process' }
    };

    navItems.forEach(item => {
        item.addEventListener('click', (e) => {
            e.preventDefault();
            const tabId = item.getAttribute('data-tab');

            navItems.forEach(nav => nav.classList.remove('active'));
            item.classList.add('active');

            tabContents.forEach(tab => tab.classList.remove('active'));
            document.getElementById(`tab-${tabId}`).classList.add('active');

            pageTitle.textContent = titles[tabId].title;
            pageSubtitle.textContent = titles[tabId].sub;

            if (tabId === 'config') loadConfig();
            if (tabId === 'logs') scrollToBottom();
        });
    });

    const btnStart = document.getElementById('btn-start');
    const btnStop = document.getElementById('btn-stop');
    const sidebarStatusDot = document.getElementById('sidebar-status-dot');
    const sidebarStatusText = document.getElementById('sidebar-status-text');
    const mainStatusBadge = document.getElementById('main-status-badge');

    const uptimeEl = document.getElementById('sys-uptime');
    const logCountEl = document.getElementById('sys-log-count');

    let isRunning = false;
    let uptimeInterval;
    let startTime = Date.now();

    function updateStatusUI(running) {
        isRunning = running;
        if (running) {
            btnStart.disabled = true;
            btnStop.disabled = false;

            sidebarStatusDot.className = 'status-dot online';
            sidebarStatusText.textContent = 'ONLINE';

            mainStatusBadge.innerHTML = '<div class="status-dot online"></div><span>Script Rodando!</span>';
            mainStatusBadge.style.color = 'var(--success-color)';

            if (!uptimeInterval) {
                startTime = Date.now();
                uptimeInterval = setInterval(updateUptime, 1000);
            }
        } else {
            btnStart.disabled = false;
            btnStop.disabled = true;

            sidebarStatusDot.className = 'status-dot offline';
            sidebarStatusText.textContent = 'OFFLINE';

            mainStatusBadge.innerHTML = '<div class="status-dot offline"></div><span>Desligado no momento</span>';
            mainStatusBadge.style.color = 'var(--text-secondary)';

            clearInterval(uptimeInterval);
            uptimeInterval = null;
            uptimeEl.textContent = '00:00:00';
        }
    }

    function updateUptime() {
        const diff = Math.floor((Date.now() - startTime) / 1000);
        const h = String(Math.floor(diff / 3600)).padStart(2, '0');
        const m = String(Math.floor((diff % 3600) / 60)).padStart(2, '0');
        const s = String(diff % 60).padStart(2, '0');
        uptimeEl.textContent = `${h}:${m}:${s}`;
    }

    async function checkStatus() {
        try {
            const res = await fetch('/api/status');
            const data = await res.json();
            updateStatusUI(data.running);
        } catch (e) { }
    }

    async function botAction(action) {
        try {
            const res = await fetch('/api/action', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ action })
            });
            await checkStatus();
        } catch (e) { }
    }

    btnStart.addEventListener('click', () => botAction('start'));
    btnStop.addEventListener('click', () => botAction('stop'));
    document.getElementById('refresh-btn').addEventListener('click', () => {
        checkStatus();
        fetchLogs();
    });

    const miniTerminal = document.getElementById('mini-terminal');
    const fullTerminal = document.getElementById('full-terminal');
    let lastLogCount = 0;

    function renderLogs(logs) {
        if (!logs || logs.length === 0) return;

        let html = '';
        logs.forEach(msg => {
            msg = msg.replace(/</g, "&lt;").replace(/>/g, "&gt;");
            html += `<div class="log-line">${msg}</div>`;
        });

        miniTerminal.innerHTML = html;
        fullTerminal.innerHTML = html;
        logCountEl.textContent = Object.keys(logs).length + ' linhas';

        if (logs.length > lastLogCount) {
            scrollToBottom();
            lastLogCount = logs.length;
        }
    }

    function scrollToBottom() {
        miniTerminal.scrollTop = miniTerminal.scrollHeight;
        fullTerminal.scrollTop = fullTerminal.scrollHeight;
    }

    async function fetchLogs() {
        try {
            const res = await fetch('/api/logs');
            const data = await res.json();
            renderLogs(data.logs);
        } catch (e) { }
    }

    document.getElementById('clear-logs').addEventListener('click', () => {
        miniTerminal.innerHTML = '<p class="log-line system-log">[Sistema] Logs limpos na sua tela.</p>';
        fullTerminal.innerHTML = '<div class="log-line system-log">[Sistema] Logs limpos na sua tela.</div>';
    });

    let currentConfig = {};
    const btnSaveConfig = document.getElementById('btn-save-config');
    const configAlert = document.getElementById('config-alert');
    const routesContainer = document.getElementById('routes-container');

    async function loadConfig() {
        try {
            const res = await fetch('/api/config');
            currentConfig = await res.json();

            document.getElementById('cfg-telegram-token').value = currentConfig.telegram_token || '';
            document.getElementById('cfg-telegram-channel').value = currentConfig.telegram_channel_id || '';
            document.getElementById('cfg-website-url').value = currentConfig.website_url || '';

            // Advanced numerical settings
            document.getElementById('cfg-pages-hashtag').value = currentConfig.pages_per_hashtag || 2;
            document.getElementById('cfg-max-media').value = currentConfig.max_media_per_hashtag || 200;
            document.getElementById('cfg-batch-size').value = currentConfig.batch_size || 20;
            document.getElementById('cfg-download-conc').value = currentConfig.download_concurrency || 16;

            renderRoutes(currentConfig.hashtags || [], currentConfig.hashtag_channels || {});
        } catch (e) { }
    }

    function renderRoutes(hashtags, channels) {
        routesContainer.innerHTML = '';
        const allTags = [...new Set([...hashtags, ...Object.keys(channels)])];

        allTags.forEach((tag) => {
            let routeData = channels[tag] || {};
            let isObj = typeof routeData === 'object' && routeData !== null;

            let pChan = isObj ? (routeData.photo || '') : '';
            let vChan = isObj ? (routeData.video || '') : '';
            let defChan = isObj ? (routeData.default || '') : (typeof routeData === 'string' ? routeData : '');
            let token = isObj ? (routeData.token || '') : '';
            let split = isObj && (routeData.photo || routeData.video);

            addRouteUI(tag, defChan, pChan, vChan, token, split);
        });
    }

    function addRouteUI(tag = '', defChan = '', pChan = '', vChan = '', token = '', split = false) {
        const div = document.createElement('div');
        div.className = 'route-card';
        div.innerHTML = `
            <div class="route-card-header">
                <input type="text" class="glass-input r-tag" placeholder="#hashtag" value="${tag}" style="max-width: 200px; padding: 0.5rem; flex:1; margin-right: 1rem;">
                <button class="btn btn-icon btn-remove-route" style="color: var(--danger-color);"><i class="fa-solid fa-xmark"></i></button>
            </div>
            <div class="route-card-body">
                <div class="input-group" style="margin-bottom:0;">
                    <label>Token Específico de Bot (Opcional)</label>
                    <input type="text" class="glass-input r-token" placeholder="Deixe vazio para usar o bot padrão global..." value="${token}">
                </div>
                
                <div class="checkbox-group">
                    <input type="checkbox" class="r-split" ${split ? 'checked' : ''}>
                    <label style="margin:0;">Separar em canais diferentes Vídeos e Fotos</label>
                </div>
                
                <div class="route-grid r-normal-view" style="${split ? 'display:none;' : ''}">
                    <div class="input-group mb-0">
                        <label>Canal Destino</label>
                        <input type="text" class="glass-input r-default" placeholder="Opcional. Se vazio, vai pro canal global." value="${defChan}">
                    </div>
                </div>
                
                <div class="route-grid r-split-view" style="${split ? '' : 'display:none;'}">
                    <div class="input-group mb-0">
                        <label>Canal para Fotos</label>
                        <input type="text" class="glass-input r-photo" placeholder="Destino foto..." value="${pChan}">
                    </div>
                    <div class="input-group mb-0">
                        <label>Canal para Vídeos</label>
                        <input type="text" class="glass-input r-video" placeholder="Destino vídeo..." value="${vChan}">
                    </div>
                </div>
            </div>
        `;

        div.querySelector('.btn-remove-route').addEventListener('click', () => div.remove());

        const splitCheck = div.querySelector('.r-split');
        const normalView = div.querySelector('.r-normal-view');
        const splitView = div.querySelector('.r-split-view');
        splitCheck.addEventListener('change', (e) => {
            if (e.target.checked) {
                normalView.style.display = 'none';
                splitView.style.display = 'grid';
            } else {
                normalView.style.display = 'grid';
                splitView.style.display = 'none';
            }
        });

        routesContainer.prepend(div);
    }

    document.getElementById('btn-add-route').addEventListener('click', () => addRouteUI());

    btnSaveConfig.addEventListener('click', async () => {
        try {
            // Keep untouched objects
            let newConfig = { ...currentConfig };

            newConfig.telegram_token = document.getElementById('cfg-telegram-token').value;
            newConfig.telegram_channel_id = document.getElementById('cfg-telegram-channel').value;
            newConfig.website_url = document.getElementById('cfg-website-url').value;

            // Advanced numerical settings
            newConfig.pages_per_hashtag = parseInt(document.getElementById('cfg-pages-hashtag').value) || 2;
            newConfig.max_media_per_hashtag = parseInt(document.getElementById('cfg-max-media').value) || 200;
            newConfig.batch_size = parseInt(document.getElementById('cfg-batch-size').value) || 20;
            newConfig.download_concurrency = parseInt(document.getElementById('cfg-download-conc').value) || 16;

            const hashtags = [];
            const channels = {};

            document.querySelectorAll('.route-card').forEach(card => {
                let tag = card.querySelector('.r-tag').value.trim();
                let split = card.querySelector('.r-split').checked;
                let token = card.querySelector('.r-token').value.trim();

                if (!tag && !token) return;
                if (!tag.startsWith('#')) tag = '#' + tag;

                hashtags.push(tag);

                if (split) {
                    let p = card.querySelector('.r-photo').value.trim();
                    let v = card.querySelector('.r-video').value.trim();
                    if (p || v || token) {
                        channels[tag] = {};
                        if (p) channels[tag].photo = p;
                        if (v) channels[tag].video = v;
                        if (token) channels[tag].token = token;
                    }
                } else {
                    let def = card.querySelector('.r-default').value.trim();
                    if (token) {
                        channels[tag] = { token: token };
                        if (def) channels[tag].default = def;
                    } else if (def) {
                        channels[tag] = def;
                    }
                }
            });

            newConfig.hashtags = hashtags;
            newConfig.hashtag_channels = channels;

            const res = await fetch('/api/config', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(newConfig)
            });
            const data = await res.json();

            if (data.status === 'success') {
                configAlert.className = 'alert success';
                configAlert.innerHTML = '<i class="fa-solid fa-check"></i> Configuration saved successfully!';
                currentConfig = newConfig; // update ref
            } else {
                throw new Error(data.message || "Failed to save");
            }
        } catch (e) {
            configAlert.className = 'alert error';
            configAlert.innerHTML = `<i class="fa-solid fa-triangle-exclamation"></i> Error: ${e.message}`;
        }

        setTimeout(() => configAlert.className = 'alert', 3000);
    });

    setInterval(checkStatus, 3000);
    setInterval(fetchLogs, 1500);

    checkStatus();
    fetchLogs();
    updateStatusUI(false);
});
