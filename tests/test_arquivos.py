import errno
import os
import stat

import pytest

from launcher import arquivos
from launcher.arquivos import (
    copiar_arquivo,
    deve_ignorar,
    esta_em_uso,
    mover_arquivo,
    processar_arquivo,
)


def nomes(pasta):
    return sorted(item.name for item in pasta.iterdir())


@pytest.fixture
def outro_disco(monkeypatch):
    """Faz o "renomear" falhar como falha entre C: e D:, exceto dentro da mesma pasta."""
    original = os.rename

    def rename(de, para):
        if os.path.dirname(de) != os.path.dirname(para):
            raise OSError(None, "outro disco", str(de), arquivos.ERRO_OUTRO_DISCO)
        original(de, para)

    monkeypatch.setattr(arquivos.os, "rename", rename)


def test_copiar_mantem_o_original(pastas):
    origem, destino = pastas
    (origem / "nota.txt").write_text("oi")
    final = copiar_arquivo(str(origem / "nota.txt"), str(destino))
    assert final == str(destino / "nota.txt")
    assert (destino / "nota.txt").read_text() == "oi"
    assert nomes(origem) == ["nota.txt"]
    assert nomes(destino) == ["nota.txt"]  # não sobrou temporário


def test_mover_tira_da_origem(pastas):
    origem, destino = pastas
    (origem / "nota.txt").write_text("oi")
    mover_arquivo(str(origem / "nota.txt"), str(destino))
    assert nomes(origem) == []
    assert (destino / "nota.txt").read_text() == "oi"


@pytest.mark.parametrize("funcao", [copiar_arquivo, mover_arquivo])
def test_nome_repetido_ganha_numero(pastas, funcao):
    origem, destino = pastas
    for texto in ("primeiro", "segundo", "terceiro"):
        (origem / "nota.txt").write_text(texto)
        funcao(str(origem / "nota.txt"), str(destino))
    assert (destino / "nota.txt").read_text() == "primeiro"
    assert (destino / "nota (1).txt").read_text() == "segundo"
    assert (destino / "nota (2).txt").read_text() == "terceiro"


def test_mover_entre_discos(pastas, outro_disco):
    origem, destino = pastas
    (origem / "nota.txt").write_text("novo")
    (destino / "nota.txt").write_text("antigo")
    os.chmod(origem / "nota.txt", stat.S_IREAD)  # somente leitura também precisa funcionar
    mover_arquivo(str(origem / "nota.txt"), str(destino))
    assert nomes(origem) == []
    assert (destino / "nota.txt").read_text() == "antigo"
    assert (destino / "nota (1).txt").read_text() == "novo"


def test_mover_entre_discos_desfaz_se_nao_apagar_o_original(pastas, outro_disco):
    origem, destino = pastas
    arquivo = origem / "nota.txt"
    arquivo.write_text("oi")
    with open(arquivo):  # aberto por outro programa: o Windows não deixa apagar
        with pytest.raises(PermissionError):
            mover_arquivo(str(arquivo), str(destino))
    assert nomes(origem) == ["nota.txt"]
    assert nomes(destino) == []


def test_copia_que_falha_nao_deixa_restos(pastas, monkeypatch):
    origem, destino = pastas
    (origem / "nota.txt").write_text("oi")

    def falhar(de, para):
        with open(para, "w") as arquivo:
            arquivo.write("o")
        raise OSError("disco cheio")

    monkeypatch.setattr(arquivos.shutil, "copy2", falhar)
    with pytest.raises(OSError):
        copiar_arquivo(str(origem / "nota.txt"), str(destino))
    assert nomes(destino) == []


def unidade_que_nao_existe():
    for letra in "QRSTUVWXYZ":
        if not os.path.exists(f"{letra}:\\"):
            return f"{letra}:\\pasta"
    pytest.skip("todas as letras de unidade estão ocupadas")


@pytest.mark.parametrize("acao", ["copiar", "mover"])
def test_unidade_desconectada_espera_em_vez_de_falhar(pastas, acao):
    origem = pastas[0]
    (origem / "nota.txt").write_text("oi")
    with pytest.raises(arquivos.DestinoIndisponivel):
        processar_arquivo(str(origem / "nota.txt"), unidade_que_nao_existe(), acao)
    assert nomes(origem) == ["nota.txt"]


def test_pasta_de_destino_apagada_e_criada_de_novo(pastas):
    origem, destino = pastas
    destino.rmdir()
    (origem / "nota.txt").write_text("oi")
    processar_arquivo(str(origem / "nota.txt"), str(destino), "copiar")
    assert (destino / "nota.txt").read_text() == "oi"


def test_disco_cheio_espera_e_nao_deixa_restos(pastas, monkeypatch, outro_disco):
    origem, destino = pastas
    (origem / "nota.txt").write_text("oi")

    def encher(de, para):
        with open(para, "w") as arquivo:
            arquivo.write("o")
        raise OSError(errno.ENOSPC, "disco cheio")

    monkeypatch.setattr(arquivos.shutil, "copy2", encher)
    with pytest.raises(arquivos.DestinoIndisponivel, match="espaço"):
        processar_arquivo(str(origem / "nota.txt"), str(destino), "mover")
    assert nomes(origem) == ["nota.txt"]
    assert nomes(destino) == []


def test_copia_menor_que_o_original_e_recusada(pastas, monkeypatch):
    origem, destino = pastas
    (origem / "nota.txt").write_text("conteudo")
    monkeypatch.setattr(arquivos.shutil, "copy2", lambda de, para: open(para, "w").close())
    with pytest.raises(OSError, match="incompleta"):
        copiar_arquivo(str(origem / "nota.txt"), str(destino))
    assert nomes(destino) == []


def test_limpa_so_as_sobras_deste_programa(pastas):
    destino = pastas[1]
    (destino / "~launcher-abc123.part").write_text("metade")
    (destino / "filme.part").write_text("de outro programa")
    (destino / "nota.txt").write_text("pronto")
    assert arquivos.limpar_temporarios(str(destino)) == 1
    assert nomes(destino) == ["filme.part", "nota.txt"]


def test_reconhece_link(pastas):
    origem = pastas[0]
    (origem / "real.txt").write_text("oi")
    try:
        os.symlink(origem / "real.txt", origem / "atalho.txt")
    except OSError:
        pytest.skip("criar links exige o Modo de Desenvolvedor do Windows")
    assert arquivos.e_link(str(origem / "atalho.txt"))
    assert not arquivos.e_link(str(origem / "real.txt"))


@pytest.mark.parametrize("acao", ["copiar", "mover"])
def test_arquivo_igual_no_destino_nao_e_enviado_de_novo(pastas, acao):
    origem, destino = pastas
    (origem / "nota.txt").write_text("mesmo conteudo")
    (destino / "nota.txt").write_text("mesmo conteudo")
    with pytest.raises(arquivos.JaExisteIgual) as igual:
        processar_arquivo(str(origem / "nota.txt"), str(destino), acao)
    assert igual.value.caminho == str(destino / "nota.txt")
    assert nomes(origem) == ["nota.txt"]  # no Mover, o original fica
    assert nomes(destino) == ["nota.txt"]


def test_mesmo_nome_com_conteudo_diferente_continua_ganhando_numero(pastas):
    origem, destino = pastas
    (origem / "nota.txt").write_text("versao nova")
    (destino / "nota.txt").write_text("versao velha")  # mesmo tamanho, outro conteúdo
    final = processar_arquivo(str(origem / "nota.txt"), str(destino), "copiar")
    assert final == str(destino / "nota (1).txt")
    assert (destino / "nota (1).txt").read_text() == "versao nova"


def test_acha_o_igual_mesmo_numerado(pastas):
    origem, destino = pastas
    (origem / "nota.txt").write_text("segunda")
    (destino / "nota.txt").write_text("primeira")
    (destino / "nota (1).txt").write_text("segunda")
    with pytest.raises(arquivos.JaExisteIgual) as igual:
        processar_arquivo(str(origem / "nota.txt"), str(destino), "copiar")
    assert igual.value.caminho == str(destino / "nota (1).txt")


def test_arquivo_grande_diferente_so_no_fim(pastas):
    origem, destino = pastas
    conteudo = b"x" * (3 * 1024 * 1024)
    (origem / "video.bin").write_bytes(conteudo + b"A")
    (destino / "video.bin").write_bytes(conteudo + b"B")
    assert not arquivos._conteudo_igual(str(origem / "video.bin"), str(destino / "video.bin"))
    (destino / "video.bin").write_bytes(conteudo + b"A")
    assert arquivos._conteudo_igual(str(origem / "video.bin"), str(destino / "video.bin"))


def test_ignora_temporarios():
    for nome in ("a.tmp", "a.pdf.crdownload", "A.PART", "desktop.ini", "~$carta.docx"):
        assert deve_ignorar(nome)
    assert not deve_ignorar("parte.pdf")


def test_detecta_arquivo_sendo_gravado(pastas):
    arquivo = pastas[0] / "a.txt"
    with open(arquivo, "w"):
        assert esta_em_uso(str(arquivo))
    assert not esta_em_uso(str(arquivo))
