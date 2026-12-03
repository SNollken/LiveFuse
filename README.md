# LiveFuse

App desktop local (Windows) para conectar eventos TikTok LIVE a ações seguras em Minecraft. Fonte: TikFinity Desktop WebSocket local; motor de regras próprio; ações fechadas/allowlist; UI PyQt6. Marca própria: LiveFuse.

## Estado atual

- **Desktop PyQt6 (principal):** `py -3.12 -m bridge.desktop`
  - `LIVEFUSE_STUB=1`: controller stub, sem persistência/sessão real.
  - Default: `LiveFuseController` com sessão real, config versionada em `%LOCALAPPDATA%/LiveFuse/config.json` (migração/fallback do legado `%LOCALAPPDATA%/instalação legada anterior/config.json`).
- **CLI TOML legado:** `py -3.12 -m bridge.main --config config.toml [--dry-run]`. Contrato TOML mantido para CLI; desktop usa JSON próprio (schemas diferentes, ver `config.example.toml`).
- **Gate E2E live real:** BLOQUEADO por ambiente autorizado. Não executar/alegar validação E2E live real sem ambiente autorizado, credenciais/infra de teste aprovadas e janela controlada.

## Requisitos

- Windows, Python 3.12 (`py -3.12`).
- TikFinity Desktop na **mesma máquina** do app/bridge.

Instalação deps:

```powershell
py -3.12 -m pip install -r requirements.txt
```

## Configuração

### Desktop (JSON)

- Caminho: `%LOCALAPPDATA%/LiveFuse/config.json` (schema versionado; segredos proibidos no JSON).
- Campos relevantes: `ws_url`, `rcon_host`, `rcon_port`, `rcon_password_env`, `dry_run`, `log_all`, `arm_on_start`, `allowed_events`, `action_rules`.
- Senha RCON: **somente** por variável de ambiente nomeada em `rcon_password_env` (default `RCON_PASSWORD`). Nunca salvar senha no arquivo.

### CLI legado (TOML)

1. Copiar exemplo:

   ```powershell
   Copy-Item config.example.toml config.toml
   ```

2. Ajustar `config.toml`. Não commitar segredo real.
3. Definir senha RCON por env:

   ```powershell
   $env:RCON_PASSWORD = "<senha-rcon>"
   ```

`config.example.toml` define `[bridge].rcon_password_env = "RCON_PASSWORD"` e `dry_run = true`. Contrato CLI: `[bridge]`, `[events].allowed`, `[commands]` templates.

## Execução

### Desktop

```powershell
py -3.12 -m bridge.desktop
```

Checklist antes de live: TikFinity conectado, WS local `ws://127.0.0.1:21213/`, túnel RCON loopback ativo, env de senha definido, dry-run/simulação validado.

### CLI legado

Dry-run primeiro (sem enviar comando RCON):

```powershell
py -3.12 -m bridge.main --config config.toml --dry-run
```

Validar logs/eventos mapeados. Depois, sem dry-run:

```powershell
py -3.12 -m bridge.main --config config.toml
```

## Túnel SSH RCON (obrigatório para envio real)

Abrir túnel local antes de rodar bridge sem dry-run/simulação real:

```powershell
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:25575:127.0.0.1:25575 <host-ssh>
```

Regras:
- NÃO usar `ClearAllForwardings`.
- NÃO usar alias `VPS-tunnel`.
- NÃO usar porta `3000/21213`.
- RCON permanece local via loopback/túnel; nunca expor RCON.

## TikFinity Desktop / WebSocket

- Endpoint: `ws://localhost:21213/` (servido pelo TikFinity Desktop na mesma máquina).
- Antes de conectar: abrir TikFinity, informar username TikTok, clicar Connect, manter live ativa.
- Ativar WebSockets em `Settings/Tools -> WebSockets` (porta default `21213`).
- `log_all` ajuda a descobrir schema real de eventos/payloads.

## Eventos suportados

- `chat`, `gift`, `share`, `follow`, `like`, `roomUser`, `subscribe`

## Presets alinhados (catálogo seguro)

Presets disponíveis na UI/API: `gift_say`, `gift_spawn_zombie`, `follow_say`, `share_say`, `like_colheita_random`, `chat_colheita_boa`, `chat_colheita_ruim`. Presets mapeiam para `action_ref` do catálogo fechado (`say`, `spawn_zombie`, `reward_random`, `reward_good`, `reward_bad` e aliases compatíveis). Sem comando livre.

## Segurança e invariantes

- Nunca expor RCON. Host RCON só loopback/túnel local (`127.0.0.1`/`localhost`/`::1`).
- Comandos somente allowlist: prefixo `say ` ou `function livefuse:`. Templates/placeholders permitidos: `{user}`, `{gift}`, `{count}`.
- Sem `@a` punitivo. Sem comando livre vindo de chat/evento.
- **Dry-run/simulação:** não abre socket RCON; ações renderizadas são contabilizadas como simuladas.
- **Timeout RCON pós-envio:** resultado incerto, **sem retry automático** (`action_uncertain_timeout`, razão `timeout_after_send_no_retry`).
- **Pausa/desarme:** descarta pendências; transições registradas em log/sessão.
- Segredos fora de arquivo versionado; senha RCON só por env.
- Export de logs: sanitiza por padrão; respeita `log_all` para incluir payloads/campos omitidos quando configurado.

## Export de logs

UI desktop oferece exportação de logs. Exportação gera JSON local com `controller_logs` e `session_logs` sanitizados por padrão; com `log_all=true`, inclui payload/campos detalhados conforme política de sanitização segura (segredos sempre redigidos).

## Troubleshooting

| Sintoma | Checagem |
|---|---|
| WS não conecta | TikFinity aberto, username conectado, live ativa, WebSockets ativado porta 21213, `ws_url` local |
| RCON falha | Túnel SSH ativo no loopback 25575, env nomeado por `rcon_password_env` definido, host/porta loopback corretos |
| Evento ignorado | Evento permitido, regra habilitada, filtro/cooldown, validar payload com `log_all` |
| Comando bloqueado | Confirmar allowlist `say `/`function livefuse:` e ausência de alvo punitivo/comando livre |
| Ação incerta | Timeout pós-envio RCON: não houve retry automático; verificar estado no servidor antes de repetir manualmente |
| Simulação não envia | Esperado quando dry-run/simulação ativo; desativar apenas com túnel/ambiente seguro |
| Export de logs incompleto | Verificar `log_all`; segredos são sempre redigidos, payload pode ser omitido por padrão |

## Desenvolvimento

- Testes: `py -3.12 -m unittest discover -s tests -p "test_*.py"`
- UI smoke: `py -3.12 -m unittest tests.test_ui_smoke -v`
- Build PyInstaller: `py -3.12 -m PyInstaller LiveFuse.spec` (validar assets/deps no ambiente de build).
- Gate E2E live real: **BLOQUEADO por ambiente autorizado**. Simulação/local tests não substituem E2E live real.
