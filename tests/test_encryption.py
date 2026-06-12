# tests/test_encryption.py
import os
import tempfile

import pytest
import pytest_asyncio

from app.services.encryption import (
    MAGIC,
    decrypt_curta,
    encrypt_to_curta,
    get_curta_info,
    is_valid_curta,
)


def _create_tmp_video(size: int = 1024) -> str:
    """Cria um ficheiro temporário com dados aleatórios para simular um ficheiro de vídeo durante os testes."""
    f = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
    f.write(os.urandom(size))
    f.close()
    return f.name


@pytest.fixture
def tmp_video():
    """Fixture que cria e retorna o caminho de um ficheiro de vídeo temporário com 2048 bytes aleatórios."""
    path = _create_tmp_video(2048)
    yield path
    os.unlink(path)


@pytest_asyncio.fixture
async def tmp_curta(tmp_video, tmp_path):
    """Fixture que encripta o vídeo temporário e retorna o caminho do ficheiro .curta gerado."""
    curta_path = str(tmp_path / "test.curta")
    await encrypt_to_curta(tmp_video, curta_path)
    return curta_path


async def test_magic_bytes_correctos(tmp_curta):
    """Verifica que os primeiros 4 bytes (magic bytes) do ficheiro .curta correspondem ao valor MAGIC esperado."""
    with open(tmp_curta, "rb") as f:
        data = f.read(4)
    assert data == MAGIC


async def test_decrypt_recupera_bytes_originais(tmp_video, tmp_curta):
    """Verifica que a desencriptação de um ficheiro .curta recupera exatamente os bytes originais do vídeo."""
    with open(tmp_video, "rb") as f:
        original = f.read()
    recovered = decrypt_curta(tmp_curta)
    assert recovered == original


def test_ficheiro_magic_errado_lanca_valueerror(tmp_path):
    """Testa que a desencriptação de um ficheiro com magic bytes inválidos lança uma exceção ValueError."""
    bad = tmp_path / "bad.curta"
    bad.write_bytes(b"FAKE" + b"\x01" + b"\x00" * 100)
    with pytest.raises(ValueError):
        decrypt_curta(str(bad))


async def test_is_valid_curta_verdadeiro(tmp_curta):
    """Verifica que a função is_valid_curta retorna True para um ficheiro .curta válido."""
    assert is_valid_curta(tmp_curta) is True


def test_is_valid_curta_mp4_normal(tmp_video):
    """Verifica que a função is_valid_curta retorna False para um ficheiro .mp4 normal (não encriptado)."""
    assert is_valid_curta(tmp_video) is False


async def test_dois_encrypt_geram_ciphertexts_diferentes(tmp_video, tmp_path):
    """Verifica que duas encriptações do mesmo vídeo produzem ficheiros .curta diferentes (devido ao salt aleatório)."""
    path1 = str(tmp_path / "a.curta")
    path2 = str(tmp_path / "b.curta")
    await encrypt_to_curta(tmp_video, path1)
    await encrypt_to_curta(tmp_video, path2)
    with open(path1, "rb") as f1, open(path2, "rb") as f2:
        assert f1.read() != f2.read()


async def test_get_curta_info(tmp_curta, tmp_video):
    """Verifica que a função get_curta_info retorna os metadados corretos: válido, versão, tamanho original e tamanho do ficheiro."""
    info = get_curta_info(tmp_curta)
    assert info["valid"] is True
    assert info["version"] == 1
    original_size = os.path.getsize(tmp_video)
    assert info["original_size"] == original_size
    assert info["curta_size"] > 0


async def test_encrypt_ficheiro_inexistente():
    """Testa que a encriptação de um ficheiro de vídeo inexistente lança FileNotFoundError."""
    with pytest.raises(FileNotFoundError):
        await encrypt_to_curta("/nao/existe.mp4", "/tmp/out.curta")


def test_is_valid_curta_ficheiro_inexistente():
    """Verifica que a função is_valid_curta retorna False para um caminho de ficheiro que não existe."""
    assert is_valid_curta("/nao/existe.curta") is False
