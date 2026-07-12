import pytest

from app.services.compression import (
    ALREADY_COMPRESSED_BITRATE_KBPS,
    MAX_SIZE_MULTIPLIER,
    should_recompress,
)


# ── should_recompress ────────────────────────────────────────────────────────

def test_should_recompress_codec_diferente_de_h264_retorna_true():
    """codec diferente de h264 → deve recomprimir sempre."""
    video_info = {"codec_video": "hevc", "bitrate_kbps": 3000}
    recompress, motivo = should_recompress(video_info)
    assert recompress is True
    assert "re-encode" in motivo
    assert "HEVC" in motivo


def test_should_recompress_h264_8000kbps_retorna_true():
    """codec h264 com 8000kbps → deve recomprimir."""
    video_info = {"codec_video": "h264", "bitrate_kbps": 8000}
    recompress, motivo = should_recompress(video_info)
    assert recompress is True
    assert "re-encode" in motivo
    assert "8000kbps" in motivo


def test_should_recompress_h264_2000kbps_retorna_true():
    """codec h264 com 2000kbps (> 500) → deve recomprimir para optimizar."""
    video_info = {"codec_video": "h264", "bitrate_kbps": 2000}
    recompress, motivo = should_recompress(video_info)
    assert recompress is True
    assert "re-encode" in motivo


def test_should_recompress_h264_700kbps_retorna_true():
    """codec h264 com 700kbps (> 500) → deve recomprimir."""
    video_info = {"codec_video": "h264", "bitrate_kbps": 700}
    recompress, motivo = should_recompress(video_info)
    assert recompress is True
    assert "re-encode" in motivo


def test_should_recompress_h264_abaixo_de_500_retorna_false():
    """codec h264 com bitrate extremamente baixo (< 500kbps) → stream-copy."""
    video_info = {"codec_video": "h264", "bitrate_kbps": 300}
    recompress, motivo = should_recompress(video_info)
    assert recompress is False
    assert "stream-copy" in motivo
    assert "300kbps" in motivo


def test_should_recompress_h264_exatamente_no_limiar_retorna_false():
    """codec h264 com bitrate exactamente igual ao limiar → stream-copy."""
    video_info = {"codec_video": "h264", "bitrate_kbps": ALREADY_COMPRESSED_BITRATE_KBPS}
    recompress, motivo = should_recompress(video_info)
    assert recompress is False
    assert "stream-copy" in motivo


def test_should_recompress_h264_acima_do_limiar_retorna_true():
    """codec h264 com bitrate 1kbps acima do limiar → re-encode."""
    video_info = {"codec_video": "h264", "bitrate_kbps": ALREADY_COMPRESSED_BITRATE_KBPS + 1}
    recompress, motivo = should_recompress(video_info)
    assert recompress is True
    assert "re-encode" in motivo


def test_should_recompress_codec_vp9_retorna_true():
    """codec VP9 → deve recomprimir mesmo com bitrate baixo."""
    video_info = {"codec_video": "vp9", "bitrate_kbps": 100}
    recompress, motivo = should_recompress(video_info)
    assert recompress is True
    assert "VP9" in motivo


def test_should_recompress_codec_av1_retorna_true():
    """codec AV1 → deve recomprimir mesmo com bitrate baixo."""
    video_info = {"codec_video": "av1", "bitrate_kbps": 500}
    recompress, motivo = should_recompress(video_info)
    assert recompress is True
    assert "AV1" in motivo


def test_should_recompress_video_info_vazio():
    """video_info vazio (codec 'unknown') → deve recomprimir."""
    video_info = {}
    recompress, motivo = should_recompress(video_info)
    assert recompress is True
    assert "UNKNOWN" in motivo


# ── constants ────────────────────────────────────────────────────────────────

def test_max_size_multiplier():
    """MAX_SIZE_MULTIPLIER deve ser 3.0."""
    assert MAX_SIZE_MULTIPLIER == 3.0
