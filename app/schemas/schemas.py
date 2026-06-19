from datetime import datetime
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, EmailStr, field_validator


# ─── Roles ───────────────────────────────────────────────────────────────────

class RoleOut(BaseModel):
    """Esquema de saída para representar um papel (role) de utilizador."""
    id: UUID
    nome: str
    descricao: Optional[str] = None

    model_config = {"from_attributes": True}


# ─── Auth ────────────────────────────────────────────────────────────────────

class RegisterRequest(BaseModel):
    """Esquema de entrada para o pedido de registo de um novo utilizador."""
    nome: str
    email: EmailStr
    senha: str
    role_id: UUID

    @field_validator("senha")
    @classmethod
    def senha_minima(cls, v: str) -> str:
        if len(v) < 8:
            raise ValueError("A senha deve ter pelo menos 8 caracteres")
        return v


class LoginRequest(BaseModel):
    """Esquema de entrada para o pedido de início de sessão."""
    email: EmailStr
    senha: str


class TokenResponse(BaseModel):
    """Esquema de saída com os tokens de acesso e de atualização após autenticação."""
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshRequest(BaseModel):
    """Esquema de entrada para o pedido de renovação do token de acesso."""
    refresh_token: str


# ─── Utilizadores ────────────────────────────────────────────────────────────

class UserOut(BaseModel):
    """Esquema de saída para representar os dados públicos de um utilizador."""
    id: UUID
    nome: str
    email: str
    role_id: UUID
    status: str
    criado_em: datetime

    model_config = {"from_attributes": True}


class PasswordChange(BaseModel):
    """Esquema de entrada para o pedido de alteração de palavra-passe."""
    senha_atual: str
    nova_senha: str

    @field_validator("nova_senha")
    @classmethod
    def senha_minima(cls, v: str) -> str:
        if len(v) < 8:
            raise ValueError("A nova senha deve ter pelo menos 8 caracteres")
        return v


class UserUpdate(BaseModel):
    """Esquema de entrada para a atualização dos dados de um utilizador."""
    nome: Optional[str] = None
    email: Optional[EmailStr] = None


# ─── Categorias ──────────────────────────────────────────────────────────────

class CategoriaOut(BaseModel):
    """Esquema de saída para representar uma categoria."""
    id: UUID
    nome: str
    descricao: Optional[str] = None

    model_config = {"from_attributes": True}


# ─── Tags ────────────────────────────────────────────────────────────────────

class TagOut(BaseModel):
    """Esquema de saída para representar uma tag."""
    id: UUID
    nome: str

    model_config = {"from_attributes": True}


# ─── Media Assets ────────────────────────────────────────────────────────────

class MediaAssetOut(BaseModel):
    """Esquema de saída para representar um ficheiro multimédia associado a uma curta-metragem."""
    id: UUID
    curta_id: UUID
    tipo: str
    path_original: str
    path_comprimido: Optional[str] = None
    tamanho_original: int
    tamanho_comprimido: Optional[int] = None
    taxa_compressao: Optional[float] = None
    tempo_processamento_ms: Optional[int] = None
    formato: str
    estado: str

    model_config = {"from_attributes": True}


# ─── Streaming Variantes ─────────────────────────────────────────────────────

class StreamingVarianteOut(BaseModel):
    """Esquema de saída para representar uma variante de streaming (resolução/bitrate) de uma curta-metragem."""
    id: UUID
    curta_id: UUID
    resolucao: str
    bitrate_kbps: int
    path_manifest: str

    model_config = {"from_attributes": True}


# ─── Curtas ──────────────────────────────────────────────────────────────────

class CurtaCreate(BaseModel):
    """Esquema de entrada para a criação de uma nova curta-metragem."""
    titulo: str
    descricao: str
    categoria_id: UUID
    tags: Optional[List[UUID]] = None


class CurtaUpdate(BaseModel):
    """Esquema de entrada para a atualização dos dados de uma curta-metragem existente."""
    titulo: Optional[str] = None
    descricao: Optional[str] = None
    categoria_id: Optional[UUID] = None
    status: Optional[str] = None


class CurtaOut(BaseModel):
    """Esquema de saída para representar os dados completos de uma curta-metragem."""
    id: UUID
    autor_id: UUID
    titulo: str
    descricao: str
    categoria_id: UUID
    video_path: Optional[str] = None
    capa_path: Optional[str] = None
    status: str
    visualizacoes: int
    publicado_em: Optional[datetime] = None
    criado_em: datetime
    media_assets: List[MediaAssetOut] = []
    streaming_variantes: List[StreamingVarianteOut] = []

    model_config = {"from_attributes": True}


class CurtaListResponse(BaseModel):
    """Esquema de saída para a listagem paginada de curtas-metragens."""
    total: int
    curtas: List[CurtaOut]


# ─── Visualização ────────────────────────────────────────────────────────────

class VisualizacaoCreate(BaseModel):
    """Esquema de entrada para registar a visualização de uma curta-metragem."""
    percentagem_assistida: float
    contabilizada: bool = False


class VisualizacaoOut(BaseModel):
    """Esquema de saída para representar o progresso de visualização de uma curta-metragem."""
    id: UUID
    utilizador_id: Optional[UUID] = None
    curta_id: UUID
    percentagem_assistida: float
    contabilizada: bool
    assistido_em: datetime

    model_config = {"from_attributes": True}


# ─── Avaliações ──────────────────────────────────────────────────────────────

class AvaliacaoCreate(BaseModel):
    """Esquema de entrada para criar uma avaliação (gosto/não gosto) numa curta-metragem."""
    tipo: str  # "gosto" ou "nao_gosto"


class AvaliacaoOut(BaseModel):
    """Esquema de saída para representar uma avaliação feita por um utilizador."""
    id: UUID
    utilizador_id: UUID
    curta_id: UUID
    tipo: str
    criado_em: datetime

    model_config = {"from_attributes": True}


class AvaliacaoSummary(BaseModel):
    """Esquema de saída com o resumo das avaliações de uma curta-metragem."""
    total_gostos: int
    total_nao_gostos: int
    avaliacao_utilizador: Optional[str] = None


# ─── Comentários ─────────────────────────────────────────────────────────────

class ComentarioCreate(BaseModel):
    """Esquema de entrada para criar um comentário numa curta-metragem."""
    conteudo: str


class ComentarioOut(BaseModel):
    """Esquema de saída para representar um comentário numa curta-metragem."""
    id: UUID
    utilizador_id: UUID
    curta_id: UUID
    conteudo: str
    criado_em: datetime
    atualizado_em: Optional[datetime] = None
    eliminado_em: Optional[datetime] = None

    model_config = {"from_attributes": True}


# ─── Favoritos ───────────────────────────────────────────────────────────────

class FavoritoOut(BaseModel):
    """Esquema de saída para representar uma curta-metragem marcada como favorita por um utilizador."""
    id: UUID
    utilizador_id: UUID
    curta_id: UUID
    adicionado_em: datetime

    model_config = {"from_attributes": True}


# ─── Downloads ───────────────────────────────────────────────────────────────

class DownloadOut(BaseModel):
    """Esquema de saída para representar o registo de download de uma curta-metragem."""
    id: UUID
    utilizador_id: UUID
    curta_id: UUID
    descarregado_em: datetime

    model_config = {"from_attributes": True}


# ─── Saúde ───────────────────────────────────────────────────────────────────

class LogoutResponse(BaseModel):
    """Esquema de saída para a resposta de término de sessão."""
    mensagem: str = "Sessão terminada com sucesso"


class HealthResponse(BaseModel):
    """Esquema de saída para o endpoint de verificação de saúde da API."""
    status: str
    version: str
