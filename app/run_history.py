"""Execution histories: seven days for sync, thirty days for DNS audit."""
import json
import sqlite3
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path

RETENTION = 7 * 24 * 60 * 60
DNS_RETENTION = 30 * 24 * 60 * 60
PAGE_SIZE = 50
METRICS = ('extracted', 'deduplicated', 'new_ips', 'total_ips')

class History:
    metrics = METRICS
    keep_manual_unchanged = False
    keep_all_unchanged = False
    retention = RETENTION
    audit_enabled = False

    def __init__(self, path):
        self.path = Path(path)

    def connect(self):
        # Use short-lived connections so monitor and HTTP threads can safely share the DB.
        db = sqlite3.connect(self.path, timeout=5)
        try:
            db.execute(f'''CREATE TABLE IF NOT EXISTS runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT, task TEXT NOT NULL,
                ts REAL NOT NULL, finished TEXT NOT NULL, sync_type TEXT NOT NULL,
                target TEXT NOT NULL, trigger TEXT NOT NULL, result TEXT NOT NULL,
                {", ".join(k+" INTEGER" for k in self.metrics)},
                error TEXT)''')
            db.execute('CREATE INDEX IF NOT EXISTS runs_task_ts ON runs(task, ts DESC, id DESC)')
            db.execute('CREATE INDEX IF NOT EXISTS runs_ts ON runs(ts)')
            if self.audit_enabled and 'ip_details' not in {r[1] for r in db.execute('PRAGMA table_info(runs)')}:
                # Serialize schema migration even when the monitor and UI start together.
                with db:
                    db.execute('BEGIN IMMEDIATE')
                    if 'ip_details' not in {r[1] for r in db.execute('PRAGMA table_info(runs)')}:
                        db.execute('ALTER TABLE runs ADD COLUMN ip_details TEXT')
            return db
        except Exception:
            db.close()
            raise

    def prune(self):
        with closing(self.connect()) as db, db:
            db.execute('DELETE FROM runs WHERE ts <= ?', (time.time()-self.retention,))

    def record(self, task, result, stats, forced=False, error=None, ip_details=None):
        if result == 'unchanged' and not (self.keep_all_unchanged or (self.keep_manual_unchanged and forced)):
            return
        ts = time.time()
        finished = datetime.fromtimestamp(ts).astimezone().isoformat(timespec='seconds')
        with closing(self.connect()) as db, db:
            db.execute('DELETE FROM runs WHERE ts <= ?', (ts-self.retention,))
            cols = ('task','ts','finished','sync_type','target','trigger','result',*self.metrics,'error')
            vals = (task['name'],ts,finished,task.get('sync_type','github'),task['target'],
                    'manual' if forced else 'auto',result,*(stats.get(k) for k in self.metrics),error)
            if self.audit_enabled:
                cols += ('ip_details',)
                vals += (json.dumps(ip_details,ensure_ascii=False) if ip_details is not None else None,)
            db.execute(f"INSERT INTO runs({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})", vals)

    def clear(self, name):
        with closing(self.connect()) as db, db:
            return db.execute('DELETE FROM runs WHERE task=?', (name,)).rowcount

    def page(self, name, page=1):
        with closing(self.connect()) as db, db:
            db.row_factory = sqlite3.Row
            db.execute('DELETE FROM runs WHERE ts <= ?', (time.time()-self.retention,))
            count = db.execute('SELECT COUNT(*) FROM runs WHERE task=?',(name,)).fetchone()[0]
            pages = max(1,(count+PAGE_SIZE-1)//PAGE_SIZE)
            page = min(page,pages)
            rows = db.execute(f'''SELECT id,finished,sync_type,target,trigger,result,
                {','.join(self.metrics)},error{',ip_details' if self.audit_enabled else ''} FROM runs WHERE task=?
                ORDER BY ts DESC,id DESC LIMIT ? OFFSET ?''',(name,PAGE_SIZE,(page-1)*PAGE_SIZE)).fetchall()
            records = [dict(r) for r in rows]
            if self.audit_enabled:
                for row in records:
                    try: row['ip_details'] = json.loads(row['ip_details']) if row['ip_details'] is not None else None
                    except (ValueError,TypeError): row['ip_details'] = None
            return {'records':records,'page':page,'pages':pages,'total':count,'retention_days':self.retention//86400}


DNS_METRICS = ("selected_count", "old_count", "removed", "added", "total")

class DNSHistory(History):
    """Independent database; task names may overlap ordinary sync tasks."""
    metrics = DNS_METRICS
    keep_manual_unchanged = True
    keep_all_unchanged = True
    retention = DNS_RETENTION
    audit_enabled = True
