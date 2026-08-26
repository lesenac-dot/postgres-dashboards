from __future__ import annotations
from collections import deque
from datetime import datetime
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.widget import Widget
from textual.widgets import Static
from widgets.charts import Graph,pct_bar

class DashboardPanel(Widget):
    DEFAULT_CSS="""
    DashboardPanel { height: 1fr; overflow-y: auto; padding: 0 1; }
    #dash-header { height: auto; }
    #dash-metrics { height: auto; }
    #dash-charts { height: 12; }
    #dash-charts Graph { width: 1fr; }
    #dash-waits { height: auto; }
    #dash-ha { height: auto; }
    """
    def __init__(self,**kwargs):
        super().__init__(**kwargs);self.history={k:deque(maxlen=120) for k in ("connections","active","tps","wal")}
    def compose(self)->ComposeResult:
        yield Static(id="dash-header");yield Static(id="dash-metrics")
        with Horizontal(id="dash-charts"):
            yield Graph("Connections",(84,239,174),id="graph-connections")
            yield Graph("Active Sessions",(68,180,255),id="graph-active")
            yield Graph("TPS",(252,213,121),id="graph-tps")
            yield Graph("WAL MB/s",(191,121,252),id="graph-wal")
        yield Static(id="dash-waits");yield Static(id="dash-ha")
    def update_dashboard(self,info,rates,waits,replicas,settings):
        self._header(info);self._metrics(info,rates,settings);self._graphs(info,rates);self._waits(waits);self._ha(info,replicas)
    def _header(self,i):
        t=Table.grid(expand=True,padding=(0,2));[t.add_column(ratio=1) for _ in range(5)]
        role="REPLICA" if i.get("replica") else "PRIMARY";rc="yellow" if i.get("replica") else "green"
        t.add_row(f"[bold cyan]{i.get('database','?')}[/]",f"[dim]v[/]{i.get('version','?')}",f"[{rc}]{role}[/]",f"[green]{'READ ONLY' if i.get('replica') else 'READ WRITE'}[/]",f"[dim]up[/] [bold]{i.get('uptime','?')}[/]")
        t.add_row(f"[dim]host:[/] {i.get('host_name','?')}",f"[dim]port:[/] {i.get('port','?')}",f"[dim]user:[/] {i.get('connected_as','?')}",f"[dim]size:[/] {i.get('database_size','?')}",f"[dim]ssl:[/] {i.get('ssl_status','?')}")
        self.query_one("#dash-header",Static).update(Panel(t,title="[bold white] Postgres Dashboards [/ ]",border_style="blue",padding=(0,1)))
    def _metrics(self,i,r,s):
        total=float(i.get("connections",0) or 0);maximum=float(i.get("max_connections",1) or 1);util=total/maximum*100
        health=Table.grid(padding=(0,1));health.add_column(width=18);health.add_column()
        health.add_row("[dim]Connections[/]",f"[bold]{int(total)}[/] / {int(maximum)}");health.add_row("[dim]Pool Used[/]",pct_bar(util));health.add_row("[dim]Sessions[/]",f"[green]{i.get('active',0)}[/] active  [yellow]{i.get('idle_in_transaction',0)}[/] idle-tx");health.add_row("[dim]Waiting[/]",f"[red]{i.get('waiting',0)}[/]");health.add_row("[dim]Blocked[/]",f"[red]{i.get('ungranted_locks',0)}[/]")
        perf=Table.grid(padding=(0,1));perf.add_column(width=18);perf.add_column()
        perf.add_row("[dim]TPS[/]",f"[bold]{r.get('TPS',0):,.2f}[/]");perf.add_row("[dim]Rows INS/s[/]",f"{r.get('Rows inserted/s',0):,.2f}");perf.add_row("[dim]Rows UPD/s[/]",f"{r.get('Rows updated/s',0):,.2f}");perf.add_row("[dim]Disk blocks/s[/]",f"[yellow]{r.get('Disk blocks/s',0):,.2f}[/]");perf.add_row("[dim]WAL MB/s[/]",f"[magenta]{r.get('WAL MB/s',0):,.2f}[/]")
        memory=Table.grid(padding=(0,1));memory.add_column(width=18);memory.add_column()
        memory.add_row("[dim]Shared Buffers[/]",str(s.get("shared_buffers","?")));memory.add_row("[dim]Work Mem[/]",str(s.get("work_mem","?")));memory.add_row("[dim]Maint Work Mem[/]",str(s.get("maintenance_work_mem","?")));memory.add_row("[dim]Cache Hit[/]",pct_bar(float(i.get("cache_hit_pct",0) or 0)));memory.add_row("[dim]Temp Written[/]",str(i.get("temp_written","?")))
        outer=Table.grid(expand=True,padding=(0,2));[outer.add_column(ratio=1) for _ in range(3)]
        outer.add_row(Panel(health,title="[bold green]Health[/]",border_style="green"),Panel(perf,title="[bold cyan]Performance[/]",border_style="cyan"),Panel(memory,title="[bold magenta]Memory & Cache[/]",border_style="magenta"))
        self.query_one("#dash-metrics",Static).update(outer)
    def _graphs(self,i,r):
        vals={"connections":i.get("connections",0),"active":i.get("active",0),"tps":r.get("TPS",0),"wal":r.get("WAL MB/s",0)}
        for k,v in vals.items():self.history[k].append(float(v or 0))
        self.query_one("#graph-connections",Graph).update_data(self.history["connections"]);self.query_one("#graph-active",Graph).update_data(self.history["active"]);self.query_one("#graph-tps",Graph).update_data(self.history["tps"]);self.query_one("#graph-wal",Graph).update_data(self.history["wal"])
    def _waits(self,waits):
        t=Table(show_header=False,box=None,expand=True);t.add_column(ratio=2);t.add_column(width=10,justify="right");t.add_column(ratio=1)
        colors={"Lock":"red","IO":"cyan","LWLock":"magenta","Client":"green","WAL":"yellow"}
        maximum=max([int(w.get("sessions",0)) for w in waits] or [1])
        for w in waits[:6]:
            n=int(w.get("sessions",0));color=colors.get(str(w.get("wait_event_type")),"white");bar="█"*int(n/max(maximum,1)*20)
            t.add_row(str(w.get("wait_event") or w.get("wait_event_type") or "CPU"),f"{n} sess",Text(bar+"  "+str(w.get("wait_event_type") or "CPU"),style=color))
        if not waits:t.add_row("No significant waits","","")
        self.query_one("#dash-waits",Static).update(Panel(t,title="[bold yellow]Top Wait Events[/]",border_style="yellow"))
    def _ha(self,i,replicas):
        left=Table.grid(padding=(0,1),expand=True);left.add_column(width=18,style="dim");left.add_column()
        left.add_row("Role:","REPLICA" if i.get("replica") else "PRIMARY");left.add_row("WAL LSN:",str(i.get("current_wal_lsn","?")));left.add_row("Timeline:",str(i.get("timeline","?")))
        rt=Table(show_header=True,header_style="bold magenta",box=None,expand=True);rt.add_column("Application");rt.add_column("Client");rt.add_column("State");rt.add_column("Sync");rt.add_column("Lag")
        for x in replicas[:8]:rt.add_row(str(x.get("application_name","")),str(x.get("client_addr","")),str(x.get("state","")),str(x.get("sync_state","")),str(x.get("replay_lag","")))
        if not replicas:rt.add_row("No streaming replicas","","","","")
        outer=Table.grid(expand=True,padding=(0,1));outer.add_column(ratio=1);outer.add_column(ratio=1);outer.add_row(Panel(left,title="[bold cyan]PostgreSQL Role[/]",border_style="cyan"),Panel(rt,title="[bold magenta]Replication / Patroni[/]",border_style="magenta"))
        self.query_one("#dash-ha",Static).update(outer)
