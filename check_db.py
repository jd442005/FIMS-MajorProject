import sys
sys.path.insert(0, r'd:\spare\fims_project(new)')
from backend import db_utils

stats = db_utils.get_stats()
print("Stats:", stats)
print("\nRecent logs:")
for log in db_utils.fetch_recent(10):
    print(f"  {log['event_type']}: {log['file_path']}")
