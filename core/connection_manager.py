"""Async PostgreSQL pool plus small Patroni/Consul HTTP client."""
import asyncio
import json
from urllib.request import Request, urlopen
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from core.config import AppConfig

class ConnectionManager:
    def __init__(self, config: AppConfig):
        self.config = config
        self.pool: AsyncConnectionPool | None = None
        self.tunnel = None

    async def connect(self):
        conninfo = self.config.dsn
        if self.config.ssh_host:
            try:
                from sshtunnel import SSHTunnelForwarder
            except ImportError as exc:
                raise RuntimeError("SSH support is not installed; run pip install -r requirements.txt") from exc
            kwargs = {
                "ssh_username": self.config.ssh_username,
                "remote_bind_address": (self.config.host, self.config.port),
                "local_bind_address": ("127.0.0.1", 0),
            }
            if self.config.ssh_password:
                kwargs["ssh_password"] = self.config.ssh_password
            if self.config.ssh_key:
                kwargs["ssh_pkey"] = self.config.ssh_key
            if self.config.ssh_key_password:
                kwargs["ssh_private_key_password"] = self.config.ssh_key_password
            self.tunnel = SSHTunnelForwarder((self.config.ssh_host, self.config.ssh_port), **kwargs)
            await asyncio.to_thread(self.tunnel.start)
            conninfo = self.config.make_dsn("127.0.0.1", self.tunnel.local_bind_port)
        self.pool = AsyncConnectionPool(conninfo, min_size=self.config.pool_min,
            max_size=self.config.pool_max, open=False, kwargs={"autocommit": True, "row_factory": dict_row})
        await self.pool.open(wait=True, timeout=self.config.connection_timeout)

    async def close(self):
        if self.pool:
            await self.pool.close()
            self.pool = None
        if self.tunnel:
            await asyncio.to_thread(self.tunnel.stop)
            self.tunnel = None

    async def query(self, sql: str, params=None) -> list[dict]:
        if not self.pool:
            raise RuntimeError("PostgreSQL connection is not open")
        async with self.pool.connection() as conn:
            async with conn.cursor() as cursor:
                await cursor.execute(sql, params)
                return list(await cursor.fetchall())

    async def one(self, sql: str, params=None) -> dict | None:
        rows = await self.query(sql, params)
        return rows[0] if rows else None

    async def json(self, url: str, token: str | None = None):
        def fetch():
            headers = {"Accept": "application/json"}
            if token:
                headers["X-Consul-Token"] = token
            with urlopen(Request(url, headers=headers), timeout=self.config.connection_timeout) as response:
                return json.loads(response.read().decode())
        return await asyncio.to_thread(fetch)

    async def collect_os_metrics(self) -> str:
        """Collect read-only Linux host metrics over SSH, optionally via bastion."""
        if not self.config.os_host:
            return ""
        return await asyncio.to_thread(self._collect_os_metrics_sync)

    def _ssh_connect_kwargs(self, target: bool = False) -> dict:
        if target:
            username = self.config.os_username or self.config.ssh_username
            password = self.config.os_password or self.config.ssh_password
            key = self.config.os_key or self.config.ssh_key
            key_password = self.config.os_key_password or self.config.ssh_key_password
        else:
            username, password, key, key_password = (self.config.ssh_username, self.config.ssh_password,
                self.config.ssh_key, self.config.ssh_key_password)
        kwargs = {"username": username, "password": password, "key_filename": key,
                  "passphrase": key_password, "timeout": self.config.connection_timeout,
                  "banner_timeout": self.config.connection_timeout, "auth_timeout": self.config.connection_timeout}
        return {k: v for k, v in kwargs.items() if v is not None}

    def _collect_os_metrics_sync(self) -> str:
        import paramiko
        command = ("LC_ALL=C sh -c 'printf \"__LOAD__ \"; cat /proc/loadavg; "
                   "printf \"__MEM__\\n\"; free -b; printf \"__DF__\\n\"; "
                   "df -Pk -x tmpfs -x devtmpfs -x squashfs -x overlay 2>/dev/null'")
        bastion = target = None
        try:
            sock = None
            if self.config.ssh_host and self.config.os_host != self.config.ssh_host:
                bastion = paramiko.SSHClient(); bastion.set_missing_host_key_policy(paramiko.AutoAddPolicy())
                bastion.connect(self.config.ssh_host, port=self.config.ssh_port, **self._ssh_connect_kwargs(False))
                sock = bastion.get_transport().open_channel("direct-tcpip",
                    (self.config.os_host, self.config.os_port), ("127.0.0.1", 0))
            target = paramiko.SSHClient(); target.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            target.connect(self.config.os_host, port=self.config.os_port, sock=sock, **self._ssh_connect_kwargs(True))
            _, stdout, stderr = target.exec_command(command, timeout=self.config.connection_timeout)
            output = stdout.read().decode("utf-8", "replace")
            error = stderr.read().decode("utf-8", "replace").strip()
            if not output and error:
                raise RuntimeError(error)
            return output
        finally:
            if target: target.close()
            if bastion: bastion.close()
