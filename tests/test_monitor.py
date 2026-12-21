"""Testes do motor de verdade, com pastas e vigilância reais."""

import json
import os
import time
from dataclasses import replace

import pytest

from launcher import monitor
from launcher.arquivos import DestinoIndisponivel
from launcher.monitor import Motor
from launcher.regras import COPIAR, MOVER, Regra


def esperar(condicao, limite=10.0):
    fim = time.monotonic() + limite
    while time.monotonic() < fim:
        if condicao():
            return True
        time.sleep(0.05)
    return False


@pytest.fixture
def ligar():
    """Liga um motor com as regras dadas e o desliga no fim do teste."""
    motores = []

    def _ligar(*regras, arquivo_fila=None):
        registro = []
        motor = Motor(
            lambda texto, erro: registro.append((texto, erro)), 0.4, 0.05, arquivo_fila
        )
        motores.append(motor)
        motor.definir_regras(list(regras))
        motor.iniciar()
        assert esperar(lambda: all(motor.vigiando(r.origem) for r in regras if r.monitorar))
        return motor, registro

    yield _ligar
    for motor in motores:
        motor.parar()
        motor.aguardar_fim()


def test_arquivo_novo_vai_sozinho(pastas, ligar):
    origem, destino = pastas
    (origem / "antigo.txt").write_text("já estava")
    _, registro = ligar(Regra(str(origem), str(destino), MOVER, True))
    (origem / "novo.txt").write_text("oi")
    assert esperar(lambda: (destino / "novo.txt").exists())
    assert esperar(lambda: any("novo.txt movido" in texto for texto, _ in registro))
    assert (origem / "antigo.txt").exists()


def test_espera_terminar_de_gravar(pastas, ligar):
    origem, destino = pastas
    ligar(Regra(str(origem), str(destino), MOVER, True))
    with open(origem / "grande.bin", "wb") as arquivo:
        for _ in range(5):
            arquivo.write(b"x" * 1000)
            arquivo.flush()
            time.sleep(0.3)
        time.sleep(0.8)  # tamanho parado, mas o arquivo continua aberto
        assert list(destino.iterdir()) == []
    assert esperar(lambda: (destino / "grande.bin").exists())
    assert (destino / "grande.bin").stat().st_size == 5000


def test_espera_tamanho_parar_mesmo_sem_arquivo_aberto(pastas, ligar):
    origem, destino = pastas
    ligar(Regra(str(origem), str(destino), MOVER, True))
    for _ in range(8):  # abre e fecha a cada pedaço
        with open(origem / "aos_poucos.txt", "a") as arquivo:
            arquivo.write("x")
        time.sleep(0.1)
    assert esperar(lambda: (destino / "aos_poucos.txt").exists())
    assert (destino / "aos_poucos.txt").read_text() == "x" * 8


def test_download_so_vai_com_o_nome_final(pastas, ligar):
    origem, destino = pastas
    ligar(Regra(str(origem), str(destino), MOVER, True))
    temporario = origem / "nota.pdf.crdownload"
    temporario.write_text("conteudo")
    time.sleep(1)
    assert list(destino.iterdir()) == []
    temporario.rename(origem / "nota.pdf")
    assert esperar(lambda: (destino / "nota.pdf").exists())


def test_download_do_firefox_nao_leva_o_arquivo_vazio(pastas, ligar):
    origem, destino = pastas
    ligar(Regra(str(origem), str(destino), MOVER, True))
    (origem / "nota.Ab12.pdf.part").write_text("conteudo")
    (origem / "nota.pdf").touch()
    time.sleep(1)
    assert list(destino.iterdir()) == []
    (origem / "nota.Ab12.pdf.part").replace(origem / "nota.pdf")
    assert esperar(lambda: (destino / "nota.pdf").exists())
    assert (destino / "nota.pdf").read_text() == "conteudo"


def test_executar_agora_usa_so_regras_ligadas_e_filtro(pastas, tmp_path, ligar):
    origem, destino = pastas
    outra = tmp_path / "outra"
    outra.mkdir()
    for nome in ("a.pdf", "b.txt", "c.tmp"):
        (origem / nome).write_text(nome)
    (outra / "d.pdf").write_text("d")
    motor, _ = ligar(
        Regra(str(origem), str(destino), COPIAR, True, (".pdf",)),
        Regra(str(outra), str(destino), COPIAR, False),
    )
    motor.executar_agora()
    assert esperar(lambda: (destino / "a.pdf").exists())
    time.sleep(0.8)
    assert [item.name for item in destino.iterdir()] == ["a.pdf"]


def test_desligar_a_regra_para_o_monitoramento(pastas, ligar):
    origem, destino = pastas
    regra = Regra(str(origem), str(destino), MOVER, True)
    motor, _ = ligar(regra)
    motor.definir_regras([replace(regra, monitorar=False)])
    assert esperar(lambda: not motor.vigiando(str(origem)))
    (origem / "novo.txt").write_text("oi")
    time.sleep(1)
    assert list(destino.iterdir()) == []


def test_copiar_e_mover_da_mesma_origem(pastas, tmp_path, ligar):
    origem, destino = pastas
    segundo = tmp_path / "segundo"
    segundo.mkdir()
    ligar(
        Regra(str(origem), str(destino), MOVER, True),
        Regra(str(origem), str(segundo), COPIAR, True),
    )
    (origem / "a.txt").write_text("oi")
    assert esperar(lambda: (destino / "a.txt").exists() and (segundo / "a.txt").exists())


def test_ao_abrir_leva_atrasados_so_das_regras_de_mover(tmp_path, ligar):
    # "junto" é origem de uma regra de Mover e de outra de Copiar: nada pode sair de lá.
    for nome in ("mover", "copiar", "junto", "d1", "d2", "d3", "d4"):
        (tmp_path / nome).mkdir()
    for nome in ("mover", "copiar", "junto"):
        (tmp_path / nome / "antigo.txt").write_text("oi")

    def regra(origem, destino, acao):
        return Regra(str(tmp_path / origem), str(tmp_path / destino), acao, True)

    motor, _ = ligar(
        regra("mover", "d1", MOVER),
        regra("copiar", "d2", COPIAR),
        regra("junto", "d3", MOVER),
        regra("junto", "d4", COPIAR),
    )
    motor.recuperar_atrasados()
    assert esperar(lambda: (tmp_path / "d1" / "antigo.txt").exists())
    time.sleep(0.8)
    assert not any(list((tmp_path / nome).iterdir()) for nome in ("d2", "d3", "d4"))
    assert (tmp_path / "junto" / "antigo.txt").exists()


def test_erro_vai_para_o_registro(pastas, ligar):
    origem, destino = pastas
    destino.rmdir()
    destino.write_text("sou um arquivo, não uma pasta")
    _, registro = ligar(Regra(str(origem), str(destino), MOVER, True))
    (origem / "a.txt").write_text("oi")
    assert esperar(lambda: any(erro and "a.txt" in texto for texto, erro in registro))
    assert (origem / "a.txt").exists()


@pytest.fixture
def derrubar(monkeypatch):
    """Simula destinos fora do ar. Devolve o conjunto de pastas "desconectadas"."""
    fora = set()
    original = monitor.processar_arquivo

    def processar(origem, destino, acao):
        if os.path.normcase(destino) in fora:
            raise DestinoIndisponivel("a rede não está respondendo")
        return original(origem, destino, acao)

    monkeypatch.setattr(monitor, "processar_arquivo", processar)
    return fora


def test_destino_fora_do_ar_espera_e_envia_quando_volta(pastas, ligar, derrubar):
    origem, destino = pastas
    derrubar.add(os.path.normcase(str(destino)))
    motor, registro = ligar(Regra(str(origem), str(destino), MOVER, True))
    (origem / "nota.txt").write_text("oi")
    assert esperar(lambda: motor.resumo[2] == 1)  # um destino fora do ar
    assert motor.resumo[0] == 1  # e o arquivo continua na fila
    assert (origem / "nota.txt").exists()
    assert not any(erro for _, erro in registro)  # queda curta não é erro

    derrubar.clear()
    assert esperar(lambda: (destino / "nota.txt").exists())
    assert esperar(lambda: any("Destino de volta" in texto for texto, _ in registro))
    assert esperar(lambda: motor.resumo == (0, None, 0))


def test_destino_fora_por_muito_tempo_vira_erro(pastas, ligar, derrubar, monkeypatch):
    monkeypatch.setattr(monitor, "SEGUNDOS_ATE_ALERTAR_DESTINO", 1)
    monkeypatch.setattr(monitor, "ESPERA_MAXIMA_DESTINO", 0.2)
    origem, destino = pastas
    derrubar.add(os.path.normcase(str(destino)))
    _, registro = ligar(Regra(str(origem), str(destino), COPIAR, True))
    (origem / "nota.txt").write_text("oi")
    assert esperar(lambda: any(erro and "fora do ar" in texto for texto, erro in registro))
    assert sum(erro for _, erro in registro) == 1  # avisa uma vez, não a cada tentativa


def test_mover_espera_a_copia_de_outra_regra(tmp_path, ligar, derrubar):
    for nome in ("origem", "copia", "movido"):
        (tmp_path / nome).mkdir()
    derrubar.add(os.path.normcase(str(tmp_path / "copia")))
    ligar(
        Regra(str(tmp_path / "origem"), str(tmp_path / "movido"), MOVER, True),
        Regra(str(tmp_path / "origem"), str(tmp_path / "copia"), COPIAR, True),
    )
    (tmp_path / "origem" / "a.txt").write_text("oi")
    time.sleep(1.5)
    # O destino da cópia está fora: mover agora faria a cópia nunca acontecer.
    assert (tmp_path / "origem" / "a.txt").exists()
    assert not (tmp_path / "movido" / "a.txt").exists()

    derrubar.clear()
    assert esperar(lambda: (tmp_path / "movido" / "a.txt").exists())
    assert (tmp_path / "copia" / "a.txt").read_text() == "oi"
    assert not (tmp_path / "origem" / "a.txt").exists()


def test_fila_e_retomada_ao_abrir_de_novo(pastas, tmp_path, ligar, derrubar):
    origem, destino = pastas
    arquivo_fila = tmp_path / "config" / "fila.json"
    derrubar.add(os.path.normcase(str(destino)))
    regra = Regra(str(origem), str(destino), COPIAR, True)
    primeiro, _ = ligar(regra, arquivo_fila=arquivo_fila)
    (origem / "nota.txt").write_text("oi")
    assert esperar(lambda: arquivo_fila.exists() and json.loads(arquivo_fila.read_text())["arquivos"])
    primeiro.parar()
    primeiro.aguardar_fim()

    # Programa aberto de novo (regras recarregadas ganham outro id) com a rede de volta.
    derrubar.clear()
    segundo, registro = ligar(replace(regra, id="outro"), arquivo_fila=arquivo_fila)
    segundo.retomar_fila()
    assert esperar(lambda: (destino / "nota.txt").exists())
    assert any("Retomando 1 arquivo" in texto for texto, _ in registro)
    assert esperar(lambda: json.loads(arquivo_fila.read_text())["arquivos"] == [])


def test_executar_agora_duas_vezes_nao_duplica(pastas, ligar):
    origem, destino = pastas
    (origem / "nota.txt").write_text("oi")
    motor, registro = ligar(Regra(str(origem), str(destino), COPIAR, True))
    motor.executar_agora()
    assert esperar(lambda: (destino / "nota.txt").exists())
    motor.executar_agora()
    assert esperar(lambda: any("já existe igual" in texto for texto, _ in registro))
    assert sorted(item.name for item in destino.iterdir()) == ["nota.txt"]
    assert not any(erro for _, erro in registro)


def test_mover_com_igual_no_destino_deixa_o_original(pastas, ligar):
    origem, destino = pastas
    (destino / "nota.txt").write_text("oi")
    _, registro = ligar(Regra(str(origem), str(destino), MOVER, True))
    (origem / "nota.txt").write_text("oi")
    assert esperar(lambda: any("original ficou na origem" in texto for texto, _ in registro))
    assert (origem / "nota.txt").exists()
    assert sorted(item.name for item in destino.iterdir()) == ["nota.txt"]


def test_apaga_copias_pela_metade_de_outra_vez(pastas, ligar):
    origem, destino = pastas
    (destino / "~launcher-0123abcd.part").write_text("metade")
    _, registro = ligar(Regra(str(origem), str(destino), COPIAR, True))
    (origem / "nota.txt").write_text("oi")
    assert esperar(lambda: (destino / "nota.txt").exists())
    assert sorted(item.name for item in destino.iterdir()) == ["nota.txt"]
    assert any("incompleta" in texto for texto, _ in registro)


def test_volta_a_vigiar_pasta_que_sumiu(pastas, ligar):
    origem, destino = pastas
    motor, _ = ligar(Regra(str(origem), str(destino), MOVER, True))
    origem.rmdir()
    assert esperar(lambda: not motor.vigiando(str(origem)))
    origem.mkdir()
    assert esperar(lambda: motor.vigiando(str(origem)))
    (origem / "novo.txt").write_text("oi")
    assert esperar(lambda: (destino / "novo.txt").exists())
