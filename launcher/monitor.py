"""O motor: vigia as pastas e processa os arquivos fora da janela.

São duas threads ("linhas de trabalho" que andam ao mesmo tempo que a janela):
  - vigia:       liga e desliga a vigilância das pastas de origem;
  - trabalhador: espera cada arquivo ficar pronto e então copia ou move.

Nenhuma delas mexe na janela. Elas só chamam `registrar(texto, erro)`.
"""

import json
import os
import queue
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

from .arquivos import (
    ArquivoEmUso,
    DestinoIndisponivel,
    JaExisteIgual,
    deve_ignorar,
    download_em_andamento,
    e_link,
    esta_em_uso,
    explicar_erro,
    limpar_temporarios,
    processar_arquivo,
)
from .regras import COPIAR, MOVER, Regra, caminho_real

MAX_TENTATIVAS = 5
SEGUNDOS_ATE_AVISAR_ESPERA = 30
# Destino fora do ar: tenta de novo em 2, 4, 8... segundos, no máximo a cada 60.
ESPERA_MAXIMA_DESTINO = 60
# Depois deste tempo fora do ar, o aviso vira erro (e aparece ao lado do relógio).
SEGUNDOS_ATE_ALERTAR_DESTINO = 5 * 60


@dataclass
class DestinoFora:
    """Uma pasta de destino que não respondeu (rede caiu, pendrive saiu...)."""

    desde: float
    proxima_tentativa: float
    tentativas: int = 1
    alertou: bool = False


@dataclass
class Pendente:
    """Um arquivo na fila de uma regra, esperando ficar pronto."""

    regra_id: str
    caminho: str
    entrou_em: float
    assinatura: tuple[int, int] | None = None  # (tamanho, data de alteração)
    igual_desde: float = 0.0
    tentativas: int = 0
    avisou_espera: bool = False
    avisou_copia: bool = False


class _Avisador(FileSystemEventHandler):
    """O watchdog chama estes métodos quando algo acontece na pasta."""

    def __init__(self, motor: "Motor", pasta: str):
        self.motor = motor
        self.pasta = pasta

    def on_created(self, evento: FileSystemEvent) -> None:
        if not evento.is_directory:
            self.motor.arquivo_chegou(self.pasta, os.path.basename(evento.src_path))

    def on_moved(self, evento: FileSystemEvent) -> None:
        # Download que terminou: "nota.pdf.crdownload" foi renomeado para "nota.pdf".
        if not evento.is_directory:
            self.motor.arquivo_chegou(self.pasta, os.path.basename(evento.dest_path))


class Motor:
    def __init__(
        self,
        registrar: Callable[[str, bool], None],
        segundos_estavel: float = 2.0,
        intervalo: float = 0.5,
        arquivo_fila: Path | None = None,
    ):
        self._registrar = registrar
        self._segundos_estavel = segundos_estavel
        self._intervalo = intervalo
        # Onde a fila é guardada, para não perder arquivos se o PC desligar.
        self._arquivo_fila = arquivo_fila
        self._fila_salva: frozenset | None = None
        self._destinos_fora: dict[str, DestinoFora] = {}
        self._destinos_limpos: set[str] = set()
        # (quantos na fila, quando entrou o mais antigo, quantos destinos fora do ar)
        self.resumo: tuple[int, float | None, int] = (0, None, 0)

        self._regras: list[Regra] = []
        self._chegadas: queue.Queue = queue.Queue()
        self._pendentes: dict[tuple[str, str], Pendente] = {}
        self._observadores: dict[str, Observer] = {}
        self._pastas_com_erro: set[str] = set()
        self._regras_mudaram = threading.Event()
        self._parar = threading.Event()
        self.processando = False

        self._vigia = threading.Thread(target=self._rodar_vigia, daemon=True)
        self._trabalhador = threading.Thread(target=self._rodar_trabalhador, daemon=True)

    # ---- chamados pela janela (todos voltam na hora) ----

    def iniciar(self) -> None:
        self._vigia.start()
        self._trabalhador.start()

    def parar(self) -> None:
        self._parar.set()
        self._regras_mudaram.set()

    def aguardar_fim(self, limite: float = 5.0) -> None:
        self._vigia.join(limite)
        self._trabalhador.join(limite)

    def definir_regras(self, regras: list[Regra]) -> None:
        self._regras = list(regras)  # troca a lista inteira; quem já pegou a antiga não sofre
        self._regras_mudaram.set()

    def executar_agora(self) -> None:
        self._chegadas.put(self._enfileirar_existentes)

    def recuperar_atrasados(self) -> None:
        """Ao abrir: leva o que chegou nas regras de Mover com o programa fechado.

        Regras de Copiar ficam de fora, porque copiariam tudo de novo a cada abertura.
        """
        self._chegadas.put(self._enfileirar_atrasados)

    def retomar_fila(self) -> None:
        """Ao abrir: volta para a fila o que ficou esperando da última vez."""
        self._chegadas.put(self._carregar_fila)

    def vigiando(self, pasta: str) -> bool:
        return pasta in self._observadores

    # ---- chamado pelo watchdog ----

    def arquivo_chegou(self, pasta: str, nome: str) -> None:
        for regra in self._regras:
            if regra.monitorar and regra.origem == pasta:
                self._chegadas.put((regra, nome))

    # ---- vigia ----

    def _rodar_vigia(self) -> None:
        while not self._parar.is_set():
            self._regras_mudaram.clear()
            try:
                self._ajustar_vigilancia()
            except Exception as erro:
                self._registrar(f"Erro na vigilância: {explicar_erro(erro)}", True)
            # Também acorda sozinho, para notar pendrive que saiu ou voltou.
            self._regras_mudaram.wait(3)
        for pasta in list(self._observadores):
            self._parar_de_vigiar(pasta)

    def _ajustar_vigilancia(self) -> None:
        desejadas = {regra.origem for regra in self._regras if regra.monitorar}
        self._pastas_com_erro &= desejadas

        for pasta, observador in list(self._observadores.items()):
            if pasta not in desejadas:
                self._parar_de_vigiar(pasta)
                self._registrar(f"Envio automático desligado: {pasta}", False)
            elif not os.path.isdir(pasta) or not all(
                emissor.is_alive() for emissor in observador.emitters
            ):
                self._parar_de_vigiar(pasta)

        for pasta in desejadas - set(self._observadores):
            try:
                if not os.path.isdir(pasta):
                    raise FileNotFoundError(pasta)
                observador = Observer()
                observador.daemon = True
                observador.schedule(_Avisador(self, pasta), pasta, recursive=False)
                observador.start()
            except Exception as erro:
                if pasta not in self._pastas_com_erro:  # avisa uma vez só
                    self._pastas_com_erro.add(pasta)
                    self._registrar(
                        f"Não consegui monitorar {pasta}: {explicar_erro(erro)}. "
                        "Vou continuar tentando.",
                        True,
                    )
            else:
                self._observadores[pasta] = observador
                self._pastas_com_erro.discard(pasta)
                self._registrar(f"Envio automático ligado: {pasta}", False)

    def _parar_de_vigiar(self, pasta: str) -> None:
        observador = self._observadores.pop(pasta)
        observador.stop()
        observador.join(2)

    # ---- trabalhador ----

    def _rodar_trabalhador(self) -> None:
        while not self._parar.is_set():
            try:
                self._receber_chegadas()
                self._processar_pendentes()
            except Exception as erro:  # um imprevisto não pode matar o trabalhador
                self._registrar(f"Erro inesperado: {explicar_erro(erro)}", True)
                self._parar.wait(self._intervalo)
            self.processando = bool(self._pendentes)
            self._atualizar_resumo()
            self._salvar_fila()
        self._salvar_fila()

    def _atualizar_resumo(self) -> None:
        pendentes = list(self._pendentes.values())
        mais_antigo = min((p.entrou_em for p in pendentes), default=None)
        if self._destinos_fora:
            # Destino sem nada esperando por ele (ou cuja regra saiu) não conta mais.
            em_uso = {
                self._chave_destino(regra.destino)
                for p in pendentes if (regra := self._regra_por_id(p.regra_id))
            }
            for chave in list(self._destinos_fora):
                if chave not in em_uso:
                    del self._destinos_fora[chave]
        self.resumo = (len(pendentes), mais_antigo, len(self._destinos_fora))

    # ---- fila guardada em arquivo ----

    def _salvar_fila(self) -> None:
        if self._arquivo_fila is None:
            return
        chaves = frozenset(self._pendentes)
        if chaves == self._fila_salva:
            return  # nada mudou desde a última gravação
        arquivos = []
        for pendente in self._pendentes.values():
            regra = self._regra_por_id(pendente.regra_id)
            if regra is not None:
                arquivos.append({
                    "origem": regra.origem, "destino": regra.destino,
                    "acao": regra.acao, "caminho": pendente.caminho,
                })
        try:
            self._arquivo_fila.parent.mkdir(parents=True, exist_ok=True)
            temporario = self._arquivo_fila.with_suffix(".json.tmp")
            texto = json.dumps({"versao": 1, "arquivos": arquivos}, ensure_ascii=False, indent=1)
            temporario.write_text(texto, encoding="utf-8")
            os.replace(temporario, self._arquivo_fila)
            self._fila_salva = chaves
        except OSError:
            pass  # tenta de novo na próxima volta; a fila na memória continua valendo

    def _carregar_fila(self) -> None:
        if self._arquivo_fila is None:
            return
        try:
            arquivos = json.loads(self._arquivo_fila.read_text(encoding="utf-8"))["arquivos"]
        except (OSError, ValueError, KeyError, TypeError):
            return  # sem fila salva (ou estragada): o "Executar agora" resolve
        if not isinstance(arquivos, list):
            return
        total = 0
        for item in arquivos:
            try:
                endereco = (os.path.normcase(item["origem"]), os.path.normcase(item["destino"]), item["acao"])
                caminho = str(item["caminho"])
            except (KeyError, TypeError, AttributeError):
                continue
            for regra in self._regras:
                mesma = (os.path.normcase(regra.origem), os.path.normcase(regra.destino), regra.acao)
                if (regra.monitorar and mesma == endereco
                        and os.path.dirname(caminho) == regra.origem and os.path.isfile(caminho)):
                    total += self._enfileirar(regra, os.path.basename(caminho))
                    break
        if total:
            self._registrar(f"Retomando {total} arquivo(s) que ficaram na fila da última vez", False)

    def _regra_por_id(self, regra_id: str) -> Regra | None:
        return next((regra for regra in self._regras if regra.id == regra_id), None)

    def _receber_chegadas(self) -> None:
        try:
            chegada = self._chegadas.get(timeout=self._intervalo)
            while True:
                if callable(chegada):  # um pedido: "olhe o que já está nas origens"
                    chegada()
                else:
                    self._enfileirar(*chegada)
                chegada = self._chegadas.get_nowait()
        except queue.Empty:
            pass

    def _enfileirar(self, regra: Regra, nome: str) -> bool:
        if deve_ignorar(nome) or not regra.aceita(nome):
            return False
        caminho = os.path.join(regra.origem, nome)
        if e_link(caminho):  # atalho para outro lugar: não é um arquivo desta pasta
            return False
        # A chave evita pôr o mesmo arquivo duas vezes na fila da mesma regra.
        chave = (regra.id, os.path.normcase(caminho))
        if chave not in self._pendentes:
            self._pendentes[chave] = Pendente(regra.id, caminho, time.monotonic())
        return True

    def _enfileirar_existentes(self) -> None:
        ligadas = [(n, r) for n, r in enumerate(self._regras, start=1) if r.monitorar]
        total = sum(self._enfileirar_pasta(posicao, regra) for posicao, regra in ligadas)
        self._registrar(f"Executar agora: {total} arquivo(s) na fila", False)

    def _enfileirar_atrasados(self) -> None:
        ligadas = [(n, r) for n, r in enumerate(self._regras, start=1) if r.monitorar]
        origens_de_copia = {caminho_real(r.origem) for _, r in ligadas if r.acao == COPIAR}
        total = 0
        for posicao, regra in ligadas:
            if regra.acao == COPIAR:
                continue
            if caminho_real(regra.origem) in origens_de_copia:
                # Mover agora tiraria o arquivo antes de a outra regra copiá-lo.
                self._registrar(
                    f"Regra {posicao}: outra regra copia da mesma origem; para os arquivos "
                    'que já estavam lá, use "Executar agora"',
                    False,
                )
                continue
            total += self._enfileirar_pasta(posicao, regra)
        if total:
            self._registrar(f"Ao abrir: {total} arquivo(s) esperando nas origens", False)

    def _enfileirar_pasta(self, posicao: int, regra: Regra) -> int:
        """Põe na fila os arquivos que já estão na origem e devolve quantos são."""
        try:
            with os.scandir(regra.origem) as itens:
                nomes = [item.name for item in itens if item.is_file()]
        except OSError as erro:
            self._registrar(
                f"Regra {posicao}: não consegui ler {regra.origem}: {explicar_erro(erro)}", True
            )
            return 0
        return sum(self._enfileirar(regra, nome) for nome in nomes)

    def _regra_atual(self, pendente: Pendente) -> tuple[int, Regra] | None:
        """A regra ainda existe, está ligada e com a mesma origem?"""
        for posicao, regra in enumerate(self._regras, start=1):
            if regra.id == pendente.regra_id:
                mesma_origem = regra.origem == os.path.dirname(pendente.caminho)
                return (posicao, regra) if regra.monitorar and mesma_origem else None
        return None

    def _processar_pendentes(self) -> None:
        self.processando = bool(self._pendentes)
        prontos = []
        for chave, pendente in list(self._pendentes.items()):
            atual = self._regra_atual(pendente)
            if atual is None or not os.path.isfile(pendente.caminho):
                del self._pendentes[chave]
            elif self._esta_pronto(pendente, atual[0]):
                prontos.append((chave, pendente))

        # Se duas regras querem o mesmo arquivo, copiar antes de mover ajuda as duas.
        prontos.sort(key=lambda item: self._acao_de(item[1]) != COPIAR)
        for chave, pendente in prontos:
            if self._parar.is_set():
                return
            atual = self._regra_atual(pendente)  # pode ter mudado durante a cópia anterior
            if atual is None:
                del self._pendentes[chave]
            elif self._destino_esperando(atual[1].destino):
                continue  # destino fora do ar: o arquivo espera a próxima tentativa
            elif atual[1].acao == MOVER and self._copia_pendente(pendente, atual[0]):
                continue
            elif self._processar(pendente, *atual):
                del self._pendentes[chave]

    def _copia_pendente(self, pendente: Pendente, posicao: int) -> bool:
        """Outra regra ainda precisa copiar este arquivo antes que ele seja movido?

        Sem isto, se o destino da cópia estiver fora do ar, o Mover levaria o
        arquivo embora e a cópia nunca aconteceria.
        """
        caminho = os.path.normcase(pendente.caminho)
        for (regra_id, outro_caminho), outro in self._pendentes.items():
            if outro is pendente or outro_caminho != caminho:
                continue
            regra = self._regra_por_id(regra_id)
            if regra is not None and regra.acao == COPIAR:
                if not pendente.avisou_copia:
                    pendente.avisou_copia = True
                    nome = os.path.basename(pendente.caminho)
                    self._registrar(
                        f"Regra {posicao}: {nome} só será movido depois que a outra regra copiá-lo",
                        False,
                    )
                return True
        return False

    # ---- destino fora do ar ----

    def _chave_destino(self, destino: str) -> str:
        return os.path.normcase(os.path.abspath(destino))

    def _destino_esperando(self, destino: str) -> bool:
        """O destino está fora do ar e ainda não é hora de tentar de novo?"""
        fora = self._destinos_fora.get(self._chave_destino(destino))
        if fora is None:
            return False
        agora = time.monotonic()
        if (not fora.alertou and agora - fora.desde >= SEGUNDOS_ATE_ALERTAR_DESTINO):
            fora.alertou = True
            esperando = sum(
                1 for p in self._pendentes.values()
                if (r := self._regra_por_id(p.regra_id)) and self._chave_destino(r.destino)
                == self._chave_destino(destino)
            )
            minutos = int((agora - fora.desde) // 60)
            self._registrar(
                f"O destino {destino} está fora do ar há {minutos} min; "
                f"{esperando} arquivo(s) esperando. Confira a rede ou o disco.",
                True,
            )
        return agora < fora.proxima_tentativa

    def _destino_caiu(self, destino: str, posicao: int, erro: Exception) -> None:
        chave = self._chave_destino(destino)
        agora = time.monotonic()
        fora = self._destinos_fora.get(chave)
        if fora is None:
            fora = self._destinos_fora[chave] = DestinoFora(desde=agora, proxima_tentativa=agora)
            self._registrar(
                f"Regra {posicao}: destino indisponível ({explicar_erro(erro)}). "
                "Os arquivos ficam na fila até ele voltar.",
                False,
            )
        else:
            fora.tentativas += 1
        espera = min(ESPERA_MAXIMA_DESTINO, 2 ** min(fora.tentativas, 6))
        fora.proxima_tentativa = agora + espera

    def _destino_voltou(self, destino: str) -> None:
        fora = self._destinos_fora.pop(self._chave_destino(destino), None)
        if fora is not None:
            minutos = int((time.monotonic() - fora.desde) // 60)
            tempo = f" depois de {minutos} min" if minutos else ""
            self._registrar(f"Destino de volta{tempo}: {destino}", False)

    def _limpar_sobras(self, destino: str, posicao: int) -> None:
        """Na primeira vez que usa um destino, apaga cópias pela metade de outra vez."""
        chave = self._chave_destino(destino)
        if chave in self._destinos_limpos or not os.path.isdir(destino):
            return
        self._destinos_limpos.add(chave)
        apagados = limpar_temporarios(destino)
        if apagados:
            self._registrar(
                f"Regra {posicao}: apaguei {apagados} cópia(s) incompleta(s) que sobraram "
                "de uma vez em que o programa foi interrompido",
                False,
            )

    def _acao_de(self, pendente: Pendente) -> str:
        atual = self._regra_atual(pendente)
        return atual[1].acao if atual else ""

    def _esta_pronto(self, pendente: Pendente, posicao: int) -> bool:
        """Pronto = tamanho e data pararam de mudar e ninguém está gravando."""
        agora = time.monotonic()
        try:
            dados = os.stat(pendente.caminho)
            assinatura = (dados.st_size, dados.st_mtime_ns)
            if assinatura != pendente.assinatura:
                pendente.assinatura = assinatura
                pendente.igual_desde = agora
                return False
            if agora - pendente.igual_desde < self._segundos_estavel:
                return False
            if not esta_em_uso(pendente.caminho) and not download_em_andamento(pendente.caminho):
                return True
        except OSError:
            return False  # sumiu ou ficou inacessível; confere de novo na próxima volta
        if not pendente.avisou_espera and agora - pendente.entrou_em > SEGUNDOS_ATE_AVISAR_ESPERA:
            pendente.avisou_espera = True
            nome = os.path.basename(pendente.caminho)
            self._registrar(f"Regra {posicao}: {nome} ainda está sendo gravado; aguardando", False)
        return False

    def _processar(self, pendente: Pendente, posicao: int, regra: Regra) -> bool:
        """Copia ou move. Devolve True se o arquivo pode sair da fila."""
        nome = os.path.basename(pendente.caminho)
        if not os.path.exists(pendente.caminho):
            self._registrar(
                f"Regra {posicao}: {nome} não está mais na origem "
                "(outra regra pode ter movido antes)",
                True,
            )
            return True
        self._limpar_sobras(regra.destino, posicao)
        try:
            final = processar_arquivo(pendente.caminho, regra.destino, regra.acao)
        except DestinoIndisponivel as erro:
            self._destino_caiu(regra.destino, posicao, erro)
            return False  # não conta como tentativa: o problema é o destino, não o arquivo
        except JaExisteIgual as igual:
            self._destino_voltou(regra.destino)
            if regra.acao == COPIAR:
                resultado = "não copiei de novo"
            else:
                resultado = "não movi, e o original ficou na origem"
            self._registrar(
                f"Regra {posicao}: {nome} já existe igual no destino "
                f"({os.path.basename(igual.caminho)}); {resultado}",
                False,
            )
            return True
        except Exception as erro:
            pendente.tentativas += 1
            pode_passar = isinstance(erro, (ArquivoEmUso, PermissionError))
            if pode_passar and pendente.tentativas < MAX_TENTATIVAS:
                pendente.assinatura = None  # recomeça a espera e tenta de novo
                return False
            self._registrar(f"Regra {posicao}: ERRO em {nome}: {explicar_erro(erro)}", True)
            return True
        self._destino_voltou(regra.destino)
        feito = "copiado" if regra.acao == COPIAR else "movido"
        self._registrar(f"Regra {posicao}: {nome} {feito} para {final}", False)
        return True
