import pytest

from app.services.compression import should_recompress


def test_should_recompress_codec_diferente_de_h264_retorna_true():
    """codec diferente de h264 → deve recomprimir sempre."""
    video_info = {"codec_video": "hevc", "bitrate_kbps": 3000}
    recompress, motivo = should_recompress(video_info)
    assert recompress is True
    assert "re-encode" in motivo
    assert "HEVC" in motivo


def test_should_recompress_h264_acima_do_alvo_retorna_true():
    """codec h264 com bitrate acima do alvo → deve recomprimir."""
    video_info = {"codec_video": "h264", "bitrate_kbps": 8000}
    recompress, motivo = should_recompress(video_info)
    assert recompress is True
    assert "re-encode" in motivo
    assert "8000kbps" in motivo
    assert "4000kbps" in motivo


def test_should_recompress_h264_dentro_do_alvo_retorna_false():
    """codec h264 com bitrate dentro do alvo → stream copy."""
    video_info = {"codec_video": "h264", "bitrate_kbps": 2000}
    recompress, motivo = should_recompress(video_info)
    assert recompress is False
    assert "stream-copy" in motivo
    assert "2000kbps" in motivo


def test_should_recompress_h264_exatamente_no_alvo_retorna_false():
    """codec h264 com bitrate exatamente igual ao alvo → stream copy (não ultrapassa)."""
    video_info = {"codec_video": "h264", "bitrate_kbps": 4000}
    recompress, motivo = should_recompress(video_info)
    assert recompress is False
    assert "stream-copy" in motivo


def test_should_recompress_target_personalizado():
    """deve respeitar target_bitrate_kbps personalizado."""
    video_info = {"codec_video": "h264", "bitrate_kbps": 5000}
    recompress, _ = should_recompress(video_info, target_bitrate_kbps=6000)
    assert recompress is False


def test_should_recompress_codec_vp9_retorna_true():
    """codec VP9 → deve recomprimir mesmo com bitrate baixo."""
    video_info = {"codec_video": "vp9", "bitrate_kbps": 1000}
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
