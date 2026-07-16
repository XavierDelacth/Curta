# Auditoria Técnica: Reconexão Automática em Live Streaming

**Data:** 2026-07-16  
**Objetivo:** Diagnosticar por que o viewer (e broadcaster) não reconecta automaticamente após perda de conectividade  
**Repositórios auditados:** curta_Desktop, curta_web, curta_backend

---

## 1. Mapa do Fluxo de Live End-to-End

### 1.1 Protocolos por Ponta

| Ponta | curta_Desktop | curta_web |
|-------|---------------|-----------|
| **Broadcaster** | WebRTC WHIP → MediaMTX (`:8889`) | WebRTC WHIP → MediaMTX (`:8889`) |
| **Viewer (baixa latência)** | HLS via hls.js (`:8888`) | WebRTC WHEP → MediaMTX (`:8889`) → fallback HLS |
| **Eventos em tempo real** | SSE (`/live/:id/events`) | Nenhum (polling de viewer count a cada 5s) |

**Nota crítica:** O curta_Desktop **não usa WHEP no viewer** — usa apenas HLS. O curta_web tenta WHEP primeiro e faz fallback para HLS.

### 1.2 Sequência de Chamadas

#### Iniciar Live (ambos)
```
1. POST /api/v1/live/iniciar       → cria registo no DB, status="ativa"
2. POST /api/v1/live/:id/whip      → proxy SDP para MediaMTX (:8889)
3. [broadcaster envia media via WebRTC]
4. MediaMTX gera HLS em :8888
```

#### Viewer Assistir
```
Desktop: GET /live-hls/:id/master.m3u8  → hls.js carrega segmentos HLS
Web:     POST /api/v1/live/:id/whep     → WebRTC WHEP receiver
         (se falhar) → fallback para HLS via hls.js
```

#### Terminar Live
```
1. DELETE /api/v1/live/:id/whip   → desconecta publisher do MediaMTX
2. POST /api/v1/live/:id/terminar → DB delete, cleanup HLS files (60s delay)
3. Broadcast SSE {"type":"ended"} → viewers notificados
```

### 1.3 Estado da Sessão

| Lado | Onde fica o estado | Persistência |
|------|-------------------|--------------|
| **Server (DB)** | `live_streams` table (`status`, `ultimo_chunk_em`) | PostgreSQL, mas **live é DELETADA no terminar** |
| **Server (memória)** | `_live_viewers` dict (SSE queues), `_active_processes` (FFmpeg) | In-memory, perdido no restart |
| **Server (MediaMTX)** | WebRTC transport state, HLS segments on disk | MediaMTX process |
| **Client Desktop** | hls.js internal state, EventSource readyState | Tudo in-memory |
| **Client Web** | RTCPeerConnection state, hls.js state | Tudo in-memory |

---

## 2. curta_Desktop (Viewer/Broadcaster Tauri)

### 2.1 Ficheiros Envolvidos

| Ficheiro | Linhas | Papel |
|----------|--------|-------|
| `src/screens/live/LivePlayerScreen.tsx` | 190 | Player viewer (HLS) |
| `src/screens/live/LiveStreamScreen.tsx` | 247 | Broadcaster (WHIP) |
| `src/screens/live/LiveIndexScreen.tsx` | 97 | Formulário criar live |
| `src/services/live-service.ts` | 39 | Chamadas API |
| `src/components/ui/web-live-card.tsx` | 108 | Card de live na home |
| `src/App.tsx:97-99` | — | Rotas live |

### 2.2 Viewer — LivePlayerScreen.tsx

#### Tecnologia: HLS via hls.js
- URL construída manualmente: `${BASE_URL.replace('/api/v1', '')}/live-hls/${id}/master.m3u8` (linha 28)
- Configuração LL-HLS agressiva (linha 48): `liveSyncDuration: 0.3`, `maxBufferLength: 2`, `backBufferLength: 0`

#### Handler de Erro HLS (linhas 52-58):
```typescript
hls.on(Hls.Events.ERROR, (_event, data) => {
  if (data.fatal) {
    if (data.type === Hls.ErrorTypes.NETWORK_ERROR) hls.startLoad();  // linha 54
    else if (data.type === Hls.ErrorTypes.MEDIA_ERROR) hls.recoverMediaError(); // linha 55
    else setIsBuffering(false); // linha 56 — erro fatal desconhecido: apenas esconde spinner
  }
});
```

**Problemas:**
- `NETWORK_ERROR`: chama `startLoad()` sem backoff, sem contador, sem delay. Uma única tentativa.
- Após hls.js esgotar retries internos, dispara erro fatal não-recoverável → linha 56 apenas esconde o spinner → **vídeo congela silenciosamente**.
- Erros não-fatais: **completamente ignorados** (linha 53 só verifica `data.fatal`).
- **Não existe** listener para evento `error` no elemento `<video>` (linhas 68-85: só `play`, `pause`, `waiting`, `canplay`).

#### SSE / EventSource (linhas 87-98):
```typescript
const eventSource = new EventSource(`${BASE_URL}/live/${id}/events`);
eventSource.onmessage = (e) => {
  try {
    const event = JSON.parse(e.data);
    if (event.type === 'ended') handleEnded();
  } catch {}
};
eventSource.onerror = () => {};  // linha 96 — SILENCIOSO, zero monitorização
return () => eventSource.close();
```

**Problemas:**
- `onerror` é um no-op. O EventSource do browser reconecta automaticamente por spec, mas não há monitorização do `readyState`.
- O SSE só deteta evento `ended`. **Não deteta** interrupção do broadcaster ou queda de rede do servidor.

#### Listeners online/offline: **NENHUM**
- Zero `window.addEventListener('online', ...)` ou `window.addEventListener('offline', ...)` em todo o ficheiro.

#### Modo de Falha Quando a Rede Cai:
1. hls.js dispara `NETWORK_ERROR` fatal → `startLoad()` (linha 54)
2. Se falhar novamente, outro `NETWORK_ERROR` → `startLoad()` otra vez
3. Após hls.js esgotar retries, pode disparar erro não-recoverável → **linha 56: esconde spinner, vídeo congela**
4. **Quando a rede volta: nada acontece.** Não há listener de `online`, não há retry, não há polling. O stream HLS está morto.

#### Fetch de Detalhe da Live (linhas 30-33):
```typescript
liveService.obter(id).then((data) => { setLive(data); setLiveLoading(false); })
  .catch(() => { setLiveLoading(false); });
```
- Erro: apenas esconde loading. Se `live` fica `null`, a UI mostra "Live Encerrada" — **enganoso** se o problema é de rede.

### 2.3 Broadcaster — LiveStreamScreen.tsx

#### WHIP Connection (startWhipBroadcast, linhas 13-100):
- RTCPeerConnection com **apenas STUN** (linhas 22-27): `stun:stun.l.google.com:19302`. **Sem TURN servers** — utilizadores atrás de NAT simétrico falham silenciosamente.
- `connectionstatechange` handler (linha 29): **vazio no-op** `() => {}`
- `iceconnectionstatechange` handler (linhas 84-88): detecta `failed`/`disconnected` → `onError('Ligação WebRTC perdida.')` → apenas mostra mensagem de erro, **sem reconexão automática**.
- Timeout de ICE gathering: 5 segundos hardcoded (linhas 54-63).

**Problemas críticos:**
- **Zero reconexão automática** quando a conexão WebRTC cai.
- Sem handler para `connectionstatechange` (apenas `iceconnectionstatechange`).
- Sem keepalive/heartbeat na conexão WebRTC.
- Sem TURN servers.

### 2.4 Live Service (live-service.ts)

- `pushChunkWithRetry` (linhas 6-22): existe com exponential backoff (1s, 2s, 4s, max 8s, 3 retries) — **mas é dead code, nunca é chamado** em lado nenhum.
- SSE EventSource é criado diretamente no `LivePlayerScreen`, fora do service layer.

---

## 3. curta_web (Viewer/Broadcaster Web)

### 3.1 Ficheiros Envolvidos

| Ficheiro | Linhas | Papel |
|----------|--------|-------|
| `src/components/live/LivePlayer.tsx` | 93 | Player viewer (WHEP → HLS fallback) |
| `src/components/live/useWhepPlayer.ts` | 98 | Hook WebRTC WHEP |
| `src/hooks/useWhipBroadcaster.ts` | 148 | Hook WebRTC WHIP |
| `src/pages/live/LivePlayerPage.tsx` | 48 | Página viewer |
| `src/pages/live/LiveStreamPage.tsx` | 108 | Página broadcaster |
| `src/pages/live/CreateLivePage.tsx` | 94 | Criar live |
| `src/api/live-service.ts` | 58 | Chamadas API |
| `src/App.tsx:68-70` | — | Rotas live |

### 3.2 Viewer — LivePlayer.tsx + useWhepPlayer.ts

#### Estratégia: WHEP primeiro, fallback HLS

**Fase 1 — WHEP** (useWhepPlayer.ts):
- Cria `RTCPeerConnection` com STUN (linha 5), adiciona transceiver `recvonly` (linha 61-66)
- Envia SDP offer para `POST /live/:id/whep` (linha 69-72)
- Se ICE state → `failed`/`disconnected` (linhas 46-51): `cleanup()` + `onFallback()` → muda para HLS
- Timeout 5s sem track recebido (linhas 53-58): `cleanup()` + `onFallback()` → muda para HLS
- **Zero reconexão WHEP** — uma vez que falha, muda permanentemente para HLS

**Fase 2 — HLS** (LivePlayer.tsx, linhas 43-62):
```typescript
hlsRef.current = new Hls({ lowLatencyMode: true });
hlsRef.current.loadSource(live.hls_url);
hlsRef.current.attachMedia(video);
hlsRef.current.on(Hls.Events.MANIFEST_PARSED, () => video.play().catch(() => {}));
```

**CRÍTICO: Não existe `Hls.Events.ERROR` handler.** Se o HLS encontrar erro fatal, o vídeo congela silenciosamente. Comparação com Desktop:

| Aspecto | curta_Desktop | curta_web |
|---------|---------------|-----------|
| Handler `Hls.Events.ERROR` | Sim (parcial, sem backoff) | **NÃO EXISTE** |
| Deteta `NETWORK_ERROR` | Sim (startLoad) | Não |
| Deteta `MEDIA_ERROR` | Sim (recoverMediaError) | Não |
| Erros fatais → utilizador | Spinner esconde, vídeo congela | Vídeo congela, sem indicação |

#### Listeners online/offline: **NENHUM** em todo o `src/`

#### SSE/EventSource: **NENHUM** em todo o `src/`
- Não existe EventSource em lado nenhum do curta_web.
- Viewer count é pollado a cada 5 segundos (LivePlayerPage.tsx:21-24).
- Live status não é monitorizado após o carregamento inicial.

### 3.3 Broadcaster — useWhipBroadcaster.ts

- ICE monitoring (linhas 57-62): deteta `failed`/`disconnected` → `setStatus('error')` + mensagem
- **Zero reconexão automática** — utilizador deve clicar "Iniciar" manualmente
- Guard: se `pcRef.current` existe, `iniciar` retorna imediatamente (linha 17) — não pode reiniciar enquanto conectado
- Parar (linhas 114-135): DELETE `/live/:id/whip`, catch silenciado (linha 129)
- **Sem TURN servers** (apenas STUN, linha 7)
- **Sem `online`/`offline`/`visibilitychange` listeners**

### 3.4 Comparação Desktop vs Web

| Aspeto | curta_Desktop | curta_web | Diferença |
|--------|---------------|-----------|-----------|
| **Viewer protocolo** | HLS apenas | WHEP → fallback HLS | Web tem WHEP, Desktop não |
| **HLS error handler** | Sim (parcial) | **Não existe** | Desktop é melhor |
| **SSE/EventSource** | Sim (para `ended`) | Não existe | Desktop tem, Web não |
| **Reconexão automática** | Nenhuma | Nenhuma | Igual (ambas falham) |
| **`online`/`offline`** | Nenhum | Nenhum | Igual (ambas falham) |
| **Broadcaster reconexão** | Nenhuma | Nenhuma | Igual |
| **TURN servers** | Não | Não | Igual |
| **Código partilhado** | Não — duplicado | Não — duplicado | Implementações independentes |

---

## 4. curta_backend (Servidor)

### 4.1 Ficheiros Envolvidos

| Ficheiro | Linhas | Papel |
|----------|--------|-------|
| `app/api/v1/routes/live.py` | 513 | Endpoints REST + SSE + WHIP/WHEP proxy |
| `app/services/live_service.py` | 415 | FFmpeg, browser HLS, auto-termination, cleanup |
| `app/models/live.py` | 37 | Modelo SQLAlchemy `LiveStream` |
| `app/schemas/schemas.py:389-451` | 63 | Schemas Pydantic |
| `main.py:104-131, 201, 209-257` | ~80 | Lifespan, proxy HLS |
| `mediamtx.yml` | 42 | Config MediaMTX |

### 4.2 WHIP Ingest (routes/live.py:144-205)

- Backend é um **proxy fino** para MediaMTX (`localhost:8889/{live_id}/whip`)
- Valifica utilizador é criador da live (linha 155-156)
- Encaminha SDP offer → MediaMTX retorna SDP answer
- Atualiza `ultimo_chunk_em` no DB (linha 193) — **apenas no connect, nunca durante a stream**

### 4.3 WHEP Playback (routes/live.py:232-294)

- **Sem autenticação** — qualquer pessoa pode assistir
- Proxy para MediaMTX (`localhost:8889/{live_id}/whep`)
- Se source=`"browser"`, retorna 404 (força cliente a usar HLS)
- DELETE WHEP (linhas 277-294): também sem auth, usa `Location` header da resposta original

### 4.4 O Que Acontece Quando o Viewer Perde a Conexão

**WebRTC/WHEP:**
- O cliente (browser) deteta ICE `failed`/`disconnected`
- Se o cliente chamar `DELETE /live/:id/whep`, o backend encaminha para MediaMTX limpar o transport
- Se o cliente **não chamar** (crash, queda de rede): MediaMTX trata internamente com timeouts (`webrtcHandshakeTimeout: 10s` na config)
- **O backend NÃO monitoriza** estado WebRTC dos viewers — não tem tracking de conexões individuais
- **A sessão de live NÃO é fechada** por causa de um viewer sair — a live continua ativa

**SSE:**
- `request.is_disconnected()` deteta disconnect (linha 478)
- Queue é removida de `_live_viewers` no `finally` (linhas 487-489)
- **Limpeza correta** — não há problema do lado do servidor

### 4.5 Timeouts e Keep-alive

| Mecanismo | Localização | Detalhes |
|-----------|-------------|----------|
| Auto-termination loop | `live_service.py:387-403` | Executa a cada 30s. Termina lives sem chunks há 3min (ativas) ou 10min (init) |
| Check MediaMTX API | `live_service.py:314-327` | Antes de terminar, verifica se stream está ativa no MediaMTX — se sim, renova `ultimo_chunk_em` |
| SSE keepalive ping | `routes/live.py:483-485` | Timeout 30s → envia `{"type":"ping","viewers":N}` |
| MediaMTX timeouts | `mediamtx.yml:429-431` | `webrtcHandshakeTimeout: 10s`, `webrtcTrackGatherTimeout: 2s` |
| HLS cleanup delay | `live_service.py:295-302` | 60s delay antes de apagar ficheiros HLS |

### 4.6 Reconexão ao Mesmo Endpoint

**Viewer reconecta a `GET /live-hls/:id/master.m3u8`:**
- Se a live ainda está ativa: MediaMTX continua a servir HLS → **responde corretamente**
- Se a live foi terminada: os ficheiros HLS foram apagados (60s depois do terminar) → **retorna 404**
- Se a live foi auto-terminada: idêntico ao caso acima

**Viewer reconecta a `POST /live/:id/whep`:**
- Se a live está ativa e source=`whip`: MediaMTX aceita nova conexão WHEP → **funciona**
- Se a live foi terminada: live não existe no DB → **retorna 404**

**Broadcaster reconecta a `POST /live/:id/whip`:**
- Se a live está ativa: MediaMTX aceita novo publisher (substitui o anterior) → **funciona**
- Se a live foi auto-terminada (DB delete): **retorna 404** — live já não existe

### 4.7 Rate Limiting

- Limite global: **60 requests/minuto por IP** (`main.py:56`)
- **Nenhum endpoint de live** tem rate limiting específico
- Reconexões rápidas repetidas (backoff exponencial) não devem atingir este limite

### 4.8 Problema: Auto-Termination vs Reconexão

**Cenário problemático:**
1. Broadcaster WHIP perde rede por >3 minutos
2. MediaMTX deteta transport inativo
3. Auto-termination loop (a cada 30s) verifica: `ultimo_chunk_em` > 3min old + MediaMTX path inativo
4. **Live é terminada e DB row DELETADA**
5. Broadcaster reconecta → `POST /live/:id/whip` → **404** (live já não existe)
6. Broadcaster precisa de criar nova live

**Janela de tolerância: 3 minutos** (`STALE_ACTIVE_TIMEOUT_MINUTES = 308`) — pode ser curta para quedas de rede.

---

## 5. Diagnóstico Consolidado

| Camada | Problema encontrado | Ficheiro:linha | Severidade |
|--------|-------------------|----------------|------------|
| **curta_Desktop** | Sem listener `window online/offline` — player não reage à restauração de rede | `LivePlayerScreen.tsx` (todo o ficheiro) | **Bloqueante** |
| **curta_Desktop** | hls.js retry sem backoff nem limite visível — após exaustão, vídeo congela silenciosamente | `LivePlayerScreen.tsx:54` | **Bloqueante** |
| **curta_Desktop** | Sem listener `error` no elemento `<video>` — erros de media não detetados | `LivePlayerScreen.tsx:68-85` | **Parcial** |
| **curta_Desktop** | `eventSource.onerror` é no-op silencioso — falha SSE ignorada | `LivePlayerScreen.tsx:96` | **Parcial** |
| **curta_Desktop** | Sem polling de status da live para detetar disconnect do broadcaster | `LivePlayerScreen.tsx` (ausente) | **Parcial** |
| **curta_Desktop** | Broadcaster WHIP sem reconexão automática — `oniceconnectionstatechange` apenas mostra erro | `LiveStreamScreen.tsx:84-88` | **Bloqueante** |
| **curta_Desktop** | `connectionstatechange` handler é no-op vazio | `LiveStreamScreen.tsx:29` | **Parcial** |
| **curta_Desktop** | Sem TURN servers — NAT simétrico falha silenciosamente | `LiveStreamScreen.tsx:22-27` | **Parcial** |
| **curta_Desktop** | Erro de fetch de detalhe mostra "Live Encerrada" enganoso | `LivePlayerScreen.tsx:30-33` | **Parcial** |
| **curta_web** | **Zero** handler `Hls.Events.ERROR` — erros HLS fatais congelam vídeo silenciosamente | `LivePlayer.tsx:43-62` | **Bloqueante** |
| **curta_web** | Sem listener `window online/offline` | `LivePlayer.tsx` + `useWhepPlayer.ts` (todo o ficheiro) | **Bloqueante** |
| **curta_web** | Sem SSE/EventSource — live status não é monitorizado | `src/` (ausente em todo o projeto) | **Bloqueante** |
| **curta_web** | WHEP falha → fallback HLS (one-shot) → HLS falha → nada acontece | `useWhepPlayer.ts:46-51` + `LivePlayer.tsx:43-62` | **Bloqueante** |
| **curta_web** | Broadcaster WHIP sem reconexão automática | `useWhipBroadcaster.ts:57-62` | **Bloqueante** |
| **curta_web** | `enviarOfertaWhep` sem check `resp.ok` — lê body mesmo em erro | `live-service.ts:33-46` | **Parcial** |
| **curta_web** | Sem TURN servers | `useWhipBroadcaster.ts:7`, `useWhepPlayer.ts:5` | **Parcial** |
| **curta_web** | `getUserMedia` catch silenciado — permissão câmara negada sem feedback | `LiveStreamPage.tsx:28` | **Parcial** |
| **curta_backend** | Auto-termination mata live após 3min sem chunks — broadcaster não pode reconectar | `live_service.py:308,330-384` | **Bloqueante** |
| **curta_backend** | `ultimo_chunk_em` atualizado apenas no connect WHIP, nunca durante a stream | `routes/live.py:193` | **Parcial** |
| **curta_backend** | SSE não envia estado inicial ao reconectar — cliente não sabe se live está pausada/ativa | `routes/live.py:465-491` | **Parcial** |
| **curta_backend** | WHEP DELETE sem autenticação — qualquer pessoa pode desconectar viewers | `routes/live.py:277-294` | **Parcial** |
| **curta_backend** | Zero testes para live streaming | `tests/` (ausente) | **Parcial** |

---

## 6. Plano de Correção Proposto

### Prioridade 1 — Desbloquear reconexão do viewer (Desktop)

**6.1.1 Adicionar listener `online` no LivePlayerScreen.tsx**
- **O que:** `window.addEventListener('online', () => hls.startLoad())` 
- **Onde:** `LivePlayerScreen.tsx`, dentro do `useEffect` que configura hls.js (após linha 61)
- **Porquê:** Quando a rede volta, hls.js retoma a carregamento automaticamente
- **Adicionar também:** cleanup no return do useEffect

**6.1.2 Adicionar backoff e limite de retries no handler HLS**
- **O que:** Contar retries de `NETWORK_ERROR`. Após N tentativas (ex: 5), mostrar estado de erro ao utilizador com botão "Tentar novamente"
- **Onde:** `LivePlayerScreen.tsx:52-58`, adicionar `retryCount` ref
- **Porquê:** Atualmente, após exaustão, o vídeo congela silenciosamente

**6.1.3 Adicionar listener `error` no elemento `<video>`**
- **O que:** `video.addEventListener('error', () => { setIsBuffering(false); /* mostrar estado de erro */ })`
- **Onde:** `LivePlayerScreen.tsx`, junto aos outros listeners (linhas 68-85)
- **Porquê:** Erros de media no elemento video não são detetados

**6.1.4 Adicionar estado de erro visível ao utilizador**
- **O que:** Novo state `connectionError: string | null`. Quando hls.js esgota retries ou video element dispara erro, mostrar banner "Ligação perdida. A reconectar..." com retry manual
- **Onde:** `LivePlayerScreen.tsx`, novo estado + UI condicional

### Prioridade 2 — Desbloquear reconexão do viewer (Web)

**6.2.1 Adicionar `Hls.Events.ERROR` handler no LivePlayer.tsx**
- **O que:** Registar listener para `Hls.Events.ERROR` com lógica similar ao Desktop (NETWORK_ERROR → startLoad, MEDIA_ERROR → recoverMediaError, fatal desconhecido → estado de erro)
- **Onde:** `LivePlayer.tsx`, após linha 51 (onde cria `new Hls()`)
- **Porquê:** **Não existe** nenhum handler — é a causa raiz do freeze no web

**6.2.2 Adicionar listener `online` no LivePlayer.tsx**
- **O que:** `window.addEventListener('online', () => { if (hlsRef.current) hlsRef.current.startLoad(); })`
- **Onde:** `LivePlayer.tsx`, no useEffect de HLS (linhas 43-62)

**6.2.3 Adicionar SSE/EventSource para monitorizar status da live**
- **O que:** Criar EventSource para `/live/:id/events` no `LivePlayerPage.tsx` ou `LivePlayer.tsx`. Detetar evento `ended` para mostrar "Live Encerrada"
- **Onde:** `LivePlayerPage.tsx` ou `LivePlayer.tsx`
- **Porquê:** Atualmente não há nenhum mecanismo de eventos em tempo real no web

### Prioridade 3 — Desbloquear reconexão do broadcaster

**6.3.1 Adicionar reconexão automática no WHIP broadcaster (ambos os clientes)**
- **O que:** Quando `iceConnectionState` → `failed`/`disconnected`, aguardar 3s e tentar renegotiar (criar nova offer SDP e enviar ao mesmo endpoint WHIP)
- **Onde:** 
  - Desktop: `LiveStreamScreen.tsx:84-88`
  - Web: `useWhipBroadcaster.ts:57-62`
- **Porquê:** Atualmente o broadcaster apenas mostra erro e fica preso

**6.3.2 Adicionar listener `online` no broadcaster**
- **O que:** `window.addEventListener('online', () => { if (state === 'error') reconnectWHIP(); })`
- **Onde:** Ambos os ficheiros de broadcaster
- **Porquê:** Quando a rede volta, o broadcaster deve tentar reconectar automaticamente

### Prioridade 4 — Backend: aumentar janela de tolerância

**6.4.1 Aumentar `STALE_ACTIVE_TIMEOUT_MINUTES`**
- **O que:** Mudar de 3 para 10 minutos (ou configurável)
- **Onde:** `live_service.py:308`
- **Porquê:** 3 minutos é curto para quedas de rede; um broadcaster que reconecta em 5 minutos já perdeu a live

**6.4.2 Atualizar `ultimo_chunk_em` periodicamente para WHIP streams**
- **O que:** No loop de auto-termination, quando deteta que MediaMTX path está ativo, atualizar `ultimo_chunk_em` (já faz isto na linha 361, mas verificar se é suficiente)
- **Onde:** `live_service.py:355-362`
- **Porquê:** Garantir que streams WHIP ativos não são falsely terminados

**6.4.3 Enviar estado inicial no SSE**
- **O que:** Ao conectar, enviar `{"type": "status", "status": "ativa"}` imediatamente
- **Onde:** `routes/live.py:469-473`, adicionar `await queue.put({"type": "status", "status": live.status"})` antes do loop
- **Porquê:** Viewer que reconecta via SSE não sabe o estado atual da live

### Prioridade 5 — Melhorias parciais

**6.5.1 Adicionar TURN servers**
- **O que:** Adicionar pelo menos um servidor TURN (ex: `turn:openrelay.metered.ca:80`) à configuração ICE
- **Onde:** `LiveStreamScreen.tsx:22-27` (Desktop), `useWhipBroadcaster.ts:7` (Web), `useWhepPlayer.ts:5` (Web)
- **Porquê:** Utilizadores atrás de NAT simétrico não conseguem ligar

**6.5.2 Corrigir `enviarOfertaWhep` sem check de erro**
- **O que:** Adicionar `if (!resp.ok) throw new Error(...)` antes de ler o body
- **Onde:** `live-service.ts:33-46` (web)

**6.5.3 Adicionar polling de status da live no viewer**
- **O que:** A cada 10s, fazer `GET /live/:id` para verificar se status mudou para `terminada`
- **Onde:** `LivePlayerScreen.tsx` (Desktop), `LivePlayerPage.tsx` (Web)
- **Porquê:** Detetar disconnect do broadcaster mesmo sem SSE funcional

**6.5.4 Autenticar WHEP DELETE**
- **O que:** Exigir token de autenticação para DELETE WHEP
- **Onde:** `routes/live.py:277-294`

### Ordem Recomendada de Implementação

1. **6.1.1** + **6.2.2** — Listeners `online` (desbloqueia reconexão básica, rápido de implementar)
2. **6.2.1** — HLS error handler no web (corrige a causa raiz do freeze no web)
3. **6.1.2** — Backoff no Desktop HLS (melhora retry existente)
4. **6.4.1** — Aumentar timeout backend (desbloqueia reconexão do broadcaster)
5. **6.3.1** — Reconexão automática WHIP broadcaster
6. **6.1.3** + **6.1.4** — Error state visível ao utilizador
7. **6.2.3** — SSE no web
8. **6.4.3** — Estado inicial no SSE
9. **6.5.*** — Melhorias parciais (TURN, polling, autenticação)
