# backend/algorithms.py
import os
import psutil
import datetime
from typing import Dict, List, Any

# 1. Adaptive Polling Interval Algorithm
def calculate_polling_interval(current_interval: float, event_count: int, max_interval: float = 300, min_interval: float = 10) -> float:
    """
    Dynamically adjust polling interval based on file activity rate and system CPU usage.
    High activity or low CPU usage leads to more frequent polling.
    Low activity or high CPU usage leads to less frequent polling.
    """
    cpu_usage = psutil.cpu_percent()
    
    # Base adjustments based on activity
    if event_count > 10:
        new_interval = current_interval * 0.8  # Increase frequency
    elif event_count == 0:
        new_interval = current_interval * 1.2  # Decrease frequency
    else:
        new_interval = current_interval
    
    # System CPU usage constraint
    if cpu_usage > 80:
        new_interval = max(new_interval, current_interval * 1.5)  # Back off
    elif cpu_usage < 20:
        new_interval = min(new_interval, current_interval * 0.9)  # More aggressive
        
    # Clamp results
    return max(min(new_interval, max_interval), min_interval)


# 2. File Criticality Scoring Algorithm
def get_file_criticality_score(file_path: str, access_count: int = 0) -> float:
    """
    Assign a risk score (0-100) based on file type, location, and access frequency.
    """
    score = 0
    
    # Path/Location Score
    critical_paths = ["/etc/", "C:\\Windows\\System32", ".env", "config", "database", "backend"]
    for path in critical_paths:
        if path.lower() in file_path.lower():
            score += 40
            break
            
    # File Extension Score
    critical_exts = [".py", ".exe", ".dll", ".sh", ".env", ".yaml", ".json", ".db", ".sqlite"]
    _, ext = os.path.splitext(file_path)
    if ext.lower() in critical_exts:
        score += 30
        
    # Access Frequency (Impact)
    score += min(access_count * 2, 30)
    
    return min(score, 100)


# 3. Change Classification Algorithm
def classify_change(file_path: str, criticality_score: float, user_role: str = "unknown", timestamp: datetime.datetime = None) -> str:
    """
    Classify file changes into benign, suspicious, or malicious based on:
    - User Role
    - Timestamp (working hours)
    - File Criticality
    """
    if timestamp is None:
        timestamp = datetime.datetime.now()
        
    hour = timestamp.hour
    is_working_hours = 9 <= hour <= 18
    
    # Malicious classification
    if criticality_score > 80 and (not is_working_hours or user_role != "admin"):
        return "Malicious"
    
    # Suspicious classification
    if criticality_score > 50 and not is_working_hours:
        return "Suspicious"
    if user_role == "unknown" and criticality_score > 30:
        return "Suspicious"
        
    # Default to benign
    return "Benign"


# 4. Event-Loss Recovery Algorithm logic (integrated in app.py)
def detect_event_loss(current_hash: str, baseline_hash: str, event_occurred: bool) -> bool:
    """
    Detect missed file events by comparing stored hash with current hash.
    Triggers recovery logging if mismatch occurs without a real-time event.
    """
    if current_hash != baseline_hash and not event_occurred:
        return True
    return False

# 5. Instant Detection Logic
def classify_instant_change(file_path: str, criticality_score: float, event_type: str) -> str:
    """
    Classify modification events that are detected instantly (pre-save).
    """
    if criticality_score > 80:
        return "Critical: Instant"
    if "Temp" in event_type or "In-Flight" in event_type:
        return "Suspicious"
    return "Benign: In-Progress"
