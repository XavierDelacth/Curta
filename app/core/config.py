from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import field_validator


class Settings(BaseSettings):
    """Configurações da aplicação carregadas via variáveis de ambiente ou ficheiro .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ── Aplicação ────────────────────────────────────────────────────────────
    APP_NAME: str = "CurtaStream"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False

    # ── Segurança JWT ─────────────────────────────────────────────────────────
    # Gera uma chave forte com: python -c "import secrets; print(secrets.token_hex(32))"
    SECRET_KEY: str = "ALTERAR_EM_PRODUCAO_gera_com_secrets_token_hex_32"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60       # token de acesso: 1 hora
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7          # refresh token: 7 dias

    # ── Encriptação proprietária .curta (AES-256-CBC) ─────────────────────────
    # DEVE ter exactamente 32 caracteres (256 bits)
    ENCRYPTION_KEY: str = "ALTERAR_32_chars_exactamente_aqui"

    # ── Base de dados ─────────────────────────────────────────────────────────
    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/curtastream"

    @field_validator("DATABASE_URL")
    @classmethod
    def ensure_asyncpg(cls, v: str) -> str:
        """Garante que a URL usa o driver asyncpg para PostgreSQL assíncrono."""
        if v.startswith("postgresql://") and "+asyncpg" not in v:
            v = v.replace("postgresql://", "postgresql+asyncpg://", 1)
        # asyncpg não aceita parâmetros libpq (sslmode, channel_binding, etc.)
        # o SSL é passado via connect_args no create_async_engine
        if "?" in v:
            v = v[: v.index("?")]
        return v

    # ── Armazenamento de ficheiros ────────────────────────────────────────────
    UPLOAD_DIR: str = "uploads/originals"       # vídeos originais recebidos
    COMPRESSED_DIR: str = "uploads/compressed"  # vídeos após FFmpeg
    THUMBNAIL_DIR: str = "uploads/thumbnails"   # imagens JPEG extraídas
    CURTA_DIR: str = "uploads/curta"            # ficheiros .curta encriptados
    MAX_UPLOAD_SIZE_MB: int = 4096              # 4 GB máximo por upload

    # ── FFmpeg – parâmetros de compressão ─────────────────────────────────────
    VIDEO_CODEC: str = "libx264"    # codec de vídeo H.264
    VIDEO_CRF: int = 28             # qualidade: 0 = perfeito, 51 = pior; 28 é equilíbrio para web
    VIDEO_PRESET: str = "faster"    # velocidade vs qualidade (faster ≈ 2x medium, boa qualidade com CRF 27)
    AUDIO_CODEC: str = "aac"        # codec de áudio
    AUDIO_BITRATE: str = "128k"     # bitrate de áudio
    TARGET_BITRATE_KBPS: int = 3000 # bitrate alvo para maxrate/bufsize no FFmpeg e decisão de recompressão (kbps)
    THUMBNAIL_WIDTH: int = 640      # largura da thumbnail em pixels
    THUMBNAIL_HEIGHT: int = 360     # altura da thumbnail em pixels

    # ── HLS / Adaptive Streaming ─────────────────────────────────────────────
    HLS_DIR: str = "uploads/hls"                # diretório para segmentos HLS de VOD

    # ── Live Streaming (RF24) ─────────────────────────────────────────────────
    LIVE_HLS_DIR: str = "uploads/live-hls"      # diretório para segmentos HLS de lives
    MEDIAMTX_CONFIG_DIR: str = "mediamtx"        # diretório de configuração do MediaMTX
    LIVE_STALE_TIMEOUT_MINUTES: int = 10         # minutos sem atividade antes de auto-terminar lives ativas
    CAPA_DIR: str = "uploads/capas"              # diretório para capas importadas pelo utilizador

    # ── Segurança – bcrypt ────────────────────────────────────────────────────
    BCRYPT_ROUNDS: int = 12

    # ── Certificados digitais (CA) ────────────────────────────────────────────
    CA_CERT_PEM: str = ""        # Base64 do certificado PEM da CA
    CA_KEY_PEM: str = ""         # Base64 da chave privada PEM da CA
    CA_KEY_PASSWORD: str = ""    # Password da chave (deixar vazio se sem password)

    # ── CORS – origens permitidas ─────────────────────────────────────────────
    ALLOWED_ORIGINS: list[str] = [
        "http://localhost:3000",
        "http://localhost:5173",
        "http://localhost:5174",
        "http://localhost:8080",
        "http://localhost:8081",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:5174",
        "tauri://localhost",
        "https://tauri.localhost",
        "http://tauri.localhost",
    ]

    # ── Cloudflare R2 ─────────────────────────────────────────────────────────
    R2_ACCESS_KEY_ID: str = ""
    R2_SECRET_ACCESS_KEY: str = ""
    R2_ENDPOINT: str = ""
    R2_REGION: str = "auto"
    R2_BUCKET_VIDEOS: str = "curta-media"
    R2_BUCKET_THUMBNAILS: str = "curta-media"
    R2_PUBLIC_URL: str = ""
    USE_R2: bool = False


# instância global – importar em todo o projecto com:
#   from app.core.config import settings
settings = Settings()
