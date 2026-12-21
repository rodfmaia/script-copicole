"""Liga e desliga o "Iniciar com o Windows".

O Windows guarda no Registro, só para o seu usuário, uma lista de programas
para abrir quando você entra. Ligar a opção é escrever uma linha nessa lista;
desligar é apagá-la.
"""

import subprocess
import sys
import winreg
from pathlib import Path

NOME = "SCRIPT COPICOLE"
CHAVE_INICIAR = r"Software\Microsoft\Windows\CurrentVersion\Run"
# Aqui o Windows anota o que foi desativado no Gerenciador de Tarefas.
CHAVE_APROVADOS = (
    r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
)
OPCAO_MINIMIZADO = "--minimizado"


def comando() -> str:
    """O comando que o Windows vai rodar, já entre aspas se houver espaços."""
    if getattr(sys, "frozen", False):  # rodando como .exe do PyInstaller
        partes = [sys.executable]
    else:
        principal = Path(__file__).resolve().parent.parent / "main.py"
        # pythonw é o Python sem a janela preta do terminal.
        partes = [str(Path(sys.executable).with_name("pythonw.exe")), str(principal)]
    return subprocess.list2cmdline([*partes, OPCAO_MINIMIZADO])


def _ler(chave: str):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, chave) as aberta:
            return winreg.QueryValueEx(aberta, NOME)[0]
    except FileNotFoundError:
        return None


def _apagar(chave: str) -> None:
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, chave, access=winreg.KEY_SET_VALUE
        ) as aberta:
            winreg.DeleteValue(aberta, NOME)
    except FileNotFoundError:
        pass


def esta_ligado() -> bool:
    if _ler(CHAVE_INICIAR) is None:
        return False
    situacao = _ler(CHAVE_APROVADOS)
    # Primeiro byte ímpar = desativado no Gerenciador de Tarefas.
    return not (situacao and situacao[0] % 2 == 1)


def ligar() -> None:
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, CHAVE_INICIAR) as aberta:
        winreg.SetValueEx(aberta, NOME, 0, winreg.REG_SZ, comando())
    _apagar(CHAVE_APROVADOS)


def desligar() -> None:
    _apagar(CHAVE_INICIAR)
    _apagar(CHAVE_APROVADOS)


def atualizar_caminho() -> None:
    """Se o .exe mudou de pasta, corrige o endereço guardado."""
    if esta_ligado() and _ler(CHAVE_INICIAR) != comando():
        ligar()
