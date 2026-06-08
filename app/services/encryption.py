# app/services/encryption.py
"""
Formato proprietário .curta
───────────────────────────
Offset  Tamanho  Campo        Descrição
──────  ───────  ─────        ──────────────────────────────────────────
0       4 B      MAGIC        b"CURT"
4       1 B      VERSION      0x01
5       16 B     IV           Vetor de Inicialização AES (aleatório)
21      8 B      KEY_ID       Identificador de chave (reservado)
29      8 B      ORIG_SIZE    Tamanho original em bytes (big-endian uint64)
37      N B      CIPHERTEXT   Dados AES-256-CBC + padding PKCS7

Cabeçalho total: 37 bytes
"""
import os
import struct

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives import padding

from app.core.config import settings

MAGIC = b"CURT"
VERSION = b"\x01"
HEADER_SIZE = 37  # 4 + 1 + 16 + 8 + 8


def _get_key() -> bytes:
    """Devolve a chave AES-256 como bytes (exactamente 32)."""
    return settings.ENCRYPTION_KEY.encode("utf-8")


def encrypt_to_curta(video_path: str, output_path: str) -> str:
    """
    Lê vídeo, aplica AES-256-CBC e grava ficheiro .curta.

    Retorna output_path confirmado.
    Lança FileNotFoundError se video_path não existir.
    """
    if not os.path.exists(video_path):
        raise FileNotFoundError(f"Vídeo não encontrado: {video_path}")

    key = _get_key()
    iv = os.urandom(16)
    key_id = os.urandom(8)

    with open(video_path, "rb") as f:
        plaintext = f.read()

    original_size = len(plaintext)

    # PKCS7 padding
    padder = padding.PKCS7(128).padder()
    padded = padder.update(plaintext) + padder.finalize()

    # Encriptar
    cipher = Cipher(algorithms.AES(key), modes.CBC(iv))
    encryptor = cipher.encryptor()
    ciphertext = encryptor.update(padded) + encryptor.finalize()

    # Montar cabeçalho
    orig_size_bytes = struct.pack(">Q", original_size)  # big-endian uint64
    header = MAGIC + VERSION + iv + key_id + orig_size_bytes

    # Gravar ficheiro .curta
    os.makedirs(os.path.dirname(output_path) if os.path.dirname(output_path) else ".", exist_ok=True)
    with open(output_path, "wb") as f:
        f.write(header + ciphertext)

    return output_path


def decrypt_curta(curta_path: str) -> bytes:
    """
    Lê .curta, valida cabeçalho e desencripta.

    Devolve bytes do vídeo original (NUNCA grava .mp4 em disco).
    Lança ValueError se magic bytes ou versão inválidos.
    Lança RuntimeError se chave errada ou dados corrompidos.
    """
    with open(curta_path, "rb") as f:
        data = f.read()

    if len(data) < HEADER_SIZE:
        raise ValueError("Ficheiro .curta demasiado pequeno — cabeçalho incompleto")

    magic = data[0:4]
    version = data[4:5]
    iv = data[5:21]
    # key_id = data[21:29]  # reservado
    orig_size = struct.unpack(">Q", data[29:37])[0]
    ciphertext = data[HEADER_SIZE:]

    if magic != MAGIC:
        raise ValueError(f"Magic bytes inválidos: {magic!r} (esperado {MAGIC!r})")
    if version != VERSION:
        raise ValueError(f"Versão .curta desconhecida: {version!r}")

    key = _get_key()
    try:
        cipher = Cipher(algorithms.AES(key), modes.CBC(iv))
        decryptor = cipher.decryptor()
        padded_plaintext = decryptor.update(ciphertext) + decryptor.finalize()

        # Remover padding PKCS7
        unpadder = padding.PKCS7(128).unpadder()
        plaintext = unpadder.update(padded_plaintext) + unpadder.finalize()
    except Exception as exc:
        raise RuntimeError(f"Falha na desencriptação: {exc}") from exc

    # Truncar ao tamanho original registado no cabeçalho
    return plaintext[:orig_size]


def is_valid_curta(path: str) -> bool:
    """
    Lê apenas 5 bytes e verifica MAGIC + VERSION.
    Devolve True se for .curta válido, False caso contrário.
    """
    try:
        with open(path, "rb") as f:
            header = f.read(5)
        return header[:4] == MAGIC and header[4:5] == VERSION
    except (OSError, IOError):
        return False


def get_curta_info(path: str) -> dict:
    """
    Lê cabeçalho sem desencriptar.

    Devolve: {valid, version, original_size, curta_size}
    """
    try:
        with open(path, "rb") as f:
            data = f.read(HEADER_SIZE)

        if len(data) < HEADER_SIZE:
            return {"valid": False, "version": None, "original_size": None, "curta_size": None}

        magic = data[0:4]
        version_byte = data[4:5]
        orig_size = struct.unpack(">Q", data[29:37])[0]
        curta_size = os.path.getsize(path)

        valid = magic == MAGIC and version_byte == VERSION
        return {
            "valid": valid,
            "version": int.from_bytes(version_byte, "big"),
            "original_size": orig_size,
            "curta_size": curta_size,
        }
    except Exception:
        return {"valid": False, "version": None, "original_size": None, "curta_size": None}
