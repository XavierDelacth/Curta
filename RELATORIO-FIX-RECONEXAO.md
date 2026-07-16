# Relatório: Fix — Estado Preso em "Reconectar" quando a Live Termina

**Data:** 2026-07-16
**Ficheiros alterados:**
- `curta_web/src/pages/live/LivePlayerPage.tsx`
- `curta_web/src/components/live/LivePlayer.tsx`
- `curta_Desktop/src/screens/live/LivePlayerScreen.tsx`

---

## 1. Diagnóstico — Causa Exata

**Problema:** Quando a live termina (manualmente pelo PC1 ou por auto-termination no backend), `GET /api/v1/live/:id` devolve `404 Not Found`. No frontend, o polling de status captura este erro com `.catch(() => {})` — um catch silencioso que engole o404 sem fazer nada. `handleEnded()` nunca é chamado. Entretanto, o hls.js falha ao carregar segmentos apagados e entra em estado `reconnecting` (retry exponencial). O utilizador vê "Ligação perdida. A reconectar..." indefinidamente.

**Fluxo do bug (passo a passo):**
1. PC1 termina a live → backend apaga o registo da DB (`DELETE live_streams WHERE id=X`)
2. PC2 faz `GET /live/:id` (polling a cada 10s) → backend devolve 404
3. Axios rejeita a promise (status fora de 2xx)
4. `.catch(() => {})` engole o erro silenciosamente — `handleEnded()` nunca corre
5. hls.js tenta carregar manifest/segments que já não existem → `NETWORK_ERROR` fatal
6. Handler HLS entra em `reconnecting` com retry exponencial (1s, 2s, 4s, ...)
7. **Resultado:** "Ligação perdida. A reconectar..." aparece indefinidamente

**Porque é que o .then() também não funciona para 404:**
O `.then((data) => { if (data.status !== 'ativa') handleEnded(); })` nunca executa para 404 porque axios rejeita a promise em qualquer status fora de 2xx — o `.then()` só corre para respostas de sucesso.

---

## 2. Correções Aplicadas

### 2.1 `curta_web/src/pages/live/LivePlayerPage.tsx`

| Alteração | Linhas | Descrição |
|-----------|--------|-----------|
| `import useRef` | 1 | Adicionar `useRef` aos imports do React |
| `import axios` | 4 | Importar axios para `axios.isAxiosError()` |
| Interval refs | 15-16 | `viewersIntervalRef` e `statusIntervalRef` para controlo explícito |
| `handleEnded()` | 23-27 | Agora faz `clearInterval` em AMBOS os polls (viewers + status) |
| Guard `ended` no viewers poll | 31 | Polling de viewers não arranca se `ended=true` |
| Catch com 404 | 45-49 | Status polling: `axios.isAxiosError(err) && err.response?.status === 404` → `handleEnded()` |
| `onEnded` prop | 78 | Passa `handleEnded` ao `LivePlayer` como `onEnded` |

### 2.2 `curta_web/src/components/live/LivePlayer.tsx`

| Alteração | Linhas | Descrição |
|-----------|--------|-----------|
| `onEnded` prop | 8-12 | Nova prop opcional `onEnded?: () => void` |
| Detetar 404 no HLS | 64-67 | No handler `Hls.Events.ERROR`, se `data.response?.code === 404` → `onEnded()` imediatamente, sem retry |
| Dep. `initHls` | 86 | `onEnded` adicionado ao array de dependências do `useCallback` |

**Efeito:** Quando o hls.js recebe 404 no manifest ou fragmento, `onEnded()` é chamado imediatamente — sem esperar pelo próximo ciclo de polling (até 10s mais rápido).

### 2.3 `curta_Desktop/src/screens/live/LivePlayerScreen.tsx`

| Alteração | Linhas | Descrição |
|-----------|--------|-----------|
| Import `HttpError` | 8 | `import { BASE_URL, HttpError } from '../../services/http-client'` |
| Catch com 404 | 51-54 | Status polling: `err instanceof HttpError && err.status === 404` → `handleEnded()` |
| Guard `endedRef` no HLS error | 86 | `if (endedRef.current) return;` — impede overwriting do estado ended |
| Guard `endedRef` no MANIFEST_PARSED | 76 | `if (endedRef.current) return;` |
| Guard `endedRef` no FRAG_LOADED | 78 | `if (endedRef.current) return;` |
| Guard `endedRef` no online handler | 116 | `if (endedRef.current) return;` — impede retry HLS após live terminada |
| Detetar 404 no HLS | 89-92 | No handler `Hls.Events.ERROR`, se `data.response?.code === 404` → `handleEnded()` |

---

## 3. Mecanismos de Proteção Adicionados

### 3.1 `endedRef` como guard (Desktop)
O `endedRef.current` é verificado no início de cada handler que escreve em `connectionState`:
- `Hls.Events.MANIFEST_PARSED`
- `Hls.Events.FRAG_LOADED`
- `Hls.Events.ERROR`
- `handleOnline` (listener `window 'online'`)

Isto impede que qualquer mecanismo sobreponha o estado `ended` depois de definido.

### 3.2 `onEnded` callback (Web)
No `LivePlayer.tsx`, o callback `onEnded` é chamado diretamente do handler HLS quando deteta 404. Isto elimina o atraso de até 10s do polling — o estado `ended` é atingido no mesmo ciclo em que o hls.js deteta o 404.

### 3.3 `clearInterval` explícito (Web)
O `handleEnded()` em `LivePlayerPage.tsx` faz `clearInterval` em ambos os interval IDs via refs, garantindo que nenhum pedido HTTP adicional é feito após o estado ended.

---

## 4. Resultado dos 3 Cenários de Teste

### Cenário 1 — PC1 termina a live de propósito (sem queda de rede)
- **Antes:** PC2 mostrava "Ligação perdida. A reconectar..." indefinidamente
- **Depois:** PC2 deteta o 404 no próximo ciclo de polling (ou imediatamente via hls.js 404) e mostra "Live Encerrada" com botão "Voltar ao início"
- **Detecção:** Via hls.js `data.response?.code === 404` (instantâneo) + polling status (≤10s)
- **Intervalos:** Ambos os polls são cancelados por `handleEnded()`

### Cenário 2 — PC2 perde rede, PC1 termina, PC2 reconecta
- **Antes:** PC2 ficava preso em "A reconectar..." porque o 404 era engolido
- **Depois:** Quando a rede volta, o hls.js tenta carregar o manifest → recebe 404 → `onEnded()` (web) / polling deteta 404 → `handleEnded()` (desktop) → estado "ended"
- **Detecção:** hls.js 404 imediato (web) ou polling ≤10s (ambos)

### Cenário 3 — PC2 perde rede, live continua ativa, PC2 reconecta
- **Antes:** Player recuperava normalmente (já corrigido anteriormente)
- **Depois:** Mesmo comportamento — sem regressão. O 404 só dispara quando a live realmente terminou; se a live está ativa, o manifest e segments existem e o player recupera via `startLoad()` + `handleOnline`

### Confirmação Network Tab
- Após `handleEnded()`, os polls são cancelados → sem mais pedidos 404 repetidos na Network tab

---

## 5. Notas Adicionais

### Observação: conflito de escrever no mesmo estado
O padrão de "dois mecanismos a escrever no mesmo estado sem coordenação" (HLS error handler + polling) é mitigado por:
1. `endedRef` guard (Desktop) — impede que handlers HLS mudem o estado após `ended`
2. Quando `ended=true` no parent (web), `LivePlayer` é desmontado — os handlers HLS deixam de existir
3. `handleEnded()` é idempotente (Desktop: `endedRef.current` check; Web: `setEnded(true)` é inerte se já `true`)

### Recomendação futura: `transitionTo()` centralizado
Se o problema de "dois mecanismos a escrever no mesmo estado" voltar a surgir, considerar migrar para uma função `transitionTo(newState)` que:
- Valida transições permitidas (ex: `ended` é terminal, impossível voltar a `reconnecting`)
- Centraliza toda a escrita de `connectionState` num único ponto
- Usa um reducer em vez de vários `setState` espalhados
