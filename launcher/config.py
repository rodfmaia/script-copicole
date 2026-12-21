"""Salvar e carregar as regras num arquivo JSON."""

import json
import os
from dataclasses import asdict, replace
from pathlib import Path

from .regras import Regra, normalizar_tipos, tem_ciclo, validar_regra


def caminho_padrao() -> Path:
    base = os.environ.get("APPDATA") or Path.home()
    # Nome antigo do programa, mantido para não perder as regras já salvas.
    return Path(base) / "LauncherArquivos" / "regras.json"


def salvar_regras(regras: list[Regra], caminho: Path) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    lista = [asdict(regra) for regra in regras]
    for dados in lista:
        del dados["id"]
    texto = json.dumps({"versao": 1, "regras": lista}, ensure_ascii=False, indent=2)
    # Grava ao lado e troca de uma vez, para nunca deixar a configuração pela metade.
    temporario = caminho.with_suffix(".json.tmp")
    with temporario.open("w", encoding="utf-8") as arquivo:
        arquivo.write(texto)
        arquivo.flush()
        os.fsync(arquivo.fileno())  # garante no disco antes de trocar, mesmo se faltar luz
    os.replace(temporario, caminho)


TAMANHO_MAXIMO_REGISTRO = 512 * 1024  # passou disso, o antigo vira registro.log.1


def anotar_no_registro(caminho: Path, linhas: list[str]) -> None:
    """Acrescenta linhas ao registro em arquivo. Falhar aqui nunca para o programa."""
    try:
        caminho.parent.mkdir(parents=True, exist_ok=True)
        if caminho.exists() and caminho.stat().st_size >= TAMANHO_MAXIMO_REGISTRO:
            os.replace(caminho, caminho.with_suffix(".log.1"))
        with caminho.open("a", encoding="utf-8") as arquivo:
            arquivo.write("".join(linha + "\n" for linha in linhas))
    except OSError:
        pass


def _ler_regra(dados: dict) -> Regra:
    return Regra(
        origem=str(dados["origem"]),
        destino=str(dados["destino"]),
        acao=str(dados["acao"]),
        monitorar=dados.get("monitorar") is True,
        tipos=normalizar_tipos(" ".join(dados.get("tipos", []))),
    )


def carregar_regras(caminho: Path) -> tuple[list[Regra], list[str]]:
    """Devolve (regras, avisos). Arquivo estragado vira aviso, não derruba o programa."""
    try:
        texto = caminho.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return [], []  # primeira vez que o programa abre

    try:
        regras = [_ler_regra(dados) for dados in json.loads(texto)["regras"]]
    except (ValueError, KeyError, TypeError, AttributeError):
        copia = caminho.with_suffix(".json.corrompido")
        os.replace(caminho, copia)
        return [], [f"O arquivo de regras estava ilegível e foi guardado em {copia}."]

    # O arquivo pode ter sido editado à mão: regra inválida fica, mas desligada.
    avisos = []
    for posicao, regra in enumerate(regras):
        # Não exige que a pasta exista: pode ser um pendrive desconectado.
        erros = validar_regra(regra, conferir_existencia=False)
        if erros:
            regras[posicao] = replace(regra, monitorar=False)
            avisos.append(f"Regra {posicao + 1} foi desligada: {' '.join(erros)}")
    if tem_ciclo([regra for regra in regras if regra.monitorar]):
        regras = [replace(regra, monitorar=False) for regra in regras]
        avisos.append("As regras formavam um círculo entre pastas e foram todas desligadas.")
    return regras, avisos
