import sys
sys.path.insert(0, r'd:\spare\fims_project(new)')
from datetime import datetime, timedelta
from backend import db_utils

now = datetime.now()
start_date = now - timedelta(hours=12)
print(f'Current time: {now}')
print(f'Start date: {start_date}')
print(f'Start date ISO: {start_date.isoformat()}')

with db_utils.get_conn() as con:
    # Check timestamp format
    row = con.execute('SELECT timestamp FROM alerts ORDER BY timestamp DESC LIMIT 1').fetchone()
    ts = row['timestamp']
    print(f'\nTimestamp type: {type(ts)}')
    print(f'Timestamp value: {repr(ts)}')
    
    # Get all alerts
    all_rows = con.execute('SELECT timestamp, level FROM alerts ORDER BY timestamp DESC LIMIT 10').fetchall()
    print(f'\nLast 10 alerts:')
    for row in all_rows:
        print(f'  {row["timestamp"]} - {row["level"]}')
    
    # Try string comparison
    start_str = start_date.strftime('%Y-%m-%d %H:%M:%S')
    print(f'\nStart string: {start_str}')
    rows = con.execute(
        'SELECT timestamp, level FROM alerts WHERE timestamp >= ? ORDER BY timestamp',
        (start_str,)
    ).fetchall()
    print(f'Alerts in last 12 hours (string compare): {len(rows)}')
    for row in rows:
        print(f'  {row["timestamp"]} - {row["level"]}')
