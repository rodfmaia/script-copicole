import pytest


@pytest.fixture
def pastas(tmp_path):
    """Uma pasta de origem e uma de destino, vazias e descartáveis."""
    origem, destino = tmp_path / "origem", tmp_path / "destino"
    origem.mkdir()
    destino.mkdir()
    return origem, destino
