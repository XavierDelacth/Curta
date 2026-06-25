# CurtaStream — Visão Geral (Backend)

## Estado Atual (25 Jun 2026)

Tudo implementado e funcional. Aguarda push para origin e restart do servidor.
3 commits ahead of origin: `222c048`, `16e7b39`, `a024bc2`.

### Últimas Alterações (Frontend — sessão atual)
- Botão Offline oculto na web (`Platform.OS !== 'web'`) em `film/[id].tsx` e `profile.tsx`
- Botão "Descarregar" oculto no mobile (`Platform.OS === 'web'`) em `film/[id].tsx`
- Extensão do download na web alterada de `.mp4` para `.curta` (download-service.ts)
- Badge "Offline" no player (`player/[id].tsx:362-367`) quando em modo offline
- Restauro de progresso offline ao abrir player (seek para posição guardada no AsyncStorage)
- `unregisterDownload` chamado ao remover filmes em `downloads.tsx` (individual e "Limpar tudo")
- `confirmClearAll` corrigido para usar `Promise.all` com async/await

---

## Funcionalidades Implementadas

### 1. Certificado Digital Automático
- `auth.py`: `issue_user_certificate()` chamado no registo (non-blocking try/except)
- `UserCertificate` persistido automaticamente
- Certificado serial no JWT (register, login, refresh)
- `TokenResponse` com `certificate_serial` e `certificado`

### 2. Não Repudiação (Pipeline de Vídeo)
- `calcular_hash_video()` em `compression.py` — SHA-256 do MP4 comprimido (stream-copy) **antes** da encriptação .curta
- Hash + serial do certificado do autor guardados em `curta_data` na Fase 1
- `content_hash` + `certificate_serial` persistidos na BD (colunas nullable)
- `GET /verificar-autoria/{curta_id}` devolve hash, serial e detalhes do certificado

### 3. Download / Offline
- `GET /download/{curta_id}?desencriptar=true/false&anexo=true/false`
- `.curta` → `application/x-cryptocurta` (MIME custom, Chrome não intercepta)
- MP4 → `video/mp4`
- `anexo=true` → `Content-Disposition: attachment` (download nativo browser)
- `FileResponse` streaming (sem carregar ficheiro todo em memória)
- R2 proxy através do backend para evitar CORS

### 4. Perfil e Estado
- `GET /certificates/estado` — estado do certificado (fixed datetime comparison)
- `POST /users/me/solicitar-permissao` — eleva role para realizador

---

## Base de Dados (PostgreSQL — Neon)

### Migrations
| Migration | Descrição |
|-----------|-----------|
| `0008_add_capa_importada_path` | Coluna `capa_importada_path` em `curtas_metragens` |
| `0009_add_segundos_assistidos` | Coluna `segundos_assistidos` em `visualizacoes` |
| `0010_visualizacoes_uc` | UniqueConstraint `(utilizador_id, curta_id)` |
| `0011_curtas_content_hash` | Colunas `content_hash` + `certificate_serial` em `curtas_metragens` |

### Head: `0011_curtas_content_hash`

---

## API — Endpoints

| Método | Endpoint | Auth | Descrição |
|--------|----------|------|-----------|
| GET | `/` | — | Lista curtas (filtros: categoria, título, tag, data) |
| POST | `/` | realizador | Cria curta em `rascunho` |
| GET | `/{id}` | — | Detalhes da curta |
| PUT | `/{id}` | autor/admin | Atualiza campos |
| DELETE | `/{id}` | autor/admin | Elimina curta |
| GET | `/{id}/status` | — | Estado de processamento |
| POST | `/{id}/upload` | realizador | Upload vídeo → 202 + pipeline background |
| PUT | `/{curta_id}/capa` | autor/admin | Upload capa personalizada |
| GET | `/download/` | user | Lista downloads do utilizador |
| POST | `/download/{curta_id}` | user | Regista download |
| GET | `/download/{curta_id}` | user | Download ficheiro (.curta ou MP4) |
| DELETE | `/download/{curta_id}` | user | Soft-delete download |
| GET | `/{curta_id}/stream` | — | Stream vídeo |
| PUT | `/{curta_id}/progress` | user | Atualiza progresso + contabiliza view |
| GET | `/{curta_id}/progress` | user | Obtém progresso |
| GET | `/historico` | user | Histórico de visualizações |
| GET | `/verificar-autoria/{curta_id}` | — | Hash, serial e certificado |
| POST | `/auth/register` | — | Registo com certificado automático |
| POST | `/auth/login` | — | Login com certificate_serial no JWT |
| POST | `/auth/refresh` | — | Refresh com certificate_serial |
| POST | `/users/me/solicitar-permissao` | user | Elevar role a realizador |

---

## Contagem de Visualizações

5 barreiras anti-race:
1. `FOR UPDATE` na `CurtaMetragem` — serializa pedidos para mesma curta
2. `FOR UPDATE` na `Visualizacao` — serializa pedidos mesmo user+curta
3. `UPDATE ... WHERE contabilizada = False` + `rowcount` — atómico
4. `SET visualizacoes = visualizacoes + 1` — incremento SQL puro
5. `UniqueConstraint(utilizador_id, curta_id)` — impede duplicados

Contabilizada quando `segundos_assistidos >= 10`.

---

## Estrutura de Diretórios

```
curta_backend/
├── main.py
├── alembic/versions/       # 0011 ficheiros
├── app/
│   ├── api/v1/routes/
│   │   ├── curtas.py        # CRUD + upload + capa + status + verificar-autoria
│   │   ├── download.py      # Download endpoints (proxy R2)
│   │   ├── streaming.py     # Streaming + progresso + view counting
│   │   ├── auth.py          # Register (com certificado), login, refresh
│   │   ├── certificates.py  # Estado do certificado
│   │   ├── users.py         # Solicitar permissão realizador
│   │   └── live.py          # Live streaming
│   ├── services/
│   │   ├── compression.py   # Pipeline + calcular_hash_video()
│   │   ├── encryption.py    # AES-256-CBC .curta
│   │   ├── files.py         # Upload, paths, sanitização
│   │   ├── r2_media.py      # Cloudflare R2 upload/proxy
│   │   └── live_service.py  # Gestão de lives
│   ├── models/
│   │   ├── curta.py         # content_hash, certificate_serial columns
│   │   └── interacao.py     # Download, Visualizacao, Avaliacao
│   ├── schemas/schemas.py   # CurtaOut com content_hash, certificate_serial
│   └── db/database.py
├── uploads/                 # originals, compressed, thumbnails, capas, curta, hls
├── mediamtx/                # bin/mediamtx.exe + mediamtx.yml
├── logs/                    # gitignored
├── tests/
└── docs/                    # sync-backend.md + documentação
```

---

## Formato .curta

- Cabeçalho de 37 bytes: MAGIC "CURT" (4), versão (1), IV (16), key_id (8), tamanho_original (8)
- AES-256-CBC com chave derivada via PBKDF2 (`settings.ENCRYPTION_KEY` + salt)
- Content hash = SHA-256 do MP4 comprimido ANTES da encriptação .curta

## Segurança

- `require_realizador` → 403: "O utilizador não tem permissão para publicar vídeos"
- `application/pdf` permitido no upload (além de vídeo)
- `pool_pre_ping=True` na engine SQLAlchemy (Neon fecha conexões idle)
- Download requer autenticação

## Problemas Conhecidos

1. **WHIP recebe `201 Created` mas WebRTC/ICE não estabelece**
2. **`test_stream_com_range_retorna_206` falha** (retorna 200 em vez de 206)
3. **R2 CORS** — bucket não tem `localhost:8081` na whitelist; proxy no backend contorna

## Próximos Passos

1. `git push origin main`
2. Restart uvicorn no servidor
3. Verificar fluxo: registar → obter certificado → upload vídeo → verificar-autoria
