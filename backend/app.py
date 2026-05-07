# backend/app.py
import os
import time
import hashlib
import fnmatch
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler, FileCreatedEvent, FileModifiedEvent, FileDeletedEvent, FileMovedEvent
from dotenv import load_dotenv
from datetime import datetime
import threading
import psutil

# load .env from project root
load_dotenv(os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env"))

# required env
MONITOR_PATH = os.getenv("MONITOR_PATH")
SCHED_INTERVAL_MIN = int(os.getenv("SCHED_INTERVAL_MIN", "60"))  # periodic verification minutes
EXCLUDE_PATTERNS = [p.strip() for p in os.getenv("EXCLUDE_PATTERNS", "").split(",") if p.strip()]

if not MONITOR_PATH:
    raise ValueError("MONITOR_PATH is not set in .env (see .env.example)")

# ensure absolute path and normalize
MONITOR_PATH = os.path.abspath(os.path.expandvars(MONITOR_PATH))

# backend modules
from . import db_utils
from . import alerts
from . import algorithms
from typing import Optional

# Global to track events for adaptive polling
RECENT_EVENTS_COUNT = 0
RECENT_EVENTS_LOCK = threading.Lock()

# Track pending modification verifications to avoid duplicates
PENDING_MODIFICATIONS = {}
PENDING_LOCK = threading.Lock()

def increment_event_count():
    global RECENT_EVENTS_COUNT
    with RECENT_EVENTS_LOCK:
        RECENT_EVENTS_COUNT += 1

def get_and_reset_event_count():
    global RECENT_EVENTS_COUNT
    with RECENT_EVENTS_LOCK:
        count = RECENT_EVENTS_COUNT
        RECENT_EVENTS_COUNT = 0
        return count

# DB path used inside db_utils
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

def should_exclude(path: str, allow_temp: bool = False) -> bool:
    """Checks if a file or directory matches any exclusion pattern."""
    basename = os.path.basename(path)
    
    # Special case: don't exclude common temp patterns if we want to detect instant changes
    if allow_temp:
        temp_triggers = [".tmp", ".swp", ".swo", ".bak", "~$"]
        if any(basename.endswith(t) or basename.startswith(t) for t in temp_triggers):
            return False

    for pattern in EXCLUDE_PATTERNS:
        # Check both filename and extension patterns
        if fnmatch.fnmatch(basename, pattern) or fnmatch.fnmatch(path, f"*/{pattern}/*"):
            return True
        if pattern.startswith(".") and path.endswith(pattern):
            return True
    return False

def get_modifying_process(file_path: str) -> Optional[dict]:
    """Identify the process currently accessing the file."""
    abs_path = os.path.abspath(file_path)
    for proc in psutil.process_iter(['pid', 'name']):
        try:
            # We check open_files() but be aware that it might not be exhaustive
            # due to permission or quick open/close.
            for f in proc.open_files():
                if os.path.abspath(f.path) == abs_path:
                    return proc.info
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return None

def sha256_of_file(path: str, chunk_size: int = 1024 * 1024, retries: int = 3, delay: float = 0.5) -> Optional[str]:
    for i in range(retries):
        try:
            if not os.path.exists(path) or os.path.isdir(path):
                return None
            h = hashlib.sha256()
            with open(path, "rb") as f:
                while True:
                    data = f.read(chunk_size)
                    if not data:
                        break
                    h.update(data)
            return h.hexdigest()
        except (PermissionError, IOError) as e:
            # File might be locked by another process (common on Windows)
            if i < retries - 1:
                time.sleep(delay)
                continue
            print(f"[Error] Could not read file {path} after {retries} attempts: {e}")
            return None
        except Exception as e:
            print(f"[Error] Unexpected error hashing file {path}: {e}")
            return None
    return None

class FIMEventHandler(FileSystemEventHandler):
    def _is_in_monitored(self, path: str) -> bool:
        # ensure path is inside monitored path(s)
        try:
            return os.path.commonpath([MONITOR_PATH, os.path.abspath(path)]) == MONITOR_PATH
        except Exception:
            return True

    def on_created(self, event: FileCreatedEvent):
        if event.is_directory: return
        path = os.path.abspath(event.src_path)
        # Check with allow_temp=True for instant detection support
        if not self._is_in_monitored(path) or should_exclude(path, allow_temp=True): return
        increment_event_count()
        
        # Detection of temp files which are signs of modification in progress
        is_temp = any(path.endswith(t) or "~$" in path for t in [".tmp", ".swp", ".swo", ".bak", "~"])
        
        new_hash = sha256_of_file(path)
        criticality = algorithms.get_file_criticality_score(path)
        
        if is_temp:
            classification = algorithms.classify_instant_change(path, criticality, "Temp File")
            event_id = db_utils.insert_log("Temp File Created", path, new_hash=new_hash, classification=classification)
            alerts.alert("INFO", f"Instant Detection: Temp file created {path} (Modification likely in progress)", file_path=path, event_id=event_id)
            return

        classification = algorithms.classify_change(path, criticality)
        db_utils.upsert_baseline(path, new_hash, datetime.utcnow().isoformat(), criticality_score=criticality)
        event_id = db_utils.insert_log("Create", path, old_hash=None, new_hash=new_hash, classification=classification)
        alerts.alert("INFO", f"File created: {path} (Class: {classification})", file_path=path, event_id=event_id)

    def _verify_modification(self, path: str, baseline: dict, parent_event_id: Optional[int] = None):
        """Background thread to verify the modification once the file is released."""
        # Short wait to let the OS/App finish the write
        time.sleep(1.0)
        
        old = baseline["hash"] if baseline else None
        criticality = baseline["criticality_score"] if baseline else algorithms.get_file_criticality_score(path)
        
        new = sha256_of_file(path)
        
        if new and new != old:
            increment_event_count()
            classification = algorithms.classify_change(path, criticality)
            db_utils.upsert_baseline(path, new, datetime.utcnow().isoformat(), criticality_score=criticality)
            event_id = db_utils.insert_log("Modify", path, old_hash=old, new_hash=new, classification=classification)
            alerts.alert("INFO", f"File modified (Verified): {path} (Class: {classification})", file_path=path, event_id=event_id)
            print(f"Verified modification for {path} (Hash changed)")
        elif new == old:
            print(f"Modification verify: {path} has same hash (metadata only or undone)")
        
        with PENDING_LOCK:
            if path in PENDING_MODIFICATIONS:
                del PENDING_MODIFICATIONS[path]

    def on_modified(self, event: FileModifiedEvent):
        if event.is_directory: return
        path = os.path.abspath(event.src_path)
        if not self._is_in_monitored(path) or should_exclude(path): return
        
        with PENDING_LOCK:
            if path in PENDING_MODIFICATIONS:
                # Still waiting for a previous modification event on this file
                return
            PENDING_MODIFICATIONS[path] = time.time()
        
        # Identification of the process (Instant detection)
        proc = get_modifying_process(path)
        proc_str = f" by {proc['name']} (PID: {proc['pid']})" if proc else " by Unknown Process"
        
        print(f"Instant detection: {path} is being modified{proc_str}...")
        
        # Log the detection instantly even before hashing is complete
        baseline = db_utils.get_baseline(path)
        criticality = baseline["criticality_score"] if baseline else algorithms.get_file_criticality_score(path)
        
        # Use algorithms for instant detection classification
        classification = algorithms.classify_instant_change(path, criticality, "Modification Detected")
        
        # Insert a preliminary log for instant detection
        event_id = db_utils.insert_log("Modification Detected", path, classification=classification)
        alerts.alert("INFO", f"INSTANT DETECTION: {path} is being modified{proc_str}", file_path=path, event_id=event_id)
        
        # Start background verification to capture the hash change as soon as it's saved/released
        t = threading.Thread(target=self._verify_modification, args=(path, baseline, event_id), daemon=True)
        t.start()

    def on_deleted(self, event: FileDeletedEvent):
        if event.is_directory: return
        path = os.path.abspath(event.src_path)
        if not self._is_in_monitored(path) or should_exclude(path): return
        increment_event_count()
        
        baseline = db_utils.get_baseline(path)
        old = baseline["hash"] if baseline else None
        criticality = baseline["criticality_score"] if baseline else algorithms.get_file_criticality_score(path)
        classification = algorithms.classify_change(path, criticality)
        
        db_utils.mark_deleted(path, datetime.utcnow().isoformat())
        event_id = db_utils.insert_log("Delete", path, old_hash=old, new_hash=None, classification=classification)
        alerts.alert("WARNING", f"File deleted: {path} (Class: {classification})", file_path=path, event_id=event_id)

    def on_moved(self, event: FileMovedEvent):
        if event.is_directory: return
        old_path = os.path.abspath(event.src_path)
        new_path = os.path.abspath(event.dest_path)
        if not self._is_in_monitored(new_path) or should_exclude(new_path): return
        increment_event_count()
        
        baseline = db_utils.get_baseline(old_path)
        old_hash = baseline["hash"] if baseline else None
        criticality = baseline["criticality_score"] if baseline else algorithms.get_file_criticality_score(new_path)
        classification = algorithms.classify_change(new_path, criticality)
        
        db_utils.rename_baseline_path(old_path, new_path, datetime.utcnow().isoformat())
        event_id = db_utils.insert_log("Rename", new_path, old_hash=old_hash, new_hash=old_hash, old_path=old_path, new_path=new_path, classification=classification)
        alerts.alert("INFO", f"File renamed: {old_path} -> {new_path} (Class: {classification})", file_path=new_path, event_id=event_id)

def periodic_verification():
    # full discovery and verification across MONITOR_PATH; runs in background thread
    print("[Scheduler] Running periodic verification...")
    now = datetime.utcnow().isoformat()
    seen = set()

    for base, dirs, files in os.walk(MONITOR_PATH):
        # Exclude directories in-place to optimize os.walk
        dirs[:] = [d for d in dirs if not should_exclude(os.path.join(base, d))]
        
        for fname in files:
            path = os.path.join(base, fname)
            if should_exclude(path): continue
            
            seen.add(path)
            new_hash = sha256_of_file(path)
            baseline = db_utils.get_baseline(path)
            old_hash = baseline["hash"] if baseline else None
            criticality = baseline["criticality_score"] if baseline else algorithms.get_file_criticality_score(path)
            
            if old_hash is None:
                # New file discovered during polling (possible event loss or just first run)
                classification = algorithms.classify_change(path, criticality)
                db_utils.upsert_baseline(path, new_hash, now, criticality_score=criticality)
                event_id = db_utils.insert_log("Create", path, old_hash=None, new_hash=new_hash, classification=classification)
                alerts.alert("INFO", f"[Scheduler] New file discovered: {path}", file_path=path, event_id=event_id)
            elif new_hash and new_hash != old_hash:
                # Hash mismatch during polling = Event Loss Recovery
                classification = algorithms.classify_change(path, criticality)
                db_utils.upsert_baseline(path, new_hash, now, criticality_score=criticality)
                # Using "Event Loss Recovery" as event type
                event_id = db_utils.insert_log("Event Loss Recovery", path, old_hash=old_hash, new_hash=new_hash, classification=classification)
                alerts.alert("WARNING", f"[Scheduler] Event Loss Detected! File modified without real-time event: {path}", file_path=path, event_id=event_id)

    # detect deletions
    with db_utils.get_conn() as con:
        rows = con.execute("SELECT file_path FROM file_baseline WHERE is_deleted=0").fetchall()
    for r in rows:
        p = r["file_path"]
        if p not in seen and not os.path.exists(p):
            db_utils.mark_deleted(p, now)
            event_id = db_utils.insert_log("Delete", p, old_hash=None, new_hash=None)
            alerts.alert("WARNING", f"[Scheduler] File deleted: {p}", file_path=p, event_id=event_id)

def start_scheduler(initial_interval_seconds: float):
    def loop():
        current_interval = initial_interval_seconds
        while True:
            time.sleep(current_interval)
            try:
                # 1. Run Verification (which detects event loss)
                periodic_verification()
                
                # 2. Get event count since last run for adaptive polling
                event_count = get_and_reset_event_count()
                
                # 3. Calculate next interval
                old_interval = current_interval
                current_interval = algorithms.calculate_polling_interval(current_interval, event_count)
                
                if current_interval != old_interval:
                    print(f"[Scheduler] Adaptive interval adjusted: {old_interval:.1f}s -> {current_interval:.1f}s")
                    
            except Exception as e:
                print("[Scheduler] Exception:", e)
    t = threading.Thread(target=loop, daemon=True)
    t.start()
    print(f"[Scheduler] Started: adaptive interval (starts at {initial_interval_seconds}s)")

def handle_monitor():
    """Detects files currently opened for writing by any process in the monitored path."""
    print(f"✅ In-Flight Monitor started for: {MONITOR_PATH}")
    while True:
        try:
            # We use process_iter for cross-platform handle detection
            for proc in psutil.process_iter(['pid', 'name']):
                try:
                    # Only check processes that are likely to modify files
                    if proc.info['name'] in ["System", "Idle", "svchost.exe"]: continue
                    
                    for f in proc.open_files():
                        p = os.path.abspath(f.path)
                        # Check if file is in MONITORED path and not excluded
                        if p.startswith(MONITOR_PATH) and not should_exclude(p, allow_temp=True):
                            with PENDING_LOCK:
                                # We check if it's already in pending to avoid redundant alerts
                                if p not in PENDING_MODIFICATIONS:
                                    # Debounce based on last-alert time to avoid spam
                                    PENDING_MODIFICATIONS[p] = time.time()
                                    
                                    criticality = algorithms.get_file_criticality_score(p)
                                    classification = algorithms.classify_instant_change(p, criticality, "In-Flight")
                                    
                                    print(f"In-Flight Modification: {p} is currently OPEN by {proc.info['name']}")
                                    event_id = db_utils.insert_log("In-Flight Modification", p, classification=classification)
                                    alerts.alert("WARNING", f"In-Flight Modification: {p} is currently OPEN by {proc.info['name']} (PID: {proc.info['pid']})", file_path=p, event_id=event_id)
                except (psutil.AccessDenied, psutil.NoSuchProcess):
                    continue
        except Exception as e:
            # Ignore transient errors in handle monitoring
            pass
        time.sleep(3.0) 

# File state tracking for polling-based detection
FILE_STATE_CACHE = {}
FILE_STATE_LOCK = threading.Lock()

def get_file_state(path):
    """Get current file state (hash and mtime)."""
    try:
        # Skip if file is a OneDrive placeholder (not fully synced)
        if os.name == 'nt':
            import ctypes
            FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS = 0x00400000
            FILE_ATTRIBUTE_RECALL_ON_OPEN = 0x00040000
            FILE_ATTRIBUTE_OFFLINE = 0x00001000
            try:
                attrs = ctypes.windll.kernel32.GetFileAttributesW(path)
                if attrs != -1:
                    # Check if file is a cloud placeholder
                    if attrs & (FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS | FILE_ATTRIBUTE_RECALL_ON_OPEN | FILE_ATTRIBUTE_OFFLINE):
                        return None  # Skip cloud-only files
            except:
                pass
        
        stat = os.stat(path)
        # Skip symlinks and special files
        if not os.path.isfile(path) or os.path.islink(path):
            return None
            
        file_hash = sha256_of_file(path)
        return {
            'hash': file_hash,
            'mtime': stat.st_mtime,
            'size': stat.st_size
        }
    except (OSError, IOError, PermissionError):
        return None

def polling_monitor_loop(interval=2.0):
    """Polling-based file monitoring that works reliably on all platforms."""
    print(f"✅ Polling monitor started (interval: {interval}s)")
    
    while True:
        try:
            current_files = set()
            
            # Walk through monitored directory
            for base, dirs, files in os.walk(MONITOR_PATH):
                # Exclude directories in-place
                dirs[:] = [d for d in dirs if not should_exclude(os.path.join(base, d))]
                
                for fname in files:
                    path = os.path.join(base, fname)
                    if should_exclude(path):
                        continue
                    
                    current_files.add(path)
                    state = get_file_state(path)
                    
                    if state is None:
                        continue
                    
                    with FILE_STATE_LOCK:
                        if path in FILE_STATE_CACHE:
                            cached = FILE_STATE_CACHE[path]
                            # Check for modification
                            if cached['hash'] != state['hash']:
                                print(f"[Polling] Detected modification: {path}")
                                handle_file_change('Modify', path, cached['hash'], state['hash'])
                                FILE_STATE_CACHE[path] = state
                        else:
                            # New file detected
                            print(f"[Polling] Detected new file: {path}")
                            handle_file_change('Create', path, None, state['hash'])
                            FILE_STATE_CACHE[path] = state
                
                # Check for deleted files
                with FILE_STATE_LOCK:
                    cached_files = set(FILE_STATE_CACHE.keys())
                    deleted = cached_files - current_files
                    for path in deleted:
                        if os.path.exists(path):
                            continue
                        print(f"[Polling] Detected deletion: {path}")
                        cached = FILE_STATE_CACHE[path]
                        handle_file_change('Delete', path, cached['hash'], None)
                        del FILE_STATE_CACHE[path]
            
            time.sleep(interval)
            
        except Exception as e:
            print(f"[Polling Monitor] Error: {e}")
            time.sleep(interval)

def handle_file_change(event_type, path, old_hash, new_hash):
    """Handle detected file changes and log them."""
    criticality = algorithms.get_file_criticality_score(path)
    
    if event_type == 'Create':
        classification = algorithms.classify_change(path, criticality)
        db_utils.upsert_baseline(path, new_hash, datetime.utcnow().isoformat(), criticality_score=criticality)
        event_id = db_utils.insert_log("Create", path, old_hash=None, new_hash=new_hash, classification=classification)
        alerts.alert("INFO", f"File created: {path} (Class: {classification})", file_path=path, event_id=event_id)
        
    elif event_type == 'Modify':
        classification = algorithms.classify_change(path, criticality)
        db_utils.upsert_baseline(path, new_hash, datetime.utcnow().isoformat(), criticality_score=criticality)
        event_id = db_utils.insert_log("Modify", path, old_hash=old_hash, new_hash=new_hash, classification=classification)
        alerts.alert("INFO", f"File modified: {path} (Class: {classification})", file_path=path, event_id=event_id)
        
    elif event_type == 'Delete':
        classification = algorithms.classify_change(path, criticality)
        db_utils.mark_deleted(path, datetime.utcnow().isoformat())
        event_id = db_utils.insert_log("Delete", path, old_hash=old_hash, new_hash=None, classification=classification)
        alerts.alert("WARNING", f"File deleted: {path} (Class: {classification})", file_path=path, event_id=event_id)

def initialize_file_cache():
    """Initialize the file state cache with current files."""
    print("[Polling] Initializing file cache...")
    count = 0
    for base, dirs, files in os.walk(MONITOR_PATH):
        dirs[:] = [d for d in dirs if not should_exclude(os.path.join(base, d))]
        for fname in files:
            path = os.path.join(base, fname)
            if should_exclude(path):
                continue
            state = get_file_state(path)
            if state:
                FILE_STATE_CACHE[path] = state
                count += 1
    print(f"[Polling] Cached {count} files")

def start_monitor():
    db_utils.init_db()
    
    # Initialize file cache for polling monitor
    initialize_file_cache()
    
    # Start polling-based monitor (reliable on Windows)
    # Use 1 second interval for faster detection
    t_polling = threading.Thread(target=polling_monitor_loop, args=(1.0,), daemon=True)
    t_polling.start()
    
    # Try to start watchdog observer as backup (may not work on all Windows setups)
    try:
        handler = FIMEventHandler()
        observer = Observer()
        observer.schedule(handler, path=MONITOR_PATH, recursive=True)
        observer.start()
        print("✅ Watchdog observer started (backup)")
    except Exception as e:
        print(f"[Watchdog] Could not start: {e}")
        observer = None
    
    # Start handle monitor for "instant" detection
    t_handle = threading.Thread(target=handle_monitor, daemon=True)
    t_handle.start()
    
    # Start periodic verification scheduler
    if SCHED_INTERVAL_MIN > 0:
        start_scheduler(SCHED_INTERVAL_MIN * 60.0)
    
    print("✅ FIMS monitor started. Watching:", MONITOR_PATH)
    print("   - Polling monitor: Active (1s interval)")
    print("   - Handle monitor: Active")
    print("   - Periodic verification: Active")
    
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n[Shutdown] Stopping monitor...")
        if observer:
            observer.stop()
            observer.join()

if __name__ == "__main__":
    start_monitor()
