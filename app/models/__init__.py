from app.models.base import Base
from app.models.role import Role, Permission, RolePermission
from app.models.user import User, AccessToken, RecuperacaoPassword
from app.models.categoria import Categoria
from app.models.curta import CurtaMetragem, Tag, CurtaTag, MediaAsset, StreamingVariante
from app.models.interacao import Visualizacao, Avaliacao, Comentario, Favorito, Download
from app.models.live import LiveStream
from app.models.system_log import SystemLog
from app.models.certificate import UserCertificate  # noqa: F401
from app.models.solicitacao_permissao import SolicitacaoPermissao  # noqa: F401

__all__ = [
    "Base",
    "Role", "Permission", "RolePermission",
    "User", "AccessToken", "RecuperacaoPassword",
    "Categoria",
    "CurtaMetragem", "Tag", "CurtaTag", "MediaAsset", "StreamingVariante",
    "Visualizacao", "Avaliacao", "Comentario", "Favorito", "Download",
    "LiveStream",
    "SystemLog",
    "UserCertificate",
    "SolicitacaoPermissao",
]
