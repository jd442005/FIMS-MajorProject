/**
 * FIMS - File Integrity Monitoring System
 * Dashboard JavaScript
 */

// ============================================
// Global Variables
// ============================================
let changesChart = null;
let trendChart = null;
let refreshInterval = null;
let lastLogsData = [];

// ============================================
// Initialization
// ============================================
document.addEventListener('DOMContentLoaded', async () => {
    // Initialize dashboard (load data and charts)
    await initializeDashboard();
    
    // Auto-refresh every 10 seconds for near real-time updates
    refreshInterval = setInterval(refreshDashboard, 10000);
    
    // Update last updated time
    updateLastUpdated();
    
    // Setup event listeners
    setupEventListeners();
});

async function initializeDashboard() {
    // Initialize charts first (with empty data)
    initializeCharts();
    
    // Load initial data (this will update charts)
    await loadDashboardData();
    
    // Load alerts from API
    await loadAlertsData();
    
    // Load initial trend data
    await updateTrendChart();
    
    // Start hourly auto-refresh for rolling window
    startTrendAutoRefresh();
}

function setupEventListeners() {
    // Search input enter key
    const searchInput = document.getElementById('searchInput');
    if (searchInput) {
        searchInput.addEventListener('keypress', (e) => {
            if (e.key === 'Enter') {
                filterLogs();
            }
        });
    }
    
    // Trend period selector
    const trendPeriod = document.getElementById('trendPeriod');
    if (trendPeriod) {
        trendPeriod.addEventListener('change', async () => {
            const period = trendPeriod.value;
            
            // Update the chart with new period
            await updateTrendChart();
            
            // Manage auto-refresh based on period selection
            if (period === '12h') {
                // Restart auto-refresh for rolling window
                startTrendAutoRefresh();
            } else {
                // Stop auto-refresh for 7d/30d views (no rolling needed)
                stopTrendAutoRefresh();
            }
        });
    }
}

// ============================================
// Data Loading
// ============================================
async function loadDashboardData() {
    try {
        showLoadingState();
        
        // Fetch real data from API
        let logs = [];
        try {
            const response = await fetch('/api/logs?limit=50');
            if (response.ok) {
                logs = await response.json();
                lastLogsData = logs; // Store for later use
            }
        } catch (e) {
            console.error('Failed to fetch logs:', e);
        }
        
        // Update UI components with real data
        renderLogsTable(logs);
        await updateSummaryStats(logs);
        updateCharts(logs);
        
        hideLoadingState();
        updateLastUpdated();
        
    } catch (error) {
        console.error('Error loading dashboard data:', error);
        hideLoadingState();
    }
}

async function loadAlertsData() {
    try {
        // Fetch alerts from API
        const response = await fetch('/api/alerts?limit=10');
        if (response.ok) {
            const alerts = await response.json();
            renderAlertsTable(alerts);
        }
    } catch (error) {
        console.error('Error loading alerts:', error);
        // Clear alerts table on error
        const tbody = document.getElementById('alerts-body');
        if (tbody) tbody.innerHTML = '';
    }
}

async function refreshTrendChart() {
    // Update trend chart with latest data
    await updateTrendChart();
}

async function refreshDashboard() {
    await loadDashboardData();
    await loadAlertsData();
    await refreshTrendChart(); // Update trend chart with latest alert counts
    updateLastUpdated();
}

// ============================================
// Table Rendering
// ============================================
function renderLogsTable(logs) {
    const tableBody = document.getElementById('recent-activity-body');
    if (!tableBody) return;
    
    // Clear existing content
    tableBody.innerHTML = '';
    
    // Show message if no logs
    if (!logs || logs.length === 0) {
        tableBody.innerHTML = '<tr><td colspan="6" class="text-center text-muted">No file changes detected yet</td></tr>';
        return;
    }
    
    // Render each log entry
    logs.forEach((log, index) => {
        const row = document.createElement('tr');
        row.style.animationDelay = `${index * 0.05}s`;
        row.className = 'animate-fade-in';
        
        const filePath = log.file_path || '';
        const eventType = log.event_type || 'Unknown';
        const oldHash = log.old_hash || null;
        const newHash = log.new_hash || null;
        const timestamp = log.timestamp || new Date().toISOString();
        
        row.innerHTML = `
            <td class="timestamp">${formatDate(timestamp)}</td>
            <td class="filepath" title="${filePath}">
                <span class="file-icon"><i class="fas ${getFileIcon(filePath)}"></i></span>
                ${truncatePath(filePath)}
            </td>
            <td>${getEventBadge(eventType)}</td>
            <td class="hash">${formatHash(oldHash)}</td>
            <td class="hash">${formatHash(newHash)}</td>
            <td>
                <a href="/file?path=${encodeURIComponent(filePath)}" class="btn btn-sm btn-outline-primary" title="View Details">
                    <i class="fas fa-eye"></i>
                </a>
            </td>
        `;
        
        tableBody.appendChild(row);
    });
}

function renderAlertsTable(alerts) {
    const tableBody = document.getElementById('alerts-body');
    if (!tableBody) return;
    
    tableBody.innerHTML = '';
    
    if (!alerts || alerts.length === 0) {
        tableBody.innerHTML = '<tr><td colspan="4" class="text-center text-muted">No alerts found</td></tr>';
        return;
    }
    
    alerts.forEach((alert, index) => {
        const row = document.createElement('tr');
        row.style.animationDelay = `${index * 0.05}s`;
        row.className = 'animate-fade-in';
        
        // Escape special characters for onclick
        const escapedMessage = (alert.message || '').replace(/'/g, "\\'").replace(/"/g, '&quot;');
        
        row.innerHTML = `
            <td class="timestamp">${formatDate(alert.timestamp)}</td>
            <td>
                <i class="fas fa-exclamation-circle text-${getSeverityColor(alert.severity)} me-2"></i>
                ${alert.message || 'No message'}
            </td>
            <td>${getSeverityBadge(alert.severity)}</td>
            <td>
                <button class="btn btn-sm btn-outline-secondary" onclick="viewAlertDetails('${escapedMessage}')">
                    <i class="fas fa-ellipsis-h"></i>
                </button>
            </td>
        `;
        
        tableBody.appendChild(row);
    });
}

// ============================================
// Charts
// ============================================
function initializeCharts() {
    initChangesChart();
    initTrendChart();
}

function initChangesChart() {
    const ctx = document.getElementById('changesChart');
    if (!ctx) return;
    
    // Initialize with zero data, will be updated after logs load
    changesChart = new Chart(ctx, {
        type: 'bar',
        data: {
            labels: ['Created', 'Modified', 'Deleted', 'Renamed'],
            datasets: [{
                label: 'Number of Changes',
                data: [0, 0, 0, 0],
                backgroundColor: [
                    'rgba(40, 167, 69, 0.8)',
                    'rgba(255, 193, 7, 0.8)',
                    'rgba(220, 53, 69, 0.8)',
                    'rgba(111, 66, 193, 0.8)'
                ],
                borderColor: [
                    'rgba(40, 167, 69, 1)',
                    'rgba(255, 193, 7, 1)',
                    'rgba(220, 53, 69, 1)',
                    'rgba(111, 66, 193, 1)'
                ],
                borderWidth: 2,
                borderRadius: 8,
                borderSkipped: false,
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { display: false },
                tooltip: {
                    backgroundColor: 'rgba(0, 0, 0, 0.8)',
                    padding: 12,
                    cornerRadius: 8,
                    titleFont: { size: 14, weight: 'bold' },
                    bodyFont: { size: 13 }
                }
            },
            scales: {
                y: {
                    beginAtZero: true,
                    ticks: {
                        stepSize: 1,
                        font: { size: 12 }
                    },
                    grid: {
                        color: 'rgba(0, 0, 0, 0.05)'
                    }
                },
                x: {
                    ticks: {
                        font: { size: 12, weight: '500' }
                    },
                    grid: {
                        display: false
                    }
                }
            },
            animation: {
                duration: 1000,
                easing: 'easeOutQuart'
            }
        }
    });
}

function initTrendChart() {
    const ctx = document.getElementById('trendChart');
    if (!ctx) return;
    
    const trendData = generateTrendData();
    
    trendChart = new Chart(ctx, {
        type: 'line',
        data: {
            labels: trendData.labels,
            datasets: [{
                label: 'Alerts',
                data: trendData.data,
                borderColor: '#dc3545',
                backgroundColor: 'rgba(220, 53, 69, 0.1)',
                borderWidth: 3,
                fill: true,
                tension: 0.4,
                pointBackgroundColor: '#dc3545',
                pointBorderColor: '#fff',
                pointBorderWidth: 2,
                pointRadius: 5,
                pointHoverRadius: 7
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { display: false },
                tooltip: {
                    backgroundColor: 'rgba(0, 0, 0, 0.8)',
                    padding: 12,
                    cornerRadius: 8,
                    titleFont: { size: 14, weight: 'bold' },
                    bodyFont: { size: 13 }
                }
            },
            scales: {
                y: {
                    beginAtZero: true,
                    ticks: {
                        stepSize: 1,
                        font: { size: 12 }
                    },
                    grid: {
                        color: 'rgba(0, 0, 0, 0.05)'
                    }
                },
                x: {
                    ticks: {
                        font: { size: 11 }
                    },
                    grid: {
                        display: false
                    }
                }
            },
            animation: {
                duration: 1500,
                easing: 'easeOutQuart'
            }
        }
    });
}

function updateCharts(logs) {
    if (changesChart) {
        changesChart.data.datasets[0].data = getChangesData(logs);
        changesChart.update('active');
    }
}

let trendRefreshInterval = null;

async function updateTrendChart() {
    if (!trendChart) return;
    
    const period = document.getElementById('trendPeriod')?.value || '12h';
    
    try {
        // Fetch real trend data from API
        const response = await fetch(`/api/alerts/trends?period=${period}`);
        if (response.ok) {
            const trendData = await response.json();
            
            // Convert UTC labels to local time for display
            const localLabels = trendData.labels.map(label => {
                // For hour labels (e.g., "13:00"), convert to local time
                if (label.includes(':')) {
                    return formatHourLabel(label);
                }
                // For date labels, keep as is
                return label;
            });
            
            // Smooth transition: update data with animation
            trendChart.data.labels = localLabels;
            trendChart.data.datasets[0].data = trendData.data;
            trendChart.update('active');
        }
    } catch (error) {
        console.error('Error loading trend data:', error);
    }
}

function startTrendAutoRefresh() {
    // Clear existing interval if any
    if (trendRefreshInterval) {
        clearInterval(trendRefreshInterval);
    }
    
    // Update trend chart every hour (3600000 ms) for rolling window effect
    // For demo/testing purposes, you can change this to 60000 (1 minute)
    trendRefreshInterval = setInterval(async () => {
        const period = document.getElementById('trendPeriod')?.value || '12h';
        // Only auto-refresh for 12h view (rolling window)
        if (period === '12h') {
            console.log('[Trend] Rolling window update - shifting to next hour');
            await updateTrendChart();
        }
    }, 3600000); // 1 hour = 3600000 ms
}

function stopTrendAutoRefresh() {
    if (trendRefreshInterval) {
        clearInterval(trendRefreshInterval);
        trendRefreshInterval = null;
    }
}

function refreshCharts() {
    updateTrendChart();
    loadDashboardData();
}

// ============================================
// Summary Stats
// ============================================
async function updateSummaryStats(logs) {
    // Calculate stats from real logs
    const filesCount = logs.length > 0 ? new Set(logs.map(l => l.file_path)).size : 0;
    const changesCount = logs.length;
    
    // Fetch real alert count
    let alertsCount = 0;
    try {
        const response = await fetch('/api/alerts?limit=1');
        if (response.ok) {
            const alerts = await response.json();
            alertsCount = alerts.length;
        }
    } catch (e) {
        console.error('Failed to fetch alert count:', e);
    }
    
    // Get current displayed values
    const filesEl = document.getElementById('files-count');
    const changesEl = document.getElementById('changes-count');
    const alertsEl = document.getElementById('alerts-count');
    
    const currentFiles = parseInt(filesEl?.textContent) || 0;
    const currentChanges = parseInt(changesEl?.textContent) || 0;
    const currentAlerts = parseInt(alertsEl?.textContent) || 0;
    
    // Update DOM with animation
    if (filesEl) animateValue('files-count', currentFiles, filesCount, 1000);
    if (changesEl) animateValue('changes-count', currentChanges, changesCount, 1000);
    if (alertsEl) animateValue('alerts-count', currentAlerts, alertsCount, 1000);
}

function animateValue(id, start, end, duration) {
    const element = document.getElementById(id);
    if (!element) return;
    
    const range = end - start;
    const increment = range / (duration / 16);
    let current = start;
    
    const timer = setInterval(() => {
        current += increment;
        if ((increment > 0 && current >= end) || (increment < 0 && current <= end)) {
            current = end;
            clearInterval(timer);
        }
        element.textContent = Math.round(current);
    }, 16);
}

// ============================================
// Helper Functions
// ============================================
function formatDate(ts) {
    if (!ts) return 'N/A';
    
    // Try to parse the timestamp
    let date;
    if (typeof ts === 'number') {
        date = new Date(ts);
    } else if (typeof ts === 'string') {
        // Handle database timestamp format "YYYY-MM-DD HH:MM:SS"
        // The backend stores UTC timestamps, so append 'Z' to parse as UTC
        const isoString = ts.replace(' ', 'T') + 'Z';
        date = new Date(isoString);
    } else {
        return 'N/A';
    }
    
    if (isNaN(date.getTime())) return String(ts);
    
    // Convert UTC to local time for display
    return date.toLocaleString('en-US', {
        month: 'short',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit'
    });
}

function formatHourLabel(utcHour) {
    // Convert UTC hour label (e.g., "13:00") to local time
    if (!utcHour || typeof utcHour !== 'string') return utcHour;
    
    const [hours, minutes] = utcHour.split(':').map(Number);
    if (isNaN(hours) || isNaN(minutes)) return utcHour;
    
    // Create a date object for today with the UTC hour
    const now = new Date();
    const utcDate = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate(), hours, minutes);
    const localDate = new Date(utcDate);
    
    // Format as local hour
    return localDate.toLocaleTimeString('en-US', {
        hour: '2-digit',
        minute: '2-digit',
        hour12: false
    });
}

function formatHash(hash) {
    if (!hash || hash === '-') return '-';
    return hash.substring(0, 8) + '...';
}

function truncatePath(path, maxLength = 40) {
    if (!path) return '';
    if (path.length <= maxLength) return path;
    return '...' + path.substring(path.length - maxLength + 3);
}

function getEventBadge(type) {
    const badges = {
        'Create': { class: 'badge-created', icon: 'fa-plus', label: 'Created' },
        'Modify': { class: 'badge-modified', icon: 'fa-edit', label: 'Modified' },
        'Delete': { class: 'badge-deleted', icon: 'fa-trash', label: 'Deleted' },
        'Rename': { class: 'badge-renamed', icon: 'fa-exchange-alt', label: 'Renamed' }
    };
    
    const badge = badges[type] || { class: 'badge-instant', icon: 'fa-bolt', label: type };
    return `<span class="badge ${badge.class}"><i class="fas ${badge.icon} me-1"></i>${badge.label}</span>`;
}

function getSeverityBadge(severity) {
    const classes = {
        'High': 'badge-high',
        'Medium': 'badge-medium',
        'Low': 'badge-low'
    };
    return `<span class="badge ${classes[severity] || 'badge-low'}">${severity}</span>`;
}

function getSeverityColor(severity) {
    const colors = {
        'High': 'danger',
        'Medium': 'warning',
        'Low': 'info'
    };
    return colors[severity] || 'secondary';
}

function getFileIcon(path) {
    if (!path) return 'fa-file';
    const ext = path.split('.').pop().toLowerCase();
    
    const icons = {
        'php': 'fa-file-code',
        'js': 'fa-file-code',
        'py': 'fa-file-code',
        'json': 'fa-file-code',
        'xml': 'fa-file-code',
        'html': 'fa-file-code',
        'css': 'fa-file-code',
        'pdf': 'fa-file-pdf',
        'doc': 'fa-file-word',
        'docx': 'fa-file-word',
        'xls': 'fa-file-excel',
        'xlsx': 'fa-file-excel',
        'jpg': 'fa-file-image',
        'jpeg': 'fa-file-image',
        'png': 'fa-file-image',
        'gif': 'fa-file-image',
        'zip': 'fa-file-archive',
        'tar': 'fa-file-archive',
        'gz': 'fa-file-archive',
        'exe': 'fa-file-exe',
        'log': 'fa-file-alt',
        'txt': 'fa-file-alt'
    };
    
    return icons[ext] || 'fa-file';
}

function getChangesData(logs) {
    // Count real event types from logs
    const counts = { 'Create': 0, 'Modify': 0, 'Delete': 0, 'Rename': 0 };
    logs.forEach(log => {
        const eventType = log.event_type;
        if (counts.hasOwnProperty(eventType)) {
            counts[eventType]++;
        }
    });
    
    return [counts['Create'], counts['Modify'], counts['Delete'], counts['Rename']];
}

function generateTrendData(period = '24h') {
    const labels = [];
    const data = [];
    
    let points = 12;
    let labelFormat = 'HH:mm';
    
    if (period === '7d') {
        points = 7;
        labelFormat = 'day';
    } else if (period === '30d') {
        points = 10;
        labelFormat = 'date';
    }
    
    for (let i = points - 1; i >= 0; i--) {
        const date = new Date();
        
        if (period === '24h') {
            date.setHours(date.getHours() - i * 2);
            labels.push(date.toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit' }));
        } else if (period === '7d') {
            date.setDate(date.getDate() - i);
            labels.push(date.toLocaleDateString('en-US', { weekday: 'short' }));
        } else {
            date.setDate(date.getDate() - i * 3);
            labels.push(date.toLocaleDateString('en-US', { month: 'short', day: 'numeric' }));
        }
        
        data.push(Math.floor(Math.random() * 8) + 1);
    }
    
    return { labels, data };
}

// ============================================
// UI Actions
// ============================================
function triggerRescan() {
    const btn = event.target.closest('button');
    const originalText = btn.innerHTML;
    
    btn.disabled = true;
    btn.innerHTML = '<span class="loading-spinner"></span> Scanning...';
    
    const statusEl = document.getElementById('scan-status');
    if (statusEl) {
        statusEl.innerHTML = '<span class="loading-spinner me-2"></span>Scanning in progress...';
    }
    
    fetch('/rescan', { method: 'POST' })
        .then(r => r.json())
        .then(data => {
            if (statusEl) {
                statusEl.innerHTML = '<span class="status-dot online me-2"></span>Scan Complete';
            }
            
            setTimeout(() => {
                btn.disabled = false;
                btn.innerHTML = originalText;
                loadDashboardData();
            }, 2000);
        })
        .catch(err => {
            console.error('Scan error:', err);
            if (statusEl) {
                statusEl.innerHTML = '<span class="status-dot bg-danger me-2"></span>Scan Error';
            }
            btn.disabled = false;
            btn.innerHTML = originalText;
        });
}

function filterLogs() {
    const q = document.getElementById('searchInput')?.value || '';
    const type = document.getElementById('typeSelect')?.value || '';
    
    // Build query string
    const params = new URLSearchParams();
    if (q) params.append('q', q);
    if (type) params.append('type', type);
    
    const queryString = params.toString();
    window.location.href = queryString ? `/?${queryString}` : '/';
}

function viewAlertDetails(message) {
    // Could open a modal with alert details
    console.log('View alert:', message);
}

function exportTable(tableId) {
    console.log('Export table:', tableId);
    // Implementation for CSV export
    alert('Export functionality would download the table data as CSV');
}

// ============================================
// Loading States
// ============================================
function showLoadingState() {
    document.body.classList.add('loading');
}

function hideLoadingState() {
    document.body.classList.remove('loading');
}

function updateLastUpdated() {
    const element = document.getElementById('last-updated');
    if (element) {
        element.textContent = new Date().toLocaleTimeString('en-US', {
            hour: '2-digit',
            minute: '2-digit',
            second: '2-digit'
        });
    }
}

// ============================================
// Utility Functions
// ============================================
function debounce(func, wait) {
    let timeout;
    return function executedFunction(...args) {
        const later = () => {
            clearTimeout(timeout);
            func(...args);
        };
        clearTimeout(timeout);
        timeout = setTimeout(later, wait);
    };
}

// Cleanup on page unload
window.addEventListener('beforeunload', () => {
    if (refreshInterval) {
        clearInterval(refreshInterval);
    }
    if (trendRefreshInterval) {
        clearInterval(trendRefreshInterval);
    }
});
