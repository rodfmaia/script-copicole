"""Ponto de partida do programa."""

import ctypes
import sys

from launcher.config import caminho_padrao
from launcher.inicializacao import OPCAO_MINIMIZADO
from launcher.instancia import Instancia
from launcher.janela import JanelaPrincipal


def main() -> None:
    # O Windows usa esta opção ao abrir o programa quando você entra na sua conta.
    escondida = OPCAO_MINIMIZADO in sys.argv[1:]

    instancia = Instancia()
    if not instancia.e_a_primeira:
        if not escondida:
            instancia.chamar_a_primeira()
        return

    # Sem isto a janela fica borrada em telas com zoom (125%, 150%...).
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
    JanelaPrincipal(caminho_padrao(), instancia, escondida).mainloop()


if __name__ == "__main__":
    main()
