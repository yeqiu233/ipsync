"""Durable per-file sync checkpoints; no file contents or connection secrets."""
import contextlib
import hashlib
import json
import os
import sqlite3
import time
from pathlib import Path
import secrets
import main as core

def signature(job):
    values=[job['mode'],job['directory'],job['a'],job['b'],job.get('extra_peers',[])]
    if job['mode']=='oneway' and job.get('extra_targets'):values.append(job['extra_targets'])
    return hashlib.sha256(json.dumps(values,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

class Journal:
    def __init__(self,data,retention=None):
        self.path=Path(data)/'.ipsync-sync-journal.sqlite3'
        self.retention=retention or (lambda:30*86400)
        if self.path.is_symlink():raise core.SyncError('同步事务日志路径无效')
        with self.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS runs (job TEXT PRIMARY KEY, run TEXT NOT NULL, signature TEXT NOT NULL, started REAL NOT NULL, ended REAL);
                CREATE TABLE IF NOT EXISTS checkpoints (job TEXT NOT NULL, run TEXT NOT NULL, path TEXT NOT NULL, value TEXT, PRIMARY KEY(job,run,path));
                CREATE TABLE IF NOT EXISTS scan_cache (job TEXT PRIMARY KEY, generation TEXT NOT NULL, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS scan_entries (job TEXT NOT NULL, side TEXT NOT NULL, path TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY(job,side,path));
                CREATE TABLE IF NOT EXISTS stages (job TEXT NOT NULL, path TEXT PRIMARY KEY, device TEXT NOT NULL, inode TEXT NOT NULL, created REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS recovery (job TEXT PRIMARY KEY, run TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY AUTOINCREMENT, job TEXT NOT NULL, run TEXT NOT NULL, signature TEXT NOT NULL, ts REAL NOT NULL, path TEXT NOT NULL, operation TEXT NOT NULL, state TEXT NOT NULL, error TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS events_job ON events(job,id);
                CREATE INDEX IF NOT EXISTS events_time ON events(ts);
                CREATE INDEX IF NOT EXISTS events_run_path ON events(job,run,path,operation,state,ts);
            """)
        if os.name!='nt':os.chmod(self.path,0o600)

    @contextlib.contextmanager
    def db(self):
        con=sqlite3.connect(self.path,timeout=30)
        try:
            con.execute('PRAGMA synchronous=FULL')
            with con:yield con
        finally:con.close()

    def load_cache(self,job,generation):
        with self.db() as db:
            row=db.execute('SELECT payload FROM scan_cache WHERE job=? AND generation=?',(job,generation)).fetchone()
            if not row:return {}
            meta=json.loads(row[0])
            if not isinstance(meta,list):return meta
            caches={side:{} for side in meta}
            for side,path,value in db.execute('SELECT side,path,value FROM scan_entries WHERE job=?',(job,)):
                if side not in caches:raise core.SyncError('扫描索引格式异常')
                caches[side][path]=json.loads(value)
        result={k:caches[k] for k in ('index_a','index_b') if k in caches}
        groups=[caches[k] for k in sorted(caches) if k.startswith('group:')]
        if groups:result['group_indexes']=groups
        return result

    def store_cache(self,job,generation,payload):
        with self.db() as db:
            caches={k:v for k,v in payload.items() if k in ('index_a','index_b')}
            caches.update({'group:'+str(i):v for i,v in enumerate(payload.get('group_indexes',[]))})
            db.execute('DELETE FROM scan_entries WHERE job=?',(job,))
            db.executemany('INSERT INTO scan_entries VALUES(?,?,?,?)',((job,side,path,json.dumps(value,ensure_ascii=False,separators=(',',':'))) for side,rows in caches.items() for path,value in rows.items()))
            db.execute('INSERT OR REPLACE INTO scan_cache VALUES(?,?,?)',(job,generation,json.dumps(list(caches))))

    def forget_cache(self,job):
        with self.db() as db:
            db.execute('DELETE FROM scan_cache WHERE job=?',(job,))
            db.execute('DELETE FROM scan_entries WHERE job=?',(job,))

    def register_stage(self,job,path,st):
        with self.db() as db:db.execute('INSERT INTO stages VALUES(?,?,?,?,?)',(job,str(path),str(st.st_dev),str(st.st_ino),time.time()))

    def forget_stage(self,path):
        with self.db() as db:db.execute('DELETE FROM stages WHERE path=?',(str(path),))

    def old_stages(self,job,age=86400):
        with self.db() as db:return db.execute('SELECT path,device,inode FROM stages WHERE job=? AND created<=?',(job,time.time()-age)).fetchall()

    def recovery_safe(self,job,run):
        with self.db() as db:
            return bool(db.execute('SELECT 1 FROM recovery WHERE job=? AND run=?',(job,run)).fetchone()) and not db.execute('SELECT 1 FROM events WHERE job=? AND run=? LIMIT 1',(job,run)).fetchone() and not db.execute('SELECT 1 FROM checkpoints WHERE job=? AND run=? LIMIT 1',(job,run)).fetchone()

    def disable_recovery(self,job,run):
        with self.db() as db:db.execute('DELETE FROM recovery WHERE job=? AND run=?',(job,run))

    def begin(self,job):
        ident=job['id'];run=secrets.token_hex(16);now=time.time()
        with self.db() as db:
            row=db.execute('SELECT ended FROM runs WHERE job=?',(ident,)).fetchone()
            if row and row[0] is None:raise core.SyncError('存在未恢复的同步事务，请重启服务核对')
            db.execute('DELETE FROM checkpoints WHERE job=?',(ident,))
            db.execute('INSERT OR REPLACE INTO runs VALUES(?,?,?,?,NULL)',(ident,run,signature(job),now))
            db.execute('DELETE FROM recovery WHERE job=?',(ident,))
            if job.get('_recoverable'):db.execute('INSERT INTO recovery VALUES(?,?)',(ident,run))
            db.execute('DELETE FROM events WHERE ts<?',(now-self.retention(),))
            db.execute('DELETE FROM events WHERE job=? AND id < COALESCE((SELECT id FROM events WHERE job=? ORDER BY id DESC LIMIT 1 OFFSET 99999),0)',(ident,ident))
        return run

    def event(self,job,run,path,operation,state,error=''):
        with self.db() as db:
            db.execute('INSERT INTO events(job,run,signature,ts,path,operation,state,error) SELECT job,run,signature,?,?,?,?,? FROM runs WHERE job=? AND run=?',
                       (time.time(),path,operation,state,error[:500],job,run))

    def checkpoint(self,job,run,path,value):
        with self.db() as db:
            db.execute('INSERT OR REPLACE INTO checkpoints VALUES(?,?,?,?)',
                       (job,run,path,json.dumps(value) if value is not None else None))

    def finish(self,job,run):
        with self.db() as db:
            db.execute('UPDATE runs SET ended=? WHERE job=? AND run=?',(time.time(),job,run))
            db.execute('DELETE FROM recovery WHERE job=? AND run=?',(job,run))
            db.execute('DELETE FROM checkpoints WHERE job=? AND run=?',(job,run))

    def interrupted(self):
        with self.db() as db:
            out=[]
            for job,run,sig in db.execute('SELECT job,run,signature FROM runs WHERE ended IS NULL').fetchall():
                changes={p:json.loads(v) if v is not None else None for p,v in db.execute('SELECT path,value FROM checkpoints WHERE job=? AND run=?',(job,run))}
                out.append((job,run,sig,changes))
            return out

    def details(self,job,page=1,failed=False):
        with self.db() as db:
            db.execute('DELETE FROM events WHERE ts<?',(time.time()-self.retention(),))
            where='job=?'+(" AND state='error'" if failed else '')
            total=db.execute('SELECT count(*) FROM events WHERE '+where,(job,)).fetchone()[0]
            pages=max(1,(total+99)//100);page=min(max(1,page),pages)
            rows=[dict(zip(('id','run','time','path','operation','state','error','elapsed'),x)) for x in db.execute(
                'SELECT id,run,ts,path,operation,state,error, CASE WHEN state IN (\'success\',\'error\') THEN ts-(SELECT MAX(r.ts) FROM events r WHERE r.job=events.job AND r.run=events.run AND r.path=events.path AND r.operation=events.operation AND r.state=\'running\' AND r.id<events.id) END FROM events WHERE '+where+' ORDER BY id DESC LIMIT 100 OFFSET ?',(job,(page-1)*100))]
        return {'rows':rows,'total':total,'page':page,'pages':pages}

    def failure(self,job,ident):
        with self.db() as db:
            row=db.execute("SELECT path,operation FROM events WHERE job=? AND signature=? AND id=? AND state='error'",(job['id'],signature(job),ident)).fetchone()
        if not row:raise core.SyncError('失败记录已不存在')
        return row
