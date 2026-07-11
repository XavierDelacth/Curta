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
from pathlib import Path

import aiofiles

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

MAGIC = b"CURT"
VERSION = b"\x01"
HEADER_SIZE = 37  # 4 + 1 + 16 + 8 + 8


_SALT = b"curtastream_aes_salt_2026"


def _get_key() -> bytes:
    """Deriva uma chave AES-256 a partir da chave de encriptação usando PBKDF2-HMAC-SHA256."""
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=_SALT,
        iterations=600000,
    )
    return kdf.derive(settings.ENCRYPTION_KEY.encode("utf-8"))


async def encrypt_to_curta(video_path: str, output_path: str) -> str:
    """Lê um vídeo, aplica encriptação AES-256-CBC e grava o resultado num ficheiro com formato .curta."""
    if not os.path.exists(video_path):
        raise FileNotFoundError(f"Vídeo não encontrado: {video_path}")

    key = _get_key()
    iv = os.urandom(16)
    key_id = os.urandom(8)

    async with aiofiles.open(video_path, "rb") as f:
        plaintext = await f.read()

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
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    async with aiofiles.open(output_path, "wb") as f:
        await f.write(header + ciphertext)

    # Validação defensiva: verificar que o overhead está dentro do esperado
    curta_size = os.path.getsize(output_path)
    max_expected = original_size + HEADER_SIZE + 16  # 37 header + até 16 padding
    if curta_size > max_expected:
        logger.error(
            "Overhead anormal no .curta: input=%d, output=%d, esperado<=%d, dif=%d. "
            "Possível regressão na encriptação.",
            original_size, curta_size, max_expected, curta_size - original_size,
        )
    else:
        logger.info(
            "Ficheiro .curta criado: %s (%d bytes → %d bytes, +%d bytes de overhead)",
            output_path, original_size, curta_size, curta_size - original_size,
        )

    return output_path


def decrypt_curta(curta_path: str) -> bytes:
    """Lê um ficheiro .curta, valida o cabeçalho e desencripta, devolvendo os bytes originais do vídeo."""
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


def decrypt_curta_range(curta_path: str, start: int, end: int) -> bytes:
    """
    Desencripta um intervalo [start, end) de bytes de um ficheiro .curta
    e devolve os bytes originais do vídeo correspondentes a esse intervalo.

    Suporta seeking em AES-CBC: decifra apenas os blocos necessários.
    """
    key = _get_key()
    block_size = 16

    with open(curta_path, "rb") as f:
        data = f.read()

    if len(data) < HEADER_SIZE:
        raise ValueError("Ficheiro .curta demasiado pequeno — cabeçalho incompleto")

    magic = data[0:4]
    version = data[4:5]
    iv = data[5:21]
    orig_size = struct.unpack(">Q", data[29:37])[0]
    ciphertext = data[HEADER_SIZE:]

    if magic != MAGIC:
        raise ValueError(f"Magic bytes inválidos: {magic!r}")
    if version != VERSION:
        raise ValueError(f"Versão .curta desconhecida: {version!r}")

    # Limitar ao tamanho original
    end = min(end, orig_size)
    if start >= end:
        return b""

    # Blocos AES que contêm o intervalo pedido
    start_block = start // block_size
    end_block = (end - 1) // block_size

    # Para CBC, precisamos do bloco cifrado anterior (ou IV para o bloco 0)
    read_start_block = max(0, start_block - 1)

    ct_start = read_start_block * block_size
    ct_end = (end_block + 1) * block_size
    ct_chunk = ciphertext[ct_start:ct_end]

    if read_start_block == 0:
        cbc_init = iv
        data_to_decrypt = ct_chunk
    else:
        cbc_init = ct_chunk[:block_size]
        data_to_decrypt = ct_chunk[block_size:]

    cipher = Cipher(algorithms.AES(key), modes.CBC(cbc_init))
    decryptor = cipher.decryptor()
    plaintext_padded = decryptor.update(data_to_decrypt)

    # Se este intervalo inclui o fim do ficheiro, validar padding
    if end_block == (orig_size - 1) // block_size:
        try:
            unpadder = padding.PKCS7(128).unpadder()
            plaintext = unpadder.update(plaintext_padded) + unpadder.finalize()
        except Exception:
            plaintext = plaintext_padded
    else:
        plaintext = plaintext_padded

    # Ajustar ao offset pedido dentro do que foi desencriptado
    offset_in_plain = start - (read_start_block * block_size)
    return plaintext[offset_in_plain:offset_in_plain + (end - start)]


def is_valid_curta(path: str) -> bool:
    """Verifica se um ficheiro é um .curta válido, lendo apenas os primeiros 5 bytes (MAGIC + VERSION)."""
    try:
        with open(path, "rb") as f:
            header = f.read(5)
        return header[:4] == MAGIC and header[4:5] == VERSION
    except (OSError, IOError):
        return False


def get_curta_info(path: str) -> dict:
    """Lê o cabeçalho de um ficheiro .curta sem o desencriptar e retorna metadados (válido, versão, tamanhos)."""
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
