"""O ícone ao lado do relógio, que mostra que o programa trabalha com a janela fechada."""

import io
import threading
from typing import Callable

import pystray
from PIL import Image, ImageDraw

ABRIR = "abrir"
EXECUTAR = "executar"
ENCERRAR = "encerrar"


def desenhar_icone() -> Image.Image:
    """Quadrado azul com uma seta branca: arquivos indo de um lado para o outro."""
    imagem = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    desenho = ImageDraw.Draw(imagem)
    desenho.rounded_rectangle((2, 2, 61, 61), radius=12, fill="#1f6feb")
    desenho.rectangle((13, 26, 35, 38), fill="white")
    desenho.polygon([(33, 14), (52, 32), (33, 50)], fill="white")
    return imagem


def icone_em_png() -> bytes:
    """O mesmo desenho, no formato que o Tkinter aceita."""
    memoria = io.BytesIO()
    desenhar_icone().save(memoria, "PNG")
    return memoria.getvalue()


class Bandeja:
    """Roda na própria thread. Os cliques só chamam `ao_escolher(pedido)`."""

    def __init__(self, titulo: str, ao_escolher: Callable[[str], None]):
        def item(texto: str, pedido: str, padrao: bool = False) -> pystray.MenuItem:
            # padrao=True: é o que acontece ao clicar no ícone com o botão esquerdo.
            return pystray.MenuItem(texto, lambda: ao_escolher(pedido), default=padrao)

        self._icone = pystray.Icon(
            "copicole",
            desenhar_icone(),
            titulo,
            pystray.Menu(
                item("Abrir", ABRIR, padrao=True),
                item("Executar agora", EXECUTAR),
                pystray.Menu.SEPARATOR,
                item("Encerrar programa", ENCERRAR),
            ),
        )
        self._thread = threading.Thread(target=self._icone.run, daemon=True)

    def iniciar(self) -> None:
        self._thread.start()

    def avisar(self, texto: str) -> None:
        """Mostra uma notificação do Windows."""
        try:
            self._icone.notify(texto[:250])
        except Exception:
            pass  # sem barra de tarefas não há onde avisar; o Registro já tem a mensagem

    def parar(self) -> None:
        try:
            self._icone.stop()
            self._thread.join(2)
        except Exception:
            pass  # o ícone nem chegou a aparecer; o programa vai fechar de todo jeito
