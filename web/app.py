# web/app.py
import os
import sys
import io
import csv
from datetime import datetime, timedelta
from flask import Flask, render_template, jsonify, request, Response

# Ensure backend folder is importable
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
BACKEND = os.path.join(ROOT, "backend")
sys.path.insert(0, BACKEND)

import backend.db_utils as db_utils

app = Flask(__name__)

# Template helper for event badges
@app.context_processor
def utility_processor():
    def get_event_badge(event_type):
        badges = {
            'Create': ('badge-created', 'fa-plus', 'Created'),
            'Modify': ('badge-modified', 'fa-edit', 'Modified'),
            'Delete': ('badge-deleted', 'fa-trash', 'Deleted'),
            'Rename': ('badge-renamed', 'fa-exchange-alt', 'Renamed')
        }
        cls, icon, label = badges.get(event_type, ('badge-instant', 'fa-bolt', event_type))
        return f'<span class="badge {cls}"><i class="fas {icon} me-1"></i>{label}</span>'
    return dict(get_event_badge=get_event_badge)

@app.route("/")
def index():
    q = request.args.get("q")
    etype = request.args.get("type")
    
    if q or etype:
        logs = db_utils.fetch_logs(q=q, event_type=etype, limit=100)
    else:
        logs = db_utils.fetch_recent(50)
        
    stats = db_utils.get_stats()
    return render_template("index.html", rows=logs, stats=stats, q=q, etype=etype)

@app.route("/export/csv")
def export_csv():
    rows = db_utils.fetch_recent(1000) # get more for export
    if not rows:
        return "No logs found", 404
    
    si = io.StringIO()
    cw = csv.DictWriter(si, fieldnames=rows[0].keys())
    cw.writeheader()
    cw.writerows(rows)
    
    output = si.getvalue()
    return Response(
        output,
        mimetype="text/csv",
        headers={"Content-disposition": "attachment; filename=fims_logs.csv"}
    )

@app.route("/api/logs")
def api_logs():
    limit = int(request.args.get("limit", 200))
    rows = db_utils.fetch_recent(limit)
    return jsonify(rows)

@app.route("/api/alerts")
def api_alerts():
    limit = int(request.args.get("limit", 100))
    rows = db_utils.fetch_alerts(limit)
    # Format alerts for frontend
    formatted = []
    for row in rows:
        formatted.append({
            'timestamp': row['timestamp'],
            'message': row['message'],
            'severity': 'High' if row['level'] in ['WARNING', 'ERROR', 'CRITICAL'] else 'Medium' if row['level'] == 'INFO' else 'Low'
        })
    return jsonify(formatted)

@app.route("/api/alerts/trends")
def api_alert_trends():
    period = request.args.get("period", "12h")  # Default to 12h
    
    # Use UTC time to match database timestamps (backend stores UTC)
    now_utc = datetime.utcnow()
    if period == "7d":
        start_date = now_utc - timedelta(days=7)
        group_by = "date"
    elif period == "30d":
        start_date = now_utc - timedelta(days=30)
        group_by = "date"
    else:  # 12h (default)
        start_date = now_utc - timedelta(hours=12)
        group_by = "hour"
    
    # Fetch alerts from database within date range
    # Use string format that matches database: 'YYYY-MM-DD HH:MM:SS'
    start_str = start_date.strftime('%Y-%m-%d %H:%M:%S')
    with db_utils.get_conn() as con:
        rows = con.execute(
            "SELECT timestamp, level FROM alerts WHERE timestamp >= ? ORDER BY timestamp",
            (start_str,)
        ).fetchall()
    
    # Group alerts by time period (in UTC)
    from collections import defaultdict
    counts = defaultdict(int)
    
    for row in rows:
        ts = row['timestamp']
        if isinstance(ts, str):
            # Parse database timestamp (UTC)
            try:
                dt = datetime.fromisoformat(ts.replace('Z', '+00:00').replace('+00:00', ''))
            except:
                continue
        else:
            dt = ts
        
        if group_by == "hour":
            # Group by UTC hour
            key = dt.strftime("%H:00")
        else:
            # Group by date for 7d/30d view
            key = dt.strftime("%b %d")
        
        counts[key] += 1
    
    # Generate labels and data points
    labels = []
    data = []
    
    if period in ["12h", "24h"]:
        # Generate last 12 hours in UTC
        for i in range(12):
            hour = (now_utc - timedelta(hours=11-i)).strftime("%H:00")
            labels.append(hour)
            data.append(counts.get(hour, 0))
    elif period == "7d":
        # Generate last 7 days
        for i in range(7):
            date = (now_utc - timedelta(days=6-i)).strftime("%b %d")
            labels.append(date)
            data.append(counts.get(date, 0))
    else:  # 30d
        # Generate last 30 days
        for i in range(30):
            date = (now_utc - timedelta(days=29-i)).strftime("%b %d")
            labels.append(date)
            data.append(counts.get(date, 0))
    
    return jsonify({
        'labels': labels,
        'data': data,
        'period': period
    })

@app.route("/rescan", methods=["POST"])
def trigger_rescan():
    import threading
    from backend.app import periodic_verification
    # Run in background to avoid blocking Flask
    threading.Thread(target=periodic_verification).start()
    return jsonify({"status": "success", "message": "Manual re-scan triggered in background."})

@app.route("/alerts")
def alerts():
    rows = db_utils.fetch_alerts(100)
    return render_template("alerts.html", rows=rows)

@app.route("/file")
def file_detail():
    path = request.args.get("path")
    if not path:
        return "Missing ?path=...", 400
    hist = db_utils.file_history(path, limit=500)
    return render_template("file_detail.html", path=path, rows=hist)

if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=5000)
