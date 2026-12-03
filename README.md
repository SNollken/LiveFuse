# LiveFuse

App desktop local (Windows) para conectar eventos TikTok LIVE a ações seguras em Minecraft. Fonte MVP: TikFinity Desktop WebSocket local; motor de regras próprio; ações fechadas/allowlist; UI PyQt6. Marca própria: LiveFuse.

## Escopo

- Pasta base: `C:/Coding/LiveFuse/`.
- Sem commit/push. Nao mexer fora da pasta. Nao tocar na VPS.
- Documentacao alinhada a assinaturas congeladas:
  - `bridge/config.py`: `BridgeConfig`, `load_config(path) -> BridgeConfig`
  - `bridge/rcon.py`: `RconClient`
  - `bridge/mapping.py`: `sanitize_token(...)`, `map_event(...)`
  - `bridge/tikfinity_ws.py`: `TikFinityEvent`, `TikFinityWS`
  - `bridge/main.py`: `main(argv) -> int`

## Requisitos

- Windows, Python 3.12 (`py -3.12`).
- TikFinity Desktop na **mesma maquina** do bridge.

Instalacao deps:

```powershell
py -3.12 -m pip install -r requirements.txt
```

## Setup

1. Copiar config:

   ```powershell
   Copy-Item config.example.toml config.toml
   ```

2. Ajustar `config.toml` conforme necessario. Nao commitar segredo real.
3. Definir senha RCON por env (nunca hardcode em repo/chat):

   ```powershell
   $env:RCON_PASSWORD = "<senha-rcon>"
   ```

   `config.example.toml` define `[bridge].rcon_password_env = "RCON_PASSWORD"`; senha vem de ambiente, nunca do TOML.

## Tune SSH RCON (obrigatorio)

Abrir tunnel local antes de rodar bridge sem dry-run:

```powershell
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:25575:127.0.0.1:25575 <host-ssh>
```

Regras:
- NAO usar `ClearAllForwardings`.
- NAO usar alias `VPS-tunnel`.
- NAO usar porta `3000/21213`.
- RCON permanece local via loopback tunnel; nunca expor RCON.

## TikFinity Desktop / WebSocket

- Endpoint: `ws://localhost:21213/` (servido pelo TikFinity Desktop na mesma maquina).
- Antes de conectar bridge:
  - abrir TikFinity Desktop;
  - entrar username TikTok;
  - clicar Connect;
  - manter live ativa.
- Ativar WebSockets em `Settings/Tools -> WebSockets` (porta default `21213`).
- Usar `log_all` para descobrir schema real de eventos/payloads.

## Execucao

### UI Desktop LiveFuse

```powershell
py -3.12 -m pip install -r requirements.txt
py -3.12 -m bridge.desktop
```

Modos:
- `LIVEFUSE_STUB=1` usa controller stub sem persistência/sessão real.
- Default usa `LiveFuseController` (sessão real + config `%LOCALAPPDATA%/LiveFuse/config.json`, migração/fallback do legado `TikLiveBridge`).

### CLI legado

Entrypoint: `bridge/main.py` (`py -3.12 -m bridge.main`).

Dry-run primeiro (sem enviar comando RCON):

```powershell
py -3.12 -m bridge.main --config config.toml --dry-run
```

Validar logs/eventos mapeados. Depois, sem dry-run:

```powershell
py -3.12 -m bridge.main --config config.toml
```

## Eventos suportados (oficiais)

- `chat`
- `gift`
- `share`
- `follow`
- `like`
- `roomUser`
- `subscribe`

Allowlist em `[events].allowed`; templates em `[commands]` em `config.toml`.
Templates aceitam somente `{user}`, `{gift}`, `{count}` e comandos começam com `say ` ou `function livefuse:`.


## Limites de seguranca

- Nunca expor RCON. Host RCON só loopback/túnel local.
- Nao reiniciar servidor com jogadores.
- Comandos somente da allowlist: prefixo `say ` ou `function livefuse:`.
- Sem `@a` punitivo. Sem comando livre vindo de chat/evento.
- Timeout RCON pós-envio = resultado incerto, sem retry automático.
- Simulação não abre socket RCON. Pausa/desarme descarta pendências.
- Segredos fora de arquivo versionado; senha RCON só por env (`RCON_PASSWORD`).
- Sem cronjob/systemd sem pedido explicito.

## Troubleshooting rapido

| Sintoma | Checagem |
|---|---|
| WS nao conecta | TikFinity aberto, username conectado, live ativa, WebSockets ativado porta 21213 |
| RCON falha | Tunnel SSH ativo no loopback 25575, env nomeado por `[bridge].rcon_password_env` definido, `[bridge].rcon_host`/`rcon_port` corretos |
| Evento ignorado | Evento em `[events].allowed`, template em `[commands]`, validar payload com `log_all` |
| Comando bloqueado | Confirmar allowlist `say `/`function livefuse:` e ausência de alvo punitivo |