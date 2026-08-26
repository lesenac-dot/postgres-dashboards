# Postgres Dashboards

Monitor PostgreSQL em terminal, com painéis adicionais para ambientes que usam Patroni e Consul. PostgreSQL comum funciona sem Patroni e sem Consul.

## Funcionalidades

- dashboard com versão, uptime, primary/replica, conexões, esperas, tamanho e WAL;
- sessões, queries ativas e cancelamento com `pg_cancel_backend`;
- bloqueadores e sessões bloqueadas;
- estatísticas e tamanho dos bancos;
- streaming replication e atraso das réplicas;
- replication slots;
- topologia e estado do cluster Patroni pela API REST;
- catálogo e health checks do Consul;
- atualização automática e manual.

## Painéis disponíveis

- Overview com saúde, ocupação de conexões, cache hit, locks, temporários, TPS, DML/s, buffers/s e WAL MB/s;
- Sessions, Active Queries, Long Transactions e Locks;
- Top SQL por tempo total, média, chamadas, blocos, temporários e WAL (`pg_stat_statements`);
- Databases, Tables, Indexes, Unused Indexes e Dead Tuples/Bloat;
- Vacuum Progress;
- Replication, Replication Slots, WAL, Checkpoints/BGWriter, Archiver e Standby Conflicts;
- SSL Sessions, Settings e Extensions;
- Patroni e Consul.
- Performance por database e I/O por tabela;
- Backup nativo em andamento e saúde do WAL archiver;
- filesystem lógico por tablespace, crescimento e maiores objetos;
- CPU, memória, swap, load e espaço livre/ocupado por coleta SSH somente leitura;
- Health Advisor com severidade e recomendação.

## Organização da interface

A interface segue o mesmo padrão operacional do monitor de referência:

- cabeçalho compacto com banco, versão, papel, modo, host, porta, tamanho, uptime e SSL;
- cards coloridos de Health, Performance e Memory & Cache;
- quatro gráficos históricos simultâneos: conexões, sessões ativas, TPS e WAL MB/s;
- Top Wait Events com barras por tipo de espera;
- resumo de papel PostgreSQL e streaming replicas/Patroni;
- um painel por função, sem uma grade enorme de abas vazias;
- navegação principal por `F1`–`F12` e painéis adicionais por `Ctrl+1`–`Ctrl+9`.

O conteúdo do dashboard Grafana `PostgreSQL Monitoring Dashboard` foi usado como matriz funcional para conexões, query pressure, checkpoints, WAL, vacuum/bloat, `pg_stat_statements`, I/O, locks, replicação, índices e TLS.

Os painéis leves são atualizados entre 3 e 15 segundos. Consultas de catálogo e configuração usam intervalos de 30 a 300 segundos para não gerar carga desnecessária no ambiente monitorado. `R` força a atualização de tudo.

### Habilitar Top SQL

O painel Top SQL usa a extensão oficial `pg_stat_statements`. Como administrador, configure `shared_preload_libraries`, reinicie quando necessário e crie a extensão no banco monitorado:

```sql
CREATE EXTENSION IF NOT EXISTS pg_stat_statements;
```

Se ela não estiver instalada, somente esse painel mostrará `Unavailable`; os demais continuam funcionando.

## Requisitos

- Python 3.12 ou superior;
- Windows 10/11, Linux ou macOS;
- acesso TCP ao PostgreSQL, normalmente na porta 5432;
- opcionalmente, acesso HTTP ao Patroni, normalmente 8008;
- opcionalmente, acesso HTTP ao Consul, normalmente 8500.

Para visualizar as queries de todos os usuários, o usuário de monitoramento deve receber `pg_monitor`.

## Clonar o projeto

```powershell
git clone https://github.com/lesenac-dot/postgres-dashboards.git
Set-Location -LiteralPath .\postgres-dashboards
```

No Linux ou macOS:

```bash
git clone https://github.com/lesenac-dot/postgres-dashboards.git
cd postgres-dashboards
```

## How to — instalar no Windows

### 1. Abrir o PowerShell

Entre na pasta clonada:

```powershell
Set-Location -LiteralPath .\postgres-dashboards
```

### 2. Instalação automática

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\install.ps1
```

O script cria `.venv`, atualiza o `pip` e instala todas as dependências. A política é alterada somente no processo atual do PowerShell.

### 3. Instalação manual, se o script estiver bloqueado

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 4. Confirmar a instalação

```powershell
.\.venv\Scripts\python.exe app.py --version
.\.venv\Scripts\python.exe app.py --help
```

Use sempre `.venv\Scripts\python.exe`; assim a instalação e a execução usam exatamente o mesmo Python.

## How to — instalar no Linux/macOS

```bash
cd /caminho/para/postgres-dashboards
chmod +x install.sh
./install.sh
.venv/bin/python app.py --version
```

Instalação manual:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
```

## Criar o usuário de monitoramento

Conecte como administrador e execute:

```sql
CREATE ROLE monitor LOGIN PASSWORD 'SUBSTITUA_POR_UMA_SENHA_FORTE';
GRANT CONNECT ON DATABASE postgres TO monitor;
GRANT pg_monitor TO monitor;
```

Se quiser monitorar outro banco, conceda `CONNECT` nele também. `pg_monitor` permite visualizar métricas e textos das sessões, mas não transforma o usuário em superuser.

## How to — PostgreSQL comum

Windows:

```powershell
.\.venv\Scripts\python.exe app.py `
  --host servidor-postgres `
  --port 5432 `
  --database postgres `
  --user monitor `
  --password 'SUA_SENHA' `
  --sslmode prefer `
  --refresh 5
```

Linux/macOS:

```bash
.venv/bin/python app.py \
  --host servidor-postgres --port 5432 --database postgres \
  --user monitor --password 'SUA_SENHA' --sslmode prefer --refresh 5
```

## How to — PostgreSQL com Patroni

Use o endereço REST de qualquer membro Patroni. A aplicação consulta `/cluster` automaticamente.

```powershell
.\.venv\Scripts\python.exe app.py `
  --host vip-ou-haproxy-postgres `
  --database postgres `
  --user monitor `
  --password 'SUA_SENHA' `
  --patroni-url 'http://pg01:8008'
```

Teste a API antes:

```powershell
Invoke-RestMethod -Uri 'http://pg01:8008/cluster'
```

## How to — conexão por túnel SSH

Em uma configuração genérica como esta:

- servidor PostgreSQL visto a partir do bastion: `db.internal.example:5432`;
- banco: `app_db`;
- usuário PostgreSQL: `postgres`;
- servidor do túnel SSH: `bastion.example.com:22`;
- usuário SSH: `ssh_user`.

O `--host` continua sendo o endereço do PostgreSQL. `--ssh-host` é o bastion usado somente para transportar a conexão.

### Autenticação SSH por senha

Para não mostrar as senhas na lista de processos nem no histórico, defina-as em variáveis da sessão atual:

```powershell
$env:PGPASSWORD = 'SENHA_DO_POSTGRES'
$env:POSTGRES_DASHBOARDS_SSH_PASSWORD = 'SENHA_DO_USUARIO_SSH'

.\.venv\Scripts\python.exe app.py `
  --host 'db.internal.example' `
  --port 5432 `
  --database 'app_db' `
  --user 'monitor' `
  --ssh-host 'bastion.example.com' `
  --ssh-port 22 `
  --ssh-user 'ssh_user'
```

Apague as variáveis ao terminar:

```powershell
Remove-Item Env:PGPASSWORD
Remove-Item Env:POSTGRES_DASHBOARDS_SSH_PASSWORD
```

Também é possível usar `--password` e `--ssh-password`, mas isso pode deixar as senhas visíveis no histórico e na lista de processos.

### Autenticação SSH por chave privada

```powershell
$env:PGPASSWORD = 'SENHA_DO_POSTGRES'

.\.venv\Scripts\python.exe app.py `
  --host 'db.internal.example' `
  --port 5432 `
  --database 'app_db' `
  --user 'monitor' `
  --ssh-host 'bastion.example.com' `
  --ssh-port 22 `
  --ssh-user 'ssh_user' `
  --ssh-key "$HOME\.ssh\id_ed25519"
```

Para uma chave protegida por senha, defina:

```powershell
$env:POSTGRES_DASHBOARDS_SSH_KEY_PASSWORD = 'SENHA_DA_CHAVE'
```

Teste primeiro se o SSH responde:

```powershell
Test-NetConnection bastion.example.com -Port 22
ssh -p 22 ssh_user@bastion.example.com
```

## How to — PostgreSQL com Patroni e Consul

```powershell
$env:CONSUL_HTTP_TOKEN = 'TOKEN_SE_NECESSARIO'
.\.venv\Scripts\python.exe app.py `
  --host vip-ou-haproxy-postgres `
  --database postgres `
  --user monitor `
  --password 'SUA_SENHA' `
  --patroni-url 'http://pg01:8008' `
  --consul-url 'http://consul01:8500' `
  --consul-service 'patroni' `
  --consul-token $env:CONSUL_HTTP_TOKEN
```

Em ambientes sem ACL, omita `--consul-token`. Valide o serviço:

```powershell
Invoke-RestMethod -Uri 'http://consul01:8500/v1/health/service/patroni?passing=false'
```

## Teclas

| Tecla | Ação |
|---|---|
| `R` | Atualiza todos os painéis imediatamente |
| `K` | Cancela a query selecionada em Sessions ou Queries |
| `Q` | Sai da aplicação |
| `F1`–`F12` | Dashboard, Sessions, Top SQL, Waits, Locks, Replication, WAL, Vacuum, Tables, Indexes, Settings e Bloat |
| `Ctrl+1`–`Ctrl+9` | Databases, Queries, Long TX, Slots, Checkpoints, Archiver, SSL, Patroni e Consul |
| `P` / `B` / `F` / `C` / `A` | Performance, Backup, Filesystem/Tablespaces, Capacity e Advisor |
| `O` | CPU, memória, swap, load e filesystems do host via SSH |

## Métricas do sistema operacional e filesystem livre

O SQL do PostgreSQL informa o tamanho utilizado por database, relação e tablespace, mas não informa com segurança o espaço livre do filesystem. Para CPU, RAM, swap, load, espaço usado e espaço disponível, configure acesso SSH somente leitura ao Linux do PostgreSQL:

```powershell
.\.venv\Scripts\python.exe app.py `
  --host 'db.internal.example' --port 5432 --database 'app_db' --user 'monitor' --sslmode prefer `
  --os-host 'db.internal.example' --os-port 22 --os-user 'usuario_linux'
```

Defina a senha fora da linha de comando:

```powershell
$env:POSTGRES_DASHBOARDS_OS_PASSWORD = 'SENHA_DO_USUARIO_LINUX'
```

Pressione `O` para abrir Host OS. A coleta executa somente `cat /proc/loadavg`, `free -b` e `df -Pk`; ela não altera o servidor.

Quando o host Linux só puder ser alcançado por um bastion, combine `--os-host` com as opções `--ssh-host`, `--ssh-user` e autenticação do túnel. A conexão SSH ao host de destino será aberta através do bastion.

## Backup

O painel `B` apresenta:

- execução atual de `pg_basebackup`, progresso, bytes transmitidos e duração;
- quantidade de WALs arquivados;
- último WAL arquivado e sua idade;
- falhas do archiver posteriores ao último sucesso.

Histórico de pgBackRest ou Barman não fica armazenado nas views nativas do PostgreSQL. Para exibi-lo é necessária uma consulta somente leitura à ferramenta instalada no servidor de backup.
| `Tab` / setas | Navega entre painéis, tabelas e linhas |

`K` usa `pg_cancel_backend`: interrompe a consulta atual, mas não encerra a conexão inteira.

## Solução de problemas

### `py` ou Python 3.12 não encontrado

Instale Python 3.12 marcando a opção **Add Python to PATH**, feche e abra o PowerShell e confira:

```powershell
py -0p
py -3.12 --version
```

### Timeout ou connection refused

```powershell
Test-NetConnection servidor-postgres -Port 5432
Test-NetConnection pg01 -Port 8008
Test-NetConnection consul01 -Port 8500
```

Confira também `listen_addresses`, `pg_hba.conf`, firewall, VIP/HAProxy e DNS.

### Métricas ou textos aparecem vazios

```sql
GRANT pg_monitor TO monitor;
```

### TLS obrigatório

Use `--sslmode require`. Para validação completa de certificado, configure certificados do cliente e utilize uma política compatível no servidor.

### Log

O log fica no diretório temporário do sistema:

```powershell
Get-Content (Join-Path $env:TEMP 'postgres_dashboards.log') -Tail 100
```

## Estrutura

```text
postgres-dashboards/
├── app.py
├── postgres_dashboards.tcss
├── install.ps1
├── install.sh
├── requirements.txt
├── pyproject.toml
└── core/
    ├── config.py
    ├── connection_manager.py
    └── version.py
```

## Compatibilidade

O painel Slots usa `wal_status` e `safe_wal_size`, disponíveis no PostgreSQL 13+. Patroni e Consul são opcionais e não são necessários para instâncias comuns.

## Segurança

- use um usuário dedicado com `pg_monitor`;
- não use superuser para monitoramento;
- evite salvar senha e token em scripts versionados;
- prefira variáveis protegidas ou um gerenciador de segredos;
- restrinja as APIs do Patroni e Consul por rede e ACL.

## Licença

MIT.
