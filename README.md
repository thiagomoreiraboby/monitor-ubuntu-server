# Monitor Ubuntu Server

Ferramenta de monitoramento para hosts Ubuntu com dashboard web e execução em Docker.

Ela suporta dois modos de coleta:

- `local`: lê métricas do host onde o container está rodando
- `ssh`: conecta via SSH em um host Ubuntu remoto e executa o probe de coleta

## O que a ferramenta monitora

- CPU
- memória RAM e swap
- rede
- armazenamento
- GPU NVIDIA via `nvidia-smi`
- sensores térmicos via `lm-sensors`
- processos ativos

## Uso rápido

### Executar com a imagem publicada

No modo `local`, o recomendado é compartilhar o namespace de PID do host. Sem `pid: host`, a coleta de processos pode refletir o namespace do container em vez do host.

```bash
docker run -d \
  --name monitor-ubuntu-server \
  --restart unless-stopped \
  --pid host \
  -p 8080:8080 \
  -e MONITOR_MODE=local \
  -e MONITOR_TARGET_NAME="Meu Ubuntu" \
  -e HOST_ROOT=/hostfs \
  -e HOST_PROC=/proc \
  -v /:/hostfs:ro,rslave \
  thiagomoreiraboby/monitor-ubuntu-server:latest
```

A interface ficará disponível em `http://localhost:8080`.

### Executar com Docker Compose

```bash
docker compose up -d
```

O [docker-compose.yml](/c:/repos/monitor-ubuntu-server/docker-compose.yml) deste repositório já está preparado para usar a imagem publicada e também permite build local.

## Exemplo remoto via SSH

```bash
docker run -d \
  --name monitor-ubuntu-server \
  --restart unless-stopped \
  -p 8080:8080 \
  -e MONITOR_MODE=ssh \
  -e MONITOR_TARGET_NAME="Servidor Produção" \
  -e SSH_HOST=192.168.1.50 \
  -e SSH_PORT=22 \
  -e SSH_USER=ubuntu \
  -e SSH_KEY_PATH=/run/secrets/id_rsa \
  -v C:/Users/thiag/.ssh/id_rsa:/run/secrets/id_rsa:ro \
  thiagomoreiraboby/monitor-ubuntu-server:latest
```

## Dependências no host monitorado

Para sensores e métricas mais completas no host Ubuntu:

```bash
sudo apt update
sudo apt install -y lm-sensors pciutils procps
sudo sensors-detect --auto
```

Para GPU NVIDIA:

```bash
sudo apt install -y nvidia-utils-535
```

Observações:

- o nome de `nvidia-utils-*` varia conforme o driver instalado
- no modo `local`, para expor GPU ao container, use NVIDIA Container Toolkit
- no modo `ssh`, o host remoto precisa ter `python3`, `ps`, `sensors` e, se aplicável, `nvidia-smi`

## Variáveis de ambiente

| Variável | Obrigatória | Padrão | Descrição |
| --- | --- | --- | --- |
| `MONITOR_MODE` | Não | `local` | Define o modo de coleta: `local` ou `ssh`. |
| `MONITOR_TARGET_NAME` | Não | `Ubuntu Host` | Nome amigável exibido na interface. |
| `HOST_ROOT` | Não | `/hostfs` quando existir, senão `/` | Raiz do host usada para leitura de disco no modo local. |
| `HOST_PROC` | Não | `/proc` | Caminho do `/proc` usado para CPU, memória, rede, processos e tabela de mounts no modo local. |
| `PORT` | Não | `8080` | Porta HTTP interna do servidor. |
| `REFRESH_SECONDS` | Não | `5` | Intervalo sugerido de atualização do dashboard. |
| `SSH_HOST` | Sim no modo `ssh` | vazio | Host ou IP do servidor remoto. |
| `SSH_PORT` | Não | `22` | Porta SSH do alvo remoto. |
| `SSH_USER` | Sim no modo `ssh` | vazio | Usuário SSH usado na conexão remota. |
| `SSH_KEY_PATH` | Não | vazio | Caminho da chave privada dentro do container. |
| `SSH_EXTRA_ARGS` | Não | vazio | Argumentos extras repassados ao comando `ssh`. |

## API

- `GET /api/config`: retorna modo, alvo e `refresh_seconds`
- `GET /api/metrics`: retorna o snapshot completo de métricas
- `GET /`: abre o dashboard web

## Documentação detalhada

Veja o guia completo em [docs/CONFIGURATION.md](/c:/repos/monitor-ubuntu-server/docs/CONFIGURATION.md).

## Publicação da imagem

Build:

```bash
docker build -t thiagomoreiraboby/monitor-ubuntu-server:latest .
```

Push:

```bash
docker push thiagomoreiraboby/monitor-ubuntu-server:latest
```
