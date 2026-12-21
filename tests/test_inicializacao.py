import winreg

import pytest

from launcher import inicializacao


@pytest.fixture(autouse=True)
def registro_de_teste(monkeypatch):
    """Usa chaves próprias, para não mexer na inicialização de verdade."""
    raiz = r"Software\LauncherArquivos-teste"
    monkeypatch.setattr(inicializacao, "CHAVE_INICIAR", raiz + r"\Run")
    monkeypatch.setattr(inicializacao, "CHAVE_APROVADOS", raiz + r"\Aprovados")
    yield
    for chave in (raiz + r"\Run", raiz + r"\Aprovados", raiz):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, chave)
        except FileNotFoundError:
            pass


def gravar(chave, tipo, valor):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, chave) as aberta:
        winreg.SetValueEx(aberta, inicializacao.NOME, 0, tipo, valor)


def test_ligar_e_desligar():
    assert not inicializacao.esta_ligado()
    inicializacao.desligar()  # desligar o que já está desligado não dá erro
    inicializacao.ligar()
    assert inicializacao.esta_ligado()
    inicializacao.desligar()
    assert not inicializacao.esta_ligado()


def test_desativado_no_gerenciador_de_tarefas():
    inicializacao.ligar()
    gravar(inicializacao.CHAVE_APROVADOS, winreg.REG_BINARY, bytes([3] + [0] * 11))
    assert not inicializacao.esta_ligado()
    inicializacao.ligar()
    assert inicializacao.esta_ligado()


def test_exe_em_pasta_com_espaco_que_mudou_de_lugar(monkeypatch):
    monkeypatch.setattr(inicializacao.sys, "frozen", True, raising=False)
    monkeypatch.setattr(inicializacao.sys, "executable", r"C:\Pasta nova\Launcher.exe")
    gravar(inicializacao.CHAVE_INICIAR, winreg.REG_SZ, r"C:\antiga\Launcher.exe")
    inicializacao.atualizar_caminho()
    assert inicializacao._ler(inicializacao.CHAVE_INICIAR) == (
        r'"C:\Pasta nova\Launcher.exe" --minimizado'
    )
