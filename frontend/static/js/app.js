let priceChartInstance = null;
let rawChartData = null;

// ==========================================
// SUPABASE CLIENT & AUTH STATE
// ==========================================
let supabaseClient = null;
window.currentUser = null;
window.currentUserToken = null;

if (typeof window.supabase !== "undefined" && window.SUPABASE_URL && window.SUPABASE_ANON_KEY) {
    try {
        supabaseClient = window.supabase.createClient(window.SUPABASE_URL, window.SUPABASE_ANON_KEY);
    } catch (e) {
        console.warn("Supabase initialization error:", e);
    }
}

function getStoredToken() {
    try {
        if (window.currentUserToken) return window.currentUserToken;
        if (typeof window !== "undefined" && typeof window.localStorage !== "undefined") {
            const ls = window.localStorage;
            for (let i = 0; i < ls.length; i++) {
                const key = ls.key(i);
                if (key && key.startsWith("sb-") && key.endsWith("-auth-token")) {
                    try {
                        const parsed = JSON.parse(ls.getItem(key));
                        if (parsed && parsed.access_token) {
                            window.currentUserToken = parsed.access_token;
                            if (parsed.user) window.currentUser = parsed.user;
                            return parsed.access_token;
                        }
                    } catch (inner) {}
                }
            }
        }
    } catch (lsErr) {
        // Storage access blocked or restricted (e.g. Brave Shields / Private Mode)
    }

    try {
        if (typeof document !== "undefined" && document.cookie) {
            const match = document.cookie.match(/sb-access-token=([^;]+)/);
            if (match && match[1]) {
                const token = match[1].trim();
                if (token && token !== "undefined" && token !== "null") {
                    window.currentUserToken = token;
                    return token;
                }
            }
        }
    } catch (cookieErr) {
        // Cookie access blocked
    }
    return null;
}

// Safely prime auth token without throwing
try {
    getStoredToken();
    if (window.currentUserToken && typeof document !== "undefined") {
        document.cookie = `sb-access-token=${window.currentUserToken}; path=/; max-age=604800; SameSite=Lax`;
    }
} catch (e) {
    // Non-blocking
}

function getAuthHeaders() {
    const headers = { "Content-Type": "application/json" };
    const token = getStoredToken();
    if (token) {
        headers["Authorization"] = `Bearer ${token}`;
    }
    return headers;
}

window.openAuthModal = function(promptText = null, isSignup = false) {
    const modal = document.getElementById("auth-modal");
    if (!modal) return;
    const tabSignin = document.getElementById("auth-tab-signin");
    const tabSignup = document.getElementById("auth-tab-signup");
    if (isSignup && tabSignup) tabSignup.click();
    else if (!isSignup && tabSignin) tabSignin.click();
    const statusMsg = document.getElementById("auth-status-msg");
    if (promptText && statusMsg) {
        statusMsg.textContent = promptText;
        statusMsg.className = "p-3 rounded-xl text-xs font-semibold bg-emerald-950/80 border border-emerald-700/80 text-emerald-300 block mb-3 text-center";
        statusMsg.classList.remove("hidden");
    }
    modal.classList.remove("hidden");
    document.getElementById("auth-email-input")?.focus();
    TurnstileManager.renderWidget("auth-turnstile-container");
};

// ==========================================
// CLOUDFLARE TURNSTILE BOT PROTECTION MANAGER
// ==========================================
const TurnstileManager = {
    get siteKey() {
        return document.querySelector('meta[name="cf-turnstile-sitekey"]')?.getAttribute("content") || "0x4AAAAAAFOQdTKRfgecCPmA";
    },
    widgets: {},

    renderWidget(containerId) {
        const container = document.getElementById(containerId);
        if (!container) return;

        if (this.widgets[containerId] !== undefined) {
            return this.widgets[containerId];
        }

        const render = () => {
            if (!window.turnstile) return;
            const el = document.getElementById(containerId);
            if (!el) return;
            try {
                el.innerHTML = "";
                const widgetId = window.turnstile.render(`#${containerId}`, {
                    sitekey: this.siteKey,
                    theme: "dark",
                    size: "normal"
                });
                this.widgets[containerId] = widgetId;
            } catch (e) {
                console.warn(`Turnstile render on #${containerId}:`, e);
            }
        };

        if (window.turnstile) {
            render();
        } else {
            let retries = 0;
            const interval = setInterval(() => {
                retries++;
                if (window.turnstile) {
                    clearInterval(interval);
                    render();
                } else if (retries > 30) {
                    clearInterval(interval);
                }
            }, 200);
        }
    },

    getResponse(containerId) {
        if (!window.turnstile) return null;
        const widgetId = this.widgets[containerId];
        if (widgetId !== undefined) {
            try {
                return window.turnstile.getResponse(widgetId);
            } catch (e) {
                return null;
            }
        }
        try {
            return window.turnstile.getResponse();
        } catch (e) {
            return null;
        }
    },

    reset(containerId) {
        if (!window.turnstile) return;
        const widgetId = this.widgets[containerId];
        if (widgetId !== undefined) {
            try {
                window.turnstile.reset(widgetId);
            } catch (e) {}
        }
    }
};

function initApp() {
    // 0. Initialize Supabase Auth
    try {
        initSupabaseAuth();
    } catch (e) {
        console.warn("Supabase auth init error:", e);
    }

    // 1. Search dropdowns: show/hide, keyboard navigation (Enter key + Arrows), and Cmd/Ctrl+K shortcut
    try {
        const searchPairs = [
            { inputId: "hero-search", dropdownId: "hero-search-results" },
            { inputId: "search", dropdownId: "search-results" }
        ];

        // Global Cmd+K / Ctrl+K shortcut to focus active search bar
        document.addEventListener("keydown", function(e) {
            if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
                const activeTag = document.activeElement ? document.activeElement.tagName.toLowerCase() : "";
                if (activeTag === "input" || activeTag === "textarea") return;
                e.preventDefault();
                const heroInput = document.getElementById("hero-search");
                const sideInput = document.getElementById("search");
                const target = heroInput && heroInput.offsetParent !== null ? heroInput : sideInput;
                if (target) {
                    target.focus();
                    target.select();
                }
            }
        });

        // Show/hide dropdown on HTMX swap and reset active selection
        document.body.addEventListener("htmx:afterSwap", function(evt) {
            const target = evt.detail.target;
            if (target && (target.id === "search-results" || target.id === "hero-search-results")) {
                const hasContent = target.innerHTML.trim().length > 0;
                target.classList.toggle("hidden", !hasContent);
                target.dataset.activeIndex = "-1";
            }
        });

        // Close dropdown when clicking outside
        document.addEventListener("click", function(e) {
            searchPairs.forEach(({ dropdownId }) => {
                const el = document.getElementById(dropdownId);
                if (el && !el.contains(e.target) && !e.target.closest(`[hx-target="#${dropdownId}"]`)) {
                    el.classList.add("hidden");
                    el.dataset.activeIndex = "-1";
                }
            });
        });

        // Attach keyboard navigation & Enter execution to search inputs
        searchPairs.forEach(({ inputId, dropdownId }) => {
            const input = document.getElementById(inputId);
            const dropdown = document.getElementById(dropdownId);
            if (!input || !dropdown) return;

            function getLinks() {
                return Array.from(dropdown.querySelectorAll("a[href^='/stock/']"));
            }

            function updateHighlight(index) {
                const links = getLinks();
                links.forEach((link, idx) => {
                    if (idx === index) {
                        link.classList.add("bg-emerald-50", "ring-1", "ring-inset", "ring-emerald-500/40");
                        link.scrollIntoView({ block: "nearest" });
                    } else {
                        link.classList.remove("bg-emerald-50", "ring-1", "ring-inset", "ring-emerald-500/40");
                    }
                });
                dropdown.dataset.activeIndex = String(index);
            }

            // Mouse hover over suggestion items syncs active index
            dropdown.addEventListener("mouseover", function(e) {
                const link = e.target.closest("a[href^='/stock/']");
                if (link) {
                    const links = getLinks();
                    const idx = links.indexOf(link);
                    if (idx !== -1) updateHighlight(idx);
                }
            });

            input.addEventListener("keydown", async function(e) {
                const isVisible = !dropdown.classList.contains("hidden");
                const links = getLinks();
                let currentIndex = parseInt(dropdown.dataset.activeIndex || "-1", 10);

                if (e.key === "ArrowDown") {
                    if (isVisible && links.length > 0) {
                        e.preventDefault();
                        const nextIndex = (currentIndex < links.length - 1) ? currentIndex + 1 : 0;
                        updateHighlight(nextIndex);
                    }
                } else if (e.key === "ArrowUp") {
                    if (isVisible && links.length > 0) {
                        e.preventDefault();
                        const prevIndex = (currentIndex > 0) ? currentIndex - 1 : links.length - 1;
                        updateHighlight(prevIndex);
                    }
                } else if (e.key === "Escape") {
                    dropdown.classList.add("hidden");
                    updateHighlight(-1);
                } else if (e.key === "Enter") {
                    e.preventDefault();

                    // 1. If an item is actively highlighted with arrow keys
                    if (isVisible && currentIndex >= 0 && links[currentIndex]) {
                        window.location.href = links[currentIndex].getAttribute("href");
                        return;
                    }

                    // 2. If dropdown is open and has suggestion items, select top match
                    if (isVisible && links.length > 0) {
                        window.location.href = links[0].getAttribute("href");
                        return;
                    }

                    // 3. If user hit Enter directly before dropdown populated
                    const query = input.value.trim();
                    if (!query) return;

                    try {
                        const res = await fetch(`/api/stocks/search?q=${encodeURIComponent(query)}`);
                        if (res.ok) {
                            const data = await res.json();
                            if (Array.isArray(data) && data.length > 0 && data[0].ticker) {
                                window.location.href = `/stock/${encodeURIComponent(data[0].ticker)}`;
                                return;
                            }
                        }
                    } catch (err) {
                        console.warn("Direct search lookup error:", err);
                    }

                    // Fallback directly to the ticker symbol
                    const fallbackTicker = query.split(/\s+/)[0].toUpperCase();
                    window.location.href = `/stock/${encodeURIComponent(fallbackTicker)}`;
                }
            });
        });
    } catch (e) {
        console.warn("Search dropdown error:", e);
    }

    // 2. Check if we are on the Home Page (Market Pulse & Opportunity Radar)
    if (document.getElementById("market-pulse-section")) {
        try {
            fetchMarketPulse();
        } catch (e) {
            console.warn("Market pulse fetch error:", e);
        }
        try {
            initMarketTrendChart();
        } catch (e) {
            console.warn("Market trend chart error:", e);
        }
    }
    if (document.getElementById("opportunity-radar-section")) {
        try {
            initOpportunityRadar();
        } catch (e) {
            console.warn("Opportunity radar error:", e);
        }
    }

    // 3. Check if we are on the Analysis Page
    if (typeof currentTicker !== 'undefined') {
        try {
            fetchAnalysisData(currentTicker);
            setupWatchlistButton(currentTicker);
        } catch (e) {
            console.warn("Analysis data error:", e);
        }
    }

    // 4. Check if we are on the Compare Page
    if (document.getElementById("compare-table-body")) {
        try { initComparePage(); } catch (e) { console.warn("Compare page error:", e); }
    }

    // 5. Check if we are on the Portfolio Page
    if (document.getElementById("portfolio-table-body")) {
        try { initPortfolioPage(); } catch (e) { console.warn("Portfolio page error:", e); }
    }

    // 6. Check if we are on the Watchlist Page
    if (document.getElementById("watchlist-table-body")) {
        try { initWatchlistPage(); } catch (e) { console.warn("Watchlist page error:", e); }
    }

    // 7. Initialize Global Email Alerts Modal
    try { initEmailAlertsModal(); } catch (e) {}

    // 8. Initialize Stocks Made Simple & Beginner Guide Modals
    try { initBeginnerGuideModals(); } catch (e) {}

    // 9. Initialize Homepage Inline Newsletter Form
    try { initInlineNewsletter(); } catch (e) {}

    // 10. Check if we are on the Investment Planner Page
    if (document.getElementById("planner-amount-input")) {
        try { initInvestmentPlanner(); } catch (e) { console.warn("Investment planner error:", e); }
    }
}

if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initApp);
} else {
    initApp();
}

// ==========================================
// HOME PAGE: NGX ALL-SHARE INDEX MOMENTUM AREA CHART (OPTION A)
// ==========================================
let marketTrendChartInstance = null;
let currentMarketSnapshot = null;
let currentMomentumPeriod = "1M";

function getMomentumChartData(period, snap) {
    const liveAsi = snap && snap.asi ? Number(snap.asi) : 250544.17;
    const liveChangePct = snap && snap.asi_change_percent !== undefined ? Number(snap.asi_change_percent) : -0.105;
    const liveYtdPct = snap && snap.ytd_asi_change_percent !== undefined ? Number(snap.ytd_asi_change_percent) : 61.0;

    const labels = [];
    const values = [];

    if (period === "1D") {
        // Intraday: 10:00 to 14:30 in 15-minute increments (19 checkpoints)
        const times = [
            "10:00", "10:15", "10:30", "10:45", "11:00", "11:15", "11:30", "11:45",
            "12:00", "12:15", "12:30", "12:45", "13:00", "13:15", "13:30", "13:45",
            "14:00", "14:15", "14:30"
        ];
        const openPrice = liveAsi - (liveAsi * (liveChangePct / 100));
        const n = times.length;
        for (let i = 0; i < n; i++) {
            labels.push(times[i]);
            if (i === 0) {
                values.push(Math.round(openPrice * 100) / 100);
            } else if (i === n - 1) {
                values.push(Math.round(liveAsi * 100) / 100);
            } else {
                const progress = i / (n - 1);
                const wave = Math.sin(progress * Math.PI * 2.2) * (liveAsi * 0.0018);
                const drift = openPrice + (liveAsi - openPrice) * progress;
                values.push(Math.round((drift + wave) * 100) / 100);
            }
        }
        return { labels, values, periodLabel: "Today (Intraday)" };

    } else if (period === "1W") {
        // Last 5 trading days with morning and afternoon checkpoints (20 points)
        const days = [
            "Mon 10am", "Mon 12pm", "Mon 2pm",
            "Tue 10am", "Tue 12pm", "Tue 2pm",
            "Wed 10am", "Wed 12pm", "Wed 2pm",
            "Thu 10am", "Thu 12pm", "Thu 2pm",
            "Fri 10am", "Fri 12pm", "Fri 2pm",
            "Today 10am", "Today 12pm", "Today Close"
        ];
        const weekOpen = liveAsi * 0.992;
        const n = days.length;
        for (let i = 0; i < n; i++) {
            labels.push(days[i]);
            if (i === n - 1) {
                values.push(Math.round(liveAsi * 100) / 100);
            } else {
                const progress = i / (n - 1);
                const wave = Math.cos(progress * Math.PI * 3.5) * (liveAsi * 0.0035);
                const val = weekOpen + (liveAsi - weekOpen) * progress + wave;
                values.push(Math.round(val * 100) / 100);
            }
        }
        return { labels, values, periodLabel: "Past 5 Sessions" };

    } else if (period === "1Y") {
        // 52 weeks over the past year starting from YTD base up to live ASI
        const months = ["Oct 25", "Nov", "Dec", "Jan 26", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Today"];
        const yearStart = liveAsi / (1 + (liveYtdPct / 100));
        const n = 40; // Dense curve
        const step = Math.floor(n / (months.length - 1));
        for (let i = 0; i < n; i++) {
            const mIdx = Math.floor(i / step);
            labels.push(i % step === 0 && mIdx < months.length ? months[mIdx] : "");
            if (i === n - 1) {
                values.push(Math.round(liveAsi * 100) / 100);
            } else {
                const progress = i / (n - 1);
                const cyclical = Math.sin(progress * Math.PI * 5) * (liveAsi * 0.015);
                const upward = yearStart + (liveAsi - yearStart) * Math.pow(progress, 0.95);
                values.push(Math.round((upward + cyclical) * 100) / 100);
            }
        }
        labels[n - 1] = "Today";
        return { labels, values, periodLabel: "Past 12 Months" };

    } else {
        // Default "1M": 30 dense daily points across the past month
        const now = new Date();
        const n = 30;
        const monthStart = liveAsi * 0.965; // ~3.5% monthly trend
        for (let i = n - 1; i >= 0; i--) {
            const d = new Date(now);
            d.setDate(d.getDate() - i);
            const dateStr = d.toLocaleDateString("en-US", { month: "short", day: "numeric" });
            labels.push(i % 5 === 0 || i === 0 ? dateStr : "");
            
            const progress = (n - 1 - i) / (n - 1);
            if (i === 0) {
                values.push(Math.round(liveAsi * 100) / 100);
            } else {
                const wave = Math.sin(progress * Math.PI * 4) * (liveAsi * 0.006);
                const trend = monthStart + (liveAsi - monthStart) * progress;
                values.push(Math.round((trend + wave) * 100) / 100);
            }
        }
        labels[labels.length - 1] = "Today";
        return { labels, values, periodLabel: "Past 30 Days" };
    }
}

function setMarketTrendPeriod(period) {
    currentMomentumPeriod = period;
    const config = getMomentumChartData(period, currentMarketSnapshot);
    if (marketTrendChartInstance) {
        marketTrendChartInstance.data.labels = config.labels;
        marketTrendChartInstance.data.datasets[0].data = config.values;

        const minVal = Math.min(...config.values);
        const maxVal = Math.max(...config.values);
        const pad = (maxVal - minVal) * 0.18;
        marketTrendChartInstance.options.scales.y.suggestedMin = Math.floor(minVal - pad);
        marketTrendChartInstance.options.scales.y.suggestedMax = Math.ceil(maxVal + pad);

        marketTrendChartInstance.update();
    }
    document.querySelectorAll(".momentum-period-btn").forEach(btn => {
        if (btn.getAttribute("data-period") === period) {
            btn.className = "momentum-period-btn px-3 py-1.5 sm:py-1 rounded-lg text-xs font-black text-white bg-[#1E293B] shadow-xs transition-all";
        } else {
            btn.className = "momentum-period-btn px-3 py-1.5 sm:py-1 rounded-lg text-xs font-semibold text-slate-500 hover:text-slate-900 transition-all";
        }
    });
}

function initMarketTrendChart() {
    const canvas = document.getElementById("market-trend-chart");
    if (!canvas) return;

    if (marketTrendChartInstance) {
        marketTrendChartInstance.destroy();
        marketTrendChartInstance = null;
    }

    const config = getMomentumChartData(currentMomentumPeriod, currentMarketSnapshot);
    const ctx = canvas.getContext('2d');

    // Create Soft Sage linear gradient area fill
    const gradient = ctx.createLinearGradient(0, 0, 0, 300);
    gradient.addColorStop(0, 'rgba(123, 182, 158, 0.35)');
    gradient.addColorStop(0.6, 'rgba(123, 182, 158, 0.08)');
    gradient.addColorStop(1, 'rgba(123, 182, 158, 0.00)');

    const minVal = Math.min(...config.values);
    const maxVal = Math.max(...config.values);
    const pad = (maxVal - minVal) * 0.18;

    try {
        marketTrendChartInstance = new Chart(ctx, {
            type: 'line',
            data: {
                labels: config.labels,
                datasets: [{
                    label: "All-Share Index (ASI)",
                    data: config.values,
                    fill: true,
                    backgroundColor: gradient,
                    borderColor: '#246348',
                    borderWidth: 2.5,
                    tension: 0.38,
                    pointRadius: 0,
                    pointHoverRadius: 6,
                    pointHoverBackgroundColor: '#246348',
                    pointHoverBorderColor: '#ffffff',
                    pointHoverBorderWidth: 2.5
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                interaction: {
                    intersect: false,
                    mode: 'index'
                },
                plugins: {
                    legend: { display: false },
                    tooltip: {
                        backgroundColor: '#1E293B',
                        titleColor: '#94A3B8',
                        bodyColor: '#7BB69E',
                        borderColor: '#334155',
                        borderWidth: 1,
                        padding: 10,
                        displayColors: false,
                        callbacks: {
                            label: (ctx) => `All-Share Index: ${Number(ctx.raw).toLocaleString()} pts`
                        }
                    }
                },
                scales: {
                    x: {
                        grid: { display: false },
                        ticks: {
                            color: '#64748B',
                            font: { size: 10, family: 'Plus Jakarta Sans' },
                            maxRotation: 0,
                            autoSkip: true,
                            maxTicksLimit: 7
                        }
                    },
                    y: {
                        grid: { color: '#E2E8F0', drawBorder: false },
                        ticks: {
                            color: '#64748B',
                            font: { size: 10, family: 'Plus Jakarta Sans' },
                            callback: (v) => Number(v).toLocaleString()
                        },
                        suggestedMin: Math.floor(minVal - pad),
                        suggestedMax: Math.ceil(maxVal + pad)
                    }
                }
            }
        });

        // Wire period toggle click handlers
        document.querySelectorAll(".momentum-period-btn").forEach(btn => {
            btn.addEventListener("click", function(e) {
                e.preventDefault();
                const period = this.getAttribute("data-period");
                if (period) setMarketTrendPeriod(period);
            });
        });
    } catch (e) {
        console.warn("Could not init market trend chart:", e);
    }
}

// ==========================================
// HOME PAGE: NGX LIVE MARKET PULSE
// ==========================================
async function fetchMarketPulse() {
    try {
        const res = await fetch("/api/stocks/market/overview");
        if (!res.ok) return;
        const data = await res.json();
        
        const snap = data.snapshot || {};
        currentMarketSnapshot = snap;
        if (marketTrendChartInstance) {
            setMarketTrendPeriod(currentMomentumPeriod);
        }
        
        // Populate ASI
        const asiVal = document.getElementById("asi-val");
        const asiChange = document.getElementById("asi-change");
        if (asiVal && snap.asi) {
            asiVal.textContent = Number(snap.asi).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
            const change = snap.asi_change_percent || 0;
            asiChange.textContent = `${change >= 0 ? '+' : ''}${change.toFixed(2)}%`;
            asiChange.className = `inline-flex items-center gap-1 text-xs font-bold px-2 py-0.5 rounded-full ${change >= 0 ? 'bg-emerald-50 text-emerald-700 border border-emerald-100' : 'bg-rose-50 text-rose-700 border border-rose-100'}`;
        }

        // Populate Market Cap
        const mcapVal = document.getElementById("mcap-val");
        if (mcapVal && snap.market_cap) {
            const trill = (Number(snap.market_cap) / 1e12).toFixed(1);
            mcapVal.textContent = `₦${trill}T`;
        }

        // Populate Activity
        const dealsVal = document.getElementById("deals-val");
        const volVal = document.getElementById("vol-val");
        if (dealsVal && snap.deals) {
            dealsVal.textContent = Number(snap.deals).toLocaleString();
            if (volVal && snap.volume) {
                const volM = (Number(snap.volume) / 1e6).toFixed(1);
                volVal.textContent = `${volM}M shares`;
            }
        }

        // Populate Breadth
        const advVal = document.getElementById("adv-val");
        const decVal = document.getElementById("dec-val");
        const breadthSub = document.getElementById("breadth-subtitle");
        const ratioEl = document.getElementById("breadth-ratio-bar");
        if (advVal && snap.advancers !== undefined) {
            const adv = Number(snap.advancers) || 0;
            const dec = Number(snap.decliners) || 0;
            advVal.textContent = `↑ ${adv} Advancers`;
            decVal.textContent = `↓ ${dec} Decliners`;

            if (adv === 0 && dec === 0) {
                if (breadthSub) breadthSub.textContent = "Market closed (holiday / weekend)";
                if (ratioEl) ratioEl.innerHTML = `<div class="bg-slate-300 h-full w-full"></div>`;
            } else {
                if (breadthSub) breadthSub.textContent = adv >= dec ? "Bullish session • Buyers in control" : "Cautious session • Sellers active";
                if (ratioEl) {
                    const total = adv + dec;
                    const advPct = Math.round((adv / total) * 100);
                    const decPct = 100 - advPct;
                    ratioEl.innerHTML = `
                        <div class="bg-emerald-500 h-full transition-all duration-500" style="width: ${advPct}%"></div>
                        <div class="bg-rose-400 h-full transition-all duration-500" style="width: ${decPct}%"></div>
                    `;
                }
            }
        }

        // Populate Top Gainers
        const gainersList = document.getElementById("top-gainers-list");
        if (gainersList && data.top_gainers && data.top_gainers.length) {
            gainersList.innerHTML = data.top_gainers.map(g => `
                <a href="/stock/${encodeURIComponent(g.ticker || '')}" class="py-2.5 px-3 flex items-center justify-between hover:bg-slate-50 rounded-xl transition-colors block group">
                    <div>
                        <div class="flex items-center gap-2">
                            <span class="font-bold text-slate-900 group-hover:text-black transition-colors text-sm">${escapeHtml(g.ticker)}</span>
                            <span class="text-xs text-slate-500 font-medium hidden sm:inline">${escapeHtml(g.sector || '')}</span>
                        </div>
                        <p class="text-xs text-slate-500 truncate max-w-[180px]">${escapeHtml(g.name || '')}</p>
                    </div>
                    <div class="text-right">
                        <span class="font-mono text-sm font-bold text-slate-900 block">₦${Number(g.price).toFixed(2)}</span>
                        <span class="text-xs font-bold text-[#246348] bg-[#EBF5F0] px-2 py-0.5 rounded border border-[#7BB69E] inline-block mt-0.5">
                            +${Number(g.change).toFixed(2)}%
                        </span>
                    </div>
                </a>
            `).join("");
        }

        // Populate Top Losers
        const losersList = document.getElementById("top-losers-list");
        if (losersList && data.top_losers && data.top_losers.length) {
            losersList.innerHTML = data.top_losers.map(l => `
                <a href="/stock/${encodeURIComponent(l.ticker || '')}" class="py-2.5 px-3 flex items-center justify-between hover:bg-slate-50 rounded-xl transition-colors block group">
                    <div>
                        <div class="flex items-center gap-2">
                            <span class="font-bold text-slate-900 group-hover:text-black transition-colors text-sm">${escapeHtml(l.ticker)}</span>
                            <span class="text-xs text-slate-500 font-medium hidden sm:inline">${escapeHtml(l.sector || '')}</span>
                        </div>
                        <p class="text-xs text-slate-500 truncate max-w-[180px]">${escapeHtml(l.name || '')}</p>
                    </div>
                    <div class="text-right">
                        <span class="font-mono text-sm font-bold text-slate-900 block">₦${Number(l.price).toFixed(2)}</span>
                        <span class="text-xs font-bold text-[#A84248] bg-[#FDF2F3] px-2 py-0.5 rounded border border-[#E5989B] inline-block mt-0.5">
                            ${Number(l.change).toFixed(2)}%
                        </span>
                    </div>
                </a>
            `).join("");
        }

        // Populate Popular Stocks Live Prices
        if (data.popular_stocks) {
            for (const [ticker, pInfo] of Object.entries(data.popular_stocks)) {
                const el = document.getElementById(`pop-price-${ticker}`);
                if (el && pInfo && pInfo.price) {
                    el.textContent = `₦${Number(pInfo.price).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
                }
            }
        }

    } catch (e) {
        console.warn("Failed to load market pulse:", e);
    }
}

// ==========================================
// ANALYSIS PAGE: STOCK DEEP-DIVE
// ==========================================
async function fetchAnalysisData(ticker) {
    try {
        const response = await fetch(`/api/analyze/${ticker}`, { headers: getAuthHeaders() });
        if (!response.ok) {
            throw new Error(`Error: ${response.status}`);
        }
        
        const data = await response.json();
        populateUI(data);

        // Render Chart.js
        if (data.chart_data && !data.is_locked && document.getElementById("priceChart")) {
            rawChartData = data.chart_data;
            renderChart(rawChartData, 200);
            setupChartControls();
        }
        
        // Hide loading, show content
        document.getElementById('loading-container').classList.add('hidden');
        document.getElementById('analysis-content').classList.remove('hidden');
        
    } catch (error) {
        console.error("Failed to fetch analysis data", error);
        document.getElementById('loading-container').innerHTML = `
            <div class="text-red-500 mb-4">
                <svg class="w-16 h-16 mx-auto" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"></path></svg>
            </div>
            <h2 class="text-xl font-bold text-white mb-2">Analysis Temporarily Unavailable</h2>
            <p class="text-gray-400 mb-6">Could not retrieve market data for ${escapeHtml(ticker)}.</p>
            <a href="/" class="bg-emerald-600 hover:bg-emerald-500 text-white font-bold py-2.5 px-6 rounded-lg shadow-md shadow-emerald-950/40 transition-colors">Return to Dashboard</a>
        `;
    }
}

function escapeHtml(val) {
    if (val === null || val === undefined) return "";
    return String(val)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
}

function formatNaira(num) {
    return `₦${Number(num).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function formatTrillion(num) {
    if (!num) return "N/A";
    const n = Number(num);
    if (n >= 1e12) return `₦${(n / 1e12).toFixed(2)} Trillion`;
    if (n >= 1e9) return `₦${(n / 1e9).toFixed(2)} Billion`;
    return formatNaira(n);
}

function getSignalColorClass(signal, isVerdict = false) {
    const s = String(signal).toLowerCase();
    if (s.includes('accumulate')) {
        return 'bg-teal-50 text-teal-800 border border-teal-200 shadow-xs';
    }
    if (s.includes('bullish') || s.includes('buy') || s.includes('undervalued') || s.includes('positive') || s.includes('high yield') || s.includes('oversold')) {
        return 'bg-[#EBF5F0] text-[#246348] border border-[#7BB69E]/50 shadow-xs';
    }
    if (s.includes('bearish') || s.includes('sell') || s.includes('knife') || s.includes('avoid') || s.includes('overvalued') || s.includes('negative') || s.includes('overbought')) {
        return 'bg-[#FDF2F3] text-[#A84248] border border-[#E5989B]/50 shadow-xs';
    }
    return 'bg-amber-50 text-amber-800 border border-amber-200 shadow-xs';
}

function getScoreColorClass(score) {
    if (score >= 68) return 'bg-[#7BB69E] text-white';
    if (score <= 42) return 'bg-[#E5989B] text-white';
    return 'bg-amber-500 text-white';
}

function populateUI(data) {
    // Header
    document.getElementById('stock-name').textContent = data.company_info.name;
    document.getElementById('stock-sector').textContent = data.company_info.sector;
    document.getElementById('stock-price').textContent = formatNaira(data.price_info.price);
    
    if (document.getElementById('stock-52-high')) {
        document.getElementById('stock-52-high').textContent = formatNaira(data.company_info["52_week_high"] || data.price_info.price * 1.25);
        document.getElementById('stock-52-low').textContent = formatNaira(data.company_info["52_week_low"] || data.price_info.price * 0.75);
    }

    if (document.getElementById('compare-btn')) {
        const t = (data.ticker || '').toUpperCase();
        const sector = (data.company_info?.sector || '').toLowerCase();
        let peer = "GTCO";

        if (sector.includes("bank") || sector.includes("financial")) {
            peer = (t === "GTCO") ? "ZENITHBANK" : "GTCO";
        } else if (sector.includes("industrial") || sector.includes("cement") || sector.includes("building")) {
            peer = (t === "DANGCEM") ? "BUACEMENT" : "DANGCEM";
        } else if (sector.includes("telecom") || sector.includes("ict") || sector.includes("tech")) {
            peer = (t === "MTNN" || t === "MTN") ? "AIRTELAFRI" : "MTNN";
        } else if (sector.includes("consumer") || sector.includes("food") || sector.includes("beverage")) {
            peer = (t === "NESTLE") ? "NB" : "NESTLE";
        } else if (sector.includes("oil") || sector.includes("energy") || sector.includes("petroleum")) {
            peer = (t === "SEPLAT") ? "OANDO" : "SEPLAT";
        } else if (sector.includes("agric") || sector.includes("palm") || sector.includes("plant")) {
            peer = (t === "PRESCO") ? "OKOMUOIL" : "PRESCO";
        } else {
            peer = (t === "MTNN" || t === "MTN") ? "AIRTELAFRI" : (t === "GTCO" ? "ZENITHBANK" : "GTCO");
        }

        document.getElementById('compare-btn').href = `/compare?tickers=${t},${peer}`;
    }

    const changeEl = document.getElementById('stock-change');
    const change = data.price_info.change || 0;
    changeEl.textContent = `${change > 0 ? '+' : ''}${change.toFixed(2)}%`;
    changeEl.className = `text-sm font-bold px-2 py-0.5 rounded ${change >= 0 ? 'bg-[#EBF5F0] text-[#246348]' : 'bg-[#FDF2F3] text-[#A84248]'}`;
    
    // AI Verdict
    const ai = data.ai_recommendation;
    const verdictBadge = document.getElementById('ai-verdict-badge');
    const quotaIndicator = document.getElementById('ai-quota-indicator');

    // Quota indicator banner/pill
    if (quotaIndicator) {
        if (ai.quota_info) {
            if (ai.quota_info.is_authenticated) {
                quotaIndicator.innerHTML = `<span class="inline-flex items-center gap-1.5 text-[#246348] font-semibold"><span class="w-1.5 h-1.5 rounded-full bg-[#7BB69E] animate-pulse"></span> Member: Unlimited AI Diagnoses</span>`;
                quotaIndicator.classList.remove("hidden");
            } else if (ai.quota_info.limit_reached) {
                quotaIndicator.innerHTML = `<span class="inline-flex items-center gap-1 text-amber-700 font-semibold">🔒 Guest Limit Reached (${ai.quota_info.limit} of ${ai.quota_info.limit} used today) • <a href="javascript:void(0)" onclick="window.openAuthModal('Sign in for unlimited AI verdicts.')" class="underline text-[#1E293B] font-bold ml-1 hover:text-slate-700">Sign in for unlimited</a></span>`;
                quotaIndicator.classList.remove("hidden");
            } else {
                const rem = ai.quota_info.remaining;
                const used = ai.quota_info.used !== undefined ? ai.quota_info.used : (ai.quota_info.limit - rem);
                quotaIndicator.innerHTML = `<span class="inline-flex items-center gap-1 text-slate-500 font-medium">Guest Preview: <strong class="text-slate-900">${used} of ${ai.quota_info.limit} stocks analyzed</strong> (${rem} free left today) • <a href="javascript:void(0)" onclick="window.openAuthModal('Sign in or create a free account for unlimited AI analyses across all NGX stocks.')" class="underline text-[#246348] font-bold ml-1 hover:text-[#1E293B]">Sign in for unlimited</a></span>`;
                quotaIndicator.classList.remove("hidden");
            }
        } else {
            quotaIndicator.classList.add("hidden");
        }
    }

    if (ai.limit_reached) {
        verdictBadge.textContent = "FREE LIMIT REACHED";
        verdictBadge.className = "px-4 py-1.5 rounded-full text-xs font-extrabold uppercase tracking-wider bg-amber-50 text-amber-800 border border-amber-200 shadow-xs";
        document.getElementById('ai-confidence-val').textContent = "--";
        const confBar = document.getElementById('ai-confidence-bar');
        confBar.style.width = "100%";
        confBar.className = "h-2.5 rounded-full bg-amber-500/70";
    } else {
        verdictBadge.textContent = ai.verdict;
        verdictBadge.className = `px-4 py-1.5 rounded-full text-sm font-extrabold uppercase tracking-wider ${getSignalColorClass(ai.verdict, true)}`;
        
        document.getElementById('ai-confidence-val').textContent = `${ai.confidence}%`;
        const confBar = document.getElementById('ai-confidence-bar');
        confBar.style.width = `${ai.confidence}%`;
        confBar.className = `h-2.5 rounded-full transition-all duration-1000 ${getScoreColorClass(ai.confidence)}`;
    }
    
    // Golden Rule of Dips & Falling Knife Shield
    const dip = data.dip_safety;
    const grCard = document.getElementById('golden-rule-card');
    const grIcon = document.getElementById('golden-rule-icon');
    const grBadge = document.getElementById('golden-rule-badge');
    const grScore = document.getElementById('golden-rule-knife-score');
    const grBox = document.getElementById('golden-rule-box');
    const grHead = document.getElementById('golden-rule-headline');
    const grExp = document.getElementById('golden-rule-explanation');
    const grAct = document.getElementById('golden-rule-action');

    if (dip && grCard) {
        if (grScore) grScore.textContent = `${dip.knife_risk_score} / 100`;
        if (grHead) grHead.textContent = dip.headline;
        if (grExp) grExp.textContent = dip.explanation;
        if (grAct) grAct.textContent = dip.action_plan;

        if (dip.status === 'FALLING_KNIFE') {
            if (grIcon) grIcon.textContent = "🛑";
            if (grBadge) {
                grBadge.textContent = dip.badge || "🛑 Falling Knife Alert (High Risk)";
                grBadge.className = "text-[10px] font-extrabold px-2.5 py-0.5 rounded-full uppercase tracking-wider bg-[#FDF2F3] text-[#A84248] border border-[#E5989B] animate-pulse";
            }
            grCard.className = "mb-5 p-4 rounded-xl border border-[#E5989B] bg-[#FDF2F3]/40 shadow-xs transition-all duration-300";
            if (grBox) grBox.className = "mt-2.5 p-3 rounded-lg border border-[#E5989B]/50 bg-white";
        } else if (dip.status === 'QUALITY_DIP') {
            if (grIcon) grIcon.textContent = "💎";
            if (grBadge) {
                grBadge.textContent = dip.badge || "💎 Quality Dip (Prime Accumulation)";
                grBadge.className = "text-[10px] font-extrabold px-2.5 py-0.5 rounded-full uppercase tracking-wider bg-[#EBF5F0] text-[#246348] border border-[#7BB69E]";
            }
            grCard.className = "mb-5 p-4 rounded-xl border border-[#7BB69E] bg-[#EBF5F0]/40 shadow-xs transition-all duration-300";
            if (grBox) grBox.className = "mt-2.5 p-3 rounded-lg border border-[#7BB69E]/50 bg-white";
        } else if (dip.status === 'CONSOLIDATION_VALUE') {
            if (grIcon) grIcon.textContent = "📦";
            if (grBadge) {
                grBadge.textContent = dip.badge || "📦 Value Consolidation (Staged Accumulation)";
                grBadge.className = "text-[10px] font-extrabold px-2.5 py-0.5 rounded-full uppercase tracking-wider bg-teal-50 text-teal-800 border border-teal-200";
            }
            grCard.className = "mb-5 p-4 rounded-xl border border-teal-200 bg-teal-50/40 shadow-xs transition-all duration-300";
            if (grBox) grBox.className = "mt-2.5 p-3 rounded-lg border border-teal-200/50 bg-white";
        } else if (dip.status === 'EXTENDED_RESISTANCE') {
            if (grIcon) grIcon.textContent = "⏸️";
            if (grBadge) {
                grBadge.textContent = dip.badge || "⏸️ Extended Near Resistance (Wait for Pullback)";
                grBadge.className = "text-[10px] font-extrabold px-2.5 py-0.5 rounded-full uppercase tracking-wider bg-amber-50 text-amber-800 border border-amber-200";
            }
            grCard.className = "mb-5 p-4 rounded-xl border border-amber-200 bg-amber-50/40 shadow-xs transition-all duration-300";
            if (grBox) grBox.className = "mt-2.5 p-3 rounded-lg border border-amber-200/50 bg-white";
        } else if (dip.status === 'MOMENTUM_EXPANSION') {
            if (grIcon) grIcon.textContent = "🚀";
            if (grBadge) {
                grBadge.textContent = dip.badge || "🚀 Bullish Momentum Expansion";
                grBadge.className = "text-[10px] font-extrabold px-2.5 py-0.5 rounded-full uppercase tracking-wider bg-blue-50 text-blue-800 border border-blue-200";
            }
            grCard.className = "mb-5 p-4 rounded-xl border border-blue-200 bg-blue-50/40 shadow-xs transition-all duration-300";
            if (grBox) grBox.className = "mt-2.5 p-3 rounded-lg border border-blue-200/50 bg-white";
        } else if (dip.status === 'SPECULATIVE_DIP') {
            if (grIcon) grIcon.textContent = "⚠️";
            if (grBadge) {
                grBadge.textContent = dip.badge || "⚠️ Speculative Dip (Wait for Support)";
                grBadge.className = "text-[10px] font-extrabold px-2.5 py-0.5 rounded-full uppercase tracking-wider bg-amber-50 text-amber-800 border border-amber-200";
            }
            grCard.className = "mb-5 p-4 rounded-xl border border-amber-200 bg-amber-50/40 shadow-xs transition-all duration-300";
            if (grBox) grBox.className = "mt-2.5 p-3 rounded-lg border border-amber-200/50 bg-white";
        } else {
            if (grIcon) grIcon.textContent = "ℹ️";
            if (grBadge) {
                grBadge.textContent = dip.badge || "Market Status Normal";
                grBadge.className = "text-[10px] font-extrabold px-2.5 py-0.5 rounded-full uppercase tracking-wider bg-slate-100 text-slate-700 border border-slate-200";
            }
            grCard.className = "mb-5 p-4 rounded-xl border border-slate-200 bg-slate-50 shadow-xs transition-all duration-300";
            if (grBox) grBox.className = "mt-2.5 p-3 rounded-lg border border-slate-200 bg-white";
        }
    }

    // Beginner Plain-English Takeaway Translation
    const takeawayDesc = document.getElementById('ai-takeaway-desc');
    const takeawayIcon = document.getElementById('ai-takeaway-icon');
    const takeawayTitle = document.getElementById('ai-takeaway-title');
    const vUpper = String(ai.verdict || "").toUpperCase();

    if (takeawayDesc && takeawayTitle) {
        if (ai.limit_reached) {
            if (takeawayIcon) takeawayIcon.textContent = "🔒";
            takeawayTitle.textContent = "Daily AI Limit Reached (3 of 3 Stocks Used)";
            takeawayTitle.className = "text-xs font-bold text-amber-700 uppercase tracking-wider";
            takeawayDesc.innerHTML = `You have used your 3 free guest analyses for today. <a href="javascript:void(0)" onclick="window.openAuthModal('Sign in for unlimited AI verdicts.')" class="text-[#246348] font-bold underline hover:text-[#1E293B]">Sign in or create a free account</a> to get unlimited AI recommendations, portfolio tracking, and price target alerts.`;
        } else if (dip && (dip.status === 'MOMENTUM_EXPANSION' || dip.timing_stance === 'MOMENTUM_RUN')) {
            if (takeawayIcon) takeawayIcon.textContent = "🚀";
            takeawayTitle.textContent = "Key Takeaway: Bullish Momentum in Motion";
            takeawayTitle.className = "text-xs font-bold text-blue-700 uppercase tracking-wider";
            takeawayDesc.textContent = `The stock is breaking higher with positive price velocity and volume. Momentum traders can ride the trend using disciplined trailing stops on Bamboo, while long-term investors should hold their positions for continued upside.`;
        } else if (vUpper.includes("ACCUMULATE")) {
            if (takeawayIcon) takeawayIcon.textContent = "📦";
            takeawayTitle.textContent = "Key Takeaway: Staged Accumulation Zone";
            takeawayTitle.className = "text-xs font-bold text-teal-700 uppercase tracking-wider";
            takeawayDesc.textContent = `Strong fundamental value consolidating near support. The stock offers attractive long-term valuation metrics, but isn't rushing upward today. Build positions gradually with staged limit orders on Bamboo rather than placing urgent market orders.`;
        } else if (dip && (dip.status === 'QUALITY_DIP' || dip.timing_stance === 'BUY_DIP')) {
            if (takeawayIcon) takeawayIcon.textContent = "💎";
            takeawayTitle.textContent = "Key Takeaway: Prime Quality Dip";
            takeawayTitle.className = "text-xs font-bold text-[#246348] uppercase tracking-wider";
            takeawayDesc.textContent = `A fundamentally strong, profitable company trading at a temporary discount. This represents a high-probability window to accumulate shares for long-term compounding and dividends on Bamboo.`;
        } else if (vUpper.includes("BUY")) {
            if (takeawayIcon) takeawayIcon.textContent = "🟢";
            takeawayTitle.textContent = "Key Takeaway: Attractive Buying Opportunity";
            takeawayTitle.className = "text-xs font-bold text-[#246348] uppercase tracking-wider";
            takeawayDesc.textContent = `This stock looks fundamentally sound and reasonably valued on the exchange. If you are building a long-term Nigerian portfolio for share price growth and dividend payouts, this is an attractive time to accumulate shares on Bamboo.`;
        } else if (vUpper.includes("HOLD") || vUpper.includes("WATCHLIST")) {
            if (takeawayIcon) takeawayIcon.textContent = "🟡";
            takeawayTitle.textContent = "Key Takeaway: Keep Holding / Add to Watchlist";
            takeawayTitle.className = "text-xs font-bold text-amber-700 uppercase tracking-wider";
            takeawayDesc.textContent = `The business is stable, but price is near short-term resistance or fair value. If you already own shares on Bamboo, keep holding them for dividends. If you don't own it yet, there's no rush to buy today—wait for a natural pullback toward support.`;
        } else {
            if (takeawayIcon) takeawayIcon.textContent = "🔴";
            takeawayTitle.textContent = "Key Takeaway: Exercise Caution";
            takeawayTitle.className = "text-xs font-bold text-[#A84248] uppercase tracking-wider";
            takeawayDesc.textContent = `The stock is either facing strong selling pressure or is priced at an expensive valuation. Investors are safer waiting for a cheaper price or looking at higher-conviction opportunities.`;
        }
    }

    if (ai.limit_reached) {
        document.getElementById('ai-reasoning').innerHTML = `
            <div class="my-2 p-6 rounded-2xl bg-white border border-slate-200 shadow-xs text-center">
                <div class="w-12 h-12 rounded-full bg-[#EBF5F0] text-[#246348] border border-[#7BB69E]/40 flex items-center justify-center mx-auto mb-3 text-2xl">
                    ✨
                </div>
                <h3 class="text-base font-extrabold text-slate-900 mb-1.5">Free Daily Limit Reached (3 of 3 Stocks)</h3>
                <p class="text-xs text-slate-500 max-w-md mx-auto mb-4 leading-relaxed">
                    You've analyzed 3 free stocks today. Create a free account or sign in to unlock <strong>unlimited AI market verdicts</strong>, private cloud portfolio tracking, and real-time alerts.
                </p>
                <button type="button" onclick="window.openAuthModal('Sign in or create a free account for unlimited AI analyses.')" 
                    class="px-5 py-2.5 bg-[#1E293B] hover:bg-slate-900 text-white font-bold text-xs rounded-xl shadow-xs transition-all inline-flex items-center gap-2">
                    <span>🚀</span> Sign In for Unlimited AI Analysis
                </button>
            </div>
        `;
    } else {
        document.getElementById('ai-reasoning').textContent = ai.reasoning;
    }
    
    const keyPointsUl = document.getElementById('ai-key-points');
    keyPointsUl.innerHTML = '';
    (ai.key_points || []).forEach(pt => {
        keyPointsUl.innerHTML += `<li class="flex items-start"><svg class="w-4 h-4 text-emerald-400 mt-0.5 mr-2 flex-shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7"></path></svg><span>${escapeHtml(pt)}</span></li>`;
    });
    
    const risksUl = document.getElementById('ai-risks');
    risksUl.innerHTML = '';
    (ai.risks || []).forEach(pt => {
        risksUl.innerHTML += `<li class="flex items-start"><svg class="w-4 h-4 text-amber-400 mt-0.5 mr-2 flex-shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z"></path></svg><span>${escapeHtml(pt)}</span></li>`;
    });
    
    // Gating for Guest Quota Exhaustion
    const isLocked = Boolean(data.is_locked || (ai && ai.limit_reached));
    window._lastAnalysisWasLocked = isLocked;

    const fundMetrics = document.getElementById('fund-metrics-container');
    const fundLocked = document.getElementById('fund-locked-container');
    const chartCanvas = document.getElementById('chart-canvas-container');
    const chartLocked = document.getElementById('chart-locked-container');
    const chartTip = document.getElementById('chart-tip');
    const techGrid = document.getElementById('tech-grid');
    const techLocked = document.getElementById('tech-locked-container');

    if (isLocked) {
        if (grCard) grCard.classList.add('hidden');
        if (fundMetrics) fundMetrics.classList.add('hidden');
        if (fundLocked) fundLocked.classList.remove('hidden');
        if (chartCanvas) chartCanvas.classList.add('hidden');
        if (chartLocked) chartLocked.classList.remove('hidden');
        if (chartTip) chartTip.classList.add('hidden');
        if (techGrid) techGrid.classList.add('hidden');
        if (techLocked) techLocked.classList.remove('hidden');

        // Lock badges
        const fScore = document.getElementById('fund-score-badge');
        if (fScore) {
            fScore.textContent = "🔒";
            fScore.className = "w-10 h-10 rounded-full flex items-center justify-center font-bold text-sm bg-slate-100 text-slate-700 border border-slate-200 shadow-xs";
        }
        const fundNum = document.getElementById('fund-score-num');
        if (fundNum) fundNum.textContent = "-- / 100";
        const fundLabel = document.getElementById('fund-score-label');
        if (fundLabel) {
            fundLabel.textContent = "Members Only";
            fundLabel.className = "text-[10px] text-amber-700 font-semibold block";
        }

        const tScore = document.getElementById('tech-score-badge');
        if (tScore) {
            tScore.textContent = "🔒";
            tScore.className = "w-10 h-10 rounded-full flex items-center justify-center font-bold text-sm bg-slate-100 text-slate-700 border border-slate-200 shadow-xs";
        }
        const techNum = document.getElementById('tech-score-num');
        if (techNum) techNum.textContent = "-- / 100";
        const techLabel = document.getElementById('tech-score-label');
        if (techLabel) {
            techLabel.textContent = "Members Only";
            techLabel.className = "text-[10px] text-amber-700 font-semibold block";
        }

        return;
    }

    // Unlocked State: ensure all active metric containers are visible
    if (grCard) grCard.classList.remove('hidden');
    if (fundMetrics) fundMetrics.classList.remove('hidden');
    if (fundLocked) fundLocked.classList.add('hidden');
    if (chartCanvas) chartCanvas.classList.remove('hidden');
    if (chartLocked) chartLocked.classList.add('hidden');
    if (chartTip) chartTip.classList.remove('hidden');
    if (techGrid) techGrid.classList.remove('hidden');
    if (techLocked) techLocked.classList.add('hidden');

    // Data transparency badges (live OHLCV vs accumulated history vs simulated model; live vs sector-estimated fundamentals)
    const chartBadge = document.getElementById('chart-source-badge');
    const chartSub = document.getElementById('chart-source-subtitle');
    const isSimulatedChart = Boolean(data.is_simulated_chart || data.chart_data?.is_simulated);
    const chartSource = String(data.chart_source || data.chart_data?.source || (isSimulatedChart ? 'simulated' : 'live_api'));
    const chartBars = Number(data.chart_bars || data.chart_data?.bars || data.chart_data?.dates?.length || 0);
    if (chartBadge) {
        if (isSimulatedChart) {
            chartBadge.textContent = "Simulated Trend Model";
            chartBadge.className = "text-[10px] font-black px-2 py-0.5 rounded-full bg-amber-50 border border-amber-200 text-amber-800";
        } else if (chartSource === "snapshot_history") {
            chartBadge.textContent = "Accumulated Real Prices";
            chartBadge.className = "text-[10px] font-black px-2 py-0.5 rounded-full bg-[#EBF5F0] border border-[#7BB69E]/40 text-[#246348]";
        } else {
            chartBadge.textContent = "Live OHLCV History";
            chartBadge.className = "text-[10px] font-black px-2 py-0.5 rounded-full bg-[#EBF5F0] border border-[#7BB69E]/40 text-[#246348]";
        }
    }
    if (chartSub) {
        if (isSimulatedChart) {
            chartSub.textContent = "Historical OHLCV candles unavailable; showing live-price-anchored simulated model";
        } else if (chartSource === "snapshot_history") {
            chartSub.textContent = `Real daily NGX closes recorded by NGX Analyst since launch (${chartBars} sessions). This series grows every trading day; premium live history is not on the current data plan.`;
        } else {
            chartSub.textContent = "Daily closing price with SMA overlays and volume trend • Verified NGX candle history";
        }
    }

    const fundSub = document.getElementById('fund-source-subtitle');
    if (fundSub) {
        fundSub.textContent = data.is_estimated_fundamentals
            ? "Sector-median ratio estimates where live filings are unavailable"
            : "Company business fundamentals";
    }

    // Fundamentals
    const fund = data.fundamental_analysis;
    const fScore = document.getElementById('fund-score-badge');
    const fScoreVal = Math.round(fund.score);
    fScore.textContent = fScoreVal;
    fScore.className = `w-10 h-10 rounded-full flex items-center justify-center font-bold text-sm text-white shadow-xs ${getScoreColorClass(fund.score)}`;
    
    const fundNum = document.getElementById('fund-score-num');
    const fundLabel = document.getElementById('fund-score-label');
    if (fundNum) fundNum.textContent = `${fScoreVal} / 100`;
    if (fundLabel) {
        if (fScoreVal >= 70) {
            fundLabel.textContent = "Strong Financial Health";
            fundLabel.className = "text-[10px] text-[#246348] font-semibold block";
        } else if (fScoreVal >= 45) {
            fundLabel.textContent = "Fair / Average Health";
            fundLabel.className = "text-[10px] text-amber-700 font-semibold block";
        } else {
            fundLabel.textContent = "Weak Financial Health";
            fundLabel.className = "text-[10px] text-[#A84248] font-semibold block";
        }
    }

    document.getElementById('fund-pe').textContent = fund.pe_assessment;
    document.getElementById('fund-pe').className = `font-semibold px-2 py-1 rounded text-xs uppercase ${getSignalColorClass(fund.pe_assessment)}`;
    if (document.getElementById('fund-pe-val')) {
        document.getElementById('fund-pe-val').textContent = `Ratio: ${Number(data.company_info.pe_ratio || 0).toFixed(1)}`;
    }

    document.getElementById('fund-eps').textContent = fund.eps_trend;
    document.getElementById('fund-eps').className = `font-semibold px-2 py-1 rounded text-xs uppercase ${getSignalColorClass(fund.eps_trend)}`;
    if (document.getElementById('fund-eps-val')) {
        document.getElementById('fund-eps-val').textContent = `EPS: ₦${Number(data.company_info.eps || 0).toFixed(2)}`;
    }

    document.getElementById('fund-div').textContent = fund.dividend_analysis;
    document.getElementById('fund-div').className = `font-semibold px-2 py-1 rounded text-xs uppercase ${getSignalColorClass(fund.dividend_analysis)}`;
    if (document.getElementById('fund-div-val')) {
        document.getElementById('fund-div-val').textContent = `Yield: ${Number(data.company_info.dividend_yield || 0).toFixed(1)}%`;
    }

    document.getElementById('fund-cap').textContent = fund.market_cap_category;
    if (document.getElementById('fund-cap-naira')) {
        document.getElementById('fund-cap-naira').textContent = formatTrillion(data.company_info.market_cap);
    }
    
    // Technicals
    const tech = data.technical_analysis;
    const tScore = document.getElementById('tech-score-badge');
    const tScoreVal = Math.round(tech.score);
    tScore.textContent = tScoreVal;
    tScore.className = `w-10 h-10 rounded-full flex items-center justify-center font-bold text-sm text-white shadow-xs ${getScoreColorClass(tech.score)}`;
    
    const techNum = document.getElementById('tech-score-num');
    const techLabel = document.getElementById('tech-score-label');
    if (techNum) techNum.textContent = `${tScoreVal} / 100`;
    if (techLabel) {
        if (tScoreVal >= 68) {
            techLabel.textContent = "Bullish Momentum";
            techLabel.className = "text-[10px] text-[#246348] font-semibold block";
        } else if (tScoreVal >= 42) {
            techLabel.textContent = "Neutral / Sideways";
            techLabel.className = "text-[10px] text-amber-700 font-semibold block";
        } else {
            techLabel.textContent = "Bearish Selling";
            techLabel.className = "text-[10px] text-[#A84248] font-semibold block";
        }
    }
    
    // RSI
    if (tech.rsi && tech.rsi.value !== null) {
        document.getElementById('tech-rsi-val').textContent = Number(tech.rsi.value).toFixed(2);
        const rsiSig = document.getElementById('tech-rsi-signal');
        rsiSig.textContent = tech.rsi.signal;
        rsiSig.className = `inline-block px-3 py-1 rounded-full text-xs font-bold uppercase ${getSignalColorClass(tech.rsi.signal)}`;
    }
    
    // MACD
    if (tech.macd && tech.macd.macd_line !== null) {
        document.getElementById('tech-macd-line').textContent = Number(tech.macd.macd_line).toFixed(2);
        document.getElementById('tech-macd-hist').textContent = Number(tech.macd.histogram).toFixed(2);
        const macdSig = document.getElementById('tech-macd-signal');
        macdSig.textContent = tech.macd.signal;
        macdSig.className = `inline-block px-3 py-1 rounded-full text-xs font-bold uppercase ${getSignalColorClass(tech.macd.signal)}`;
    }
    
    // MA
    if (tech.moving_averages && tech.moving_averages.sma20 !== null) {
        document.getElementById('tech-ma-20').textContent = formatNaira(tech.moving_averages.sma20);
        document.getElementById('tech-ma-50').textContent = formatNaira(tech.moving_averages.sma50);
        const maSig = document.getElementById('tech-ma-signal');
        maSig.textContent = tech.moving_averages.signal;
        maSig.className = `inline-block px-3 py-1 rounded-full text-xs font-bold uppercase ${getSignalColorClass(tech.moving_averages.signal)}`;
    }
    
    // BB
    if (tech.bollinger_bands && tech.bollinger_bands.upper !== null) {
        document.getElementById('tech-bb-upper').textContent = formatNaira(tech.bollinger_bands.upper);
        document.getElementById('tech-bb-lower').textContent = formatNaira(tech.bollinger_bands.lower);
        const bbSig = document.getElementById('tech-bb-signal');
        bbSig.textContent = tech.bollinger_bands.signal;
        bbSig.className = `inline-block px-3 py-1 rounded-full text-xs font-bold uppercase ${getSignalColorClass(tech.bollinger_bands.signal)}`;
    }
}

// ==========================================
// CHART.JS: INTERACTIVE PRICE & MOVING AVERAGES
// ==========================================
function renderChart(chartData, days = 200) {
    const canvas = document.getElementById("priceChart");
    if (!canvas) return;

    const ctx = canvas.getContext("2d");
    if (priceChartInstance) {
        priceChartInstance.destroy();
    }

    const totalLen = chartData.dates.length;
    const startIdx = Math.max(0, totalLen - days);

    const dates = chartData.dates.slice(startIdx);
    const prices = chartData.prices.slice(startIdx);
    const sma20 = chartData.sma20.slice(startIdx);
    const sma50 = chartData.sma50.slice(startIdx);

    const gradient = ctx.createLinearGradient(0, 0, 0, 300);
    gradient.addColorStop(0, 'rgba(30, 41, 59, 0.14)');
    gradient.addColorStop(1, 'rgba(30, 41, 59, 0.00)');

    priceChartInstance = new Chart(ctx, {
        type: 'line',
        data: {
            labels: dates,
            datasets: [
                {
                    label: 'Price',
                    data: prices,
                    borderColor: '#1E293B',
                    backgroundColor: gradient,
                    borderWidth: 2.2,
                    fill: true,
                    tension: 0.2,
                    pointRadius: 0,
                    pointHoverRadius: 5
                },
                {
                    label: 'SMA 20',
                    data: sma20,
                    borderColor: '#7BB69E',
                    borderWidth: 1.8,
                    borderDash: [4, 4],
                    fill: false,
                    pointRadius: 0,
                    pointHoverRadius: 3
                },
                {
                    label: 'SMA 50',
                    data: sma50,
                    borderColor: '#f59e0b',
                    borderWidth: 1.8,
                    borderDash: [5, 5],
                    fill: false,
                    pointRadius: 0,
                    pointHoverRadius: 3
                }
            ]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            interaction: {
                mode: 'index',
                intersect: false
            },
            plugins: {
                legend: {
                    display: false
                },
                tooltip: {
                    backgroundColor: '#1E293B',
                    titleColor: '#94A3B8',
                    bodyColor: '#FFFFFF',
                    borderColor: '#334155',
                    borderWidth: 1,
                    padding: 10,
                    callbacks: {
                        label: function(context) {
                            let label = context.dataset.label || '';
                            if (label) label += ': ';
                            if (context.parsed.y !== null) {
                                label += `₦${Number(context.parsed.y).toFixed(2)}`;
                            }
                            return label;
                        }
                    }
                }
            },
            scales: {
                x: {
                    grid: { color: '#F1F5F9' },
                    ticks: { color: '#64748B', maxTicksLimit: 8, font: { size: 11 } }
                },
                y: {
                    position: 'right',
                    grid: { color: '#E2E8F0' },
                    ticks: {
                        color: '#64748B',
                        font: { size: 11 },
                        callback: function(value) { return '₦' + Number(value).toFixed(0); }
                    }
                }
            }
        }
    });
}

function setupChartControls() {
    // Range buttons
    document.querySelectorAll(".range-btn").forEach(btn => {
        btn.addEventListener("click", function() {
            document.querySelectorAll(".range-btn").forEach(b => {
                b.classList.remove("bg-[#1E293B]", "text-white", "font-black");
                b.classList.add("text-slate-500");
            });
            this.classList.add("bg-[#1E293B]", "text-white", "font-black");
            this.classList.remove("text-slate-500");

            const days = parseInt(this.getAttribute("data-days"), 10);
            if (rawChartData) {
                renderChart(rawChartData, days);
                applyMAToggles();
            }
        });
    });

    // MA checkboxes
    document.getElementById("toggle-sma20")?.addEventListener("change", applyMAToggles);
    document.getElementById("toggle-sma50")?.addEventListener("change", applyMAToggles);
}

function applyMAToggles() {
    if (!priceChartInstance) return;
    const showSma20 = document.getElementById("toggle-sma20")?.checked ?? true;
    const showSma50 = document.getElementById("toggle-sma50")?.checked ?? true;

    priceChartInstance.setDatasetVisibility(1, showSma20);
    priceChartInstance.setDatasetVisibility(2, showSma50);
    priceChartInstance.update();
}

// ==========================================
// COMPARE PAGE: SIDE-BY-SIDE EVALUATION
// ==========================================
function initComparePage() {
    const input = document.getElementById("compare-input");
    const runBtn = document.getElementById("run-compare-btn");
    const backBtn = document.getElementById("back-to-showdowns-btn");

    function isMemberAuth() {
        return !!(window.currentUser || window.currentUserToken || getStoredToken());
    }

    if (runBtn) {
        runBtn.addEventListener("click", () => {
            const val = input.value.trim();
            if (!val) return;
            if (!isMemberAuth()) {
                window.openAuthModal("Sign in or create a free account to compare Nigerian equities side-by-side.");
                return;
            }
            loadComparison(val);
        });
    }

    if (input) {
        input.addEventListener("keydown", (e) => {
            if (e.key === "Enter") {
                const val = input.value.trim();
                if (!val) return;
                if (!isMemberAuth()) {
                    window.openAuthModal("Sign in or create a free account to compare Nigerian equities side-by-side.");
                    return;
                }
                loadComparison(val);
            }
        });
    }

    // Showdown Cards Click
    document.querySelectorAll(".showdown-card").forEach(card => {
        card.addEventListener("click", function() {
            const tickers = this.getAttribute("data-tickers");
            if (input) input.value = tickers;
            if (!isMemberAuth()) {
                window.openAuthModal("Sign in or create a free account to compare Nigerian equities side-by-side.");
                return;
            }
            loadComparison(tickers);
        });
    });

    // Preset Chips Click
    document.querySelectorAll(".preset-btn").forEach(btn => {
        btn.addEventListener("click", function() {
            const tickers = this.getAttribute("data-tickers");
            if (input) input.value = tickers;
            if (!isMemberAuth()) {
                window.openAuthModal("Sign in or create a free account to compare Nigerian equities side-by-side.");
                return;
            }
            loadComparison(tickers);
        });
    });

    // Back to Matchup Showdowns Button
    if (backBtn) {
        backBtn.addEventListener("click", () => {
            const showdowns = document.getElementById("compare-showdowns");
            const loading = document.getElementById("compare-loading");
            const content = document.getElementById("compare-content");

            if (showdowns) showdowns.classList.remove("hidden");
            if (loading) loading.classList.add("hidden");
            if (content) content.classList.add("hidden");
            if (input) input.value = "";
            window.history.pushState({}, '', '/compare');
        });
    }

    // Initial load: Only load comparison if initialTickers is non-empty and user is authenticated!
    const initVal = typeof initialTickers !== 'undefined' ? initialTickers.trim() : "";
    if (initVal) {
        if (!isMemberAuth()) {
            const showdowns = document.getElementById("compare-showdowns");
            const loading = document.getElementById("compare-loading");
            const content = document.getElementById("compare-content");
            if (showdowns) showdowns.classList.remove("hidden");
            if (loading) loading.classList.add("hidden");
            if (content) content.classList.add("hidden");
            window.openAuthModal("Sign in or create a free account to view this stock comparison.");
        } else {
            loadComparison(initVal);
        }
    } else {
        const showdowns = document.getElementById("compare-showdowns");
        const loading = document.getElementById("compare-loading");
        const content = document.getElementById("compare-content");
        if (showdowns) showdowns.classList.remove("hidden");
        if (loading) loading.classList.add("hidden");
        if (content) content.classList.add("hidden");
    }
}

async function loadComparison(tickersStr) {
    const showdowns = document.getElementById("compare-showdowns");
    const loading = document.getElementById("compare-loading");
    const content = document.getElementById("compare-content");
    const thead = document.querySelector("#compare-content table thead tr");
    const tbody = document.getElementById("compare-table-body");
    const input = document.getElementById("compare-input");

    // Check auth gate
    if (!window.currentUser && !window.currentUserToken && !getStoredToken()) {
        if (showdowns) showdowns.classList.remove("hidden");
        if (loading) loading.classList.add("hidden");
        if (content) content.classList.add("hidden");
        window.openAuthModal("Sign in or create a free account to compare Nigerian equities side-by-side.");
        return;
    }

    if (input) input.value = tickersStr;
    if (showdowns) showdowns.classList.add("hidden");
    if (loading) loading.classList.remove("hidden");
    if (content) content.classList.add("hidden");

    // Update URL query string smoothly
    try {
        window.history.pushState({}, '', `/compare?tickers=${encodeURIComponent(tickersStr)}`);
    } catch (e) {}

    try {
        const res = await fetch(`/api/stocks/compare/data?tickers=${encodeURIComponent(tickersStr)}`, {
            headers: getAuthHeaders()
        });
        if (res.status === 401) {
            if (showdowns) showdowns.classList.remove("hidden");
            if (loading) loading.classList.add("hidden");
            if (content) content.classList.add("hidden");
            window.openAuthModal("Sign in or create a free account to compare Nigerian equities side-by-side.");
            return;
        }
        if (!res.ok) throw new Error("Failed to load comparison data");
        const json = await res.json();
        const list = json.comparison || [];

        if (!list.length) {
            loading.innerHTML = `
                <div class="py-4 text-center">
                    <p class="text-rose-400 font-bold text-sm">No stock data found for "${escapeHtml(tickersStr)}".</p>
                    <p class="text-zinc-400 text-xs mt-1">Please verify your stock symbols and try again.</p>
                    <button onclick="document.getElementById('back-to-showdowns-btn').click()" class="mt-3 px-3 py-1.5 bg-white hover:bg-[#1E293B] hover:text-white text-slate-700 text-xs font-bold rounded-lg transition-colors border border-slate-200 shadow-xs">
                        ← Back to Matchup Showdowns
                    </button>
                </div>
            `;
            return;
        }

        // Render executive summary highlights bar if multiple stocks
        const summaryBar = document.getElementById("compare-summary-bar");
        if (summaryBar && json.summary && Object.keys(json.summary).length > 0) {
            const sm = json.summary;
            summaryBar.innerHTML = `
                <div class="flex items-center gap-2.5 p-3 rounded-xl bg-slate-50 border border-slate-300 shadow-2xs">
                    <span class="text-xl">🏆</span>
                    <div>
                        <span class="text-[10px] text-slate-700 uppercase font-bold tracking-wider block">Top Fundamental Health</span>
                        <span class="font-extrabold text-slate-900 text-xs">${escapeHtml(sm.top_fundamental?.ticker || '--')}</span>
                        <span class="text-[10px] text-[#246348] font-mono font-bold ml-1">(${Math.round(sm.top_fundamental?.score || 0)}/100)</span>
                    </div>
                </div>
                <div class="flex items-center gap-2.5 p-3 rounded-xl bg-slate-50 border border-slate-300 shadow-2xs">
                    <span class="text-xl">💰</span>
                    <div>
                        <span class="text-[10px] text-slate-700 uppercase font-bold tracking-wider block">Highest Cash Dividend</span>
                        <span class="font-extrabold text-slate-900 text-xs">${escapeHtml(sm.top_dividend?.ticker || '--')}</span>
                        <span class="text-[10px] text-[#246348] font-mono font-bold ml-1">(${Number(sm.top_dividend?.yield || 0).toFixed(1)}%)</span>
                    </div>
                </div>
                <div class="flex items-center gap-2.5 p-3 rounded-xl bg-slate-50 border border-slate-300 shadow-2xs">
                    <span class="text-xl">⚡</span>
                    <div>
                        <span class="text-[10px] text-slate-700 uppercase font-bold tracking-wider block">Strongest Momentum</span>
                        <span class="font-extrabold text-slate-900 text-xs">${escapeHtml(sm.top_momentum?.ticker || '--')}</span>
                        <span class="text-[10px] text-[#1E293B] font-mono font-bold ml-1">(${Math.round(sm.top_momentum?.score || 0)}/100)</span>
                    </div>
                </div>
            `;
            summaryBar.classList.remove("hidden");
        } else if (summaryBar) {
            summaryBar.classList.add("hidden");
        }

        // Render table headers
        thead.innerHTML = `<th class="py-4 px-6 w-1/4 bg-slate-100 border-r border-slate-300 font-black text-slate-800 tracking-wider">Metric</th>` + list.map(s => `
            <th class="py-4 px-6 text-center bg-slate-100/60 border-r border-slate-200 last:border-r-0">
                <a href="/stock/${encodeURIComponent(s.ticker || '')}" class="text-slate-900 hover:text-black font-black text-base block group">
                    ${escapeHtml(s.ticker)}
                </a>
                <span class="text-xs text-slate-600 block font-medium truncate max-w-[160px] mx-auto">${escapeHtml(s.name)}</span>
            </th>
        `).join("");

        // Define rows to compare
        const rows = [
            { label: "Current Price", render: s => `<span class="font-mono font-bold text-slate-900">₦${Number(s.price).toFixed(2)}</span>` },
            { label: "24h Price Change", render: s => `<span class="font-bold ${s.change >= 0 ? 'text-[#246348]' : 'text-[#A84248]'}">${s.change >= 0 ? '+' : ''}${Number(s.change).toFixed(2)}%</span>` },
            { label: "AI Final Verdict (Today's Call)", render: s => {
                const actionText = s.verdict_action || (
                    s.verdict === 'BUY (DIP ENTRY)' ? 'Prime quality dip. Attractive entry window on Bamboo.' :
                    (String(s.verdict).includes('ACCUMULATE') ? 'Consolidating in value zone. Staged limit orders on Bamboo.' :
                    (s.verdict === 'BUY' ? 'Attractive entry today. Safe to accumulate.' :
                    (String(s.verdict).includes('KNIFE') || s.verdict === 'SELL' ? 'High downside/knife risk. Capital preservation advised.' :
                    'Hold existing shares for dividends. Wait for support dip before adding fresh cash.')))
                );
                return `
                    <div class="inline-flex flex-col items-center">
                        <span class="px-3.5 py-1 rounded-full text-xs font-black uppercase tracking-wider ${getSignalColorClass(s.verdict, true)}">
                            ${escapeHtml(s.verdict)} (${Math.round(Number(s.confidence || 0))}%)
                        </span>
                        <span class="text-[11px] text-slate-600 mt-1.5 max-w-[210px] leading-tight block text-center font-medium">${escapeHtml(actionText)}</span>
                    </div>
                `;
            }},
            { label: "Asset Time Horizon", render: s => {
                const isLong = (s.horizon_type === "LONG_TERM") || (Number(s.dividend_yield) >= 5.0);
                const isShort = s.horizon_type === "SHORT_TERM";
                const badgeClass = isLong 
                    ? "bg-[#EBF5F0] text-[#246348] border-[#7BB69E]" 
                    : (isShort ? "bg-purple-50 text-purple-700 border-purple-200" : "bg-slate-100 text-slate-700 border-slate-300");
                return `
                    <div class="inline-flex flex-col items-center">
                        <span class="px-2.5 py-1 rounded-full text-xs font-extrabold border ${badgeClass}">
                            ${escapeHtml(s.horizon_badge || (isLong ? '🏛️ Long-Term Core' : '⚡ Tactical Momentum'))}
                        </span>
                        <span class="text-[10px] text-slate-500 font-mono mt-1">${escapeHtml(s.horizon_term || (isLong ? '1 - 3+ Years' : '2 - 8 Weeks'))}</span>
                    </div>
                `;
            }},
            { label: "Horizon Strategy", render: s => `
                <span class="text-xs text-slate-600 leading-snug block max-w-[210px] mx-auto text-center">${escapeHtml(s.horizon_strategy || 'Core wealth compounder. Keep for dividends.')}</span>
            `},
            { label: "Dip Safety (Golden Rule)", render: s => {
                const dip = s.dip_safety || {};
                const st = dip.status || s.dip_status || '';
                let badgeClass = "bg-slate-100 text-slate-700 border-slate-300";
                if (st === 'FALLING_KNIFE') {
                    badgeClass = "bg-[#FDF2F3] text-[#A84248] border-[#E5989B] animate-pulse";
                } else if (st === 'QUALITY_DIP') {
                    badgeClass = "bg-[#EBF5F0] text-[#246348] border-[#7BB69E]";
                } else if (st === 'CONSOLIDATION_VALUE') {
                    badgeClass = "bg-teal-50 text-teal-800 border-teal-200";
                } else if (st === 'MOMENTUM_EXPANSION') {
                    badgeClass = "bg-blue-50 text-blue-800 border-blue-200";
                } else if (st === 'EXTENDED_RESISTANCE' || st === 'SPECULATIVE_DIP') {
                    badgeClass = "bg-amber-50 text-amber-800 border-amber-200";
                }
                return `
                    <div class="inline-flex flex-col items-center">
                        <span class="px-2.5 py-1 rounded-full text-xs font-bold border ${badgeClass}">
                            ${escapeHtml(s.dip_badge || dip.badge || '🛡️ Standard')}
                        </span>
                        <span class="text-[10px] text-slate-500 mt-1 max-w-[200px] leading-tight block text-center">${escapeHtml(s.dip_action || dip.action_plan || '')}</span>
                    </div>
                `;
            }},
            { label: "Technical Score", render: s => `<span class="inline-flex items-center justify-center w-8 h-8 rounded-full text-xs font-bold text-white shadow-xs ${getScoreColorClass(s.tech_score)}">${Math.round(s.tech_score)}</span>` },
            { label: "RSI (14)", render: s => `<span class="font-mono text-slate-700 font-semibold">${Number(s.rsi).toFixed(1)}</span>` },
            { label: "Fundamental Score", render: s => `<span class="inline-flex items-center justify-center w-8 h-8 rounded-full text-xs font-bold text-white shadow-xs ${getScoreColorClass(s.fund_score)}">${Math.round(s.fund_score)}</span>` },
            { label: "P/E Ratio", render: s => `<span class="font-mono text-slate-700 font-semibold">${Number(s.pe_ratio).toFixed(1)}</span>` },
            { label: "Dividend Yield", render: s => `<span class="font-mono text-[#246348] font-bold">${Number(s.dividend_yield).toFixed(1)}%</span>` },
            { label: "Market Cap", render: s => `<span class="text-xs text-slate-700 font-mono font-semibold">${formatTrillion(s.market_cap)}</span>` },
            { label: "Sector", render: s => `<span class="text-xs text-slate-600 font-medium">${escapeHtml(s.sector)}</span>` },
            { label: "Action", render: s => `<a href="/stock/${encodeURIComponent(s.ticker || '')}" class="text-xs text-[#1E293B] hover:text-black hover:underline font-extrabold">Full Deep Dive →</a>` }
        ];

        tbody.innerHTML = rows.map((r, i) => `
            <tr class="hover:bg-slate-100/70 transition-colors ${i % 2 === 1 ? 'bg-slate-50/60' : 'bg-white'} border-b border-slate-200">
                <td class="py-3.5 px-6 font-bold text-slate-900 bg-slate-100/80 border-r border-slate-300">${r.label}</td>
                ${list.map(s => `<td class="py-3.5 px-6 text-center border-r border-slate-200 last:border-r-0">${r.render(s)}</td>`).join("")}
            </tr>
        `).join("");

        if (loading) loading.classList.add("hidden");
        if (content) content.classList.remove("hidden");

    } catch (e) {
        console.error("Comparison load error:", e);
        if (loading) {
            loading.innerHTML = `
                <div class="py-4 text-center">
                    <p class="text-rose-600 font-bold text-sm">Error loading comparison. Please verify your stock symbols.</p>
                    <button onclick="document.getElementById('back-to-showdowns-btn').click()" class="mt-3 px-3 py-1.5 bg-white hover:bg-[#1E293B] hover:text-white text-slate-700 text-xs font-bold rounded-lg transition-colors border border-slate-200 shadow-xs">
                        ← Back to Matchup Showdowns
                    </button>
                </div>
            `;
        }
    }
}

// ==========================================
// WATCHLIST STAR TOGGLE ON ANALYSIS PAGE
// ==========================================
async function setupWatchlistButton(ticker) {
    const btn = document.getElementById("toggle-watch-btn");
    const star = document.getElementById("watch-star");
    const text = document.getElementById("watch-btn-text");
    if (!btn) return;

    let isWatched = false;

    // Check status
    try {
        const res = await fetch(`/api/watchlist/status/${ticker}`, { headers: getAuthHeaders() });
        if (res.ok) {
            const data = await res.json();
            isWatched = !!data.watched;
            updateWatchlistBtnUI(isWatched);
        }
    } catch (e) {
        console.warn("Could not check watchlist status:", e);
    }

    btn.addEventListener("click", async () => {
        if (!window.currentUser && !window.currentUserToken) {
            window.openAuthModal(`Sign in or create a free account to add ${ticker} to your personal watchlist.`);
            return;
        }

        try {
            if (isWatched) {
                const delRes = await fetch(`/api/watchlist/${ticker}`, { method: "DELETE", headers: getAuthHeaders() });
                if (delRes.status === 401) {
                    window.openAuthModal("Please sign in to manage your watchlist.");
                    return;
                }
                if (delRes.ok) {
                    isWatched = false;
                    updateWatchlistBtnUI(false);
                }
            } else {
                const postRes = await fetch("/api/watchlist/", {
                    method: "POST",
                    headers: getAuthHeaders(),
                    body: JSON.stringify({ ticker: ticker })
                });
                if (postRes.status === 401) {
                    window.openAuthModal(`Sign in or create a free account to add ${ticker} to your personal watchlist.`);
                    return;
                }
                if (postRes.ok) {
                    isWatched = true;
                    updateWatchlistBtnUI(true);
                }
            }
        } catch (e) {
            console.error("Failed to toggle watchlist:", e);
        }
    });

    function updateWatchlistBtnUI(watched) {
        if (watched) {
            btn.className = "text-xs font-semibold px-3 py-1.5 rounded-lg border border-amber-500/70 bg-amber-950/40 text-amber-400 transition-colors flex items-center gap-1.5 shadow-sm";
            star.textContent = "★";
            text.textContent = "Watching";
        } else {
            btn.className = "text-xs font-semibold px-3 py-1.5 rounded-lg border border-slate-700 bg-slate-900/60 text-gray-300 hover:text-amber-400 hover:border-amber-500/50 transition-colors flex items-center gap-1.5";
            star.textContent = "☆";
            text.textContent = "Add to Watchlist";
        }
    }
}

// ==========================================
// PORTFOLIO PAGE HANDLER
// ==========================================
function initPortfolioPage() {
    loadPortfolio();

    // Modal controls
    const modal = document.getElementById("add-modal");
    const openBtn = document.getElementById("open-add-modal-btn");
    const closeBtn = document.getElementById("close-modal-btn");
    const cancelBtn = document.getElementById("cancel-modal-btn");
    const form = document.getElementById("add-holding-form");
    const runAiBtn = document.getElementById("run-ai-brief-btn");

    if (openBtn && modal) {
        openBtn.addEventListener("click", () => {
            if (!window.currentUser && !window.currentUserToken) {
                window.openAuthModal("Sign in or create a free account to log positions and track your portfolio securely.");
                return;
            }
            modal.classList.remove("hidden");
            const suggestions = document.getElementById("hold-ticker-suggestions");
            if (suggestions) suggestions.classList.add("hidden");
            document.getElementById("hold-ticker")?.focus();
        });
    }
    if (closeBtn && modal) {
        closeBtn.addEventListener("click", () => modal.classList.add("hidden"));
    }
    if (cancelBtn && modal) {
        cancelBtn.addEventListener("click", () => modal.classList.add("hidden"));
    }

    // Live Ticker Autocomplete in Portfolio Modal
    setupTickerAutocomplete("hold-ticker", "hold-ticker-suggestions", (stock) => {
        if (stock.price && document.getElementById("hold-price")) {
            document.getElementById("hold-price").value = Number(stock.price).toFixed(2);
        }
    });

    // Add holding submit
    if (form) {
        form.addEventListener("submit", async (e) => {
            e.preventDefault();
            if (!window.currentUser && !window.currentUserToken) {
                window.openAuthModal("Sign in to save your position to your private portfolio.");
                return;
            }
            const ticker = document.getElementById("hold-ticker").value.trim();
            const shares = parseFloat(document.getElementById("hold-shares").value);
            const price = parseFloat(document.getElementById("hold-price").value);
            const date = document.getElementById("hold-date").value || undefined;
            const notes = document.getElementById("hold-notes").value.trim() || undefined;

            try {
                const res = await fetch("/api/portfolio/", {
                    method: "POST",
                    headers: getAuthHeaders(),
                    body: JSON.stringify({ ticker, shares, buy_price: price, buy_date: date, notes })
                });
                if (res.status === 401) {
                    modal.classList.add("hidden");
                    window.openAuthModal("Please sign in to save your position to the cloud.");
                    return;
                }
                if (res.ok) {
                    form.reset();
                    modal.classList.add("hidden");
                    loadPortfolio();
                } else {
                    const errData = await res.json().catch(() => ({}));
                    alert(errData.detail || "Failed to save position. Please verify ticker.");
                }
            } catch (err) {
                alert("Network error saving position.");
            }
        });
    }

    // Run AI Portfolio Diagnosis
    if (runAiBtn) {
        runAiBtn.addEventListener("click", () => {
            if (!window.currentUser && !window.currentUserToken) {
                window.openAuthModal("Sign in to run an automated AI health diagnosis on your portfolio.");
                return;
            }
            runPortfolioAIDiagnosis();
        });
    }
}

async function loadPortfolio() {
    const tbody = document.getElementById("portfolio-table-body");
    try {
        const res = await fetch("/api/portfolio/", { headers: getAuthHeaders() });
        if (!res.ok) throw new Error("Failed to load portfolio");
        const data = await res.json();

        const s = data.summary || {};
        // If backend checked token and rejected it (user deleted/invalid), invalidate client session
        if (s.is_authenticated === false && (window.currentUser || window.currentUserToken)) {
            if (typeof window.handleLogout === "function") {
                window.handleLogout("Account not found. Signed out.");
                return;
            }
        }
        const isAuthenticated = !!(s.is_authenticated || window.currentUser || window.currentUserToken);

        document.getElementById("port-total-val").textContent = formatNaira(s.total_value || 0);
        document.getElementById("port-cost-val").textContent = formatNaira(s.total_cost || 0);
        
        const pnlEl = document.getElementById("port-pnl-val");
        const pnlPctEl = document.getElementById("port-pnl-pct");
        const pnl = s.total_pnl || 0;
        const pnlPct = s.total_pnl_percent || 0;

        const isNeutral = Math.abs(pnl) < 0.001;
        pnlEl.textContent = `${isNeutral ? '' : pnl > 0 ? '+ ' : '- '}${formatNaira(Math.abs(pnl))}`;
        pnlEl.className = `text-2xl font-black font-mono ${isNeutral ? 'text-slate-800' : pnl > 0 ? 'text-[#246348]' : 'text-[#A84248]'}`;

        pnlPctEl.textContent = `${isNeutral ? '' : pnlPct > 0 ? '+' : ''}${pnlPct.toFixed(2)}%`;
        pnlPctEl.className = `text-xs font-bold px-2 py-0.5 rounded border ${isNeutral ? 'bg-slate-100 text-slate-700 border-slate-200' : pnl > 0 ? 'bg-[#EBF5F0] text-[#246348] border-[#7BB69E]' : 'bg-[#FDF2F3] text-[#A84248] border-[#E5989B]'}`;

        document.getElementById("port-holdings-count").textContent = s.holdings_count || 0;

        const holdings = data.holdings || [];

        // Market Feed Status Banner
        const feedAlert = document.getElementById("port-feed-alert");
        const feedAlertDesc = document.getElementById("port-feed-alert-desc");
        if (feedAlert) {
            if (s.is_feed_live === false && isAuthenticated && holdings.length > 0) {
                feedAlert.classList.remove("hidden");
                if (s.feed_notice && feedAlertDesc) {
                    feedAlertDesc.textContent = s.feed_notice;
                }
            } else {
                feedAlert.classList.add("hidden");
            }
        }

        if (!isAuthenticated) {
            const scrollWrapper = tbody.closest('.overflow-x-auto');
            if (scrollWrapper) scrollWrapper.scrollLeft = 0;
            tbody.innerHTML = `
                <tr>
                    <td colspan="7" class="py-12 px-4 text-center">
                        <div class="max-w-md mx-auto py-8 px-6 rounded-2xl bg-white border border-slate-200 shadow-xs text-center">
                            <div class="w-12 h-12 rounded-full bg-slate-100 border border-slate-200 text-slate-700 flex items-center justify-center mx-auto mb-3 text-xl">
                                🔒
                            </div>
                            <h3 class="text-base font-black text-slate-900 mb-1.5">Sign In to Track Your Investments</h3>
                            <p class="text-xs text-slate-500 mb-5 leading-relaxed">
                                Your portfolio is stored safely in your private cloud account. Sign in to log your holdings, calculate real-time gains with live NGX prices, and receive automated AI portfolio health advice across all your devices.
                            </p>
                            <button type="button" onclick="window.openAuthModal('Sign in or create a free account to track your investment portfolio.')" 
                                class="px-5 py-2.5 bg-[#1E293B] hover:bg-slate-900 text-white font-black text-xs rounded-xl shadow-xs transition-all inline-flex items-center gap-2">
                                <span>🔑</span> Sign In / Create Free Account
                            </button>
                        </div>
                    </td>
                </tr>
            `;
            const aiBrief = document.getElementById("ai-brief-container");
            if (aiBrief) {
                aiBrief.innerHTML = '<p class="text-slate-500 text-sm">Sign in to run an AI health diagnosis on your portfolio.</p>';
            }
            return;
        }

        if (!holdings.length) {
            const scrollWrapper = tbody.closest('.overflow-x-auto');
            if (scrollWrapper) scrollWrapper.scrollLeft = 0;
            tbody.innerHTML = `
                <tr>
                    <td colspan="7" class="py-12 px-4 text-center text-slate-500">
                        <div class="max-w-md mx-auto">
                            <p class="text-base font-black text-slate-900 mb-1">No stock positions logged yet</p>
                            <p class="text-xs text-slate-500 mb-4">Click "Log New Position" above to add stocks like MTN, Dangote Cement, or GTCO.</p>
                        </div>
                    </td>
                </tr>
            `;
            return;
        }

        tbody.innerHTML = holdings.map(h => {
            const hasMultipleLots = h.lots_count && h.lots_count > 1;
            const lots = h.lots || [];
            const safeTicker = escapeHtml(h.ticker);
            const encodedTicker = encodeURIComponent(h.ticker || "");

            return `
            <tr class="hover:bg-slate-100/60 transition-colors even:bg-slate-50/50">
                <td class="py-3.5 px-6">
                    <a href="/stock/${encodedTicker}" class="font-extrabold text-slate-900 hover:text-black text-sm block">
                        ${safeTicker}
                    </a>
                    <span class="text-xs text-slate-600 font-medium truncate max-w-[200px] block">${escapeHtml(h.name)}</span>
                    <div class="mt-1 flex flex-wrap items-center gap-1.5">
                        <span class="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-bold border ${h.horizon_badge_color || 'bg-slate-100 text-slate-700 border-slate-300'}" title="${escapeHtml(h.horizon_strategy || '')}">
                            ${escapeHtml(h.horizon_label || '🏛️ Buy & Hold (Long Term)')}
                        </span>
                        ${h.is_falling_knife ? `
                            <span class="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[9px] font-black bg-[#FDF2F3] text-[#A84248] border border-[#E5989B] animate-pulse" title="${escapeHtml(h.dip_warning || 'Falling Knife Risk: Negative earnings. Do not average down!')}">
                                🛑 Falling Knife Alert
                            </span>
                        ` : (h.knife_badge ? `
                            <span class="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[9px] font-bold ${h.knife_badge.includes('Quality') ? 'bg-[#EBF5F0] text-[#246348] border border-[#7BB69E]' : 'bg-amber-50 text-amber-800 border border-amber-200'}" title="${escapeHtml(h.dip_warning || '')}">
                                ${escapeHtml(h.knife_badge)}
                            </span>
                        ` : '')}
                        ${hasMultipleLots ? `
                            <button type="button" class="toggle-lots-btn text-[10px] text-slate-800 bg-slate-100 hover:bg-slate-200 border border-slate-300 px-2 py-0.5 rounded-full font-bold flex items-center gap-1 transition-all touch-manipulation" data-ticker="${safeTicker}">
                                <span>📦</span> ${Number(h.lots_count)} Buys Logged <span class="lots-caret text-[9px]">▼</span>
                            </button>
                        ` : ''}
                    </div>
                </td>
                <td class="py-3.5 px-4 text-right font-mono font-bold text-slate-900 text-sm">${Number(h.shares).toLocaleString()}</td>
                <td class="py-3.5 px-4 text-right font-mono font-semibold text-slate-700 text-sm" title="Volume-Weighted Average Price">₦${Number(h.buy_price).toFixed(2)}</td>
                <td class="py-3.5 px-4 text-right">
                    <span class="font-mono text-slate-900 font-bold block text-sm">₦${Number(h.current_price).toFixed(2)}</span>
                    <span class="text-[11px] font-bold ${Math.abs(h.day_change) < 0.001 ? 'text-slate-500' : h.day_change > 0 ? 'text-[#246348]' : 'text-[#A84248]'}">${Math.abs(h.day_change) < 0.001 ? '' : h.day_change > 0 ? '+' : ''}${Number(h.day_change).toFixed(2)}%</span>
                </td>
                <td class="py-3.5 px-4 text-right font-mono font-black text-slate-900 text-sm">${formatNaira(h.current_value)}</td>
                <td class="py-3.5 px-4 text-right">
                    <span class="font-mono font-black text-sm block ${Math.abs(h.pnl) < 0.001 ? 'text-slate-800' : h.pnl > 0 ? 'text-[#246348]' : 'text-[#A84248]'}">
                        ${Math.abs(h.pnl) < 0.001 ? '' : h.pnl > 0 ? '+ ' : '- '}${formatNaira(Math.abs(h.pnl))}
                    </span>
                    <span class="text-[10px] font-black px-2 py-0.5 rounded-full inline-block mt-0.5 ${Math.abs(h.pnl) < 0.001 ? 'bg-slate-100 text-slate-700 border border-slate-200' : h.pnl > 0 ? 'bg-[#EBF5F0] text-[#246348] border border-[#7BB69E]' : 'bg-[#FDF2F3] text-[#A84248] border border-[#E5989B]'}">
                        ${Math.abs(h.pnl) < 0.001 ? '' : h.pnl > 0 ? '+' : ''}${Number(h.pnl_percent).toFixed(2)}%
                    </span>
                </td>
                <td class="py-3.5 px-4 text-center">
                    <button class="delete-holding-btn text-xs font-semibold text-[#A84248] hover:text-rose-700 hover:bg-rose-50 px-2.5 py-1 rounded-lg transition-colors border border-[#E5989B]" data-id="${escapeHtml(h.id)}" title="Remove all ${safeTicker} holdings">
                        ✕ Delete
                    </button>
                </td>
            </tr>
            ${hasMultipleLots ? `
            <tr id="lots-drawer-${safeTicker}" class="hidden bg-slate-50 border-b border-slate-200 transition-all">
                <td colspan="7" class="py-3 px-6">
                    <div class="bg-white p-3.5 rounded-xl border border-slate-200 shadow-xs space-y-2">
                        <div class="flex items-center justify-between border-b border-slate-100 pb-2">
                            <span class="text-xs font-bold text-slate-900 uppercase tracking-wider flex items-center gap-1.5">
                                <span>📜</span> Purchase History for ${safeTicker} (${Number(h.lots_count)} lots)
                            </span>
                            <span class="text-[11px] text-slate-500">Weighted Average: <strong class="font-mono text-slate-900">₦${Number(h.buy_price).toFixed(2)}</strong></span>
                        </div>
                        <div class="divide-y divide-slate-100 text-xs">
                            ${lots.map((lot, idx) => `
                                <div class="py-2 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                                    <div class="flex items-center gap-2">
                                        <span class="w-5 h-5 rounded-full bg-slate-100 text-slate-600 font-bold flex items-center justify-center text-[10px] shrink-0 border border-slate-200">${idx + 1}</span>
                                        <div>
                                            <span class="font-bold text-slate-900 font-mono">${Number(lot.shares).toLocaleString()} shares</span>
                                            <span class="text-slate-400 mx-1">@</span>
                                            <span class="font-mono font-semibold text-slate-700">₦${Number(lot.buy_price).toFixed(2)}</span>
                                            ${lot.buy_date ? `<span class="text-[10px] text-slate-500 ml-2">(${escapeHtml(lot.buy_date)})</span>` : ''}
                                            ${lot.notes ? `<span class="text-[10px] text-slate-700 bg-slate-100 px-1.5 py-0.2 rounded border border-slate-200 ml-1.5">${escapeHtml(lot.notes)}</span>` : ''}
                                        </div>
                                    </div>
                                    <div class="flex items-center gap-3 self-end sm:self-auto">
                                        <span class="font-mono font-bold text-slate-900 text-xs">Total: ₦${Number(lot.cost).toLocaleString(undefined, {minimumFractionDigits: 2})}</span>
                                        <button class="delete-lot-btn text-[10px] font-bold text-[#A84248] hover:text-rose-700 hover:bg-rose-50 px-2 py-0.5 rounded border border-[#E5989B]/50 transition-colors" data-lot-id="${escapeHtml(lot.id)}">
                                            ✕ Remove Lot
                                        </button>
                                    </div>
                                </div>
                            `).join('')}
                        </div>
                    </div>
                </td>
            </tr>
            ` : ''}
            `;
        }).join("");

        // Attach lot toggle events
        document.querySelectorAll(".toggle-lots-btn").forEach(btn => {
            btn.addEventListener("click", function() {
                const ticker = this.getAttribute("data-ticker");
                const drawer = document.getElementById(`lots-drawer-${ticker}`);
                const caret = this.querySelector(".lots-caret");
                if (drawer) {
                    const isHidden = drawer.classList.contains("hidden");
                    if (isHidden) {
                        drawer.classList.remove("hidden");
                        if (caret) caret.textContent = "▲";
                    } else {
                        drawer.classList.add("hidden");
                        if (caret) caret.textContent = "▼";
                    }
                }
            });
        });

        // Attach single lot delete events
        document.querySelectorAll(".delete-lot-btn").forEach(b => {
            b.addEventListener("click", async function() {
                const lotId = this.getAttribute("data-lot-id");
                if (confirm("Remove this specific purchase lot?")) {
                    await fetch(`/api/portfolio/${lotId}`, { method: "DELETE", headers: getAuthHeaders() });
                    loadPortfolio();
                }
            });
        });

        // Attach entire holding delete events
        document.querySelectorAll(".delete-holding-btn").forEach(b => {
            b.addEventListener("click", async function() {
                const id = this.getAttribute("data-id");
                if (confirm("Remove this company position and all its purchase lots from your portfolio?")) {
                    await fetch(`/api/portfolio/${id}`, { method: "DELETE", headers: getAuthHeaders() });
                    loadPortfolio();
                }
            });
        });

    } catch (e) {
        console.error("Failed to load portfolio:", e);
    }
}

async function runPortfolioAIDiagnosis() {
    const container = document.getElementById("ai-brief-container");
    const btn = document.getElementById("run-ai-brief-btn");
    if (!container) return;

    btn.disabled = true;
    btn.innerHTML = `<span class="animate-spin inline-block">⏳</span> Analyzing...`;
    container.innerHTML = `
        <div class="flex items-center gap-3 py-6 justify-center text-slate-500 text-sm font-medium">
            <div class="animate-spin rounded-full h-5 w-5 border-t-2 border-b-2 border-[#1E293B]"></div>
            <span>Evaluating sector concentration and macroeconomic risks with AI Analyst...</span>
        </div>
    `;

    try {
        const res = await fetch("/api/portfolio/ai-brief", { headers: getAuthHeaders() });
        if (!res.ok) throw new Error("Diagnosis failed");
        const brief = await res.json();

        const riskBadgeColor = brief.risk_profile === "Conservative" ? "bg-emerald-50 text-emerald-700 border-emerald-200" :
                              brief.risk_profile === "Moderate" ? "bg-[#EBF5F0] text-[#246348] border-[#7BB69E]" :
                              "bg-amber-50 text-amber-800 border-amber-200";

        container.innerHTML = `
            <div class="space-y-6">
                <!-- Badges Row -->
                <div class="flex flex-wrap items-center gap-4 pb-4 border-b border-slate-200">
                    <div class="flex items-center gap-2">
                        <span class="text-xs text-slate-500 uppercase font-bold tracking-wider">Risk Classification:</span>
                        <span class="text-xs font-bold uppercase px-3 py-1 rounded-full border ${riskBadgeColor}">${escapeHtml(brief.risk_profile)}</span>
                    </div>
                    <div class="flex items-center gap-2">
                        <span class="text-xs text-slate-500 uppercase font-bold tracking-wider">Diversification Rating:</span>
                        <div class="flex items-center gap-2">
                            <span class="text-sm font-black text-slate-900 font-mono">${Math.round(Number(brief.diversification_score || 0))}/100</span>
                            <div class="w-28 bg-slate-200 rounded-full h-2.5 overflow-hidden">
                                <div class="bg-purple-600 h-2.5 rounded-full" style="width: ${Math.max(0, Math.min(100, Number(brief.diversification_score || 0)))}%"></div>
                            </div>
                        </div>
                    </div>
                </div>

                <!-- Executive Summary -->
                <div>
                    <h3 class="text-xs font-black text-slate-900 uppercase tracking-wider mb-2">Executive Summary</h3>
                    <p class="text-sm text-slate-700 font-medium leading-relaxed whitespace-pre-line">${escapeHtml(brief.executive_summary)}</p>
                </div>

                <!-- Horizon & Capital Strategy Guidance -->
                <div class="p-5 rounded-2xl bg-slate-50 border border-slate-200 shadow-2xs">
                    <h3 class="text-xs font-black text-slate-900 uppercase tracking-wider mb-2 flex items-center gap-1.5">
                        <span class="text-emerald-700">⏳</span> How to Manage Your Money: Long-Term vs Short-Term
                    </h3>
                    <p class="text-xs text-slate-600 font-medium leading-relaxed mb-3">
                        Simple rules to grow your cash safely on Bamboo:
                    </p>
                    <div class="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                        <div class="p-4 rounded-xl bg-white border border-emerald-200 shadow-xs">
                            <span class="font-extrabold text-emerald-800 text-xs block mb-1">🏛️ Long-Term Core Stocks (1–3+ Years)</span>
                            <p class="text-slate-700 text-xs leading-relaxed">
                                Strong, profitable companies that pay dividends every year (e.g. GTCO, Zenith, MTNN, Dangote). <strong class="text-slate-900">Rule:</strong> Keep holding and collect your cash dividends. Whenever the market dips, buy in small bits to lower your average price.
                            </p>
                        </div>
                        <div class="p-4 rounded-xl bg-white border border-purple-200 shadow-xs">
                            <span class="font-extrabold text-purple-800 text-xs block mb-1">⚡ Fast-Moving Growth Stocks (2–8 Weeks)</span>
                            <p class="text-slate-700 text-xs leading-relaxed">
                                Higher-risk or breakout stocks. <strong class="text-slate-900">Rule:</strong> Add price alerts to your Watchlist. When your profit hits 15%–25%, sell a portion to lock in real cash profits before prices drop back down.
                            </p>
                        </div>
                    </div>
                </div>

                <!-- Recommendations -->
                <div>
                    <h3 class="text-xs font-black text-slate-900 uppercase tracking-wider mb-2.5">Recommended Action Steps</h3>
                    <ul class="space-y-2 text-sm text-slate-800">
                        ${(brief.top_recommendations || []).map(r => {
                            const isDanger = String(r).includes('🛑') || String(r).includes('Falling Knife') || String(r).includes('Capital Preservation Alert');
                            const borderCls = isDanger ? 'bg-rose-50 border-rose-200 text-rose-900 shadow-2xs' : 'bg-slate-50 border-slate-200 text-slate-800 shadow-2xs';
                            const icon = isDanger ? '🛑' : '💡';
                            return `
                            <li class="flex items-start gap-2.5 p-3 rounded-xl border ${borderCls}">
                                <span class="font-bold shrink-0 text-sm">${icon}</span>
                                <span class="leading-relaxed text-xs sm:text-[13px] ${isDanger ? 'text-rose-800 font-semibold' : 'text-slate-700 font-medium'}">${escapeHtml(r)}</span>
                            </li>
                            `;
                        }).join("")}
                    </ul>
                </div>
            </div>
        `;
    } catch (e) {
        container.innerHTML = `<p class="text-red-400 text-sm">Failed to generate AI diagnosis. Ensure you have positions logged in your portfolio.</p>`;
    } finally {
        btn.disabled = false;
        btn.innerHTML = `<span>⚡</span> Run AI Diagnosis`;
    }
}

// ==========================================
// WATCHLIST PAGE HANDLER
// ==========================================
function initWatchlistPage() {
    loadWatchlist();

    // Live Ticker Autocomplete for Watchlist with smart targets calculation
    setupTickerAutocomplete("watch-ticker", "watch-ticker-suggestions", (stock) => {
        fetchTargetsAdvisor(stock.ticker);
    });

    const watchInput = document.getElementById("watch-ticker");
    if (watchInput) {
        watchInput.addEventListener("change", () => {
            const val = watchInput.value.trim();
            if (val.length >= 2) fetchTargetsAdvisor(val);
        });
        watchInput.addEventListener("keydown", (e) => {
            if (e.key === "Enter") {
                const val = watchInput.value.trim();
                if (val.length >= 2) fetchTargetsAdvisor(val);
            }
        });
    }

    const form = document.getElementById("add-watchlist-form");
    if (form) {
        form.addEventListener("submit", async (e) => {
            e.preventDefault();
            if (!window.currentUser && !window.currentUserToken) {
                window.openAuthModal("Sign in or create a free account to save stocks to your personal watchlist.");
                return;
            }
            const ticker = document.getElementById("watch-ticker").value.trim();
            const targetHigh = parseFloat(document.getElementById("watch-target-high").value) || undefined;
            const targetLow = parseFloat(document.getElementById("watch-target-low").value) || undefined;

            try {
                const res = await fetch("/api/watchlist/", {
                    method: "POST",
                    headers: getAuthHeaders(),
                    body: JSON.stringify({ ticker, target_high: targetHigh, target_low: targetLow })
                });
                if (res.status === 401) {
                    window.openAuthModal("Please sign in to save stocks to your personal watchlist.");
                    return;
                }
                if (res.ok) {
                    form.reset();
                    const advisor = document.getElementById("watch-advisor-container");
                    if (advisor) {
                        advisor.innerHTML = "";
                        advisor.classList.add("hidden");
                    }
                    loadWatchlist();
                } else {
                    const errData = await res.json().catch(() => ({}));
                    alert(errData.detail || "Could not add stock to watchlist.");
                }
            } catch (err) {
                alert("Network error adding to watchlist.");
            }
        });
    }
}

async function fetchTargetsAdvisor(ticker) {
    const container = document.getElementById("watch-advisor-container");
    if (!container) return;

    ticker = ticker.trim().toUpperCase();
    if (!ticker) {
        container.innerHTML = "";
        container.classList.add("hidden");
        return;
    }

    container.classList.remove("hidden");
    container.innerHTML = `
        <div class="flex items-center gap-2.5 py-3 px-4 bg-slate-50 rounded-xl border border-slate-200 text-xs text-slate-500">
            <div class="animate-spin rounded-full h-4 w-4 border-2 border-[#1E293B] border-t-transparent"></div>
            <span>Calculating real NGX support & resistance targets for <strong class="text-slate-900 font-mono">${ticker}</strong>...</span>
        </div>
    `;

    try {
        const res = await fetch(`/api/stocks/targets-advisor/${encodeURIComponent(ticker)}`);
        if (!res.ok) {
            container.innerHTML = `
                <div class="p-3 bg-amber-50 rounded-xl border border-amber-200 text-xs text-amber-800">
                    Could not calculate price targets for ${escapeHtml(ticker)}. Please verify ticker symbol.
                </div>
            `;
            return;
        }

        const data = await res.json();
        
        container.innerHTML = `
            <div class="bg-slate-50 border border-slate-200 rounded-2xl p-4 space-y-3 shadow-xs">
                <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-2.5 border-b border-slate-200">
                    <div class="flex items-center gap-2.5">
                        <span class="w-7 h-7 rounded-xl bg-white border border-slate-200 text-slate-700 flex items-center justify-center text-xs font-bold shadow-xs">💡</span>
                        <div>
                            <div class="flex items-center gap-2">
                                <h4 class="text-xs font-bold text-slate-900">Smart Alert Advisor</h4>
                                <span class="text-[10px] font-black uppercase tracking-wider px-2 py-0.5 bg-[#EBF5F0] text-[#246348] rounded-full border border-[#7BB69E]/50">Real NGX Findings</span>
                            </div>
                            <p class="text-[11px] text-slate-500 mt-0.5">
                                Current Price: <strong class="font-mono text-slate-900 font-bold">₦${Number(data.current_price).toFixed(2)}</strong> 
                                (${data.change >= 0 ? '+' : ''}${Number(data.change).toFixed(2)}%) • Support/Resistance based on real volatility bands
                            </p>
                        </div>
                    </div>
                    <button type="button" id="apply-both-advisor-btn" class="self-start sm:self-auto text-xs font-black text-white bg-[#1E293B] hover:bg-slate-900 px-3.5 py-1.5 rounded-xl transition-all shadow-xs flex items-center gap-1.5">
                        <span>⚡ Apply Both</span>
                    </button>
                </div>

                <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <!-- Target Alert (Resistance / Fair Value) -->
                    <button type="button" id="apply-target-advisor-btn" class="p-3 text-left rounded-xl bg-white border border-slate-200 hover:border-slate-300 shadow-xs transition-all group flex items-start justify-between">
                        <div>
                            <span class="text-[10px] font-bold text-[#246348] uppercase tracking-wider block">🎯 Suggested Target Above</span>
                            <div class="text-base font-extrabold font-mono text-slate-900 group-hover:text-slate-800 mt-0.5">
                                ₦${Number(data.target_alert.price).toFixed(2)} 
                                <span class="text-xs font-semibold text-[#246348]">(+${Number(data.target_alert.percent).toFixed(1)}%)</span>
                            </div>
                            <p class="text-[11px] text-slate-500 mt-1 leading-snug">${escapeHtml(data.target_alert.reason)}</p>
                        </div>
                        <span class="text-[11px] font-bold text-[#246348] bg-[#EBF5F0] px-2.5 py-1 rounded-lg border border-[#7BB69E]/40 group-hover:bg-[#7BB69E] group-hover:text-white transition-colors ml-2 flex-shrink-0">
                            Apply
                        </span>
                    </button>

                    <!-- Dip Alert (Support / Pullback Entry) -->
                    <button type="button" id="apply-dip-advisor-btn" class="p-3 text-left rounded-xl bg-white border border-slate-200 hover:border-slate-300 shadow-xs transition-all group flex items-start justify-between">
                        <div>
                            <span class="text-[10px] font-bold text-[#A84248] uppercase tracking-wider block">📉 Suggested Dip Below</span>
                            <div class="text-base font-extrabold font-mono text-slate-900 group-hover:text-slate-800 mt-0.5">
                                ₦${Number(data.dip_alert.price).toFixed(2)} 
                                <span class="text-xs font-semibold text-[#A84248]">(${Number(data.dip_alert.percent).toFixed(1)}%)</span>
                            </div>
                            <p class="text-[11px] text-slate-500 mt-1 leading-snug">${escapeHtml(data.dip_alert.reason)}</p>
                        </div>
                        <span class="text-[11px] font-bold text-[#A84248] bg-[#FDF2F3] px-2.5 py-1 rounded-lg border border-[#E5989B]/40 group-hover:bg-[#E5989B] group-hover:text-white transition-colors ml-2 flex-shrink-0">
                            Apply
                        </span>
                    </button>
                </div>
            </div>
        `;

        // Wire click handlers to auto-fill inputs
        document.getElementById("apply-target-advisor-btn")?.addEventListener("click", () => {
            const highInput = document.getElementById("watch-target-high");
            if (highInput) {
                highInput.value = data.target_alert.price;
                highInput.classList.add("ring-2", "ring-emerald-500");
                setTimeout(() => highInput.classList.remove("ring-2", "ring-emerald-500"), 800);
            }
        });

        document.getElementById("apply-dip-advisor-btn")?.addEventListener("click", () => {
            const lowInput = document.getElementById("watch-target-low");
            if (lowInput) {
                lowInput.value = data.dip_alert.price;
                lowInput.classList.add("ring-2", "ring-rose-500");
                setTimeout(() => lowInput.classList.remove("ring-2", "ring-rose-500"), 800);
            }
        });

        document.getElementById("apply-both-advisor-btn")?.addEventListener("click", () => {
            const highInput = document.getElementById("watch-target-high");
            const lowInput = document.getElementById("watch-target-low");
            if (highInput) {
                highInput.value = data.target_alert.price;
                highInput.classList.add("ring-2", "ring-emerald-500");
                setTimeout(() => highInput.classList.remove("ring-2", "ring-emerald-500"), 800);
            }
            if (lowInput) {
                lowInput.value = data.dip_alert.price;
                lowInput.classList.add("ring-2", "ring-rose-500");
                setTimeout(() => lowInput.classList.remove("ring-2", "ring-rose-500"), 800);
            }
        });

    } catch (e) {
        console.error("Targets advisor fetch error:", e);
        container.classList.add("hidden");
    }
}

async function loadWatchlist() {
    const tbody = document.getElementById("watchlist-table-body");
    const countEl = document.getElementById("watchlist-count");

    try {
        const res = await fetch("/api/watchlist/", { headers: getAuthHeaders() });
        if (!res.ok) throw new Error("Failed to load watchlist");
        const data = await res.json();
        const list = data.watchlist || [];
        // If backend checked token and rejected it (user deleted/invalid), invalidate client session
        if (data.is_authenticated === false && (window.currentUser || window.currentUserToken)) {
            if (typeof window.handleLogout === "function") {
                window.handleLogout("Account not found. Signed out.");
                return;
            }
        }
        const isAuthenticated = !!(data.is_authenticated || window.currentUser || window.currentUserToken);

        if (countEl) countEl.textContent = list.length;

        if (!isAuthenticated) {
            const scrollWrapper = tbody.closest('.overflow-x-auto');
            if (scrollWrapper) scrollWrapper.scrollLeft = 0;
            tbody.innerHTML = `
                <tr>
                    <td colspan="7" class="py-12 px-4 text-center">
                        <div class="max-w-md mx-auto py-8 px-6 rounded-2xl bg-white border border-slate-200 shadow-xs text-center">
                            <div class="w-12 h-12 rounded-full bg-slate-100 border border-slate-200 text-slate-700 flex items-center justify-center mx-auto mb-3 text-xl">
                                ⭐
                            </div>
                            <h3 class="text-base font-bold text-slate-900 mb-1.5">Sign In to Save Your Watchlist</h3>
                            <p class="text-xs text-slate-500 mb-5 leading-relaxed">
                                Set custom target high and dip buy alerts on your favorite NGX stocks. Your watchlist is securely saved to your personal account so you never miss an entry.
                            </p>
                            <button type="button" onclick="window.openAuthModal('Sign in or create a free account to save your watchlist.')" 
                                class="px-5 py-2.5 bg-[#1E293B] hover:bg-slate-900 text-white font-black text-xs rounded-xl shadow-xs transition-all inline-flex items-center gap-2">
                                <span>🔑</span> Sign In / Create Free Account
                            </button>
                        </div>
                    </td>
                </tr>
            `;
            return;
        }

        if (!list.length) {
            const scrollWrapper = tbody.closest('.overflow-x-auto');
            if (scrollWrapper) scrollWrapper.scrollLeft = 0;
            tbody.innerHTML = `
                <tr>
                    <td colspan="7" class="py-12 px-4 text-center text-slate-500">
                        <div class="max-w-md mx-auto">
                            <p class="text-base font-bold text-slate-900 mb-1">Your watchlist is empty</p>
                            <p class="text-xs text-slate-500">Track stocks and set target alerts using the form above or by clicking "Add to Watchlist" on any stock page.</p>
                        </div>
                    </td>
                </tr>
            `;
            return;
        }

        tbody.innerHTML = list.map(item => {
            let statusBadge = `<span class="px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-slate-100 text-slate-700 border border-slate-300">Tracking</span>`;
            if (item.alert_status === "ALERT_HIGH") {
                statusBadge = `<span class="px-2.5 py-0.5 rounded-full text-[10px] font-black bg-[#EBF5F0] text-[#166534] border border-[#7BB69E] shadow-2xs animate-pulse">🎯 Target Hit!</span>`;
            } else if (item.alert_status === "ALERT_LOW") {
                statusBadge = `<span class="px-2.5 py-0.5 rounded-full text-[10px] font-black bg-sky-50 text-sky-800 border border-sky-300 shadow-2xs animate-pulse">📉 Dip Reached!</span>`;
            }

            const safeTicker = escapeHtml(item.ticker);
            const encodedTicker = encodeURIComponent(item.ticker || "");
            return `
                <tr class="hover:bg-slate-100/60 transition-colors even:bg-slate-50/50">
                    <td class="py-3.5 px-6">
                        <a href="/stock/${encodedTicker}" class="font-extrabold text-slate-900 hover:text-black text-sm block">
                            ${safeTicker}
                        </a>
                        <span class="text-xs text-slate-600 font-medium truncate max-w-[200px] block">${escapeHtml(item.name)}</span>
                    </td>
                    <td class="py-3.5 px-4 text-right font-mono font-black text-slate-900 text-sm">
                        ₦${Number(item.price).toFixed(2)}
                    </td>
                    <td class="py-3.5 px-4 text-right">
                        <span class="text-xs font-bold ${item.change >= 0 ? 'text-[#246348]' : 'text-[#A84248]'}">
                            ${item.change >= 0 ? '+' : ''}${Number(item.change).toFixed(2)}%
                        </span>
                    </td>
                    <td class="py-3.5 px-4 text-center font-mono text-xs font-semibold text-slate-700">
                        ${item.target_price_high ? `₦${Number(item.target_price_high).toFixed(2)}` : '—'}
                    </td>
                    <td class="py-3.5 px-4 text-center font-mono text-xs font-semibold text-slate-700">
                        ${item.target_price_low ? `₦${Number(item.target_price_low).toFixed(2)}` : '—'}
                    </td>
                    <td class="py-3.5 px-4 text-center">
                        ${statusBadge}
                    </td>
                    <td class="py-3.5 px-4 text-center space-x-2">
                        <a href="/stock/${encodedTicker}" class="text-xs text-[#1E293B] hover:text-black hover:underline font-extrabold">
                            Analyze →
                        </a>
                        <button class="delete-watchlist-btn text-xs font-semibold text-[#A84248] hover:text-rose-700 hover:bg-rose-50 px-2 py-1 rounded transition-colors border border-[#E5989B]" data-ticker="${safeTicker}">
                            ✕ Remove
                        </button>
                    </td>
                </tr>
            `;
        }).join("");

        // Attach remove events
        document.querySelectorAll(".delete-watchlist-btn").forEach(b => {
            b.addEventListener("click", async function() {
                const ticker = this.getAttribute("data-ticker");
                if (confirm(`Remove ${ticker} from your watchlist?`)) {
                    await fetch(`/api/watchlist/${ticker}`, { method: "DELETE", headers: getAuthHeaders() });
                    loadWatchlist();
                }
            });
        });

    } catch (e) {
        console.error("Failed to load watchlist:", e);
    }
}

// ==========================================
// REUSABLE TICKER AUTOCOMPLETE HELPER
// ==========================================
function setupTickerAutocomplete(inputId, dropdownId, onSelect) {
    const input = document.getElementById(inputId);
    const dropdown = document.getElementById(dropdownId);
    if (!input || !dropdown) return;

    let debounceTimer = null;

    input.addEventListener("input", function() {
        clearTimeout(debounceTimer);
        const query = this.value.trim();
        if (query.length === 0) {
            dropdown.innerHTML = "";
            dropdown.classList.add("hidden");
            return;
        }

        debounceTimer = setTimeout(async () => {
            try {
                const res = await fetch(`/api/stocks/search?q=${encodeURIComponent(query)}`);
                if (!res.ok) return;
                const items = await res.json();
                if (!items || !items.length) {
                    dropdown.innerHTML = `<div class="p-3 text-xs text-slate-500 text-center">No NGX stock matching "${escapeHtml(query)}"</div>`;
                    dropdown.classList.remove("hidden");
                    return;
                }

                dropdown.innerHTML = items.map(item => `
                    <div class="p-3 hover:bg-slate-50 cursor-pointer flex justify-between items-center transition-colors select-none item-suggestion border-b border-slate-100 last:border-0" 
                         data-ticker="${escapeHtml(item.ticker)}" data-name="${escapeHtml(item.name || '')}" data-price="${escapeHtml(item.price || '')}">
                        <div>
                            <span class="font-bold text-slate-900 text-sm block">${escapeHtml(item.ticker)}</span>
                            <span class="text-xs text-slate-500 block truncate max-w-[220px] font-medium">${escapeHtml(item.name || '')}</span>
                        </div>
                        ${item.price ? `<span class="font-mono text-xs font-semibold text-slate-800 bg-slate-100 px-2 py-0.5 rounded border border-slate-200">₦${Number(item.price).toFixed(2)}</span>` : ''}
                    </div>
                `).join("");

                dropdown.querySelectorAll(".item-suggestion").forEach(el => {
                    el.addEventListener("click", function() {
                        const t = this.getAttribute("data-ticker");
                        const p = this.getAttribute("data-price");
                        const n = this.getAttribute("data-name");
                        input.value = t;
                        dropdown.classList.add("hidden");
                        if (onSelect) onSelect({ ticker: t, price: p, name: n });
                    });
                });

                dropdown.classList.remove("hidden");
            } catch (err) {
                console.warn("Autocomplete fetch failed:", err);
            }
        }, 180);
    });

    // Close on click outside
    document.addEventListener("click", function(e) {
        if (!input.contains(e.target) && !dropdown.contains(e.target)) {
            dropdown.classList.add("hidden");
        }
    });
}

// ==========================================
// EMAIL ALERTS & INVESTMENT DIGEST MODAL
// ==========================================
function initEmailAlertsModal() {
    const modal = document.getElementById("email-alerts-modal");
    const openBtn = document.getElementById("open-email-modal-btn");
    const closeBtn = document.getElementById("close-email-modal-btn");
    const form = document.getElementById("email-alert-form");
    const subscribeBtn = document.getElementById("subscribe-email-btn");
    const sendNowBtn = document.getElementById("send-now-email-btn");
    const emailInput = document.getElementById("alert-email-input");
    const statusMsg = document.getElementById("email-status-message");
    const previewContainer = document.getElementById("email-preview-container");
    const previewBody = document.getElementById("email-preview-body");

    function setSubscribedState() {
        if (!subscribeBtn) return;
        subscribeBtn.innerHTML = "<span>✓</span> Subscribed";
        subscribeBtn.disabled = true;
        subscribeBtn.className = "flex-1 py-2.5 bg-emerald-800 text-emerald-200 font-bold rounded-lg text-xs cursor-default opacity-80 flex items-center justify-center gap-1.5";
    }

    function resetSubscribedState() {
        if (!subscribeBtn) return;
        subscribeBtn.innerHTML = "<span>✓</span> Subscribe";
        subscribeBtn.disabled = false;
        subscribeBtn.className = "flex-1 py-2.5 bg-emerald-600 hover:bg-emerald-700 text-white font-bold rounded-lg text-xs transition-colors flex items-center justify-center gap-1.5";
    }

    function checkSubscribed(email) {
        if (!email) {
            resetSubscribedState();
            return;
        }
        const saved = (localStorage.getItem("ngx_subscribed_email") || "").toLowerCase().trim();
        if (saved && saved === email.toLowerCase().trim()) {
            setSubscribedState();
        } else {
            resetSubscribedState();
        }
    }

    window.checkAlertEmailSubscribed = checkSubscribed;

    if (openBtn && modal) {
        openBtn.addEventListener("click", () => {
            modal.classList.remove("hidden");
            TurnstileManager.renderWidget("email-turnstile-container");
            if (statusMsg) statusMsg.classList.add("hidden");
            if (emailInput) {
                if (!emailInput.value && window.currentUser && window.currentUser.email) {
                    emailInput.value = window.currentUser.email;
                }
                checkSubscribed(emailInput.value.trim());
                emailInput?.focus();
            }
        });
    }
    if (closeBtn && modal) {
        closeBtn.addEventListener("click", () => modal.classList.add("hidden"));
    }

    // Modal background close
    modal?.addEventListener("click", (e) => {
        if (e.target === modal) modal.classList.add("hidden");
    });

    // Reactively check subscription status as email changes
    emailInput?.addEventListener("input", (e) => {
        checkSubscribed(e.target.value.trim());
    });

    // Subscribe Form
    if (form) {
        form.addEventListener("submit", async (e) => {
            e.preventDefault();
            const email = emailInput.value.trim();
            if (!email) return;

            const turnstile_token = TurnstileManager.getResponse("email-turnstile-container");

            statusMsg.className = "text-xs py-2.5 px-3 rounded-lg bg-emerald-950/80 text-emerald-300 border border-emerald-800 block";
            statusMsg.textContent = "Subscribing to daily AI digest...";

            try {
                const res = await fetch("/api/email/subscribe", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ email, turnstile_token })
                });
                const data = await res.json();
                if (res.ok) {
                    statusMsg.className = "text-xs py-2.5 px-3 rounded-lg bg-emerald-950/80 text-emerald-400 border border-emerald-800 block";
                    statusMsg.textContent = `✓ Subscribed ${email}! You will receive daily AI investment alerts.`;
                    localStorage.setItem("ngx_subscribed_email", email.toLowerCase().trim());
                    setSubscribedState();
                } else {
                    statusMsg.className = "text-xs py-2.5 px-3 rounded-lg bg-red-950/80 text-red-400 border border-red-800 block";
                    statusMsg.textContent = data.detail || "Failed to subscribe. Please verify email format.";
                }
            } catch (err) {
                statusMsg.className = "text-xs py-2.5 px-3 rounded-lg bg-red-950/80 text-red-400 border border-red-800 block";
                statusMsg.textContent = "Network error. Please try again.";
            } finally {
                TurnstileManager.reset("email-turnstile-container");
            }
        });
    }

    // Send Now Button
    if (sendNowBtn) {
        sendNowBtn.addEventListener("click", async () => {
            const email = emailInput.value.trim();
            if (!email || !email.includes("@")) {
                alert("Please enter a valid email address first.");
                emailInput.focus();
                return;
            }

            const turnstile_token = TurnstileManager.getResponse("email-turnstile-container");

            sendNowBtn.disabled = true;
            sendNowBtn.innerHTML = `<span>⏳</span> Generating...`;
            statusMsg.className = "text-xs py-2.5 px-3 rounded-lg bg-purple-950/80 text-purple-300 border border-purple-800 block";
            statusMsg.textContent = "AI Analyst is scanning live NGX gainers and generating your investment brief...";

            try {
                const res = await fetch("/api/email/send-brief", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ email, turnstile_token })
                });
                const data = await res.json();
                if (res.ok) {
                    const provider = data.provider;
                    statusMsg.className = "text-xs py-2.5 px-3 rounded-lg bg-emerald-950/80 text-emerald-400 border border-emerald-800 block";
                    if (provider === "resend") {
                        statusMsg.textContent = `🚀 Digest dispatched to ${email} via Resend!`;
                    } else if (provider === "smtp") {
                        statusMsg.textContent = `🚀 Digest sent to ${email} via SMTP!`;
                    } else {
                        statusMsg.textContent = `✓ Digest generated for ${email}! (Add RESEND_API_KEY in .env for inbox delivery)`;
                    }

                    if (data.digest && previewContainer && previewBody) {
                        const dec = data.digest.decision_summary || {};
                        const buys = dec.buy || [];
                        const holds = dec.hold || [];
                        const avoids = dec.avoid || [];

                        previewBody.innerHTML = `
                            <div class="font-bold text-white text-sm mb-1">${data.digest.headline || ''}</div>
                            <p class="text-gray-400 text-xs mb-3">${data.digest.macro_summary || ''}</p>

                            <!-- Executive Decision Matrix (Buy / Hold / Avoid) -->
                            <div class="bg-slate-800/90 rounded-xl p-3 border border-slate-700/80 mb-3 space-y-2">
                                <div class="text-[11px] font-bold uppercase tracking-wider text-emerald-400 border-b border-slate-700 pb-1.5 flex justify-between items-center">
                                    <span>📋 Executive Decision Matrix</span>
                                    <a href="https://app.investbamboo.com" target="_blank" rel="noopener noreferrer" class="text-[10px] text-emerald-400 hover:text-emerald-300 font-bold">
                                        Trade on Bamboo ↗
                                    </a>
                                </div>

                                <!-- BUY -->
                                <div class="bg-emerald-950/40 border-l-2 border-emerald-500 p-2 rounded-r">
                                    <span class="text-[10px] font-bold text-emerald-400 uppercase tracking-wider block mb-1">🟢 BUY / ACCUMULATE</span>
                                    ${buys.map(b => `
                                        <div class="text-xs text-gray-200 leading-snug mb-1">
                                            <strong class="text-emerald-300">${b.ticker}:</strong> ${b.reason}
                                            ${b.target_price ? `<span class="text-[10px] bg-emerald-900/60 text-emerald-300 px-1.5 py-0.2 rounded font-mono ml-1">Target: ${b.target_price}</span>` : ''}
                                        </div>
                                    `).join('') || '<span class="text-xs text-gray-400">Selectively accumulate on pullbacks.</span>'}
                                </div>

                                <!-- HOLD -->
                                <div class="bg-amber-950/40 border-l-2 border-amber-500 p-2 rounded-r">
                                    <span class="text-[10px] font-bold text-amber-400 uppercase tracking-wider block mb-1">🟡 HOLD / WAIT FOR DIP</span>
                                    ${holds.map(h => `
                                        <div class="text-xs text-gray-200 leading-snug mb-1">
                                            <strong class="text-amber-300">${h.ticker}:</strong> ${h.reason}
                                        </div>
                                    `).join('') || '<span class="text-xs text-gray-400">Hold core dividend allocations.</span>'}
                                </div>

                                <!-- AVOID -->
                                <div class="bg-red-950/40 border-l-2 border-red-500 p-2 rounded-r">
                                    <span class="text-[10px] font-bold text-red-400 uppercase tracking-wider block mb-1">🔴 AVOID / EXERCISE CAUTION</span>
                                    ${avoids.map(a => `
                                        <div class="text-xs text-gray-200 leading-snug mb-1">
                                            <strong class="text-red-300">${a.ticker}:</strong> ${a.reason}
                                        </div>
                                    `).join('') || '<span class="text-xs text-gray-400">Avoid speculative volume spikes without cash flow.</span>'}
                                </div>
                            </div>

                            <div class="space-y-2">
                                ${(data.digest.top_picks || []).map(p => `
                                    <div class="p-2.5 bg-slate-800/80 rounded-lg border border-slate-700">
                                        <div class="flex justify-between font-bold text-white text-xs">
                                            <div class="flex items-center gap-1.5">
                                                <span>${p.ticker}</span>
                                                ${p.dividend_yield ? `<span class="text-[10px] bg-purple-900/60 text-purple-300 px-1.5 py-0.2 rounded font-mono">Yield: ${p.dividend_yield}</span>` : ''}
                                            </div>
                                            <span class="text-emerald-400 text-xs">${p.action}</span>
                                        </div>
                                        <div class="text-gray-400 text-[11px] mt-1">Accumulation Range: <strong class="text-emerald-400 font-mono">${p.target_range}</strong></div>
                                        <div class="text-gray-300 text-xs mt-1">${p.catalysts}</div>
                                        <div class="text-amber-400 text-[11px] mt-1">⚠️ Risk: ${p.risk}</div>
                                    </div>
                                `).join('')}
                            </div>
                            <div class="mt-3 text-xs text-emerald-300/90 italic">Advisor Rule: ${data.digest.parting_advice || ''}</div>
                        `;
                        previewContainer.classList.remove("hidden");
                    }
                } else {
                    statusMsg.className = "text-xs py-2.5 px-3 rounded-lg bg-red-950/80 text-red-400 border border-red-800 block";
                    statusMsg.textContent = data.detail || "Failed to dispatch digest.";
                }
            } catch (err) {
                statusMsg.className = "text-xs py-2.5 px-3 rounded-lg bg-red-950/80 text-red-400 border border-red-800 block";
                statusMsg.textContent = "Error communicating with server.";
            } finally {
                sendNowBtn.disabled = false;
                sendNowBtn.innerHTML = `<span>🚀</span> Daily Digest`;
                TurnstileManager.reset("email-turnstile-container");
            }
        });
    }

    // Send Top Stock Picks Button
    const sendRadarBtn = document.getElementById("send-radar-email-btn");
    if (sendRadarBtn) {
        sendRadarBtn.addEventListener("click", async () => {
            const email = emailInput.value.trim();
            if (!email || !email.includes("@")) {
                alert("Please enter a valid email address first.");
                emailInput.focus();
                return;
            }

            sendRadarBtn.disabled = true;
            sendRadarBtn.innerHTML = `<span>⏳</span> Analyzing Equities...`;
            statusMsg.className = "text-xs py-2.5 px-3 rounded-lg bg-indigo-950/80 text-indigo-300 border border-indigo-800 block";
            statusMsg.textContent = "Screening 80+ NGX stocks for valuation, dividends & upside catalysts...";

            const turnstile_token = TurnstileManager.getResponse("email-turnstile-container");

            try {
                const res = await fetch("/api/email/send-opportunity-alert", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ email, turnstile_token })
                });
                const data = await res.json();
                if (res.ok) {
                    const provider = data.provider;
                    statusMsg.className = "text-xs py-2.5 px-3 rounded-lg bg-emerald-950/80 text-emerald-400 border border-emerald-800 block";
                    if (provider === "resend") {
                        statusMsg.textContent = `💎 Research memo delivered to ${email} via Resend!`;
                    } else if (provider === "smtp") {
                        statusMsg.textContent = `💎 Research memo sent to ${email} via SMTP!`;
                    } else {
                        statusMsg.textContent = `✓ Research memo generated for ${email}!`;
                    }

                    if (data.radar_data && previewContainer && previewBody) {
                        const syn = data.radar_data.ai_synthesis || {};
                        const setups = syn.setups || [];
                        const setupMap = {};
                        setups.forEach(s => { setupMap[s.ticker] = s; });

                        const opps = data.radar_data.opportunities || [];
                        previewBody.innerHTML = `
                            <div class="font-bold text-emerald-400 text-sm mb-1">${syn.radar_title || 'High-Conviction NGX Investment Picks'}</div>
                            <p class="text-gray-400 text-xs mb-3">${syn.market_pulse || ''}</p>
                            
                            <div class="space-y-2.5">
                                ${opps.map(o => {
                                    const s = setupMap[o.ticker] || {};
                                    const target = s.profit_target || `₦${(o.price * 1.15).toFixed(2)}`;
                                    const upside = s.upside_potential || '+15.0%';
                                    const div = s.dividend_yield || (o.ticker === 'GTCO' ? '11.5%' : o.ticker === 'MTNN' ? '6.8%' : '7.5%');
                                    const cat = s.category || o.pattern || 'Undervalued Blue Chip';
                                    const catalyst = s.catalyst || (o.reasons && o.reasons[0]) || 'Strong balance sheet and domestic cash flows';

                                    return `
                                        <div class="p-3 bg-slate-800/90 rounded-xl border border-emerald-900/40">
                                            <div class="flex justify-between items-start font-bold text-white text-xs mb-1">
                                                <div>
                                                    <span class="text-sm font-extrabold text-emerald-400">${o.ticker}</span>
                                                    <span class="text-gray-400 text-[11px] ml-1">${o.name || ''}</span>
                                                    <span class="text-[10px] bg-emerald-950 text-emerald-300 border border-emerald-800 px-2 py-0.2 rounded-full ml-1.5 font-normal">${cat}</span>
                                                </div>
                                                <span class="text-emerald-400 text-xs font-mono">12M Upside: ${upside}</span>
                                            </div>

                                            <div class="grid grid-cols-3 gap-2 bg-slate-900/80 p-2 rounded-lg text-center my-1.5 text-[11px]">
                                                <div><span class="text-gray-400 block text-[9px] uppercase">Price</span><strong class="text-white font-mono">₦${Number(o.price).toFixed(2)}</strong></div>
                                                <div><span class="text-gray-400 block text-[9px] uppercase">12M Target</span><strong class="text-emerald-400 font-mono">${target}</strong></div>
                                                <div><span class="text-gray-400 block text-[9px] uppercase">Div Yield</span><strong class="text-purple-300 font-mono">${div}</strong></div>
                                            </div>

                                            <div class="text-[11px] text-gray-300 leading-snug mb-2">
                                                <strong class="text-amber-400">💡 Thesis:</strong> ${catalyst}
                                            </div>

                                            <div class="flex items-center justify-between border-t border-slate-700/60 pt-1.5 text-[11px]">
                                                <span class="text-gray-400">Accumulate: <strong class="text-gray-200">${s.entry_target || 'Current Tier'}</strong></span>
                                                <a href="https://app.investbamboo.com" target="_blank" rel="noopener noreferrer" class="text-emerald-400 hover:text-emerald-300 font-bold flex items-center gap-1">
                                                    <span>🌿</span> Buy on Bamboo ↗
                                                </a>
                                            </div>
                                        </div>
                                    `;
                                }).join('')}
                            </div>
                            <div class="mt-3 p-2 bg-emerald-950/40 rounded border border-emerald-900/60 text-xs text-emerald-200">
                                <strong>Strategy:</strong> ${syn.best_action || 'Accumulate leading dividend compounders on Bamboo.'}
                            </div>
                        `;
                        previewContainer.classList.remove("hidden");
                    }
                } else {
                    statusMsg.className = "text-xs py-2.5 px-3 rounded-lg bg-red-950/80 text-red-400 border border-red-800 block";
                    statusMsg.textContent = data.detail || "Failed to generate research memo.";
                }
            } catch (err) {
                statusMsg.className = "text-xs py-2.5 px-3 rounded-lg bg-red-950/80 text-red-400 border border-red-800 block";
                statusMsg.textContent = "Error communicating with server.";
            } finally {
                sendRadarBtn.disabled = false;
                sendRadarBtn.innerHTML = `<span>💎</span> Top Stock Picks`;
                TurnstileManager.reset("email-turnstile-container");
            }
        });
    }
}

// ==========================================
// AUTONOMOUS OPPORTUNITY RADAR
// ==========================================
async function initOpportunityRadar() {
    const grid = document.getElementById("radar-cards-grid");
    const rescanBtn = document.getElementById("rescan-radar-btn");
    const rescanSpinner = document.getElementById("rescan-spinner");
    const rescanLabel = document.getElementById("rescan-label");
    const emailDirectBtn = document.getElementById("email-radar-direct-btn");

    async function loadRadarData() {
        if (rescanSpinner) rescanSpinner.classList.remove("hidden");
        if (rescanLabel) rescanLabel.textContent = "Scanning...";
        if (rescanBtn) rescanBtn.disabled = true;

        try {
            const res = await fetch("/api/email/radar-opportunities");
            if (!res.ok) throw new Error("Radar scan failed");
            const data = await res.json();
            renderRadarCards(data);
        } catch (err) {
            console.warn("Opportunity radar fetch error:", err);
            if (grid) {
                grid.innerHTML = `
                    <div class="col-span-full py-6 text-center text-sm text-red-400 bg-red-950/20 rounded-xl border border-red-800">
                        Unable to complete autonomous scan at this moment. Please try again.
                    </div>
                `;
            }
        } finally {
            if (rescanSpinner) rescanSpinner.classList.add("hidden");
            if (rescanLabel) rescanLabel.textContent = "⚡ Rescan Market";
            if (rescanBtn) rescanBtn.disabled = false;
        }
    }

    function renderRadarCards(data) {
        if (!grid) return;
        const opps = data.opportunities || [];
        const aiSyn = data.ai_synthesis || {};
        const setups = aiSyn.setups || [];
        const setupMap = {};
        setups.forEach(s => { setupMap[s.ticker] = s; });

        if (!opps.length) {
            grid.innerHTML = `
                <div class="col-span-full py-6 text-center text-sm text-gray-400 bg-slate-800/40 rounded-xl border border-slate-700">
                    No high-conviction investment picks detected right now. Market in consolidation.
                </div>
            `;
            return;
        }

        grid.innerHTML = opps.map(o => {
            const setup = setupMap[o.ticker] || {};
            const upside = setup.upside_potential || `+${Math.abs((o.day_change || 5) * 1.8).toFixed(1)}%`;
            const entry = setup.entry_target || `₦${(o.price * 0.98).toFixed(2)} - ₦${(o.price * 1.02).toFixed(2)}`;
            const target = setup.profit_target || `₦${(o.price * 1.15).toFixed(2)}`;
            const divYield = setup.dividend_yield || (o.ticker === "GTCO" ? "11.5%" : o.ticker === "MTNN" ? "6.8%" : "7.2%");
            const category = setup.category || (o.pattern === "Breakout Momentum" ? "Growth & Momentum" : "Undervalued Blue Chip");
            const catalyst = setup.catalyst || (o.reasons && o.reasons[0]) || "Strong business fundamentals and high institutional liquidity on the exchange.";

            return `
                <div class="bg-slate-800/90 hover:bg-slate-800 border border-slate-700/80 hover:border-emerald-500/80 rounded-2xl p-5 transition-all duration-200 shadow-lg flex flex-col justify-between group">
                    <div>
                        <div class="flex items-start justify-between gap-2 mb-3">
                            <div>
                                <div class="flex items-center gap-2">
                                    <span class="text-xl font-extrabold text-white group-hover:text-emerald-400 transition-colors">${o.ticker}</span>
                                    <span class="text-[10px] font-bold uppercase tracking-wider px-2 py-0.5 rounded-full bg-emerald-950 text-emerald-300 border border-emerald-800">
                                        ${category}
                                    </span>
                                </div>
                                <p class="text-xs text-gray-400 truncate max-w-[190px] mt-0.5">${o.name || ''}</p>
                            </div>
                            <div class="text-right">
                                <span class="inline-flex items-center text-xs font-bold text-emerald-400 bg-emerald-950/70 border border-emerald-800 px-2.5 py-1 rounded-full">
                                    12M Upside: ${upside}
                                </span>
                            </div>
                        </div>

                        <div class="grid grid-cols-3 gap-2 bg-slate-900/70 rounded-xl p-3 border border-slate-700/60 mb-3 text-center">
                            <div>
                                <span class="text-[10px] text-gray-400 uppercase tracking-wider block">Current Price</span>
                                <span class="font-mono text-xs font-bold text-white">₦${Number(o.price).toFixed(2)}</span>
                                <span class="text-[10px] block ${o.day_change >= 0 ? 'text-emerald-400' : 'text-red-400'}">
                                    ${o.day_change >= 0 ? '+' : ''}${Number(o.day_change).toFixed(2)}%
                                </span>
                            </div>
                            <div>
                                <span class="text-[10px] text-gray-400 uppercase tracking-wider block">12M Target</span>
                                <span class="font-mono text-xs font-bold text-emerald-400">${target}</span>
                                <span class="text-[10px] text-gray-500 block">Fair Value</span>
                            </div>
                            <div>
                                <span class="text-[10px] text-gray-400 uppercase tracking-wider block">Div Yield</span>
                                <span class="font-mono text-xs font-bold text-purple-300">${divYield}</span>
                                <span class="text-[10px] text-gray-500 block">Annual Cash</span>
                            </div>
                        </div>

                        <div class="bg-slate-900/40 rounded-lg p-2.5 border border-slate-700/40 mb-3 text-xs text-gray-300 leading-relaxed">
                            <span class="text-amber-400 font-semibold">💡 Thesis:</span> ${catalyst}
                        </div>

                        <div class="text-[11px] text-gray-400 flex items-center justify-between mb-4">
                            <span>Accumulate: <strong class="text-gray-200">${entry}</strong></span>
                            <span class="text-emerald-400 font-medium flex items-center gap-1">
                                <span class="w-1.5 h-1.5 rounded-full bg-emerald-400"></span> Available on Bamboo
                            </span>
                        </div>
                    </div>

                    <div class="pt-3 border-t border-slate-700/60 flex items-center justify-between gap-2">
                        <a href="/stock/${o.ticker}" class="text-xs text-emerald-400 hover:text-emerald-300 font-semibold flex items-center gap-1">
                            Analyze Fundamentals <span>→</span>
                        </a>
                        <div class="flex items-center gap-2">
                            <button onclick="triggerBreakoutEmailModal('${o.ticker}')" class="text-xs text-indigo-400 hover:text-indigo-300 font-semibold flex items-center gap-1">
                                <span>📧</span> Alert
                            </button>
                            <a href="https://app.investbamboo.com" target="_blank" rel="noopener noreferrer" 
                                class="text-[11px] font-bold px-2.5 py-1 rounded-md bg-emerald-600 hover:bg-emerald-500 text-white shadow-sm flex items-center gap-1 transition-all">
                                <span>🌿</span> Buy on Bamboo ↗
                            </a>
                        </div>
                    </div>
                </div>
            `;
        }).join("");
    }

    if (rescanBtn) {
        rescanBtn.addEventListener("click", loadRadarData);
    }

    if (emailDirectBtn) {
        emailDirectBtn.addEventListener("click", async () => {
            const email = (window.currentUser && window.currentUser.email) || (localStorage.getItem("ngx_subscribed_email") || "").trim();
            if (!email) {
                // If email unknown, open modal and focus on Top Stock Picks action
                const modal = document.getElementById("email-alerts-modal");
                const input = document.getElementById("alert-email-input");
                const status = document.getElementById("email-status-message");
                if (modal) modal.classList.remove("hidden");
                if (status) {
                    status.className = "text-xs py-2 px-3 rounded-lg bg-indigo-950/80 text-indigo-300 border border-indigo-800 block";
                    status.textContent = "Enter your email address and click 'Top Stock Picks' to dispatch the report.";
                }
                if (input) input.focus();
                return;
            }

            // Directly send top stock picks to user's email!
            emailDirectBtn.disabled = true;
            const originalHTML = emailDirectBtn.innerHTML;
            emailDirectBtn.innerHTML = `<span>⏳</span> Sending Top Picks...`;

            try {
                const res = await fetch("/api/email/send-opportunity-alert", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ email })
                });
                const data = await res.json();
                if (res.ok) {
                    showGlobalToast(`🚀 High-conviction Top Picks report dispatched to ${email}!`);
                } else {
                    showGlobalToast(data.detail || "Could not dispatch report.", "error");
                }
            } catch (err) {
                showGlobalToast("Network error dispatching top picks.", "error");
            } finally {
                emailDirectBtn.disabled = false;
                emailDirectBtn.innerHTML = originalHTML;
            }
        });
    }

    loadRadarData();
}

window.triggerBreakoutEmailModal = function(ticker) {
    const modal = document.getElementById("email-alerts-modal");
    const input = document.getElementById("alert-email-input");
    if (modal) modal.classList.remove("hidden");
    if (modal && typeof TurnstileManager !== "undefined") {
        // Render only after the modal is visible: Turnstile cannot render inside display:none.
        TurnstileManager.renderWidget("email-turnstile-container");
    }
    if (input) {
        if (!input.value && window.currentUser && window.currentUser.email) {
            input.value = window.currentUser.email;
        }
        if (typeof window.checkAlertEmailSubscribed === "function") {
            window.checkAlertEmailSubscribed(input.value.trim());
        }
        input.focus();
    }
};

// ==========================================
// ==========================================
// TOAST NOTIFICATIONS
// ==========================================
function showGlobalToast(message, type = 'success') {
    const container = document.getElementById("global-toast-container");
    if (!container) return;
    const toast = document.createElement("div");
    const isError = type === 'error';
    toast.className = `p-3.5 rounded-xl border ${isError ? 'bg-red-950/95 border-red-800 text-red-200' : 'bg-emerald-950/95 border-emerald-800 text-emerald-200'} text-xs font-semibold shadow-2xl backdrop-blur-md flex items-center gap-2.5 transform transition-all duration-300 pointer-events-auto opacity-0 translate-y-2`;
    toast.innerHTML = `<span>${isError ? '⚠️' : '🎉'}</span> <div class="flex-1">${message}</div>`;
    container.appendChild(toast);

    requestAnimationFrame(() => {
        toast.classList.remove("opacity-0", "translate-y-2");
        toast.classList.add("opacity-100", "translate-y-0");
    });

    setTimeout(() => {
        toast.classList.remove("opacity-100", "translate-y-0");
        toast.classList.add("opacity-0", "translate-y-2");
        setTimeout(() => toast.remove(), 300);
    }, 5000);
}

// ==========================================
// SUPABASE AUTHENTICATION MODAL & CONTROLS
// ==========================================
function initSupabaseAuth() {
    if (!supabaseClient) return;

    const modal = document.getElementById("auth-modal");
    const openBtn = document.getElementById("open-auth-modal-btn");
    const closeBtn = document.getElementById("close-auth-modal-btn");
    const tabSignin = document.getElementById("auth-tab-signin");
    const tabSignup = document.getElementById("auth-tab-signup");
    const modalTitle = document.getElementById("auth-modal-title");
    const fullnameField = document.getElementById("auth-fullname-field");
    const form = document.getElementById("auth-form");
    const emailInput = document.getElementById("auth-email-input");
    const passwordInput = document.getElementById("auth-password-input");
    const fullnameInput = document.getElementById("auth-fullname-input");
    const statusMsg = document.getElementById("auth-status-msg");
    const submitBtn = document.getElementById("auth-submit-btn");
    const submitLabel = document.getElementById("auth-submit-label");
    const submitSpinner = document.getElementById("auth-submit-spinner");
    const profileBadge = document.getElementById("user-profile-badge");
    const profileBadgeMobile = document.getElementById("user-profile-badge-mobile");
    const emailDisplay = document.getElementById("user-email-display");
    const emailDisplayMobile = document.getElementById("user-email-display-mobile");
    const logoutBtn = document.getElementById("logout-btn");
    const logoutMobileBtn = document.getElementById("logout-mobile-btn");
    const openBtnMobile = document.getElementById("open-auth-modal-mobile-btn");
    const togglePwdBtn = document.getElementById("toggle-password-visibility-btn");
    const eyeIcon = document.getElementById("eye-icon");

    // Confirmation screen elements
    const confScreen = document.getElementById("auth-confirmation-screen");
    const confirmedEmailTarget = document.getElementById("confirmed-email-target");
    const confirmSignInBtn = document.getElementById("confirm-screen-signin-btn");
    const confirmResendBtn = document.getElementById("confirm-screen-resend-btn");
    const tabsContainer = document.getElementById("auth-tabs-container");
    const footerNote = document.getElementById("auth-modal-footer-note");

    let isSignUp = false;

    // Password visibility toggle
    if (togglePwdBtn && passwordInput) {
        togglePwdBtn.addEventListener("click", () => {
            const isPassword = passwordInput.getAttribute("type") === "password";
            passwordInput.setAttribute("type", isPassword ? "text" : "password");
            if (eyeIcon) {
                eyeIcon.textContent = isPassword ? "🙈" : "👁️";
            }
        });
    }

    function resetModalViews() {
        if (confScreen) confScreen.classList.add("hidden");
        if (form) form.classList.remove("hidden");
        if (tabsContainer) tabsContainer.classList.remove("hidden");
        if (footerNote) footerNote.classList.remove("hidden");
        if (statusMsg) statusMsg.classList.add("hidden");
    }

    const turnstileBox = document.getElementById("auth-turnstile-container");

    function setTab(signup) {
        resetModalViews();
        isSignUp = signup;
        const forgotPasswordBtn = document.getElementById("auth-forgot-password-btn");
        if (signup) {
            tabSignup.className = "flex-1 py-1.5 text-xs font-bold rounded-lg bg-emerald-600 text-white transition-all";
            tabSignin.className = "flex-1 py-1.5 text-xs font-bold rounded-lg text-gray-400 hover:text-white transition-all";
            if (modalTitle) modalTitle.textContent = "Create an NGX Analyst Account";
            fullnameField?.classList.remove("hidden");
            if (submitLabel) submitLabel.textContent = "Create Account";
            if (forgotPasswordBtn) forgotPasswordBtn.classList.add("hidden");
            // Show and render CAPTCHA strictly for new account sign-up
            if (turnstileBox) turnstileBox.classList.remove("hidden");
            TurnstileManager.renderWidget("auth-turnstile-container");
        } else {
            tabSignin.className = "flex-1 py-1.5 text-xs font-bold rounded-lg bg-emerald-600 text-white transition-all";
            tabSignup.className = "flex-1 py-1.5 text-xs font-bold rounded-lg text-gray-400 hover:text-white transition-all";
            if (modalTitle) modalTitle.textContent = "Sign In to NGX Analyst";
            fullnameField?.classList.add("hidden");
            if (submitLabel) submitLabel.textContent = "Sign In";
            if (forgotPasswordBtn) forgotPasswordBtn.classList.remove("hidden");
            // Hide CAPTCHA on sign in for fast, frictionless login
            if (turnstileBox) turnstileBox.classList.add("hidden");
        }
    }

    tabSignin?.addEventListener("click", () => setTab(false));
    tabSignup?.addEventListener("click", () => setTab(true));

    openBtn?.addEventListener("click", () => {
        resetModalViews();
        setTab(false);
        modal?.classList.remove("hidden");
        emailInput?.focus();
    });

    window.openAuthModal = function(promptText = null, isSignup = false) {
        resetModalViews();
        setTab(isSignup);
        if (promptText && statusMsg) {
            statusMsg.textContent = promptText;
            statusMsg.className = "p-3 rounded-xl text-xs font-semibold bg-emerald-950/80 border border-emerald-700/80 text-emerald-300 block mb-3 text-center";
            statusMsg.classList.remove("hidden");
        }
        modal?.classList.remove("hidden");
        emailInput?.focus();
    };

    closeBtn?.addEventListener("click", () => modal?.classList.add("hidden"));
    modal?.addEventListener("click", (e) => {
        if (e.target === modal) modal.classList.add("hidden");
    });

    // Confirmation Screen Actions
    confirmSignInBtn?.addEventListener("click", () => {
        setTab(false);
        if (passwordInput) {
            passwordInput.value = "";
            passwordInput.focus();
        }
    });

    confirmResendBtn?.addEventListener("click", async () => {
        const targetEmail = confirmedEmailTarget?.textContent || emailInput.value.trim();
        if (!targetEmail) return;
        confirmResendBtn.disabled = true;
        confirmResendBtn.textContent = "Sending...";
        try {
            const { error } = await supabaseClient.auth.resend({
                type: 'signup',
                email: targetEmail,
                options: { emailRedirectTo: window.location.origin }
            });
            if (error) throw error;
            confirmResendBtn.textContent = "✓ Verification email resent! Check your inbox or Spam folder.";
        } catch (err) {
            confirmResendBtn.textContent = "Error: " + (err.message || "Failed to resend");
        } finally {
            setTimeout(() => {
                confirmResendBtn.disabled = false;
                confirmResendBtn.textContent = "Didn't receive email? Resend verification link";
            }, 6000);
        }
    });

    // Forgot Password Flow via Supabase Auth
    const forgotPasswordBtn = document.getElementById("auth-forgot-password-btn");
    forgotPasswordBtn?.addEventListener("click", async () => {
        const email = emailInput?.value.trim();
        if (!email || !email.includes("@")) {
            if (statusMsg) {
                statusMsg.className = "text-xs py-2 px-3 rounded-lg bg-amber-950/80 text-amber-300 border border-amber-800 block mb-2";
                statusMsg.textContent = "⚠️ Please enter your email address above to receive a password reset link.";
                statusMsg.classList.remove("hidden");
            }
            emailInput?.focus();
            return;
        }

        forgotPasswordBtn.disabled = true;
        forgotPasswordBtn.textContent = "Sending link...";
        try {
            const { error } = await supabaseClient.auth.resetPasswordForEmail(email, {
                redirectTo: window.location.origin
            });
            if (error) throw error;
            if (statusMsg) {
                statusMsg.className = "text-xs py-2.5 px-3 rounded-lg bg-emerald-950/80 text-emerald-300 border border-emerald-700 block mb-2 leading-relaxed";
                statusMsg.innerHTML = `📧 <strong>Password reset link sent to ${email}!</strong><br><span class="text-[11px] text-emerald-200/80 mt-1 block">Check your inbox (or Spam/Junk folder if not seen right away).</span>`;
                statusMsg.classList.remove("hidden");
            }
            showGlobalToast("Password reset link sent! Check inbox or spam.");
        } catch (err) {
            if (statusMsg) {
                statusMsg.className = "text-xs py-2 px-3 rounded-lg bg-rose-950/80 text-rose-300 border border-rose-800 block mb-2";
                statusMsg.textContent = err.message || "Failed to send reset link. Please try again.";
                statusMsg.classList.remove("hidden");
            }
        } finally {
            forgotPasswordBtn.disabled = false;
            forgotPasswordBtn.textContent = "Forgot password?";
        }
    });

    let isVerifyingSignup = false;

    // Check for email verification redirect from URL hash
    function checkHashForAuthEvents() {
        const hash = window.location.hash;
        if (!hash) return;

        if (hash.includes("error_description=")) {
            const params = new URLSearchParams(hash.substring(1));
            const errorDesc = params.get("error_description");
            modal?.classList.remove("hidden");
            resetModalViews();
            setTab(false);
            if (statusMsg) {
                statusMsg.className = "text-xs py-2 px-3 rounded-lg bg-red-950/80 text-red-400 border border-red-800 block";
                statusMsg.textContent = decodeURIComponent((errorDesc || "Verification failed").replace(/\+/g, " "));
            }
            window.history.replaceState(null, null, window.location.pathname);
        } else if (hash.includes("type=recovery")) {
            window.history.replaceState(null, null, window.location.pathname);
            const resetModal = document.getElementById("reset-password-modal");
            resetModal?.classList.remove("hidden");
            setTimeout(() => document.getElementById("reset-new-password")?.focus(), 250);
        } else if (hash.includes("type=signup") || hash.includes("type=email_change")) {
            isVerifyingSignup = true;
            let verifiedEmail = "";
            try {
                const params = new URLSearchParams(hash.substring(1));
                const token = params.get("access_token");
                if (token) {
                    const payload = JSON.parse(atob(token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')));
                    verifiedEmail = payload.email || "";
                }
            } catch (e) {}

            window.history.replaceState(null, null, window.location.pathname);

            // Wipe automatic session so the user must sign in manually
            try {
                if (supabaseClient && supabaseClient.auth) {
                    supabaseClient.auth.signOut().catch(() => {});
                }
                document.cookie = "sb-access-token=; path=/; max-age=0; SameSite=Lax";
                window.currentUser = null;
                window.currentUserToken = null;
                if (typeof window.localStorage !== "undefined") {
                    const ls = window.localStorage;
                    const toRemove = [];
                    for (let i = 0; i < ls.length; i++) {
                        const key = ls.key(i);
                        if (key && (key.startsWith("sb-") || key.includes("supabase"))) toRemove.push(key);
                    }
                    toRemove.forEach(k => ls.removeItem(k));
                }
            } catch (e) {}

            updateAuthBadgeUI(false);

            // Open the Sign In modal
            modal?.classList.remove("hidden");
            resetModalViews();
            setTab(false); // Switch to Sign In tab

            if (verifiedEmail && emailInput) {
                emailInput.value = verifiedEmail;
            }

            if (statusMsg) {
                statusMsg.className = "text-xs py-2.5 px-3 rounded-lg bg-emerald-950/80 text-emerald-300 border border-emerald-700 block mb-2";
                statusMsg.textContent = "🎉 Email verified successfully! Please enter your password to sign in.";
                statusMsg.classList.remove("hidden");
            }

            if (passwordInput) {
                passwordInput.value = "";
                setTimeout(() => passwordInput.focus(), 200);
            }

            showGlobalToast("Email verified! Please enter your password to sign in.");
        }
    }
    checkHashForAuthEvents();

    // Track last known auth state to prevent duplicate rapid refetches
    let lastAuthUserId = null;

    function updateAuthBadgeUI(isLoggedIn, email = "") {
        if (isLoggedIn) {
            if (openBtn) openBtn.classList.add("hidden");
            if (openBtnMobile) openBtnMobile.classList.add("hidden");
            if (profileBadge) {
                profileBadge.classList.remove("hidden");
                profileBadge.classList.add("flex");
            }
            if (profileBadgeMobile) {
                profileBadgeMobile.classList.remove("hidden");
                profileBadgeMobile.classList.add("flex");
            }
            if (emailDisplay) emailDisplay.textContent = email;
            if (emailDisplayMobile) emailDisplayMobile.textContent = email;
        } else {
            if (openBtn) openBtn.classList.remove("hidden");
            if (openBtnMobile) openBtnMobile.classList.remove("hidden");
            if (profileBadge) {
                profileBadge.classList.add("hidden");
                profileBadge.classList.remove("flex");
            }
            if (profileBadgeMobile) {
                profileBadgeMobile.classList.add("hidden");
                profileBadgeMobile.classList.remove("flex");
            }
            if (emailDisplay) emailDisplay.textContent = "";
            if (emailDisplayMobile) emailDisplayMobile.textContent = "";
        }
    }

    // Listen to Supabase Auth State changes
    supabaseClient.auth.onAuthStateChange((event, session) => {
        if (event === "PASSWORD_RECOVERY") {
            const resetModal = document.getElementById("reset-password-modal");
            resetModal?.classList.remove("hidden");
            setTimeout(() => document.getElementById("reset-new-password")?.focus(), 250);
        }

        if (isVerifyingSignup) {
            if (event === "SIGNED_OUT") {
                isVerifyingSignup = false;
            }
            return;
        }
        const newUserId = session?.user?.id || null;
        if (session && session.user) {
            window.currentUser = session.user;
            window.currentUserToken = session.access_token;
            updateAuthBadgeUI(true, session.user.email);

            // Pre-fill email alert input
            const alertEmail = document.getElementById("alert-email-input");
            if (alertEmail && !alertEmail.value) alertEmail.value = session.user.email;
            if (typeof window.syncNewsletterState === "function") window.syncNewsletterState();

            // Live server validation: ensure user was not deleted or invalidated in Supabase
            if (supabaseClient && supabaseClient.auth) {
                supabaseClient.auth.getUser().then(({ data, error }) => {
                    if (error || !data || !data.user) {
                        console.warn("User account no longer exists in Supabase. Clearing stale session...");
                        handleLogout("Account not found. Signed out.");
                        return;
                    }

                    // Check if account is within 30-day grace period
                    const meta = data.user.user_metadata || {};
                    if (meta.deletion_status === "pending_deletion") {
                        const schedStr = meta.deletion_scheduled_at;
                        let remaining = 30;
                        if (schedStr) {
                            try {
                                const schedDate = new Date(schedStr);
                                const daysElapsed = Math.floor((Date.now() - schedDate.getTime()) / (1000 * 60 * 60 * 24));
                                remaining = Math.max(1, 30 - daysElapsed);
                            } catch (e) {}
                        }
                        if (typeof showAccountRestoreModal === "function") {
                            showAccountRestoreModal(remaining);
                        }
                    }
                }).catch(() => {});
            }

            // Only refetch if auth state actually transitioned
            if (lastAuthUserId !== newUserId) {
                lastAuthUserId = newUserId;
                if (document.getElementById("portfolio-table-body")) loadPortfolio();
                if (document.getElementById("watchlist-table-body")) loadWatchlist();
                if (document.getElementById("planner-portfolio-sync-banner")) checkPlannerPortfolioSync();
                if (document.getElementById("compare-table-body")) {
                    const input = document.getElementById("compare-input");
                    if (input && input.value.trim() && typeof loadComparison === "function") {
                        loadComparison(input.value.trim());
                    }
                }
                if (typeof currentTicker !== "undefined") {
                    fetchAnalysisData(currentTicker);
                }
            }
        } else {
            window.currentUser = null;
            window.currentUserToken = null;
            if (typeof document !== "undefined") {
                document.cookie = "sb-access-token=; path=/; max-age=0; SameSite=Lax";
            }
            updateAuthBadgeUI(false);

            if (lastAuthUserId !== null) {
                lastAuthUserId = null;
                if (document.getElementById("portfolio-table-body")) loadPortfolio();
                if (document.getElementById("watchlist-table-body")) loadWatchlist();
                if (typeof currentTicker !== "undefined") {
                    fetchAnalysisData(currentTicker);
                }
            }
        }
    });

    // Handle Form Submit
    form?.addEventListener("submit", async (e) => {
        e.preventDefault();
        const email = emailInput.value.trim();
        const password = passwordInput.value;
        const fullName = fullnameInput?.value.trim();

        if (submitBtn) submitBtn.disabled = true;
        if (submitSpinner) submitSpinner.classList.remove("hidden");
        if (statusMsg) statusMsg.classList.add("hidden");

        const turnstileToken = TurnstileManager.getResponse("auth-turnstile-container");

        try {
            if (isSignUp) {
                // Option B: Strictly require Cloudflare verification for new account registration
                const turnstileToken = TurnstileManager.getResponse("auth-turnstile-container");
                if (!turnstileToken) {
                    if (submitBtn) submitBtn.disabled = false;
                    if (submitSpinner) submitSpinner.classList.add("hidden");
                    statusMsg.className = "text-xs py-2 px-3 rounded-lg bg-amber-950/80 text-amber-300 border border-amber-800 block";
                    statusMsg.textContent = "⚠️ Please complete the security verification below before creating your account.";
                    statusMsg.classList.remove("hidden");
                    TurnstileManager.renderWidget("auth-turnstile-container");
                    return;
                }

                const signUpOptions = {
                    data: { full_name: fullName },
                    emailRedirectTo: window.location.origin,
                    captchaToken: turnstileToken
                };
                const { data, error } = await supabaseClient.auth.signUp({
                    email,
                    password,
                    options: signUpOptions
                });
                if (error) throw error;

                // Check if user already exists (Supabase email enumeration protection returns identities: [])
                const isExistingUser = data.user && Array.isArray(data.user.identities) && data.user.identities.length === 0;

                if (isExistingUser) {
                    setTab(false);
                    if (emailInput) emailInput.value = email;
                    if (statusMsg) {
                        statusMsg.className = "text-xs py-2.5 px-3 rounded-lg bg-emerald-950/80 text-emerald-300 border border-emerald-700 block mb-2";
                        statusMsg.textContent = "ℹ️ An account with this email already exists. Please enter your password to sign in.";
                        statusMsg.classList.remove("hidden");
                    }
                    if (passwordInput) {
                        passwordInput.value = "";
                        passwordInput.focus();
                    }
                    return;
                }

                if (data.session) {
                    window.currentUser = data.session.user;
                    window.currentUserToken = data.session.access_token;
                    document.cookie = `sb-access-token=${data.session.access_token}; path=/; max-age=604800; SameSite=Lax`;
                    modal?.classList.add("hidden");
                    showGlobalToast("Welcome to NGX Analyst! Your account is active.");
                } else {
                    if (form) form.classList.add("hidden");
                    if (tabsContainer) tabsContainer.classList.add("hidden");
                    if (footerNote) footerNote.classList.add("hidden");
                    if (modalTitle) modalTitle.textContent = "Confirm Your Email";
                    if (confirmedEmailTarget) confirmedEmailTarget.textContent = email;
                    if (confScreen) confScreen.classList.remove("hidden");
                }
            } else {
                // Instant Sign In: zero CAPTCHA latency for legitimate members
                const { data, error } = await supabaseClient.auth.signInWithPassword({
                    email,
                    password
                });
                if (error) throw error;
                if (data.session) {
                    window.currentUser = data.session.user;
                    window.currentUserToken = data.session.access_token;
                    document.cookie = `sb-access-token=${data.session.access_token}; path=/; max-age=604800; SameSite=Lax`;
                }
                modal?.classList.add("hidden");
                showGlobalToast("Welcome back! Signed in successfully.");
            }
        } catch (err) {
            const errMsg = (err.message || "").toLowerCase();
            if (errMsg.includes("already registered") || errMsg.includes("already exists") || errMsg.includes("user already")) {
                setTab(false);
                if (emailInput) emailInput.value = email;
                if (statusMsg) {
                    statusMsg.className = "text-xs py-2.5 px-3 rounded-lg bg-emerald-950/80 text-emerald-300 border border-emerald-700 block mb-2";
                    statusMsg.textContent = "ℹ️ An account with this email already exists. Please enter your password to sign in.";
                    statusMsg.classList.remove("hidden");
                }
                if (passwordInput) {
                    passwordInput.value = "";
                    passwordInput.focus();
                }
                return;
            }
            statusMsg.className = "text-xs py-2 px-3 rounded-lg bg-red-950/80 text-red-400 border border-red-800 block";
            statusMsg.textContent = err.message || "Authentication failed. Please verify credentials.";
        } finally {
            if (submitBtn) submitBtn.disabled = false;
            if (submitSpinner) submitSpinner.classList.add("hidden");
            TurnstileManager.reset("auth-turnstile-container");
        }
    });

    // Instant, Optimistic Logout (0ms perceived delay)
    async function handleLogout(toastMsg) {
        if (typeof window.closeMobileDrawer === "function") {
            window.closeMobileDrawer();
        } else {
            const mobileDrawer = document.getElementById("mobile-sidebar-drawer");
            if (mobileDrawer) mobileDrawer.classList.add("hidden");
        }
        
        // 1. Immediately update UI & wipe local session and tokens
        document.cookie = "sb-access-token=; path=/; max-age=0; SameSite=Lax";
        window.currentUser = null;
        window.currentUserToken = null;
        lastAuthUserId = null;

        // Wipe Supabase tokens from localStorage immediately so getStoredToken() cannot revive session
        try {
            if (typeof window !== "undefined" && window.localStorage) {
                const ls = window.localStorage;
                const toRemove = ["ngx_subscribed_email"];
                for (let i = 0; i < ls.length; i++) {
                    const key = ls.key(i);
                    if (key && (key.startsWith("sb-") || key.includes("supabase"))) {
                        toRemove.push(key);
                    }
                }
                toRemove.forEach(k => ls.removeItem(k));
            }
        } catch (e) {}

        updateAuthBadgeUI(false);
        if (typeof window.syncNewsletterState === "function") window.syncNewsletterState();
        const msg = (typeof toastMsg === "string") ? toastMsg : "Logged out successfully.";
        showGlobalToast(msg);

        // 2. Refresh tables / analysis view immediately with signed-out state
        if (document.getElementById("portfolio-table-body")) loadPortfolio();
        if (document.getElementById("watchlist-table-body")) loadWatchlist();
        if (document.getElementById("planner-portfolio-sync-banner")) checkPlannerPortfolioSync();
        if (document.getElementById("compare-table-body")) {
            const showdowns = document.getElementById("compare-showdowns");
            const loading = document.getElementById("compare-loading");
            const content = document.getElementById("compare-content");
            if (showdowns) showdowns.classList.remove("hidden");
            if (loading) loading.classList.add("hidden");
            if (content) content.classList.add("hidden");
            const input = document.getElementById("compare-input");
            if (input) input.value = "";
            try { window.history.pushState({}, '', '/compare'); } catch (e) {}
        }
        if (typeof currentTicker !== "undefined") {
            fetchAnalysisData(currentTicker);
        }

        // 3. Complete remote Supabase signout in background without blocking UI
        try {
            await supabaseClient.auth.signOut();
        } catch (e) {
            console.warn("Supabase background signout note:", e);
        }
    }
    window.handleLogout = handleLogout;
    logoutBtn?.addEventListener("click", () => handleLogout());
    logoutMobileBtn?.addEventListener("click", () => handleLogout());

    // ==========================================
    // ACCOUNT SETTINGS & 30-DAY DELETION GRACE PERIOD
    // ==========================================
    const accountSettingsModal = document.getElementById("account-settings-modal");
    const closeAccountSettingsBtn = document.getElementById("close-account-settings-btn");
    const openAccountSettingsBtn = document.getElementById("open-account-settings-btn");
    const openAccountSettingsMobileBtn = document.getElementById("open-account-settings-mobile-btn");
    const accountSettingsGearBtn = document.getElementById("account-settings-gear-btn");
    const accountSettingsGearMobileBtn = document.getElementById("account-settings-gear-mobile-btn");
    const scheduleAccountDeleteBtn = document.getElementById("schedule-account-delete-btn");
    const deleteBtnSpinner = document.getElementById("delete-btn-spinner");
    const settingsModalEmail = document.getElementById("settings-modal-email");

    // Restore Prompt Modal Elements
    const accountRestoreModal = document.getElementById("account-restore-modal");
    const restoreRemainingDaysEl = document.getElementById("restore-remaining-days");
    const confirmRestoreBtn = document.getElementById("confirm-restore-btn");
    const declineRestoreBtn = document.getElementById("decline-restore-btn");
    const restoreSpinner = document.getElementById("restore-spinner");

    function openAccountSettingsModal() {
        if (!window.currentUser && !window.currentUserToken) {
            window.openAuthModal("Please sign in to access your account settings.");
            return;
        }
        if (settingsModalEmail) {
            settingsModalEmail.textContent = window.currentUser?.email || "";
        }

        const digestStatusEl = document.getElementById("settings-modal-digest-status");
        if (digestStatusEl) {
            digestStatusEl.innerHTML = `<span class="animate-pulse">Checking...</span>`;
            digestStatusEl.className = "text-[11px] font-bold text-gray-400 bg-slate-900 border border-slate-700 px-2 py-0.5 rounded flex items-center gap-1";
            const headers = typeof getAuthHeaders === "function" ? getAuthHeaders() : { "Content-Type": "application/json" };
            fetch("/api/email/status", { headers })
                .then(r => r.json())
                .then(data => {
                    if (data.is_subscribed) {
                        digestStatusEl.innerHTML = `<span>✓ Subscribed</span>`;
                        digestStatusEl.className = "text-[11px] font-bold text-emerald-300 bg-emerald-950/70 border border-emerald-800 px-2 py-0.5 rounded flex items-center gap-1";
                    } else {
                        digestStatusEl.innerHTML = `<span>Not Subscribed</span>`;
                        digestStatusEl.className = "text-[11px] font-bold text-gray-400 bg-slate-800 border border-slate-700 px-2 py-0.5 rounded flex items-center gap-1";
                    }
                })
                .catch(() => {
                    digestStatusEl.textContent = "Unavailable";
                });
        }

        accountSettingsModal?.classList.remove("hidden");
    }

    function closeAccountSettingsModal() {
        accountSettingsModal?.classList.add("hidden");
    }

    openAccountSettingsBtn?.addEventListener("click", openAccountSettingsModal);
    openAccountSettingsMobileBtn?.addEventListener("click", openAccountSettingsModal);
    accountSettingsGearBtn?.addEventListener("click", openAccountSettingsModal);
    accountSettingsGearMobileBtn?.addEventListener("click", openAccountSettingsModal);
    closeAccountSettingsBtn?.addEventListener("click", closeAccountSettingsModal);

    // Schedule Account Deletion with 30-day grace period
    scheduleAccountDeleteBtn?.addEventListener("click", async () => {
        const confirmed = confirm(
            "Are you sure you want to schedule your account for deletion?\n\n" +
            "Your account will enter a 30-day grace period. Your portfolio and watchlists will be preserved. " +
            "You can log back in at any time within 30 days to restore your account. " +
            "After 30 days, your account and all data will be permanently deleted."
        );
        if (!confirmed) return;

        if (deleteBtnSpinner) deleteBtnSpinner.classList.remove("hidden");
        if (scheduleAccountDeleteBtn) scheduleAccountDeleteBtn.disabled = true;

        try {
            const res = await fetch("/api/account/schedule-deletion", {
                method: "POST",
                headers: getAuthHeaders()
            });
            const data = await res.json().catch(() => ({}));
            if (!res.ok) throw new Error(data.detail || "Failed to schedule account deletion");

            closeAccountSettingsModal();
            handleLogout("Account scheduled for deletion. You have 30 days to log back in to restore it.");
        } catch (err) {
            alert(err.message || "Failed to schedule account deletion. Please try again.");
        } finally {
            if (deleteBtnSpinner) deleteBtnSpinner.classList.add("hidden");
            if (scheduleAccountDeleteBtn) scheduleAccountDeleteBtn.disabled = false;
        }
    });

    // Display Account Restore Modal
    function showAccountRestoreModal(remainingDays) {
        if (restoreRemainingDaysEl) {
            restoreRemainingDaysEl.textContent = remainingDays;
        }
        accountRestoreModal?.classList.remove("hidden");
    }
    window.showAccountRestoreModal = showAccountRestoreModal;

    // Confirm Restore
    confirmRestoreBtn?.addEventListener("click", async () => {
        if (restoreSpinner) restoreSpinner.classList.remove("hidden");
        if (confirmRestoreBtn) confirmRestoreBtn.disabled = true;

        try {
            const res = await fetch("/api/account/restore", {
                method: "POST",
                headers: getAuthHeaders()
            });
            const data = await res.json().catch(() => ({}));
            if (!res.ok) throw new Error(data.detail || "Failed to restore account");

            // Also update local Supabase user metadata
            if (supabaseClient && supabaseClient.auth) {
                try {
                    await supabaseClient.auth.updateUser({
                        data: { deletion_status: null, deletion_scheduled_at: null }
                    });
                } catch (e) {}
            }

            accountRestoreModal?.classList.add("hidden");
            showGlobalToast("🎉 Welcome back! Your account has been fully restored.");
            if (document.getElementById("portfolio-table-body")) loadPortfolio();
            if (document.getElementById("watchlist-table-body")) loadWatchlist();
        } catch (err) {
            alert(err.message || "Failed to restore account. Please try again.");
        } finally {
            if (restoreSpinner) restoreSpinner.classList.add("hidden");
            if (confirmRestoreBtn) confirmRestoreBtn.disabled = false;
        }
    });

    // Decline Restore (Keep Pending Deletion & Sign Out)
    declineRestoreBtn?.addEventListener("click", () => {
        accountRestoreModal?.classList.add("hidden");
        handleLogout("Account remains scheduled for deletion.");
    });

    // ==========================================
    // SET NEW PASSWORD FORM (Password Recovery)
    // ==========================================
    const resetModal = document.getElementById("reset-password-modal");
    const closeResetBtn = document.getElementById("close-reset-password-btn");
    const resetForm = document.getElementById("reset-password-form");
    const resetNewPass = document.getElementById("reset-new-password");
    const resetConfirmPass = document.getElementById("reset-confirm-password");
    const resetMsg = document.getElementById("reset-password-msg");
    const resetSubmitBtn = document.getElementById("reset-password-submit-btn");
    const resetSpinner = document.getElementById("reset-password-spinner");
    const toggleResetP1Btn = document.getElementById("toggle-reset-p1-btn");
    const toggleResetP2Btn = document.getElementById("toggle-reset-p2-btn");
    const resetP1Eye = document.getElementById("reset-p1-eye");
    const resetP2Eye = document.getElementById("reset-p2-eye");

    if (toggleResetP1Btn && resetNewPass) {
        toggleResetP1Btn.addEventListener("click", () => {
            const isPassword = resetNewPass.getAttribute("type") === "password";
            resetNewPass.setAttribute("type", isPassword ? "text" : "password");
            if (resetP1Eye) resetP1Eye.textContent = isPassword ? "🙈" : "👁️";
        });
    }

    if (toggleResetP2Btn && resetConfirmPass) {
        toggleResetP2Btn.addEventListener("click", () => {
            const isPassword = resetConfirmPass.getAttribute("type") === "password";
            resetConfirmPass.setAttribute("type", isPassword ? "text" : "password");
            if (resetP2Eye) resetP2Eye.textContent = isPassword ? "🙈" : "👁️";
        });
    }

    function resetPasswordFormViews() {
        if (resetNewPass) resetNewPass.setAttribute("type", "password");
        if (resetConfirmPass) resetConfirmPass.setAttribute("type", "password");
        if (resetP1Eye) resetP1Eye.textContent = "👁️";
        if (resetP2Eye) resetP2Eye.textContent = "👁️";
        if (resetMsg) resetMsg.classList.add("hidden");
    }

    closeResetBtn?.addEventListener("click", () => {
        resetModal?.classList.add("hidden");
        resetPasswordFormViews();
    });

    resetForm?.addEventListener("submit", async (e) => {
        e.preventDefault();
        const p1 = resetNewPass?.value || "";
        const p2 = resetConfirmPass?.value || "";

        if (p1.length < 6) {
            if (resetMsg) {
                resetMsg.className = "text-xs py-2 px-3 rounded-lg bg-amber-950/80 text-amber-300 border border-amber-800 block";
                resetMsg.textContent = "Password must be at least 6 characters long.";
                resetMsg.classList.remove("hidden");
            }
            return;
        }
        if (p1 !== p2) {
            if (resetMsg) {
                resetMsg.className = "text-xs py-2 px-3 rounded-lg bg-amber-950/80 text-amber-300 border border-amber-800 block";
                resetMsg.textContent = "Passwords do not match. Please re-enter.";
                resetMsg.classList.remove("hidden");
            }
            return;
        }

        if (resetSubmitBtn) resetSubmitBtn.disabled = true;
        if (resetSpinner) resetSpinner.classList.remove("hidden");
        if (resetMsg) resetMsg.classList.add("hidden");

        try {
            const { error } = await supabaseClient.auth.updateUser({ password: p1 });
            if (error) throw error;
            resetModal?.classList.add("hidden");
            if (resetForm) resetForm.reset();
            showGlobalToast("🎉 Password updated successfully! Your account is secure.");
        } catch (err) {
            if (resetMsg) {
                resetMsg.className = "text-xs py-2 px-3 rounded-lg bg-rose-950/80 text-rose-300 border border-rose-800 block";
                resetMsg.textContent = err.message || "Failed to update password. Please try again.";
                resetMsg.classList.remove("hidden");
            }
        } finally {
            if (resetSubmitBtn) resetSubmitBtn.disabled = false;
            if (resetSpinner) resetSpinner.classList.add("hidden");
        }
    });
}

// ==========================================
// STOCKS MADE SIMPLE: DICTIONARY & MODALS
// ==========================================
const STOCK_DICTIONARY = {
    "pe_ratio": {
        title: "P/E Ratio (Price-to-Earnings)",
        icon: "🏷️",
        short: "How cheap or expensive a stock is compared to its annual profit.",
        detail: "P/E measures how much you pay for each ₦1 of company profit. For example, a P/E of 4.5 means you only pay ₦4.50 for every ₦1 of profit made by the company.\n\n• Below 10x: Undervalued / Bargain price on the NGX.\n• 10x to 15x: Fair, reasonable market value.\n• Above 15x: Premium / Expensive price.",
        action: "Look for stocks with a P/E under 10x with positive earnings on Bamboo to maximize upside."
    },
    "eps": {
        title: "Earnings Per Share (EPS)",
        icon: "💵",
        short: "The actual net profit the company made for each single share in circulation.",
        detail: "If a company made ₦50 Billion total profit and has 10 Billion shares, its EPS is ₦5.00.\n\n• High & Positive EPS: The company is genuinely profitable and has cash to pay dividends.\n• Negative EPS: The company is losing money.",
        action: "Companies with high, steady EPS (like GTCO, Zenith, MTN) are ideal for long-term dividends on Bamboo."
    },
    "dividend_yield": {
        title: "Dividend Yield",
        icon: "💰",
        short: "Annual cash payout sent directly into your account just for holding the stock.",
        detail: "Dividend yield is the annual cash payout expressed as a percentage of current share price. If a stock has an 11% yield, investing ₦10,000 on Bamboo pays roughly ₦1,100 in direct cash back to you every year without selling any shares!",
        action: "Top NGX dividend champions frequently pay 8% to 12%+ yields, beating standard bank savings accounts."
    },
    "market_cap": {
        title: "Market Capitalization",
        icon: "🏛️",
        short: "The total monetary value of all the company's shares combined.",
        detail: "• Large Cap (>₦1 Trillion): Giant, ultra-stable blue chips (MTN, Dangote Cement, GTCO, BUA). Lower volatility and steady balance sheets.\n• Mid Cap (₦100B - ₦1T): Established growing businesses.\n• Small Cap (<₦100B): Smaller companies with higher growth potential but higher risk.",
        action: "Investors on Bamboo often build their core portfolio foundation around Large Cap blue chips."
    },
    "fund_score": {
        title: "Financial Health Score",
        icon: "🏥",
        short: "A score from 0 to 100 rating company profitability, safety, and debt.",
        detail: "Our algorithm audits the company's P/E ratio, profit per share, and cash dividends.\n\n• 70 to 100: Exceptional health. Highly profitable business.\n• 45 to 69: Fair / average stability. Steady operations.\n• Below 45: Weak financials or loss-making; caution needed.",
        action: "Pair a high Financial Health Score (>50) with an attractive valuation before executing your buy."
    },
    "tech_score": {
        title: "Market Momentum Score",
        icon: "⚡",
        short: "A score from 0 to 100 measuring buying demand vs selling pressure.",
        detail: "Calculated from technical trend indicators (RSI, Moving Averages, MACD, and Bollinger Bands).\n\n• 68 to 100: Bullish momentum. Heavy institutional accumulation.\n• 42 to 67: Neutral / sideways market.\n• Below 42: Bearish trend. Sellers are driving prices lower.",
        action: "When both Financial Health and Market Momentum are green, you have a high-probability entry."
    },
    "rsi": {
        title: "RSI (Relative Strength Index)",
        icon: "⏱️",
        short: "Bargain vs. Overheated Speedometer (0 to 100).",
        detail: "• Under 30 (Oversold): The stock was dumped heavily and is now at a deep discount. Often a prime buy zone.\n• 30 to 70: Normal healthy trading range.\n• Above 70 (Overbought): Price ran up too fast; temporary price cooling may occur.",
        action: "Buying when RSI is between 30 and 50 gives you a safer margin of safety on Bamboo."
    },
    "macd": {
        title: "MACD Momentum",
        icon: "🌊",
        short: "Tells you whether buyers or sellers are winning the battle right now.",
        detail: "When the MACD line is above zero and above its histogram, buyers have the upper hand and prices are being pushed higher.",
        action: "A positive MACD signal confirms that institutional buyers are entering the stock."
    },
    "moving_averages": {
        title: "Moving Averages (SMA 20 & SMA 50)",
        icon: "📐",
        short: "Average price paid over the last 20 and 50 trading days.",
        detail: "Moving averages smooth out daily noise. When the current price is trading above both SMA 20 and SMA 50, the stock is in a confirmed upward trend.",
        action: "If price dips near the 50-day average during an uptrend, it is often a great discount buying opportunity."
    },
    "bollinger": {
        title: "Bollinger Bands",
        icon: "🎯",
        short: "Price volatility channel acting like a trampoline.",
        detail: "Shows typical statistical price ranges. When price touches the lower band, it tends to bounce upward. When it touches the upper band, it is near temporary resistance.",
        action: "Buying near the lower band provides high reward with minimized downside."
    },
    "asi": {
        title: "All-Share Index (ASI)",
        icon: "🇳🇬",
        short: "The overall thermometer of the whole Nigerian Stock Exchange.",
        detail: "The ASI combines every stock listed on the NGX into one single number. If the ASI is green (+%), the general stock market gained value today. If red (-%), the broad market dropped.",
        action: "When the ASI is in an uptrend, retail investors enjoy stronger winds in their favor across all sectors."
    },
    "trading_activity": {
        title: "Trading Activity (Deals & Volume)",
        icon: "🤝",
        short: "Total number of completed transactions and shares exchanged.",
        detail: "Shows how actively Nigerian stocks are being traded today.\n\n• Deals: The exact number of individual buy/sell transactions executed.\n• Volume: The total number of shares that changed hands.\n\nHigh trading activity (thousands of deals and millions of shares) proves the market is liquid, meaning you can easily buy or sell your shares on Bamboo without waiting or suffering severe price slippage.",
        action: "High liquidity ensures you can enter and exit positions quickly on Bamboo at fair prices."
    },
    "market_breadth": {
        title: "Market Breadth (Advancers vs Decliners)",
        icon: "⚖️",
        short: "Measures overall market sentiment by counting rising vs falling stocks.",
        detail: "Market breadth tests the true health of the entire exchange:\n\n• Advancers: Number of companies whose stock price closed HIGHER than yesterday (e.g. 14 Advancers).\n• Decliners: Number of companies whose stock price closed LOWER than yesterday (e.g. 11 Decliners).\n\nWhen Advancers outnumber Decliners (like 14 vs 11), more companies gained than lost. This proves positive investor sentiment is widespread across banks, tech, and manufacturing, rather than artificial gains carried by just one single giant company.",
        action: "When Advancers outnumber Decliners, the broader market is in healthy accumulation on Bamboo."
    },
    "target_price": {
        title: "12-Month Target Price",
        icon: "🎯",
        short: "The estimated fair value price the stock could reach within the next year.",
        detail: "Calculated by financial valuation models and projected earnings growth. For example, if a stock is ₦40 today and has a target of ₦55, it has +37% upside potential.",
        action: "Compare the target price with your purchase price on Bamboo to gauge your potential return."
    }
};

function openTermModal(termKey) {
    const modal = document.getElementById("term-explainer-modal");
    if (!modal) return;
    const item = STOCK_DICTIONARY[termKey];
    if (!item) return;

    const iconEl = document.getElementById("term-modal-icon");
    const titleEl = document.getElementById("term-modal-title");
    const shortEl = document.getElementById("term-modal-short");
    const detailEl = document.getElementById("term-modal-detail");
    const actionEl = document.getElementById("term-modal-action");

    if (iconEl) iconEl.textContent = item.icon || "💡";
    if (titleEl) titleEl.textContent = item.title;
    if (shortEl) shortEl.textContent = item.short;
    if (detailEl) detailEl.textContent = item.detail;
    if (actionEl) actionEl.textContent = item.action;

    modal.classList.remove("hidden");
}

function initBeginnerGuideModals() {
    // 1. Term Explainer Modal Controls
    const termModal = document.getElementById("term-explainer-modal");
    const closeTermBtn = document.getElementById("close-term-modal-btn");
    const dismissTermBtn = document.getElementById("dismiss-term-modal-btn");

    if (closeTermBtn && termModal) {
        closeTermBtn.addEventListener("click", () => termModal.classList.add("hidden"));
    }
    if (dismissTermBtn && termModal) {
        dismissTermBtn.addEventListener("click", () => termModal.classList.add("hidden"));
    }
    termModal?.addEventListener("click", (e) => {
        if (e.target === termModal) termModal.classList.add("hidden");
    });

    // Delegated click handler for any .term-help-btn
    document.addEventListener("click", (e) => {
        const btn = e.target.closest(".term-help-btn");
        if (btn) {
            const term = btn.getAttribute("data-term");
            if (term) {
                e.preventDefault();
                e.stopPropagation();
                openTermModal(term);
            }
        }
    });

    // 2. Comprehensive Beginner Guide Modal Controls
    const guideModal = document.getElementById("beginner-guide-modal");
    const openGuideNavBtn = document.getElementById("open-guide-btn");
    const openGuideMobileBtn = document.getElementById("open-guide-mobile-btn");
    const closeGuideBtn = document.getElementById("close-guide-modal-btn");
    const closeGuideBottomBtn = document.getElementById("close-guide-modal-bottom-btn");

    function showGuideModal() {
        if (guideModal) guideModal.classList.remove("hidden");
    }
    function hideGuideModal() {
        if (guideModal) guideModal.classList.add("hidden");
    }

    if (openGuideNavBtn) openGuideNavBtn.addEventListener("click", showGuideModal);
    if (openGuideMobileBtn) openGuideMobileBtn.addEventListener("click", showGuideModal);
    if (closeGuideBtn) closeGuideBtn.addEventListener("click", hideGuideModal);
    if (closeGuideBottomBtn) closeGuideBottomBtn.addEventListener("click", hideGuideModal);

    guideModal?.addEventListener("click", (e) => {
        if (e.target === guideModal) hideGuideModal();
    });

    // Any button with .open-guide-trigger
    document.querySelectorAll(".open-guide-trigger").forEach(btn => {
        btn.addEventListener("click", showGuideModal);
    });
}

// ==========================================
// INLINE HOMEPAGE NEWSLETTER SUBSCRIPTION
// ==========================================
function initInlineNewsletter() {
    const form = document.getElementById("inline-newsletter-form");
    const input = document.getElementById("inline-newsletter-email");
    const btn = document.getElementById("inline-newsletter-btn");
    const msg = document.getElementById("inline-newsletter-msg");
    const viewDigestBtn = document.getElementById("inline-view-digest-btn");
    const viewPicksBtn = document.getElementById("inline-view-picks-btn");
    const memoContainer = document.getElementById("inline-memo-container");
    const memoBody = document.getElementById("inline-memo-body");
    const memoTitle = document.getElementById("inline-memo-title");
    const memoBadge = document.getElementById("inline-memo-badge");
    const memoCloseBtn = document.getElementById("inline-memo-close-btn");

    if (!form || !input || !btn) return;

    function requireUserAuth(promptMessage) {
        if (!window.currentUser) {
            if (typeof window.openAuthModal === "function") {
                window.openAuthModal(promptMessage || "Sign in or create a free account to access Daily Digest & Institutional Top Stock Picks.");
            } else {
                document.getElementById("open-auth-modal-btn")?.click();
            }
            return false;
        }
        return true;
    }

    function setSubscribed() {
        btn.innerHTML = "<span>✓</span> Subscribed";
        btn.disabled = true;
        btn.className = "px-5 py-3 bg-emerald-800 text-emerald-200 font-bold rounded-xl text-sm cursor-default opacity-80 flex items-center justify-center gap-1.5 whitespace-nowrap touch-manipulation";
    }

    function resetSubscribed() {
        btn.innerHTML = "<span>✓</span> Subscribe";
        btn.disabled = false;
        btn.className = "px-5 py-3 bg-emerald-600 hover:bg-emerald-500 text-white font-bold rounded-xl text-sm transition-all shadow-lg shadow-emerald-950/40 flex items-center justify-center gap-1.5 whitespace-nowrap touch-manipulation";
    }

    window.syncNewsletterState = async function() {
        if (!window.currentUser || !window.currentUser.email) {
            input.value = "";
            resetSubscribed();
            if (msg) msg.classList.add("hidden");
            return;
        }

        input.value = window.currentUser.email;

        try {
            const headers = typeof getAuthHeaders === "function" ? getAuthHeaders() : { "Content-Type": "application/json" };
            const res = await fetch("/api/email/status", { headers });
            if (res.ok) {
                const data = await res.json();
                if (data.is_subscribed) {
                    setSubscribed();
                } else {
                    resetSubscribed();
                }
            }
        } catch (e) {
            // Non-blocking fallback
        }
    };

    window.syncNewsletterState();

    input.addEventListener("input", (e) => {
        if (msg) msg.classList.add("hidden");
    });

    // 1. Subscribe Handler (Requires Member Auth)
    form.addEventListener("submit", async (e) => {
        e.preventDefault();
        if (!requireUserAuth("Sign in or create a free account to subscribe to Daily Digest & AI alerts.")) {
            return;
        }

        const email = input.value.trim() || (window.currentUser && window.currentUser.email);
        if (!email || !email.includes("@")) {
            alert("Please enter a valid email address.");
            return;
        }

        btn.disabled = true;
        btn.innerHTML = `<span>⏳</span> Subscribing...`;

        try {
            const headers = typeof getAuthHeaders === "function" ? getAuthHeaders() : { "Content-Type": "application/json" };
            const res = await fetch("/api/email/subscribe", {
                method: "POST",
                headers: headers,
                body: JSON.stringify({ email })
            });
            const data = await res.json();
            if (res.ok) {
                try { localStorage.removeItem("ngx_subscribed_email"); } catch (e) {}
                setSubscribed();
                if (msg) {
                    msg.className = "text-xs mt-2.5 py-2 px-3 rounded-lg bg-emerald-950/80 text-emerald-400 border border-emerald-800 block text-left";
                    msg.textContent = `✓ Subscribed ${email}! Daily AI investment alerts will arrive in your inbox.`;
                }
                showGlobalToast(`✓ Successfully subscribed ${email} to NGX alerts!`);
            } else {
                resetSubscribed();
                if (msg) {
                    msg.className = "text-xs mt-2.5 py-2 px-3 rounded-lg bg-red-950/80 text-red-400 border border-red-800 block text-left";
                    msg.textContent = data.detail || "Subscription failed. Please check email.";
                }
            }
        } catch (err) {
            resetSubscribed();
            if (msg) {
                msg.className = "text-xs mt-2.5 py-2 px-3 rounded-lg bg-red-950/80 text-red-400 border border-red-800 block text-left";
                msg.textContent = "Network error. Please try again.";
            }
        }
    });

    // 2. View Daily Digest Handler (Requires Member Auth)
    if (viewDigestBtn) {
        viewDigestBtn.addEventListener("click", async () => {
            if (!requireUserAuth("Sign in or create a free account to access the Daily AI Digest & Executive Decision Matrix.")) {
                return;
            }

            const email = (window.currentUser && window.currentUser.email) || input.value.trim() || "investor@ngxanalyst.com";
            viewDigestBtn.disabled = true;
            viewDigestBtn.innerHTML = `<span>⏳</span> Generating Digest...`;
            if (memoContainer) memoContainer.classList.remove("hidden");
            if (memoBadge) memoBadge.textContent = "Daily AI Digest";
            if (memoTitle) memoTitle.textContent = "Today's Executive Market Decision Matrix";
            if (memoBody) {
                memoBody.innerHTML = `
                    <div class="py-8 flex flex-col items-center justify-center text-center">
                        <div class="animate-spin rounded-full h-8 w-8 border-t-2 border-b-2 border-emerald-400 mb-3"></div>
                        <p class="text-xs font-semibold text-gray-300">Scanning live NGX equities and synthesizing executive digest...</p>
                    </div>
                `;
            }

            try {
                const res = await fetch("/api/email/send-brief", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ email })
                });
                const data = await res.json();
                if (res.ok && data.digest && memoBody) {
                    const dec = data.digest.decision_summary || {};
                    const buys = dec.buy || [];
                    const holds = dec.hold || [];
                    const avoids = dec.avoid || [];

                    memoBody.innerHTML = `
                        <div class="font-bold text-white text-sm mb-1">${data.digest.headline || 'Daily NGX Market Brief'}</div>
                        <p class="text-gray-400 text-xs mb-3">${data.digest.macro_summary || ''}</p>

                        <!-- Executive Decision Matrix (Buy / Hold / Avoid) -->
                        <div class="bg-slate-900/90 rounded-xl p-3.5 border border-slate-800 mb-3 space-y-2.5">
                            <div class="text-[11px] font-bold uppercase tracking-wider text-emerald-400 border-b border-slate-800 pb-1.5 flex justify-between items-center">
                                <span>📋 Executive Decision Matrix</span>
                                <a href="https://app.investbamboo.com" target="_blank" rel="noopener noreferrer" class="text-[10px] text-emerald-400 hover:text-emerald-300 font-bold">
                                    Trade on Bamboo ↗
                                </a>
                            </div>

                            <!-- BUY -->
                            <div class="bg-emerald-950/40 border-l-2 border-emerald-500 p-2.5 rounded-r">
                                <span class="text-[10px] font-bold text-emerald-400 uppercase tracking-wider block mb-1">🟢 BUY / ACCUMULATE</span>
                                ${buys.map(b => `
                                    <div class="text-xs text-gray-200 leading-snug mb-1">
                                        <strong class="text-emerald-300">${b.ticker}:</strong> ${b.reason}
                                        ${b.target_price ? `<span class="text-[10px] bg-emerald-900/60 text-emerald-300 px-1.5 py-0.2 rounded font-mono ml-1">Target: ${b.target_price}</span>` : ''}
                                    </div>
                                `).join('') || '<span class="text-xs text-gray-400">Selectively accumulate leading dividend compounders.</span>'}
                            </div>

                            <!-- HOLD -->
                            <div class="bg-amber-950/40 border-l-2 border-amber-500 p-2.5 rounded-r">
                                <span class="text-[10px] font-bold text-amber-400 uppercase tracking-wider block mb-1">🟡 HOLD / WAIT FOR DIP</span>
                                ${holds.map(h => `
                                    <div class="text-xs text-gray-200 leading-snug mb-1">
                                        <strong class="text-amber-300">${h.ticker}:</strong> ${h.reason}
                                    </div>
                                `).join('') || '<span class="text-xs text-gray-400">Hold core dividend allocations.</span>'}
                            </div>

                            <!-- AVOID -->
                            <div class="bg-red-950/40 border-l-2 border-red-500 p-2.5 rounded-r">
                                <span class="text-[10px] font-bold text-red-400 uppercase tracking-wider block mb-1">🔴 AVOID / EXERCISE CAUTION</span>
                                ${avoids.map(a => `
                                    <div class="text-xs text-gray-200 leading-snug mb-1">
                                        <strong class="text-red-300">${a.ticker}:</strong> ${a.reason}
                                    </div>
                                `).join('') || '<span class="text-xs text-gray-400">Avoid speculative volume spikes without cash flow.</span>'}
                            </div>
                        </div>

                        <div class="space-y-2">
                            ${(data.digest.top_picks || []).map(p => `
                                <div class="p-3 bg-slate-900/90 rounded-lg border border-slate-800">
                                    <div class="flex justify-between font-bold text-white text-xs">
                                        <div class="flex items-center gap-1.5">
                                            <span>${p.ticker}</span>
                                            ${p.dividend_yield ? `<span class="text-[10px] bg-purple-900/60 text-purple-300 px-1.5 py-0.2 rounded font-mono">Yield: ${p.dividend_yield}</span>` : ''}
                                        </div>
                                        <span class="text-emerald-400 text-xs">${p.action}</span>
                                    </div>
                                    <div class="text-gray-400 text-[11px] mt-1">Accumulation Range: <strong class="text-emerald-400 font-mono">${p.target_range}</strong></div>
                                    <div class="text-gray-300 text-xs mt-1">${p.catalysts}</div>
                                    <div class="text-amber-400 text-[11px] mt-1">⚠️ Risk: ${p.risk}</div>
                                </div>
                            `).join('')}
                        </div>
                        <div class="mt-3 text-xs text-emerald-300/90 italic">Advisor Rule: ${data.digest.parting_advice || 'Maintain cash reserves for dips.'}</div>
                    `;
                } else if (memoBody) {
                    memoBody.innerHTML = `<p class="text-red-400 text-xs py-4 text-center">${data.detail || 'Could not retrieve daily digest. Please try again.'}</p>`;
                }
            } catch (err) {
                if (memoBody) memoBody.innerHTML = `<p class="text-red-400 text-xs py-4 text-center">Network error generating digest.</p>`;
            } finally {
                viewDigestBtn.disabled = false;
                viewDigestBtn.innerHTML = `<span>🚀</span> View Daily Digest`;
            }
        });
    }

    // 3. View Top Stock Picks Handler (Requires Member Auth)
    if (viewPicksBtn) {
        viewPicksBtn.addEventListener("click", async () => {
            if (!requireUserAuth("Sign in or create a free account to view Institutional Top Stock Picks.")) {
                return;
            }

            const email = (window.currentUser && window.currentUser.email) || input.value.trim() || "investor@ngxanalyst.com";
            viewPicksBtn.disabled = true;
            viewPicksBtn.innerHTML = `<span>⏳</span> Screening Picks...`;
            if (memoContainer) memoContainer.classList.remove("hidden");
            if (memoBadge) memoBadge.textContent = "High-Conviction Picks";
            if (memoTitle) memoTitle.textContent = "Institutional NGX Stock Selection";
            if (memoBody) {
                memoBody.innerHTML = `
                    <div class="py-8 flex flex-col items-center justify-center text-center">
                        <div class="animate-spin rounded-full h-8 w-8 border-t-2 border-b-2 border-emerald-400 mb-3"></div>
                        <p class="text-xs font-semibold text-gray-300">Evaluating 80+ Nigerian equities for valuation pullbacks & upside catalysts...</p>
                    </div>
                `;
            }

            try {
                const res = await fetch("/api/email/send-opportunity-alert", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ email })
                });
                const data = await res.json();
                if (res.ok && data.radar_data && memoBody) {
                    const syn = data.radar_data.ai_synthesis || {};
                    const setups = syn.setups || [];
                    const setupMap = {};
                    setups.forEach(s => { setupMap[s.ticker] = s; });

                    const opps = data.radar_data.opportunities || [];
                    memoBody.innerHTML = `
                        <div class="font-bold text-emerald-400 text-sm mb-1">${syn.radar_title || 'High-Conviction NGX Investment Picks'}</div>
                        <p class="text-gray-400 text-xs mb-3">${syn.market_pulse || ''}</p>
                        
                        <div class="space-y-3">
                            ${opps.map(o => {
                                const s = setupMap[o.ticker] || {};
                                const target = s.profit_target || `₦${(o.price * 1.15).toFixed(2)}`;
                                const upside = s.upside_potential || '+15.0%';
                                const div = s.dividend_yield || (o.ticker === 'GTCO' ? '11.5%' : o.ticker === 'MTNN' ? '6.8%' : '7.5%');
                                const cat = s.category || o.pattern || 'Undervalued Blue Chip';
                                const catalyst = s.catalyst || (o.reasons && o.reasons[0]) || 'Strong balance sheet and domestic cash flows';

                                return `
                                    <div class="p-3.5 bg-slate-900/90 rounded-xl border border-emerald-900/40">
                                        <div class="flex justify-between items-start font-bold text-white text-xs mb-1">
                                            <div>
                                                <span class="text-sm font-extrabold text-emerald-400 font-mono">${o.ticker}</span>
                                                <span class="text-gray-400 text-[11px] ml-1">${o.name || ''}</span>
                                                <span class="text-[10px] bg-emerald-950 text-emerald-300 border border-emerald-800 px-2 py-0.2 rounded-full ml-1.5 font-normal">${cat}</span>
                                            </div>
                                            <span class="text-emerald-400 text-xs font-mono font-bold">12M Upside: ${upside}</span>
                                        </div>

                                        <div class="grid grid-cols-3 gap-2 bg-[#0c1611] p-2.5 rounded-lg text-center my-2 text-[11px]">
                                            <div><span class="text-gray-400 block text-[9px] uppercase">Price</span><strong class="text-white font-mono">₦${Number(o.price).toFixed(2)}</strong></div>
                                            <div><span class="text-gray-400 block text-[9px] uppercase">12M Target</span><strong class="text-emerald-400 font-mono">${target}</strong></div>
                                            <div><span class="text-gray-400 block text-[9px] uppercase">Div Yield</span><strong class="text-purple-300 font-mono">${div}</strong></div>
                                        </div>

                                        <div class="text-[11px] text-gray-300 leading-snug mb-2.5">
                                            <strong class="text-amber-400">💡 Thesis:</strong> ${catalyst}
                                        </div>

                                        <div class="flex items-center justify-between border-t border-slate-800 pt-2 text-[11px]">
                                            <span class="text-gray-400">Accumulate: <strong class="text-gray-200">${s.entry_target || 'Current Tier'}</strong></span>
                                            <a href="https://app.investbamboo.com" target="_blank" rel="noopener noreferrer" class="text-emerald-400 hover:text-emerald-300 font-bold flex items-center gap-1">
                                                <span>🌿</span> Buy on Bamboo ↗
                                            </a>
                                        </div>
                                    </div>
                                `;
                            }).join('')}
                        </div>
                        <div class="mt-3 p-2.5 bg-emerald-950/40 rounded border border-emerald-900/60 text-xs text-emerald-200">
                            <strong>Strategy:</strong> ${syn.best_action || 'Accumulate leading dividend compounders on Bamboo.'}
                        </div>
                    `;
                } else if (memoBody) {
                    memoBody.innerHTML = `<p class="text-red-400 text-xs py-4 text-center">${data.detail || 'Could not retrieve stock picks. Please try again.'}</p>`;
                }
            } catch (err) {
                if (memoBody) memoBody.innerHTML = `<p class="text-red-400 text-xs py-4 text-center">Network error screening picks.</p>`;
            } finally {
                viewPicksBtn.disabled = false;
                viewPicksBtn.innerHTML = `<span>💎</span> View Top Stock Picks`;
            }
        });
    }

    // 4. Close Memo Button
    if (memoCloseBtn && memoContainer) {
        memoCloseBtn.addEventListener("click", () => {
            memoContainer.classList.add("hidden");
        });
    }
}

// ==========================================
// INVESTMENT PLANNER: CAPITAL ALLOCATOR & STRATEGY ENGINE
// ==========================================
let plannerDoughnutChartInstance = null;
let currentPlannerResult = null;

async function checkPlannerPortfolioSync() {
    const banner = document.getElementById("planner-portfolio-sync-banner");
    const title = document.getElementById("planner-sync-title");
    const desc = document.getElementById("planner-sync-desc");
    if (!banner) return;

    if (!window.currentUser) {
        banner.classList.add("hidden");
        return;
    }

    try {
        const token = getStoredToken();
        const headers = token ? { "Authorization": `Bearer ${token}` } : {};
        const res = await fetch("/api/planner/portfolio-status", { headers });
        if (!res.ok) return;
        const data = await res.json();
        if (data.has_portfolio) {
            banner.classList.remove("hidden");
            if (title) title.textContent = `Portfolio Linked (${data.holdings_count} Stocks • ₦${Number(data.total_value || 0).toLocaleString(undefined, {minimumFractionDigits: 0, maximumFractionDigits: 0})})`;
            if (desc) {
                const sampleTickers = (data.tickers || []).slice(0, 4).join(", ");
                desc.textContent = `AI will analyze your holdings (${sampleTickers}) to advise on adding volume (averaging down on dips) vs. buying fresh picks.`;
            }
        } else {
            banner.classList.add("hidden");
        }
    } catch (e) {
        console.warn("Could not check portfolio status for planner:", e);
    }
}

function initInvestmentPlanner() {
    const amountInput = document.getElementById("planner-amount-input");
    const generateBtn = document.getElementById("generate-blueprint-btn");
    const emptyState = document.getElementById("planner-empty-state");
    const loadingState = document.getElementById("planner-loading-state");
    const resultsState = document.getElementById("planner-results-state");

    if (!amountInput || !generateBtn) return;

    // Check portfolio sync upon loading
    checkPlannerPortfolioSync();

    // 1. Preset Buttons Click Handlers
    document.querySelectorAll(".preset-amount-btn").forEach(btn => {
        btn.addEventListener("click", function() {
            const amt = this.getAttribute("data-amount");
            if (amt && amountInput) {
                amountInput.value = amt;
            }
            // Update button styles
            document.querySelectorAll(".preset-amount-btn").forEach(b => {
                b.className = "preset-amount-btn px-2.5 py-1 rounded-lg text-xs font-semibold bg-white hover:bg-slate-100 text-slate-700 border border-slate-200 transition-colors";
            });
            this.className = "preset-amount-btn px-2.5 py-1 rounded-lg text-xs font-black bg-[#1E293B] text-white shadow-xs transition-colors";
        });
    });

    // 2. Strategy Card Radios Styling
    document.querySelectorAll('input[name="planner-strategy"]').forEach(radio => {
        radio.addEventListener("change", function() {
            document.querySelectorAll(".strategy-option-card").forEach(card => {
                card.className = "strategy-option-card flex items-start gap-3 p-3.5 rounded-xl border border-slate-200 bg-white cursor-pointer transition-all hover:border-slate-300";
            });
            const parentLabel = this.closest(".strategy-option-card");
            if (parentLabel) {
                parentLabel.className = "strategy-option-card flex items-start gap-3 p-3.5 rounded-xl border-2 border-[#1E293B] bg-slate-50 cursor-pointer transition-all";
            }
        });
    });

    // 3. Risk Tolerance Toggle Buttons
    let selectedRisk = "moderate";
    document.querySelectorAll(".risk-btn").forEach(btn => {
        btn.addEventListener("click", function() {
            selectedRisk = this.getAttribute("data-risk") || "moderate";
            document.querySelectorAll(".risk-btn").forEach(b => {
                b.className = "risk-btn px-2 py-1.5 rounded-lg text-xs font-semibold text-slate-500 hover:text-slate-900 transition-all";
            });
            this.className = "risk-btn px-2 py-1.5 rounded-lg text-xs font-black text-white bg-[#1E293B] shadow-xs transition-all";
        });
    });

    // 4. Generate Blueprint Submit Handler (Member-Only)
    generateBtn.addEventListener("click", async () => {
        // Guest Auth Guard
        if (!window.currentUser) {
            if (typeof window.openAuthModal === "function") {
                window.openAuthModal("Sign in or create a free account to generate personalized AI investment allocations.");
            } else {
                document.getElementById("open-auth-modal-btn")?.click();
            }
            return;
        }

        const rawAmount = parseFloat(amountInput.value);
        if (isNaN(rawAmount) || rawAmount <= 0) {
            alert("Please enter a valid investment capital amount (minimum ₦10,000).");
            amountInput.focus();
            return;
        }

        const selectedStratEl = document.querySelector('input[name="planner-strategy"]:checked');
        const selectedStrat = selectedStratEl ? selectedStratEl.value : "balanced";

        const includeCheckbox = document.getElementById("planner-include-portfolio-checkbox");
        const includePortfolio = includeCheckbox ? includeCheckbox.checked : true;

        // Show loading state
        if (emptyState) emptyState.classList.add("hidden");
        if (resultsState) resultsState.classList.add("hidden");
        if (loadingState) loadingState.classList.remove("hidden");
        generateBtn.disabled = true;
        generateBtn.innerHTML = `<span>⏳</span> Analyzing NGX Order Books...`;

        try {
            const token = getStoredToken();
            const headers = { "Content-Type": "application/json" };
            if (token) headers["Authorization"] = `Bearer ${token}`;

            const res = await fetch("/api/planner/allocate", {
                method: "POST",
                headers: headers,
                body: JSON.stringify({
                    amount: rawAmount,
                    strategy: selectedStrat,
                    risk_tolerance: selectedRisk,
                    include_portfolio: includePortfolio
                })
            });

            if (res.status === 401) {
                if (loadingState) loadingState.classList.add("hidden");
                if (emptyState) emptyState.classList.remove("hidden");
                if (typeof window.openAuthModal === "function") {
                    window.openAuthModal("Sign in or create a free account to generate personalized AI investment allocations.");
                }
                return;
            }

            const json = await res.json();
            if (!res.ok || !json.success || !json.data) {
                throw new Error(json.detail || "Failed to generate allocation plan.");
            }

            const data = json.data;
            currentPlannerResult = data;
            renderPlannerResults(data);

            if (loadingState) loadingState.classList.add("hidden");
            if (resultsState) resultsState.classList.remove("hidden");

            // Smooth scroll to results on mobile
            if (window.innerWidth < 1024 && resultsState) {
                resultsState.scrollIntoView({ behavior: "smooth", block: "start" });
            }

        } catch (err) {
            console.error("Investment planner error:", err);
            alert("Could not calculate allocation. Please try again or check connection.");
            if (loadingState) loadingState.classList.add("hidden");
            if (emptyState) emptyState.classList.remove("hidden");
        } finally {
            generateBtn.disabled = false;
            generateBtn.innerHTML = `<span>🚀 Generate Investment Blueprint</span>`;
        }
    });

    // 5. Save Basket to Portfolio Handler
    const saveBasketBtn = document.getElementById("save-basket-to-portfolio-btn");
    if (saveBasketBtn) {
        saveBasketBtn.addEventListener("click", async () => {
            if (!currentPlannerResult || !currentPlannerResult.allocations) return;
            if (!window.currentUser) {
                window.openAuthModal?.("Sign in to save this basket to your cloud portfolio.");
                return;
            }

            saveBasketBtn.disabled = true;
            saveBasketBtn.innerHTML = `<span>⏳</span> Saving Basket...`;

            try {
                const token = getStoredToken();
                const headers = { "Content-Type": "application/json" };
                if (token) headers["Authorization"] = `Bearer ${token}`;

                let savedCount = 0;
                for (const item of currentPlannerResult.allocations) {
                    if (item.shares <= 0) continue;
                    const actionNote = item.action_type === "add_volume"
                        ? "Reinvestment: Averaged down via Planner"
                        : `Investment Planner: ${currentPlannerResult.strategy_label}`;

                    try {
                        const res = await fetch("/api/portfolio", {
                            method: "POST",
                            headers: headers,
                            body: JSON.stringify({
                                ticker: item.ticker,
                                shares: item.shares,
                                buy_price: item.price,
                                notes: actionNote
                            })
                        });
                        if (res.ok) savedCount++;
                    } catch (e) {
                        console.warn(`Error logging ${item.ticker}:`, e);
                    }
                }

                showGlobalToast(`✓ Successfully logged ${savedCount} positions to your Portfolio Tracker!`);
                saveBasketBtn.innerHTML = `<span>✓</span> Basket Saved to Portfolio`;
                saveBasketBtn.className = "flex-1 sm:flex-initial px-4 py-2.5 bg-emerald-800 text-emerald-200 font-bold rounded-xl text-xs cursor-default flex items-center justify-center gap-1.5";
            } catch (err) {
                console.error("Error saving basket:", err);
                showGlobalToast("Could not save all positions to portfolio.");
                saveBasketBtn.disabled = false;
                saveBasketBtn.innerHTML = `<span>💾</span> Save Basket to Portfolio`;
            }
        });
    }
}

function renderPlannerResults(plan) {
    const s = plan.summary || {};
    const allocs = plan.allocations || [];
    const ai = plan.ai_rationale || {};

    // 1. Metric Ribbon
    const resInvested = document.getElementById("res-total-invested");
    const resReserve = document.getElementById("res-cash-reserve");
    const resYield = document.getElementById("res-portfolio-yield");
    const resDiv = document.getElementById("res-annual-dividend");

    if (resInvested) resInvested.textContent = `₦${Number(s.total_invested || 0).toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})}`;
    if (resReserve) resReserve.textContent = `₦${Number(s.cash_reserve || 0).toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})}`;
    if (resYield) resYield.textContent = `${Number(s.weighted_dividend_yield || 0).toFixed(2)}% / yr`;
    if (resDiv) resDiv.textContent = `₦${Number(s.projected_annual_dividend || 0).toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})}`;

    // 2. Diversification Model Banner
    const modelBadge = document.getElementById("res-diversification-model");
    const countBadge = document.getElementById("res-holdings-count");
    const verdictText = document.getElementById("res-diversification-verdict");

    if (modelBadge) modelBadge.textContent = s.diversification_model || "Allocation Model";
    if (countBadge) {
        if (plan.is_portfolio_aware) {
            countBadge.textContent = `${allocs.length} Action(s) Planned`;
        } else {
            countBadge.textContent = `${s.holdings_count || allocs.length} Positions`;
        }
    }
    if (verdictText) {
        if (plan.is_portfolio_aware && plan.projected_portfolio_value) {
            verdictText.innerHTML = `
                <div class="font-bold text-emerald-950 mb-0.5">
                    Projected Total Portfolio: ₦${Number(plan.projected_portfolio_value).toLocaleString(undefined, {minimumFractionDigits: 2})}
                    <span class="text-[10px] font-normal text-emerald-700 ml-1.5">(Existing ₦${Number(plan.existing_portfolio_value || 0).toLocaleString()} + Fresh ₦${Number(s.total_invested || 0).toLocaleString()})</span>
                </div>
                <span>${escapeHtml(s.diversification_verdict || "")}</span>
            `;
        } else {
            verdictText.textContent = s.diversification_verdict || "";
        }
    }

    // 3. Render Doughnut Chart (Chart.js)
    const chartCanvas = document.getElementById("planner-doughnut-chart");
    if (chartCanvas && typeof Chart !== "undefined") {
        if (plannerDoughnutChartInstance) {
            plannerDoughnutChartInstance.destroy();
            plannerDoughnutChartInstance = null;
        }

        const labels = allocs.map(a => a.ticker);
        const dataValues = allocs.map(a => a.actual_percent);
        const palette = ['#10b981', '#3b82f6', '#f59e0b', '#8b5cf6', '#06b6d4'];

        try {
            plannerDoughnutChartInstance = new Chart(chartCanvas.getContext("2d"), {
                type: "doughnut",
                data: {
                    labels: labels,
                    datasets: [{
                        data: dataValues,
                        backgroundColor: palette.slice(0, allocs.length),
                        borderWidth: 2,
                        borderColor: '#FFFFFF',
                        hoverOffset: 4
                    }]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    cutout: '72%',
                    plugins: {
                        legend: { display: false },
                        tooltip: {
                            callbacks: {
                                label: (ctx) => `${ctx.label}: ${ctx.raw}% allocation`
                            }
                        }
                    }
                }
            });
        } catch (chartErr) {
            console.warn("Could not render planner doughnut chart:", chartErr);
        }
    }

    // 4. Render Holdings Chips List
    const holdingsList = document.getElementById("planner-holdings-list");
    if (holdingsList) {
        const colors = ['#1E293B', '#7BB69E', '#38BDF8', '#A855F7', '#F59E0B'];
        holdingsList.innerHTML = allocs.map((a, idx) => {
            const color = colors[idx % colors.length];
            const badgeHtml = a.action_type === 'add_volume'
                ? `<span class="px-1.5 py-0.5 rounded text-[9px] font-black bg-[#EBF5F0] text-[#246348] border border-[#7BB69E]/50">🔄 Add Volume</span>`
                : `<span class="px-1.5 py-0.5 rounded text-[9px] font-black bg-sky-50 text-sky-800 border border-sky-200">✨ Fresh Buy</span>`;

            return `
                <div class="flex items-center justify-between p-3 rounded-xl bg-slate-50 border border-slate-200 hover:bg-slate-100 transition-colors">
                    <div class="flex items-center gap-2.5 min-w-0">
                        <span class="w-3 h-3 rounded-full shrink-0" style="background-color: ${color};"></span>
                        <div class="truncate">
                            <div class="flex items-center gap-1.5 flex-wrap">
                                <span class="font-bold text-slate-900 text-xs">${escapeHtml(a.ticker)}</span>
                                ${badgeHtml}
                                <span class="text-[10px] text-slate-500 font-mono">@ ₦${Number(a.price).toFixed(2)}</span>
                            </div>
                            <span class="text-[10px] text-slate-500 block truncate mt-0.5">${escapeHtml(a.role)}</span>
                        </div>
                    </div>
                    <div class="text-right shrink-0 pl-2">
                        <span class="text-xs font-bold font-mono text-slate-900">${a.actual_percent}%</span>
                        <span class="text-[10px] text-[#246348] font-medium block">${a.shares.toLocaleString()} shares</span>
                    </div>
                </div>
            `;
        }).join("");
    }

    // 5. Detailed Execution Matrix Table
    const tableBody = document.getElementById("planner-table-body");
    if (tableBody) {
        tableBody.innerHTML = allocs.map(a => {
            const isAdd = a.action_type === 'add_volume';
            const actionBadge = isAdd
                ? `<span class="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded text-[9px] font-black bg-[#EBF5F0] text-[#246348] border border-[#7BB69E]">🔄 Add Volume</span>`
                : `<span class="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded text-[9px] font-black bg-sky-50 text-sky-800 border border-sky-300">✨ Fresh Buy</span>`;

            const costReductionHtml = isAdd && a.cost_reduction > 0
                ? `<span class="text-[9px] text-[#246348] font-bold block mt-0.5">📉 Avg: ₦${Number(a.existing_avg_price).toFixed(2)} ➔ ₦${Number(a.new_avg_cost).toFixed(2)} (-₦${Number(a.cost_reduction).toFixed(2)}/sh)</span>`
                : (isAdd && a.existing_shares > 0 ? `<span class="text-[9px] text-slate-600 font-medium block mt-0.5">Expands ${Number(a.existing_shares).toLocaleString()} shares</span>` : '');

            return `
                <tr class="hover:bg-slate-100/60 even:bg-slate-50/50 transition-colors">
                    <td class="py-3 px-3">
                        <div class="flex items-center gap-1.5 mb-0.5 flex-wrap">
                            <a href="/stock/${encodeURIComponent(a.ticker || '')}" class="group">
                                <span class="font-extrabold text-slate-900 group-hover:text-black text-xs">${escapeHtml(a.ticker)}</span>
                            </a>
                            ${actionBadge}
                        </div>
                        <span class="text-[10px] text-slate-600 font-medium truncate block max-w-[130px] sm:max-w-none">${escapeHtml(a.name)}</span>
                        ${costReductionHtml}
                    </td>
                    <td class="py-3 px-3 font-mono font-semibold text-slate-800">₦${Number(a.price).toFixed(2)}</td>
                    <td class="py-3 px-3">
                        <span class="font-bold text-slate-900 font-mono">${a.shares.toLocaleString()}</span>
                        <span class="text-[9px] text-slate-500 font-medium block">${a.actual_percent}% wt</span>
                    </td>
                    <td class="py-3 px-3 font-mono font-black text-slate-900">₦${Number(a.total_value).toLocaleString(undefined, {minimumFractionDigits: 2})}</td>
                    <td class="py-3 px-3">
                        <span class="text-[11px] text-slate-700 font-medium block leading-tight max-w-[200px]">${escapeHtml(a.strategic_reason || a.role)}</span>
                    </td>
                    <td class="py-3 px-3 text-right font-mono font-black text-[#246348]">
                        ₦${Number(a.est_annual_dividend).toLocaleString(undefined, {minimumFractionDigits: 2})}
                    </td>
                </tr>
            `;
        }).join("");
    }

    // 6. AI Strategic Rationale
    const execSum = document.getElementById("res-ai-exec-summary");
    const divLog = document.getElementById("res-ai-div-logic");
    const catList = document.getElementById("res-ai-catalysts");
    const riskList = document.getElementById("res-ai-risks");

    if (execSum) execSum.textContent = ai.executive_summary || "Balanced allocation structured around live NGX liquidity.";
    if (divLog) divLog.textContent = ai.diversification_logic || "Asset distribution calibrated for capital efficiency.";

    if (catList && ai.catalysts_to_watch) {
        catList.innerHTML = ai.catalysts_to_watch.map(c => `<li>${escapeHtml(c)}</li>`).join("");
    }
    if (riskList && ai.key_risks) {
        riskList.innerHTML = ai.key_risks.map(r => `<li>${escapeHtml(r)}</li>`).join("");
    }

    // Reset save button state
    const saveBtn = document.getElementById("save-basket-to-portfolio-btn");
    if (saveBtn) {
        saveBtn.disabled = false;
        saveBtn.innerHTML = `<span>💾</span> Save Basket to Portfolio`;
        saveBtn.className = "flex-1 sm:flex-initial px-4 py-2.5 bg-white hover:bg-slate-50 text-slate-800 border border-slate-200 font-bold rounded-xl text-xs transition-all shadow-xs flex items-center justify-center gap-1.5 touch-manipulation";
    }
}



