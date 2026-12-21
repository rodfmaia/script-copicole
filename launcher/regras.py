"""O que é uma regra e quando ela é válida."""

import os
import re
import uuid
from dataclasses import dataclass, field

COPIAR = "copiar"
MOVER = "mover"


@dataclass(frozen=True)
class Regra:
    """Uma regra. É "frozen" (não muda): para editar, cria-se outra com dataclasses.replace."""

    origem: str
    destino: str
    acao: str = COPIAR
    monitorar: bool = False  # na tela: "Envio automático"
    tipos: tuple[str, ...] = ()  # vazio = aceita todos
    # Identifica a regra enquanto o programa está aberto; não é salvo nem comparado.
    id: str = field(default_factory=lambda: uuid.uuid4().hex, compare=False)

    def aceita(self, nome_arquivo: str) -> bool:
        """O arquivo passa no filtro de tipos desta regra?"""
        return not self.tipos or nome_arquivo.lower().endswith(self.tipos)


def normalizar_tipos(texto: str) -> tuple[str, ...]:
    """Transforma "pdf, .JPG; *.png" em (".pdf", ".jpg", ".png")."""
    tipos = []
    for pedaco in re.split(r"[,;\s]+", texto):
        pedaco = pedaco.lower().lstrip("*").strip(".")
        if pedaco and "." + pedaco not in tipos:
            tipos.append("." + pedaco)
    return tuple(tipos)


def caminho_real(pasta: str) -> str:
    """Forma única de escrever uma pasta, para comparar C:\\X, c:/x/ e atalhos de pasta."""
    return os.path.normcase(os.path.realpath(pasta))


def _esta_dentro(pasta: str, outra: str) -> bool:
    try:
        return os.path.commonpath([pasta, outra]) == outra
    except ValueError:  # unidades diferentes (C: e D:)
        return False


def validar_regra(regra: Regra, conferir_existencia: bool = True) -> list[str]:
    """Devolve a lista de problemas da regra. Lista vazia = regra válida."""
    erros = []
    for rotulo, pasta in (("origem", regra.origem), ("destino", regra.destino)):
        if not pasta.strip():
            erros.append(f"Escolha a pasta de {rotulo}.")
        elif not os.path.isabs(pasta):
            erros.append(f"A pasta de {rotulo} precisa ser um caminho completo (ex.: C:\\Pasta).")
        elif conferir_existencia and not os.path.isdir(pasta):
            erros.append(f"A pasta de {rotulo} não existe: {pasta}")
    if regra.acao not in (COPIAR, MOVER):
        erros.append("A ação precisa ser Copiar ou Mover.")
    if erros:
        return erros

    origem, destino = caminho_real(regra.origem), caminho_real(regra.destino)
    if origem == destino:
        erros.append("A origem e o destino não podem ser a mesma pasta.")
    elif _esta_dentro(destino, origem):
        erros.append("O destino não pode ficar dentro da pasta de origem.")
    return erros


def origens_repetidas(regras: list[Regra]) -> list[list[int]]:
    """Grupos de posições (0, 1, 2...) das regras que usam a mesma origem."""
    grupos: dict[str, list[int]] = {}
    for posicao, regra in enumerate(regras):
        grupos.setdefault(caminho_real(regra.origem), []).append(posicao)
    return [grupo for grupo in grupos.values() if len(grupo) > 1]


def tem_ciclo(regras: list[Regra]) -> bool:
    """As regras formam um círculo (A -> B e B -> A)?

    Num círculo o mesmo arquivo ficaria indo e voltando para sempre, e com
    "Copiar" encheria o disco. O filtro conta: se A -> B só aceita .pdf e
    B -> A só aceita .jpg, não há círculo.
    """
    # "" representa "qualquer tipo que nenhum filtro cita".
    tipos = {tipo for regra in regras for tipo in regra.tipos} | {""}
    for tipo in tipos:
        caminhos: dict[str, set[str]] = {}
        for regra in regras:
            if regra.aceita("arquivo" + tipo):
                caminhos.setdefault(caminho_real(regra.origem), set()).add(
                    caminho_real(regra.destino)
                )
        for inicio in caminhos:
            visitar, vistos = list(caminhos[inicio]), set()
            while visitar:
                pasta = visitar.pop()
                if pasta == inicio:
                    return True
                if pasta not in vistos:
                    vistos.add(pasta)
                    visitar.extend(caminhos.get(pasta, ()))
    return False
