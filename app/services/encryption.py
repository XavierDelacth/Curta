"""
Formato proprietário .curta — CurtaStream
==========================================

Estrutura binária do ficheiro:

  Offset  Tamanho  Campo           Descrição
  ──────  ───────  ─────           ──────────────────────────────────────────
  0       4 B      MAGIC           Identificador: b"CURT" (0x43 0x55 0x52 0x54)
  4       1 B      VERSION         Versão do formato: 0x01
  5       16 B     IV              Vetor de Inicialização AES (aleatório por ficheiro)
  21      8 B      KEY_ID          Identificador da chave (para rotação futura)
  29      8 B      ORIG_SIZE       Tamanho original em bytes (big-endian uint64)
  37      N B      CIPHERTEXT      Dados encriptados com AES-256-CBC + padding PKCS7

Total do cabeçalho: 37 bytes

Por que AES-256-CBC?
  - Chave de 256 bits: resistente a força bruta por décadas
  - IV aleatório por ficheiro: dois vídeos idênticos geram ciphertexts diferentes
  - Padding PKCS7: compatível com blocos de 16 bytes do AES

Por que os ficheiros .curta não abrem noutros programas?
  - Os magic bytes b"CURT" não correspondem a nenhum formato de vídeo conhecido
  - VLC, ffplay, Windows Media Player rejeitam-no imediatamente
  - Sem a ENCRYPTION_KEY (guardada na app cliente), os dados são ilegíveis
"""

import os
import struct
import logging
from pathlib import Path

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives import padding

from app.core.config import settings

logger = logging.getLogger(__name__)

# ── Constantes do formato ─────────────────────────────────────────────────────
MAGIC = b"CURT"          # 4 bytes – identifica o formato proprietário
VERSION = b"\x01"        # 1 byte  – versão 1
HEADER_SIZE = 37         # 4 + 1 + 16 + 8 + 8 = 37 bytes

# ── Chave AES derivada da configuração ────────────────────────────────────────
# Garante exactamente 32 bytes (256 bits) independentemente do tamanho da variável
def _get_key() -> bytes:
    raw = settings.ENCRYPTION_KEY.encode("utf-8")
    if len(raw) < 32:
        # preenche com zeros se a chave for curta (não deve acontecer em produção)
        return raw.ljust(32, b"\x00")
    return raw[:32]


def _build_cipher(iv: bytes) -> Cipher:
    """Cria o objecto Cipher AES-256-CBC com a chave e IV fornecidos."""
    return Cipher(
        algorithms.AES(_get_key()),
        modes.CBC(iv),
        backend=default_backend(),
    )


# ─────────────────────────────────────────────────────────────────────────────
# Encriptação
# ─────────────────────────────────────────────────────────────────────────────

def encrypt_to_curta(video_path: str, output_path: str) -> str:
    """
    Lê um ficheiro de vídeo, encripta-o com AES-256-CBC e grava no formato .curta.

    Parâmetros:
        video_path  – caminho para o vídeo comprimido (mp4, mkv, etc.)
        output_path – caminho de destino do ficheiro .curta

    Devolve:
        output_path confirmado após escrita bem-sucedida

    Lança:
        FileNotFoundError – se video_path não existir
        RuntimeError      – se a escrita falhar
    """
    if not Path(video_path).exists():
        raise FileNotFoundError(f"Vídeo não encontrado: {video_path}")

    # garantir que a pasta de destino existe
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)

    # IV único por ficheiro (protege contra análise de padrões)
    iv = os.urandom(16)
    key_id = os.urandom(8)

    # ler o vídeo original
    with open(video_path, "rb") as f:
        plaintext = f.read()

    original_size = len(plaintext)

    # aplicar padding PKCS7 (AES exige blocos de 16 bytes)
    padder = padding.PKCS7(128).padder()
    padded_data = padder.update(plaintext) + padder.finalize()

    # encriptar
    encryptor = _build_cipher(iv).encryptor()
    ciphertext = encryptor.update(padded_data) + encryptor.finalize()

    # montar cabeçalho binário
    # ">Q" = unsigned 64-bit big-endian
    header = (
        MAGIC                              # 4 bytes
        + VERSION                          # 1 byte
        + iv                               # 16 bytes
        + key_id                           # 8 bytes
        + struct.pack(">Q", original_size) # 8 bytes
    )

    # escrever ficheiro .curta
    with open(output_path, "wb") as f:
        f.write(header + ciphertext)

    compressed_kb = original_size / 1024
    curta_kb = (HEADER_SIZE + len(ciphertext)) / 1024
    logger.info(
        "Ficheiro .curta criado: %s (%.1f KB → %.1f KB)",
        output_path, compressed_kb, curta_kb,
    )

    return output_path


# ─────────────────────────────────────────────────────────────────────────────
# Desencriptação
# ─────────────────────────────────────────────────────────────────────────────

def decrypt_curta(curta_path: str) -> bytes:
    """
    Lê um ficheiro .curta, valida o cabeçalho e devolve os bytes do vídeo original.

    Os bytes são devolvidos em memória — NUNCA são gravados em disco como .mp4.
    O cliente deve passar estes bytes directamente ao player de vídeo.

    Parâmetros:
        curta_path – caminho para o ficheiro .curta

    Devolve:
        bytes do vídeo original desencriptado

    Lança:
        FileNotFoundError – se o ficheiro não existir
        ValueError        – se o magic bytes ou versão forem inválidos
        RuntimeError      – se a desencriptação falhar (chave errada, dados corrompidos)
    """
    if not Path(curta_path).exists():
        raise FileNotFoundError(f"Ficheiro .curta não encontrado: {curta_path}")

    with open(curta_path, "rb") as f:
        data = f.read()

    # validar tamanho mínimo
    if len(data) < HEADER_SIZE:
        raise ValueError(
            f"Ficheiro demasiado pequeno para ser .curta: {len(data)} bytes"
        )

    # validar magic bytes
    if data[:4] != MAGIC:
        raise ValueError(
            f"Magic bytes inválidos: {data[:4]!r} (esperado: {MAGIC!r}). "
            "Este ficheiro não é um .curta válido."
        )

    # validar versão
    if data[4:5] != VERSION:
        raise ValueError(
            f"Versão do formato não suportada: {data[4]} (suportado: 1)"
        )

    # extrair campos do cabeçalho
    iv            = data[5:21]                          # 16 bytes
    # key_id      = data[21:29]                         # 8 bytes (reservado)
    original_size = struct.unpack(">Q", data[29:37])[0] # 8 bytes
    ciphertext    = data[HEADER_SIZE:]                  # resto do ficheiro

    try:
        # desencriptar
        decryptor = _build_cipher(iv).decryptor()
        padded_plaintext = decryptor.update(ciphertext) + decryptor.finalize()

        # remover padding PKCS7
        unpadder = padding.PKCS7(128).unpadder()
        plaintext = unpadder.update(padded_plaintext) + unpadder.finalize()

    except Exception as e:
        raise RuntimeError(
            f"Falha na desencriptação — chave incorrecta ou ficheiro corrompido: {e}"
        ) from e

    # truncar ao tamanho original (elimina eventuais bytes residuais)
    result = plaintext[:original_size]

    logger.info(
        "Ficheiro .curta desencriptado: %s → %d bytes",
        curta_path, len(result),
    )

    return result


# ─────────────────────────────────────────────────────────────────────────────
# Utilitários
# ─────────────────────────────────────────────────────────────────────────────

def is_valid_curta(path: str) -> bool:
    """
    Verifica rapidamente se um ficheiro tem o cabeçalho .curta válido.
    Não desencripta — apenas lê os primeiros 5 bytes.

    Devolve True se o ficheiro for um .curta reconhecível, False caso contrário.
    """
    try:
        with open(path, "rb") as f:
            header_start = f.read(5)
        return header_start[:4] == MAGIC and header_start[4:5] == VERSION
    except Exception:
        return False


def get_curta_info(path: str) -> dict:
    """
    Lê o cabeçalho do ficheiro .curta e devolve metadados sem desencriptar.

    Devolve um dicionário com:
        valid         – True se o cabeçalho for reconhecido
        version       – versão do formato
        original_size – tamanho original do vídeo em bytes
        curta_size    – tamanho total do ficheiro .curta em bytes
    """
    try:
        with open(path, "rb") as f:
            data = f.read(HEADER_SIZE)

        if len(data) < HEADER_SIZE or data[:4] != MAGIC:
            return {"valid": False}

        original_size = struct.unpack(">Q", data[29:37])[0]
        curta_size = Path(path).stat().st_size

        return {
            "valid": True,
            "version": data[4],
            "original_size": original_size,
            "curta_size": curta_size,
        }
    except Exception:
        return {"valid": False}
