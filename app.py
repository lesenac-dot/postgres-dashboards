"""Postgres Dashboards terminal monitor."""
from __future__ import annotations
import argparse, asyncio, logging, os, sys, tempfile, time
from pathlib import Path
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.widgets import ContentSwitcher, DataTable, Footer, Header, Static
from core.config import AppConfig
from core.connection_manager import ConnectionManager
from core.version import __version__
from widgets.dashboard import DashboardPanel

# psycopg async requires a selector-based loop on Windows. Textual creates its
# event loop later in App.run(), so the policy must be selected at import time.
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

logging.basicConfig(level=logging.INFO, handlers=[logging.FileHandler(Path(tempfile.gettempdir()) / "postgres_dashboards.log")])

QUERIES = {
"sessions": """SELECT pid,usename,datname,application_name,client_addr::text,state,wait_event_type,wait_event,
 now()-query_start AS query_age,left(regexp_replace(query,E'[\\n\\r\\t]+',' ','g'),100) AS query
 FROM pg_stat_activity WHERE pid<>pg_backend_pid() ORDER BY query_start NULLS LAST""",
"queries": """SELECT pid,usename,datname,now()-query_start AS duration,state,wait_event,
 left(regexp_replace(query,E'[\\n\\r\\t]+',' ','g'),140) AS query FROM pg_stat_activity
 WHERE state<>'idle' AND pid<>pg_backend_pid() ORDER BY query_start NULLS LAST LIMIT 100""",
"locks": """SELECT blocked.pid blocked_pid,blocked.usename blocked_user,blocker.pid blocker_pid,
 blocker.usename blocker_user,blocked.wait_event,now()-blocked.query_start waiting,left(blocked.query,90) blocked_query
 FROM pg_stat_activity blocked JOIN pg_locks bl ON bl.pid=blocked.pid AND NOT bl.granted
 JOIN pg_locks kl ON kl.locktype=bl.locktype AND kl.database IS NOT DISTINCT FROM bl.database
 AND kl.relation IS NOT DISTINCT FROM bl.relation AND kl.page IS NOT DISTINCT FROM bl.page
 AND kl.tuple IS NOT DISTINCT FROM bl.tuple AND kl.transactionid IS NOT DISTINCT FROM bl.transactionid
 AND kl.classid IS NOT DISTINCT FROM bl.classid AND kl.objid IS NOT DISTINCT FROM bl.objid
 AND kl.objsubid IS NOT DISTINCT FROM bl.objsubid AND kl.granted JOIN pg_stat_activity blocker ON blocker.pid=kl.pid
 WHERE blocker.pid<>blocked.pid""",
"wait_events": """SELECT COALESCE(wait_event_type,'CPU') wait_event_type,COALESCE(wait_event,'On CPU') wait_event,
 count(*) sessions FROM pg_stat_activity WHERE state='active' AND pid<>pg_backend_pid()
 GROUP BY wait_event_type,wait_event ORDER BY count(*) DESC""",
"databases": """SELECT datname,numbackends,xact_commit,xact_rollback,blks_read,blks_hit,tup_returned,tup_fetched,
 tup_inserted,tup_updated,tup_deleted,pg_size_pretty(pg_database_size(datname)) size
 FROM pg_stat_database WHERE datname IS NOT NULL ORDER BY pg_database_size(datname) DESC""",
"replication": """SELECT pid,usename,application_name,client_addr::text,state,sync_state,sent_lsn::text,
 write_lsn::text,flush_lsn::text,replay_lsn::text,pg_size_pretty(pg_wal_lsn_diff(sent_lsn,replay_lsn)) replay_lag,
 write_lag,flush_lag,replay_lag AS replay_time FROM pg_stat_replication ORDER BY application_name""",
"slots": """SELECT slot_name,slot_type,database,active,active_pid,restart_lsn::text,confirmed_flush_lsn::text,
 wal_status,safe_wal_size FROM pg_replication_slots ORDER BY slot_name""",
"top_sql": """SELECT queryid,calls,round(total_exec_time::numeric,1) total_ms,round(mean_exec_time::numeric,2) mean_ms,
 rows,shared_blks_hit,shared_blks_read,temp_blks_written,round(wal_bytes::numeric/1048576,2) wal_mb,
 left(regexp_replace(query,E'[\\n\\r\\t]+',' ','g'),140) query FROM pg_stat_statements
 ORDER BY total_exec_time DESC LIMIT 100""",
"long_tx": """SELECT pid,usename,datname,application_name,client_addr::text,state,now()-xact_start transaction_age,
 now()-query_start query_age,wait_event_type,wait_event,left(query,120) query FROM pg_stat_activity
 WHERE xact_start IS NOT NULL AND pid<>pg_backend_pid() ORDER BY xact_start LIMIT 100""",
"tables": """SELECT schemaname,relname table_name,n_live_tup,n_dead_tup,
 round(100.0*n_dead_tup/GREATEST(n_live_tup+n_dead_tup,1),2) dead_pct,seq_scan,idx_scan,n_tup_ins,n_tup_upd,n_tup_del,
 last_vacuum,last_autovacuum,last_analyze,last_autoanalyze FROM pg_stat_user_tables
 ORDER BY n_live_tup+n_dead_tup DESC LIMIT 200""",
"indexes": """SELECT schemaname,relname table_name,indexrelname index_name,idx_scan,idx_tup_read,idx_tup_fetch,
 pg_size_pretty(pg_relation_size(indexrelid)) index_size FROM pg_stat_user_indexes
 ORDER BY pg_relation_size(indexrelid) DESC LIMIT 200""",
"unused_indexes": """SELECT schemaname,relname table_name,indexrelname index_name,idx_scan,
 pg_size_pretty(pg_relation_size(indexrelid)) index_size FROM pg_stat_user_indexes
 WHERE idx_scan=0 AND indexrelid NOT IN (SELECT indexrelid FROM pg_index WHERE indisunique OR indisprimary)
 ORDER BY pg_relation_size(indexrelid) DESC LIMIT 200""",
"vacuum": """SELECT p.pid,p.datname,p.relid::regclass table_name,p.phase,p.heap_blks_total,p.heap_blks_scanned,
 p.heap_blks_vacuumed,round(100.0*p.heap_blks_scanned/GREATEST(p.heap_blks_total,1),1) scan_pct,
 p.index_vacuum_count,p.max_dead_tuples,p.num_dead_tuples FROM pg_stat_progress_vacuum p ORDER BY p.pid""",
"bloat": """SELECT schemaname,relname table_name,n_live_tup,n_dead_tup,
 round(100.0*n_dead_tup/GREATEST(n_live_tup+n_dead_tup,1),2) dead_pct,
 pg_size_pretty(pg_total_relation_size(relid)) total_size,last_autovacuum,autovacuum_count
 FROM pg_stat_user_tables WHERE n_dead_tup>0 ORDER BY n_dead_tup DESC LIMIT 200""",
"wal": """SELECT wal_records,wal_fpi,pg_size_pretty(wal_bytes::bigint) wal_generated,wal_buffers_full,
 wal_write,wal_sync,round(wal_write_time::numeric,2) write_ms,round(wal_sync_time::numeric,2) sync_ms,stats_reset
 FROM pg_stat_wal""",
"bgwriter": """SELECT checkpoints_timed,checkpoints_req,checkpoint_write_time,checkpoint_sync_time,buffers_checkpoint,
 buffers_clean,maxwritten_clean,buffers_backend,buffers_backend_fsync,buffers_alloc,stats_reset FROM pg_stat_bgwriter""",
"archiver": """SELECT archived_count,last_archived_wal,last_archived_time,failed_count,last_failed_wal,last_failed_time,
 stats_reset FROM pg_stat_archiver""",
"settings": """SELECT name,setting,unit,source,context,pending_restart FROM pg_settings WHERE name IN
 ('max_connections','shared_buffers','effective_cache_size','work_mem','maintenance_work_mem','wal_level','max_wal_size',
 'min_wal_size','checkpoint_timeout','checkpoint_completion_target','autovacuum','track_io_timing','shared_preload_libraries',
 'max_wal_senders','max_replication_slots','hot_standby','archive_mode','archive_command','log_min_duration_statement') ORDER BY name""",
"extensions": """SELECT e.extname,e.extversion,n.nspname schema_name FROM pg_extension e JOIN pg_namespace n ON n.oid=e.extnamespace ORDER BY e.extname""",
"ssl": """SELECT a.pid,a.usename,a.application_name,a.client_addr::text,s.ssl,s.version,s.cipher,s.bits,
 s.client_dn FROM pg_stat_activity a JOIN pg_stat_ssl s USING(pid) WHERE a.backend_type='client backend' ORDER BY a.pid""",
"conflicts": """SELECT datname,confl_tablespace,confl_lock,confl_snapshot,confl_bufferpin,confl_deadlock
 FROM pg_stat_database_conflicts ORDER BY datname""",
"performance": """SELECT datname,numbackends,round(100.0*blks_hit/GREATEST(blks_hit+blks_read,1),2) cache_hit_pct,
 xact_commit,xact_rollback,round(100.0*xact_rollback/GREATEST(xact_commit+xact_rollback,1),2) rollback_pct,
 blks_read,blks_hit,blk_read_time,blk_write_time,temp_files,pg_size_pretty(temp_bytes) temp_written,
 deadlocks,conflicts,stats_reset FROM pg_stat_database WHERE datname IS NOT NULL ORDER BY datname""",
"io_tables": """SELECT schemaname,relname table_name,heap_blks_read,heap_blks_hit,
 round(100.0*heap_blks_hit/GREATEST(heap_blks_hit+heap_blks_read,1),2) heap_hit_pct,
 idx_blks_read,idx_blks_hit,round(100.0*idx_blks_hit/GREATEST(idx_blks_hit+idx_blks_read,1),2) index_hit_pct,
 toast_blks_read,toast_blks_hit FROM pg_statio_user_tables
 ORDER BY heap_blks_read+idx_blks_read DESC LIMIT 200""",
"checkpoints": """SELECT checkpoints_timed,checkpoints_req,
 round(100.0*checkpoints_req/GREATEST(checkpoints_timed+checkpoints_req,1),2) requested_pct,
 round(checkpoint_write_time::numeric/1000,2) write_seconds,round(checkpoint_sync_time::numeric/1000,2) sync_seconds,
 buffers_checkpoint,buffers_clean,buffers_backend,maxwritten_clean,buffers_backend_fsync,stats_reset FROM pg_stat_bgwriter""",
"backup": """SELECT 'Archiver' source,CASE WHEN failed_count>0 AND last_failed_time>COALESCE(last_archived_time,'epoch') THEN 'WARNING' ELSE 'OK' END status,
 archived_count::text detail,last_archived_wal object_name,last_archived_time event_time,
 CASE WHEN last_archived_time IS NULL THEN NULL ELSE now()-last_archived_time END age FROM pg_stat_archiver
 UNION ALL SELECT 'Base Backup',p.phase,COALESCE(p.backup_streamed::text,'0')||' of '||COALESCE(p.backup_total::text,'?'),p.pid::text,
 a.backend_start,now()-a.backend_start FROM pg_stat_progress_basebackup p LEFT JOIN pg_stat_activity a ON a.pid=p.pid""",
"storage": """SELECT spcname tablespace,COALESCE(NULLIF(pg_tablespace_location(oid),''),'PGDATA') location,
 pg_size_pretty(pg_tablespace_size(oid)) used_size,pg_tablespace_size(oid) used_bytes FROM pg_tablespace
 ORDER BY pg_tablespace_size(oid) DESC""",
"capacity": """SELECT n.nspname schema_name,c.relname object_name,CASE c.relkind WHEN 'r' THEN 'TABLE' WHEN 'm' THEN 'MATVIEW' ELSE c.relkind::text END object_type,
 pg_size_pretty(pg_relation_size(c.oid)) data_size,pg_size_pretty(pg_indexes_size(c.oid)) indexes_size,
 pg_size_pretty(pg_total_relation_size(c.oid)) total_size,pg_total_relation_size(c.oid) total_bytes
 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE c.relkind IN ('r','m') AND n.nspname NOT IN ('pg_catalog','information_schema')
 ORDER BY pg_total_relation_size(c.oid) DESC LIMIT 200""",
"freeze": """SELECT datname,age(datfrozenxid) xid_age,current_setting('autovacuum_freeze_max_age')::bigint freeze_max_age,
 round(100.0*age(datfrozenxid)/current_setting('autovacuum_freeze_max_age')::bigint,2) freeze_pct
 FROM pg_database WHERE datallowconn ORDER BY age(datfrozenxid) DESC""",
"alerts": """SELECT severity,area,finding,value,recommendation FROM (
 SELECT CASE WHEN count(*)>=current_setting('max_connections')::int*.9 THEN 'CRITICAL' WHEN count(*)>=current_setting('max_connections')::int*.75 THEN 'WARNING' ELSE 'OK' END severity,
 'Connections' area,'Connection pool utilization' finding,count(*)||' / '||current_setting('max_connections') value,'Review pool sizing and max_connections' recommendation FROM pg_stat_activity
 UNION ALL SELECT CASE WHEN count(*)>5 THEN 'CRITICAL' WHEN count(*)>0 THEN 'WARNING' ELSE 'OK' END,'Transactions','Idle in transaction sessions',count(*)::text,'Inspect application transaction handling' FROM pg_stat_activity WHERE state='idle in transaction'
 UNION ALL SELECT CASE WHEN count(*)>0 THEN 'CRITICAL' ELSE 'OK' END,'Locks','Sessions waiting for locks',count(*)::text,'Open Locks panel and identify blocker' FROM pg_locks WHERE NOT granted
 UNION ALL SELECT CASE WHEN COALESCE(max(age(datfrozenxid)),0)>current_setting('autovacuum_freeze_max_age')::bigint*.8 THEN 'CRITICAL' WHEN COALESCE(max(age(datfrozenxid)),0)>current_setting('autovacuum_freeze_max_age')::bigint*.6 THEN 'WARNING' ELSE 'OK' END,
 'Vacuum','Oldest database XID age',COALESCE(max(age(datfrozenxid)),0)::text,'Review autovacuum and freeze strategy' FROM pg_database WHERE datallowconn
 UNION ALL SELECT CASE WHEN COALESCE(sum(temp_bytes),0)>107374182400 THEN 'WARNING' ELSE 'OK' END,'Temporary I/O','Temporary data written since reset',pg_size_pretty(COALESCE(sum(temp_bytes),0)::bigint),'Review work_mem and spilling queries' FROM pg_stat_database
 ) findings ORDER BY CASE severity WHEN 'CRITICAL' THEN 1 WHEN 'WARNING' THEN 2 ELSE 3 END,area"""}

PANEL_DEFS = [
    ("Sessions","sessions"),("Active Queries","queries"),("Long Transactions","long_tx"),("Wait Events","wait_events"),("Locks","locks"),
    ("Top SQL","top_sql"),("Databases","databases"),("Tables","tables"),("Indexes","indexes"),
    ("Unused Indexes","unused_indexes"),("Vacuum Progress","vacuum"),("Dead Tuples / Bloat","bloat"),
    ("Replication","replication"),("Replication Slots","slots"),("WAL","wal"),("Checkpoints / BGWriter","bgwriter"),
    ("Archiver","archiver"),("Standby Conflicts","conflicts"),("SSL Sessions","ssl"),
    ("Settings","settings"),("Extensions","extensions")]
PANEL_DEFS += [("Performance","performance"),("Table I/O","io_tables"),("Checkpoint Detail","checkpoints"),
    ("Backup & Archive","backup"),("Filesystem / Tablespaces","storage"),("Capacity / Largest Objects","capacity"),
    ("Freeze Age","freeze"),("Health Advisor","alerts")]

PANEL_INTERVALS = {
    "sessions": 5, "queries": 5, "long_tx": 5, "locks": 3, "top_sql": 15,
    "databases": 15, "replication": 5, "slots": 15, "vacuum": 10, "wal": 10,
    "bgwriter": 15, "archiver": 30, "conflicts": 30, "ssl": 30,
    "tables": 60, "indexes": 60, "unused_indexes": 120, "bloat": 60,
    "settings": 300, "extensions": 300,
}

OVERVIEW = """SELECT current_database() database,current_user connected_as,current_setting('server_version') version,
 pg_is_in_recovery() replica,inet_server_addr()::text host_name,inet_server_port() port,
 COALESCE((SELECT CASE WHEN ssl THEN 'ON' ELSE 'OFF' END FROM pg_stat_ssl WHERE pid=pg_backend_pid()),'OFF') ssl_status,
 pg_postmaster_start_time() started,now()-pg_postmaster_start_time() uptime,
 (SELECT count(*) FROM pg_stat_activity) connections,current_setting('max_connections') max_connections,
 (SELECT count(*) FROM pg_stat_activity WHERE state='active') active,
 (SELECT count(*) FROM pg_stat_activity WHERE state='idle in transaction') idle_in_transaction,
 (SELECT count(*) FROM pg_stat_activity WHERE wait_event IS NOT NULL) waiting,
 (SELECT count(*) FROM pg_locks WHERE NOT granted) ungranted_locks,
 pg_size_pretty(pg_database_size(current_database())) database_size,
 (SELECT round(100.0*blks_hit/GREATEST(blks_hit+blks_read,1),2) FROM pg_stat_database WHERE datname=current_database()) cache_hit_pct,
 (SELECT xact_commit FROM pg_stat_database WHERE datname=current_database()) commits,
 (SELECT xact_rollback FROM pg_stat_database WHERE datname=current_database()) rollbacks,
 (SELECT deadlocks FROM pg_stat_database WHERE datname=current_database()) deadlocks,
 (SELECT temp_files FROM pg_stat_database WHERE datname=current_database()) temp_files,
 (SELECT pg_size_pretty(temp_bytes) FROM pg_stat_database WHERE datname=current_database()) temp_written,
 pg_current_wal_lsn()::text current_wal_lsn"""

RATE_SQL = """SELECT d.xact_commit,d.xact_rollback,d.tup_inserted,d.tup_updated,d.tup_deleted,d.blks_read,d.blks_hit,
 d.temp_bytes,w.wal_bytes FROM pg_stat_database d CROSS JOIN pg_stat_wal w WHERE d.datname=current_database()"""

DASH_SETTINGS = """SELECT name,setting,unit FROM pg_settings WHERE name IN ('shared_buffers','work_mem','maintenance_work_mem')"""

def show(value): return "—" if value is None else ("yes" if value is True else "no" if value is False else str(value))

class MetricTable(DataTable):
    def __init__(self, manager, sql, **kwargs):
        super().__init__(zebra_stripes=True, cursor_type="row", **kwargs); self.manager=manager; self.sql=sql; self.last_refresh=0.0
    async def reload(self, force=False):
        interval=PANEL_INTERVALS.get(str(self.id).removeprefix("table-"),30)
        if not force and time.monotonic()-self.last_refresh<interval:return
        try:
            rows=await self.manager.query(self.sql); self.clear(columns=True)
            if rows:
                self.add_columns(*[k.replace('_',' ').title() for k in rows[0]])
                for row in rows: self.add_row(*[show(v) for v in row.values()])
            else:
                self.add_column("Status"); self.add_row("No rows")
        except Exception as exc:
            self.clear(columns=True); self.add_columns("Status","Details")
            self.add_row("Unavailable",str(exc).splitlines()[0][:180])
        finally:self.last_refresh=time.monotonic()

class PostgresDashboardsApp(App):
    TITLE=f"Postgres Dashboards v{__version__}"; SUB_TITLE="PostgreSQL · Patroni · Consul"
    CSS_PATH=Path(__file__).parent / "postgres_dashboards.tcss"
    BINDINGS=[Binding("f1","show_panel('overview')","Dashboard"),Binding("f2","show_panel('sessions')","Sessions"),
        Binding("f3","show_panel('top_sql')","Top SQL"),Binding("f4","show_panel('wait_events')","Waits"),Binding("f5","show_panel('locks')","Locks"),
        Binding("f6","show_panel('replication')","Replication"),Binding("f7","show_panel('wal')","WAL"),Binding("f8","show_panel('vacuum')","Vacuum"),
        Binding("f9","show_panel('tables')","Tables"),Binding("f10","show_panel('indexes')","Indexes"),Binding("f11","show_panel('settings')","Settings"),
        Binding("f12","show_panel('bloat')","Bloat"),Binding("ctrl+1","show_panel('databases')","Databases"),
        Binding("ctrl+2","show_panel('queries')","Queries"),Binding("ctrl+3","show_panel('long_tx')","Long TX"),
        Binding("ctrl+4","show_panel('slots')","Slots"),Binding("ctrl+5","show_panel('bgwriter')","Checkpoints"),
        Binding("ctrl+6","show_panel('archiver')","Archiver"),Binding("ctrl+7","show_panel('ssl')","SSL"),
        Binding("ctrl+8","show_panel('patroni')","Patroni"),Binding("ctrl+9","show_panel('consul')","Consul"),
        Binding("p","show_panel('performance')","Performance"),Binding("b","show_panel('backup')","Backup"),
        Binding("f","show_panel('storage')","Filesystem"),Binding("c","show_panel('capacity')","Capacity"),
        Binding("o","show_panel('os_metrics')","Host OS"),Binding("a","show_panel('alerts')","Advisor"),Binding("r","refresh_now","Refresh"),
        Binding("k","cancel_backend","Cancel query"),Binding("q","quit","Quit")]
    def __init__(self, config): super().__init__(); self.config=config; self.manager=ConnectionManager(config); self._rate_sample=None
    def compose(self)->ComposeResult:
        yield Header(show_clock=True)
        with ContentSwitcher(initial="overview"):
            yield DashboardPanel(id="overview")
            for label,key in PANEL_DEFS:
                yield MetricTable(self.manager,QUERIES[key],id=key)
            yield Static("Patroni URL not configured",id="patroni")
            yield Static("Consul URL not configured",id="consul")
            yield Static("Configure --os-host and SSH credentials for host CPU, memory and filesystem",id="os_metrics")
        yield Footer()
    async def on_mount(self):
        try: await self.manager.connect(); await self.refresh_all(force=True); self.set_interval(self.config.refresh_interval,self.refresh_all)
        except Exception as exc: self.notify(f"Connection failed: {exc}",severity="error",timeout=10)
    async def refresh_all(self, force=False):
        tasks=[self.refresh_overview(),self.refresh_patroni(),self.refresh_consul(),self.refresh_os_metrics()]+[t.reload(force) for t in self.query(MetricTable)]
        errors=[x for x in await asyncio.gather(*tasks,return_exceptions=True) if isinstance(x,Exception)]
        if errors: logging.warning("Refresh errors: %s",errors)
    async def refresh_overview(self):
        row=await self.manager.one(OVERVIEW)
        if row:
            sample=await self.manager.one(RATE_SQL); now=time.monotonic()
            metrics={}
            if sample and self._rate_sample:
                previous,then=self._rate_sample; elapsed=max(now-then,0.001)
                metrics={"TPS":(sample['xact_commit']+sample['xact_rollback']-previous['xact_commit']-previous['xact_rollback'])/elapsed,
                    "Rows inserted/s":(sample['tup_inserted']-previous['tup_inserted'])/elapsed,
                    "Rows updated/s":(sample['tup_updated']-previous['tup_updated'])/elapsed,
                    "Rows deleted/s":(sample['tup_deleted']-previous['tup_deleted'])/elapsed,
                    "Buffer hits/s":(sample['blks_hit']-previous['blks_hit'])/elapsed,
                    "Disk blocks/s":(sample['blks_read']-previous['blks_read'])/elapsed,
                    "WAL MB/s":float(sample['wal_bytes']-previous['wal_bytes'])/1048576/elapsed}
                metrics={key:max(0,value) for key,value in metrics.items()}
            if sample:self._rate_sample=(sample,now)
            settings_rows,waits,replicas=await asyncio.gather(self.manager.query(DASH_SETTINGS),self.manager.query(QUERIES['wait_events']),self.manager.query(QUERIES['replication']))
            settings={x['name']:f"{x['setting']} {x['unit'] or ''}".strip() for x in settings_rows}
            self.query_one("#overview",DashboardPanel).update_dashboard(row,metrics,waits,replicas,settings)
    async def refresh_patroni(self):
        if not self.config.patroni_url:return
        data=await self.manager.json(self.config.patroni_url.rstrip('/')+'/cluster'); lines=["Patroni cluster"]
        for m in data.get('members',[]): lines.append(f"  {m.get('name','?'):<20} {m.get('role','?'):<10} {m.get('state','?'):<12} {m.get('host','?')}:{m.get('port','?')} lag={m.get('lag','—')}")
        self.query_one("#patroni",Static).update(Panel("\n".join(lines),title="Patroni Cluster",border_style="magenta"))
    async def refresh_consul(self):
        if not self.config.consul_url:return
        url=f"{self.config.consul_url.rstrip('/')}/v1/health/service/{self.config.consul_service}?passing=false"
        data=await self.manager.json(url,self.config.consul_token); lines=[f"Consul service: {self.config.consul_service}"]
        for item in data:
            node,svc,checks=item.get('Node',{}),item.get('Service',{}),item.get('Checks',[]); status=','.join(c.get('Status','?') for c in checks) or 'unknown'
            lines.append(f"  {node.get('Node','?'):<20} {svc.get('Address') or node.get('Address','?')}:{svc.get('Port','?')} {status}")
        self.query_one("#consul",Static).update(Panel("\n".join(lines),title="Consul Services",border_style="cyan"))
    async def refresh_os_metrics(self):
        if not self.config.os_host:return
        raw=await self.manager.collect_os_metrics()
        load_part,rest=raw.split("__MEM__",1) if "__MEM__" in raw else (raw,"")
        mem_part,df_part=rest.split("__DF__",1) if "__DF__" in rest else (rest,"")
        load_line=load_part.replace("__LOAD__","").strip().splitlines()
        load_values=load_line[0].split()[:3] if load_line else []
        t=Table.grid(expand=True,padding=(0,2));t.add_column(width=28,style="dim");t.add_column()
        t.add_row("Host",self.config.os_host)
        t.add_row("Load 1m / 5m / 15m"," / ".join(load_values) if load_values else "N/A")
        mem_line=next((line for line in mem_part.splitlines() if line.strip().startswith("Mem:")),"")
        if mem_line:
            parts=mem_line.split();total,used,available=int(parts[1]),int(parts[2]),int(parts[6]);pct=100.0*(total-available)/max(total,1)
            t.add_row("RAM",f"{used/1073741824:,.1f} GB used / {total/1073741824:,.1f} GB total  ({pct:,.1f}%)")
        swap_line=next((line for line in mem_part.splitlines() if line.strip().startswith("Swap:")),"")
        if swap_line:
            parts=swap_line.split();t.add_row("Swap",f"{int(parts[2])/1073741824:,.1f} GB used / {int(parts[1])/1073741824:,.1f} GB total")
        fs=Table(show_header=True,header_style="bold cyan",box=None,expand=True);fs.add_column("Device");fs.add_column("Mount");fs.add_column("Size",justify="right");fs.add_column("Used",justify="right");fs.add_column("Available",justify="right");fs.add_column("Use %",justify="right")
        rows=0
        for line in df_part.strip().splitlines()[1:]:
            parts=line.split(None,5)
            if len(parts)<6:continue
            device,blocks,used,available,pct,mount=parts;color="red" if int(pct.rstrip('%'))>=90 else "yellow" if int(pct.rstrip('%'))>=80 else "green"
            fs.add_row(device,mount,f"{int(blocks)/1048576:,.1f} GB",f"{int(used)/1048576:,.1f} GB",f"{int(available)/1048576:,.1f} GB",Text(pct,style=color));rows+=1
        if not rows:fs.add_row("No filesystem data","","","","","")
        outer=Table.grid(expand=True);outer.add_row(Panel(t,title="Host Health",border_style="green"));outer.add_row(Panel(fs,title="Filesystem",border_style="cyan"))
        self.query_one("#os_metrics",Static).update(outer)
    async def action_refresh_now(self): await self.refresh_all(force=True); self.notify("Metrics refreshed")
    def action_show_panel(self, panel_id: str):
        self.query_one(ContentSwitcher).current=panel_id
    async def action_cancel_backend(self):
        table=self.focused
        if not isinstance(table,MetricTable) or table.id not in {"sessions","queries"}: self.notify("Select Sessions or Queries",severity="warning"); return
        try:
            cell=table.get_row_at(table.cursor_row)[0]; pid=int(getattr(cell,"plain",cell)); await self.manager.one("SELECT pg_cancel_backend(%s) cancelled",(pid,)); self.notify(f"Cancel requested for PID {pid}"); await table.reload()
        except Exception as exc:self.notify(str(exc),severity="error")
    async def on_unmount(self): await self.manager.close()

def make_parser():
    p=argparse.ArgumentParser(description="Postgres Dashboards — PostgreSQL, Patroni and Consul terminal monitor")
    p.add_argument("--host",default="localhost");p.add_argument("--port",type=int,default=5432);p.add_argument("--database","--dbname",default="postgres")
    p.add_argument("--user",default="postgres");p.add_argument("--password",default=os.getenv("PGPASSWORD", ""));p.add_argument("--sslmode",default="prefer");p.add_argument("--refresh",type=int,default=5)
    p.add_argument("--patroni-url");p.add_argument("--consul-url");p.add_argument("--consul-service",default="patroni");p.add_argument("--consul-token",default=os.getenv("CONSUL_HTTP_TOKEN"))
    p.add_argument("--os-host",help="Linux PostgreSQL host for read-only SSH metrics");p.add_argument("--os-port",type=int,default=22);p.add_argument("--os-user")
    p.add_argument("--os-password",default=os.getenv("POSTGRES_DASHBOARDS_OS_PASSWORD"));p.add_argument("--os-key");p.add_argument("--os-key-password",default=os.getenv("POSTGRES_DASHBOARDS_OS_KEY_PASSWORD"))
    p.add_argument("--ssh-host",help="SSH bastion/jump host");p.add_argument("--ssh-port",type=int,default=22);p.add_argument("--ssh-user")
    p.add_argument("--ssh-password",default=os.getenv("POSTGRES_DASHBOARDS_SSH_PASSWORD"));p.add_argument("--ssh-key",help="Private key file");p.add_argument("--ssh-key-password",default=os.getenv("POSTGRES_DASHBOARDS_SSH_KEY_PASSWORD"))
    p.add_argument("--version",action="store_true")
    return p
def main():
    a=make_parser().parse_args()
    if a.version: Console().print(f"Postgres Dashboards v{__version__}", style="bold cyan");return
    PostgresDashboardsApp(AppConfig(host=a.host,port=a.port,database=a.database,username=a.user,password=a.password,sslmode=a.sslmode,
        refresh_interval=max(1,a.refresh),patroni_url=a.patroni_url,consul_url=a.consul_url,consul_service=a.consul_service,consul_token=a.consul_token,
        ssh_host=a.ssh_host,ssh_port=a.ssh_port,ssh_username=a.ssh_user,ssh_password=a.ssh_password,ssh_key=a.ssh_key,ssh_key_password=a.ssh_key_password,
        os_host=a.os_host,os_port=a.os_port,os_username=a.os_user,os_password=a.os_password,os_key=a.os_key,os_key_password=a.os_key_password)).run()
if __name__=="__main__":main()
