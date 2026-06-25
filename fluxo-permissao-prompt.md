# CurtaStream — Prompt: Fluxo de Aprovação de Permissão de Realizador (v2)

> **Contexto:** Projeto Final Multimídia 2026 — Grupo 20, Tema 20.
> Backend FastAPI + PostgreSQL (Neon). Frontend React Native (Expo Router).
> Este documento descreve todas as alterações necessárias para substituir o auto-serviço imediato por um fluxo de aprovação com estado persistido.

---

## 0. Situação Atual (a substituir)

O endpoint `POST /users/me/solicitar-permissao` atribui **imediatamente** `role_id = realizador` ao utilizador sem nenhuma aprovação. Não existe estado intermédio, não existe fila de pedidos e o admin não tem forma de gerir quem se torna realizador.

---

## 1. Nova Tabela — `solicitacoes_permissao`

Criar migration Alembic `0012_solicitacoes_permissao` com a seguinte tabela:

```sql
CREATE TABLE solicitacoes_permissao (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    utilizador_id UUID NOT NULL REFERENCES utilizadores(id) ON DELETE CASCADE,
    estado        VARCHAR(20) NOT NULL DEFAULT 'pendente',
                  -- valores válidos: 'pendente' | 'aceite' | 'rejeitado'
    criado_em     TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
    respondido_em TIMESTAMP WITH TIME ZONE,
    respondido_por UUID REFERENCES utilizadores(id),  -- admin que respondeu
    motivo_rejeicao TEXT,                              -- preenchido se rejeitado

    CONSTRAINT chk_estado CHECK (estado IN ('pendente', 'aceite', 'rejeitado')),
    CONSTRAINT uq_utilizador_pendente
        UNIQUE (utilizador_id, estado)                -- impede duplicados ativos
        DEFERRABLE INITIALLY DEFERRED
);

CREATE INDEX idx_solicitacoes_estado ON solicitacoes_permissao(estado);
CREATE INDEX idx_solicitacoes_utilizador ON solicitacoes_permissao(utilizador_id);
```

**Nota sobre o UNIQUE:** a constraint `uq_utilizador_pendente` impede que o mesmo utilizador tenha mais de uma solicitação no mesmo estado. Ao rejeitar, o estado muda para `rejeitado`, libertando a possibilidade de criar um novo `pendente` no futuro (após o utilizador eliminar a solicitação rejeitada).

---

## 2. Modelo SQLAlchemy — `SolicitacaoPermissao`

Criar ficheiro `app/models/solicitacao_permissao.py`:

```python
import uuid
from datetime import datetime
from sqlalchemy import String, ForeignKey, Text, CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.database import Base

class SolicitacaoPermissao(Base):
    __tablename__ = "solicitacoes_permissao"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    utilizador_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("utilizadores.id", ondelete="CASCADE"), nullable=False
    )
    estado: Mapped[str] = mapped_column(String(20), default="pendente", nullable=False)
    criado_em: Mapped[datetime] = mapped_column(default=datetime.utcnow, nullable=False)
    respondido_em: Mapped[datetime | None] = mapped_column(nullable=True)
    respondido_por: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("utilizadores.id"), nullable=True
    )
    motivo_rejeicao: Mapped[str | None] = mapped_column(Text, nullable=True)

    utilizador: Mapped["User"] = relationship("User", foreign_keys=[utilizador_id])
    admin: Mapped["User | None"] = relationship("User", foreign_keys=[respondido_por])

    __table_args__ = (
        CheckConstraint("estado IN ('pendente', 'aceite', 'rejeitado')", name="chk_estado"),
    )
```

Adicionar ao `app/models/__init__.py`:
```python
from app.models.solicitacao_permissao import SolicitacaoPermissao
```

---

## 3. Schemas Pydantic

Em `app/schemas/schemas.py`, adicionar:

```python
class SolicitacaoPermissaoOut(BaseModel):
    id: uuid.UUID
    estado: str                        # "pendente" | "aceite" | "rejeitado"
    criado_em: datetime
    respondido_em: datetime | None
    motivo_rejeicao: str | None

    model_config = ConfigDict(from_attributes=True)


class SolicitacaoAdminOut(SolicitacaoPermissaoOut):
    """Versão alargada para o painel admin (inclui dados do utilizador)."""
    utilizador_id: uuid.UUID
    utilizador_nome: str
    utilizador_email: str
```

---

## 4. Alterações ao Backend

### 4.1 `app/api/v1/routes/users.py` — Reformular endpoint existente

**Substituir** a lógica atual do `POST /users/me/solicitar-permissao`:

```
ANTES: altera role imediatamente → devolve mensagem de sucesso
DEPOIS: cria registo na tabela solicitacoes_permissao com estado='pendente'
```

**Endpoints a implementar/alterar em `users.py`:**

---

#### `POST /users/me/solicitar-permissao`
- **Auth:** qualquer utilizador autenticado
- **Validações (por ordem):**
  1. User já é `realizador` ou `admin` → `400 "Já és realizador"`
  2. Já existe solicitação com `estado='pendente'` para este utilizador → `409 "Já tens uma solicitação pendente"`
  3. Existe solicitação com `estado='rejeitado'` → eliminar antes de criar nova (ou `409` a pedir que elimine primeiro — ver nota abaixo)
- **Ação:** `INSERT INTO solicitacoes_permissao (utilizador_id) VALUES (:uid)` com `estado='pendente'`
- **Log:** `SystemLog` com `tipo_evento="permissao_solicitada"`, `dados_extras={"user_id": ..., "email": ...}`
- **Resposta `201`:**
  ```json
  { "mensagem": "Solicitação enviada. Aguarda aprovação do administrador.", "solicitacao": { ...SolicitacaoPermissaoOut } }
  ```

> **Nota de design:** Decidir se o utilizador pode re-solicitar após rejeição sem eliminar primeiro. Recomendado: obrigar a eliminar a rejeição primeiro (mantém histórico limpo). O frontend trata disso automaticamente (só mostra "Solicitar" se não existir nenhuma solicitação ativa).

---

#### `GET /users/me/solicitar-permissao`
- **Auth:** qualquer utilizador autenticado
- **Ação:** devolve a solicitação mais recente do utilizador (ou `null` se não existir nenhuma)
- **Resposta `200`:**
  ```json
  { "solicitacao": { ...SolicitacaoPermissaoOut } }
  -- ou --
  { "solicitacao": null }
  ```

---

#### `DELETE /users/me/solicitar-permissao`
- **Auth:** qualquer utilizador autenticado
- **Validações:**
  1. Não existe solicitação → `404 "Não tens solicitações ativas"`
  2. Solicitação já foi `aceite` → `400 "Não é possível eliminar uma solicitação aceite"`
- **Ação:** `DELETE FROM solicitacoes_permissao WHERE utilizador_id = :uid AND estado IN ('pendente', 'rejeitado')`
- **Log:** `SystemLog` com `tipo_evento="permissao_cancelada"`
- **Resposta `200`:**
  ```json
  { "mensagem": "Solicitação eliminada com sucesso." }
  ```

---

### 4.2 `app/api/v1/routes/admin.py` — Novos endpoints de gestão

#### `GET /admin/solicitacoes`
- **Auth:** `require_admin`
- **Query params:** `estado: str = "pendente"` (filtro: `pendente` | `aceite` | `rejeitado` | `todos`)
- **Ação:** lista solicitações com JOIN para dados do utilizador
- **Resposta `200`:**
  ```json
  { "solicitacoes": [ ...SolicitacaoAdminOut ], "total": 5 }
  ```

---

#### `PUT /admin/solicitacoes/{solicitacao_id}/aprovar`
- **Auth:** `require_admin`
- **Body:** (nenhum)
- **Validações:**
  1. Solicitação não existe → `404`
  2. Estado não é `pendente` → `400 "Esta solicitação já foi respondida"`
- **Ação (transação atómica):**
  ```python
  # 1. Atualizar solicitação
  solicitacao.estado = "aceite"
  solicitacao.respondido_em = datetime.utcnow()
  solicitacao.respondido_por = admin_id

  # 2. Alterar role do utilizador
  user.role_id = role_realizador.id

  # 3. Invalidar tokens antigos (opcional — ver nota abaixo)
  # user.token_version += 1  (se implementares versionamento de tokens)

  db.commit()
  ```
- **Log:** `SystemLog` com `tipo_evento="permissao_aprovada"`, `dados_extras={"user_id": ..., "admin_id": ...}`
- **Resposta `200`:**
  ```json
  { "mensagem": "Solicitação aprovada. Utilizador promovido a realizador." }
  ```

---

#### `PUT /admin/solicitacoes/{solicitacao_id}/rejeitar`
- **Auth:** `require_admin`
- **Body:**
  ```json
  { "motivo": "string (opcional)" }
  ```
- **Validações:**
  1. Solicitação não existe → `404`
  2. Estado não é `pendente` → `400 "Esta solicitação já foi respondida"`
- **Ação:**
  ```python
  solicitacao.estado = "rejeitado"
  solicitacao.respondido_em = datetime.utcnow()
  solicitacao.respondido_por = admin_id
  solicitacao.motivo_rejeicao = body.motivo or "Solicitação não aprovada."
  db.commit()
  # NÃO altera o role do utilizador
  ```
- **Log:** `SystemLog` com `tipo_evento="permissao_rejeitada"`
- **Resposta `200`:**
  ```json
  { "mensagem": "Solicitação rejeitada." }
  ```

---

### 4.3 Problema do JWT desatualizado após aprovação

Quando o admin aprova, o role muda na BD mas o JWT do utilizador ainda tem `role: "espectador"`.

**Solução recomendada para o projeto:**

No frontend, após o utilizador ver o estado `aceite`, forçar um refresh do token automaticamente:

```typescript
// Em status.tsx, quando solicitacao.estado === "aceite":
useEffect(() => {
  if (solicitacao?.estado === "aceite") {
    refreshToken(); // chama POST /auth/refresh e atualiza o AsyncStorage
  }
}, [solicitacao?.estado]);
```

O `POST /auth/refresh` já inclui o `certificate_serial` e deve reler o `role` da BD ao gerar o novo access token. **Confirmar** que `auth.py` faz isso:

```python
# Em POST /auth/refresh (auth.py) — deve reler role da BD:
user = await db.get(User, user_id)           # ← reler da BD
role = user.role_rel.nome                    # ← role atual
new_token = create_access_token({
    "sub": str(user.id),
    "role": role,                            # ← role atualizado
    "certificate_serial": str(cert_serial)
})
```

---

## 5. Alterações ao Frontend

### 5.1 `status.tsx` — Lógica de estados

**Ao montar o ecrã**, chamar `GET /users/me/solicitar-permissao` para obter o estado atual da solicitação.

Guardar em estado local:
```typescript
const [solicitacao, setSolicitacao] = useState<SolicitacaoPermissao | null>(null);
const [loading, setLoading] = useState(true);
```

---

**Tabela de renderização consoante o estado:**

| Condição | Botão principal | Cor | Clicável | Elemento extra abaixo |
|----------|----------------|-----|----------|----------------------|
| `solicitacao === null` E `podeSolicitar` | "Solicitar permissão de Realizador" | Azul/primário | ✅ Sim | — |
| `solicitacao.estado === 'pendente'` | "Solicitação Pendente..." | 🟡 Amarelo | ❌ Não | Botão vermelho "Eliminar solicitação" |
| `solicitacao.estado === 'rejeitado'` | "Solicitar permissão de Realizador" | Cinza/desativado | ❌ Não (até eliminar) | Mensagem de rejeição + botão "Eliminar solicitação" |
| `solicitacao.estado === 'aceite'` | — (não renderizar) | — | — | Badge verde "Aceite ✓" |
| `role === 'realizador'` ou `role === 'admin'` | — (não renderizar) | — | — | Badge verde "Realizador" |

---

**Mensagem de rejeição** (renderizada quando `estado === 'rejeitado'`):

```tsx
<View style={styles.rejeitadoContainer}>
  <Text style={styles.rejeitadoTexto}>
    ❌ A tua solicitação foi recusada.
  </Text>
  {solicitacao.motivo_rejeicao && (
    <Text style={styles.motivoTexto}>
      Motivo: {solicitacao.motivo_rejeicao}
    </Text>
  )}
  <Text style={styles.resubmitTexto}>
    Podes eliminar esta solicitação e submeter uma nova.
  </Text>
</View>
```

---

**Handler do botão "Eliminar solicitação":**

```typescript
const handleEliminar = async () => {
  try {
    await api.delete('/users/me/solicitar-permissao');
    setSolicitacao(null); // volta ao estado inicial
  } catch (e) {
    Alert.alert('Erro', 'Não foi possível eliminar a solicitação.');
  }
};
```

---

**Polling (opcional mas recomendado):**

Para que o utilizador veja o estado mudar sem ter de sair e entrar no ecrã:

```typescript
useEffect(() => {
  const interval = setInterval(async () => {
    if (solicitacao?.estado === 'pendente') {
      const nova = await fetchSolicitacao();
      setSolicitacao(nova);
      if (nova?.estado === 'aceite') {
        await refreshToken(); // força novo JWT com role=realizador
      }
    }
  }, 15_000); // verifica a cada 15 segundos

  return () => clearInterval(interval);
}, [solicitacao?.estado]);
```

---

### 5.2 Estilos necessários em `status.tsx`

```typescript
const styles = StyleSheet.create({
  // Botão amarelo — estado pendente
  botaoPendente: {
    backgroundColor: '#F59E0B',   // amber-500
    opacity: 0.85,
    borderRadius: 8,
    paddingVertical: 12,
    paddingHorizontal: 20,
    alignItems: 'center',
  },
  textoBotaoPendente: {
    color: '#FFFFFF',
    fontWeight: '600',
    fontSize: 15,
  },

  // Botão eliminar — vermelho subtil
  botaoEliminar: {
    backgroundColor: 'transparent',
    borderWidth: 1,
    borderColor: '#EF4444',
    borderRadius: 8,
    paddingVertical: 10,
    paddingHorizontal: 20,
    alignItems: 'center',
    marginTop: 10,
  },
  textoBotaoEliminar: {
    color: '#EF4444',
    fontWeight: '500',
    fontSize: 14,
  },

  // Caixa de rejeição
  rejeitadoContainer: {
    backgroundColor: '#FEF2F2',
    borderColor: '#FECACA',
    borderWidth: 1,
    borderRadius: 8,
    padding: 12,
    marginTop: 10,
  },
  rejeitadoTexto: {
    color: '#DC2626',
    fontWeight: '600',
    marginBottom: 4,
  },
  motivoTexto: {
    color: '#7F1D1D',
    fontSize: 13,
    marginBottom: 6,
  },
  resubmitTexto: {
    color: '#6B7280',
    fontSize: 12,
  },
});
```

---

## 6. Alterações ao Painel Admin

### 6.1 Novo ecrã — `(admin)/solicitacoes.tsx`

**Rota:** `/admin/solicitacoes`

**Funcionalidade:**
- Lista todas as solicitações com estado `pendente` por defeito
- Tabs ou filtro para ver `aceites` e `rejeitadas`
- Cada item mostra: nome, email, data do pedido
- Dois botões por item: **"Aprovar" (verde)** e **"Rejeitar" (vermelho)**
- Ao rejeitar: modal/input para inserir motivo (opcional)

**Skeleton do ecrã:**

```tsx
// (admin)/solicitacoes.tsx
export default function SolicitacoesScreen() {
  const [solicitacoes, setSolicitacoes] = useState([]);
  const [filtro, setFiltro] = useState<'pendente' | 'aceite' | 'rejeitado'>('pendente');

  const handleAprovar = async (id: string) => {
    await api.put(`/admin/solicitacoes/${id}/aprovar`);
    fetchSolicitacoes();
  };

  const handleRejeitar = async (id: string, motivo: string) => {
    await api.put(`/admin/solicitacoes/${id}/rejeitar`, { motivo });
    fetchSolicitacoes();
  };

  return (
    // Lista de cards com nome, email, data e botões aprovar/rejeitar
  );
}
```

### 6.2 Adicionar ao `(admin)/_layout.tsx`

```typescript
// Adicionar à lista de tabs/rotas existentes:
{ name: 'solicitacoes', title: 'Solicitações', icon: 'person-add' }
```

### 6.3 Badge de notificação no layout admin

No `_layout.tsx` do admin, ao montar, fazer `GET /admin/solicitacoes?estado=pendente` e mostrar badge com o número de pendentes no ícone da tab "Solicitações".

---

## 7. Fluxo Completo (v2)

```
UTILIZADOR (espectador)
  ↓
Profile → Status → /profile/status
GET /users/me/solicitar-permissao → { solicitacao: null }
  ↓
Vê botão azul "Solicitar permissão de Realizador"
  ↓
Clica
POST /users/me/solicitar-permissao
  ↓ BD: INSERT solicitacoes_permissao (estado='pendente')
  ↓ Log: permissao_solicitada
  ↓
Botão muda para AMARELO "Solicitação Pendente..." (disabled)
Aparece botão "Eliminar solicitação" abaixo
  ↓
           ┌───────────────────────────────┐
           │         ADMIN                 │
           │ /admin/solicitacoes           │
           │ Vê pedido pendente            │
           │ Nome + Email + Data           │
           └───────────┬───────────────────┘
                       │
         ┌─────────────┴──────────────┐
         ▼                            ▼
    APROVAR                      REJEITAR
PUT /admin/solicitacoes/         PUT /admin/solicitacoes/
    {id}/aprovar                     {id}/rejeitar
         │                            │ Body: { motivo: "..." }
         │                            │
    BD: estado='aceite'          BD: estado='rejeitado'
    BD: user.role_id=realizador  BD: motivo_rejeicao=...
    Log: permissao_aprovada      Log: permissao_rejeitada
         │                            │
         ▼                            ▼
  FRONTEND (polling 15s)       FRONTEND (polling 15s)
  estado === 'aceite'          estado === 'rejeitado'
         │                            │
  refreshToken()               Botão fica cinza (disabled)
  JWT novo: role=realizador    Caixa vermelha com motivo
  Badge "Aceite ✓"             Botão "Eliminar solicitação"
         │                            │
  Pode publicar vídeos         Utilizador elimina e pode
                               re-submeter nova solicitação
```

---

## 8. Sumário das Alterações por Ficheiro

| Ficheiro | Tipo de alteração |
|----------|------------------|
| `alembic/versions/0012_solicitacoes_permissao.py` | **Novo** — migration |
| `app/models/solicitacao_permissao.py` | **Novo** — modelo SQLAlchemy |
| `app/models/__init__.py` | **Editar** — importar novo modelo |
| `app/schemas/schemas.py` | **Editar** — `SolicitacaoPermissaoOut`, `SolicitacaoAdminOut` |
| `app/api/v1/routes/users.py` | **Editar** — reformular `POST`, adicionar `GET` e `DELETE` |
| `app/api/v1/routes/admin.py` | **Editar** — `GET`, `PUT aprovar`, `PUT rejeitar` |
| `app/api/v1/router.py` | Verificar se novos endpoints estão registados |
| `frontend/app/(tabs)/profile/status.tsx` | **Editar** — nova lógica de estados |
| `frontend/app/(admin)/solicitacoes.tsx` | **Novo** — ecrã admin de solicitações |
| `frontend/app/(admin)/_layout.tsx` | **Editar** — adicionar rota + badge |

---

## 9. Ordem de Implementação Sugerida

1. **Migration + Modelo** (`0012` + `SolicitacaoPermissao`) — base de dados primeiro
2. **Schemas** — `SolicitacaoPermissaoOut` e `SolicitacaoAdminOut`
3. **Backend users.py** — `POST` (reformular), `GET`, `DELETE`
4. **Backend admin.py** — `GET /solicitacoes`, `PUT aprovar`, `PUT rejeitar`
5. **Verificar `POST /auth/refresh`** — confirmar que relê role da BD
6. **Frontend status.tsx** — nova lógica de estados + polling
7. **Frontend solicitacoes.tsx** (admin) — novo ecrã
8. **Frontend _layout.tsx** (admin) — adicionar tab + badge

---

*Documento gerado em 25 Jun 2026 para o CurtaStream — Projeto Final Multimídia 2026, Grupo 20.*
