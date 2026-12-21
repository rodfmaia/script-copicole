"""Garante um programa aberto por vez.

Dois ao mesmo tempo processariam cada arquivo em dobro. Quando a pessoa abre o
programa de novo, o segundo só "toca a campainha" do primeiro e sai; o primeiro
ouve e mostra a janela.
"""

import ctypes
from ctypes import wintypes

ERRO_JA_EXISTE = 183
PERMITIR_QUALQUER_PROCESSO = 0xFFFFFFFF

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.CreateEventW.argtypes = [
    wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR,
]
_kernel32.CreateEventW.restype = wintypes.HANDLE
_kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
_kernel32.CreateMutexW.restype = wintypes.HANDLE
_kernel32.SetEvent.argtypes = [wintypes.HANDLE]
_kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
_kernel32.WaitForSingleObject.restype = wintypes.DWORD
_user32 = ctypes.WinDLL("user32")
_user32.AllowSetForegroundWindow.argtypes = [wintypes.DWORD]


class Instancia:
    def __init__(self, nome: str = "LauncherArquivos"):
        # A "campainha". Ela se desliga sozinha depois de ouvida.
        self._campainha = _kernel32.CreateEventW(None, False, False, nome + "-mostrar")
        # A "placa de ocupado". O Windows a retira quando o programa fecha.
        self._placa = _kernel32.CreateMutexW(None, False, nome + "-aberto")
        self.e_a_primeira = ctypes.get_last_error() != ERRO_JA_EXISTE

    def chamar_a_primeira(self) -> None:
        # O Windows só deixa uma janela vir para a frente com permissão.
        _user32.AllowSetForegroundWindow(PERMITIR_QUALQUER_PROCESSO)
        _kernel32.SetEvent(self._campainha)

    def foi_chamada(self) -> bool:
        """Alguém tocou a campainha desde a última vez? Responde na hora."""
        return _kernel32.WaitForSingleObject(self._campainha, 0) == 0
