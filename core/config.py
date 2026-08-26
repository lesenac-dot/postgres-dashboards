from dataclasses import dataclass

@dataclass(slots=True)
class AppConfig:
    host: str = "localhost"
    port: int = 5432
    database: str = "postgres"
    username: str = "postgres"
    password: str = ""
    sslmode: str = "prefer"
    refresh_interval: int = 5
    connection_timeout: int = 10
    pool_min: int = 1
    pool_max: int = 4
    patroni_url: str | None = None
    consul_url: str | None = None
    consul_service: str = "patroni"
    consul_token: str | None = None
    ssh_host: str | None = None
    ssh_port: int = 22
    ssh_username: str | None = None
    ssh_password: str | None = None
    ssh_key: str | None = None
    ssh_key_password: str | None = None
    os_host: str | None = None
    os_port: int = 22
    os_username: str | None = None
    os_password: str | None = None
    os_key: str | None = None
    os_key_password: str | None = None

    def make_dsn(self, host: str | None = None, port: int | None = None) -> str:
        return (f"host={host or self.host} port={port or self.port} dbname={self.database} user={self.username} "
                f"password={self.password} sslmode={self.sslmode} connect_timeout={self.connection_timeout} "
                "application_name=postgres-dashboards")

    @property
    def dsn(self) -> str:
        return self.make_dsn()
