"""Copiar e mover arquivos com segurança."""

import ctypes
import errno
import glob
import os
import shutil
import stat
import uuid
from ctypes import wintypes

from .regras import COPIAR

EXTENSOES_TEMPORARIAS = (".tmp", ".crdownload", ".part", ".partial", ".opdownload")
# Arquivos de controle do Windows, que não são do usuário.
NOMES_IGNORADOS = ("desktop.ini", "thumbs.db")
PREFIXO_TEMPORARIO = "~launcher-"

ERRO_OUTRO_DISCO = 17  # o Windows não "renomeia" de um disco para outro
ERRO_EM_USO = 32
ATALHO_DE_PASTA = 0x400  # links e "pontos de nova análise" do Windows
# Erros do Windows de rede caída, compartilhamento sumido ou unidade desconectada.
ERROS_DE_CONEXAO = {21, 53, 54, 55, 58, 59, 64, 67, 112, 121, 1222, 1231, 1232}


class ArquivoEmUso(Exception):
    """O arquivo mudou ou está sendo gravado; vale tentar de novo depois."""


class DestinoIndisponivel(OSError):
    """A pasta de destino sumiu, a rede caiu ou o disco encheu. O arquivo espera."""


class JaExisteIgual(Exception):
    """O destino já tem um arquivo com o mesmo conteúdo. Nada foi feito."""

    def __init__(self, caminho: str):
        super().__init__(caminho)
        self.caminho = caminho  # o arquivo igual que já estava no destino


def deve_ignorar(nome: str) -> bool:
    nome = nome.lower()
    return (
        nome.endswith(EXTENSOES_TEMPORARIAS)
        or nome in NOMES_IGNORADOS
        or nome.startswith("~$")  # arquivo de bloqueio do Word/Excel
    )


def e_link(caminho: str) -> bool:
    """Atalho de arquivo (link simbólico)? Esses ficam de fora: não são o arquivo de verdade."""
    try:
        dados = os.lstat(caminho)
    except OSError:
        return False
    return stat.S_ISLNK(dados.st_mode) or bool(
        getattr(dados, "st_file_attributes", 0) & ATALHO_DE_PASTA
    )


def erro_de_conexao(erro: OSError) -> bool:
    """O erro é de rede, unidade desconectada ou disco cheio, e não do arquivo?"""
    return getattr(erro, "winerror", None) in ERROS_DE_CONEXAO or erro.errno in {
        errno.ENOSPC, errno.ETIMEDOUT, errno.ECONNRESET, errno.ECONNABORTED,
        errno.ENETDOWN, errno.ENETUNREACH, errno.EHOSTUNREACH,
    }


_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.CreateFileW.argtypes = [
    wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
    wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
]
_kernel32.CreateFileW.restype = wintypes.HANDLE
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


def esta_em_uso(caminho: str) -> bool:
    """Algum programa está com o arquivo aberto para gravação?

    Pedimos ao Windows para abrir o arquivo "sem ninguém gravando". Se alguém
    estiver gravando, ele recusa com o erro 32.
    """
    ler, deixar_outros_lerem, abrir_existente = 0x80000000, 1, 3
    handle = _kernel32.CreateFileW(
        caminho, ler, deixar_outros_lerem, None, abrir_existente, 0, None
    )
    if handle == wintypes.HANDLE(-1).value:
        return ctypes.get_last_error() == ERRO_EM_USO
    _kernel32.CloseHandle(handle)
    return False


def download_em_andamento(caminho: str) -> bool:
    """Arquivo vazio com um temporário de mesmo nome ao lado.

    O Firefox cria "nota.pdf" vazio e baixa em "nota.xyz.pdf.part". O vazio só
    guarda o lugar e não deve ser levado.
    """
    if os.path.getsize(caminho) > 0:
        return False
    pasta, nome = os.path.split(caminho)
    comeco = os.path.splitext(nome)[0].lower() + "."
    return any(
        outro.lower().startswith(comeco) and outro.lower().endswith(EXTENSOES_TEMPORARIAS)
        for outro in os.listdir(pasta)
    )


def _unidade_acessivel(pasta: str) -> bool:
    """O disco (C:, E:) ou a pasta de rede (\\\\servidor\\pasta) da pasta está no ar?"""
    unidade = os.path.splitdrive(os.path.abspath(pasta))[0]
    return os.path.isdir(unidade + os.sep)


def _conferir_destino(pasta_destino: str) -> None:
    """Pendrive fora ou rede caída: espera. Só a pasta apagada: cria de novo."""
    if os.path.isdir(pasta_destino):
        return
    if not _unidade_acessivel(pasta_destino):
        raise DestinoIndisponivel(f"a unidade do destino não está acessível: {pasta_destino}")
    os.makedirs(pasta_destino, exist_ok=True)


def _conteudo_igual(um: str, outro: str) -> bool:
    """Os dois arquivos têm exatamente os mesmos bytes?

    Compara o tamanho primeiro, que é instantâneo. Só se for igual lê os dois
    arquivos, pedaço por pedaço, e para no primeiro pedaço diferente.
    """
    try:
        if os.path.getsize(um) != os.path.getsize(outro):
            return False
        with open(um, "rb") as primeiro, open(outro, "rb") as segundo:
            while True:
                pedaco = primeiro.read(1024 * 1024)
                if pedaco != segundo.read(1024 * 1024):
                    return False
                if not pedaco:
                    return True
    except OSError:
        return False  # sem conseguir ler, trata como diferente: envia como sempre


def procurar_igual(origem: str, pasta_destino: str) -> str | None:
    """Procura no destino um arquivo com o mesmo conteúdo da origem.

    Confere "nome.ext", "nome (1).ext", "nome (2).ext"... até o primeiro nome
    livre, que é onde o arquivo seria gravado. Devolve o igual, ou None.
    """
    base, extensao = os.path.splitext(os.path.basename(origem))
    for numero in range(1000):
        candidato = base + extensao if numero == 0 else f"{base} ({numero}){extensao}"
        caminho = os.path.join(pasta_destino, candidato)
        if not os.path.lexists(caminho):
            return None
        if os.path.isfile(caminho) and _conteudo_igual(origem, caminho):
            return caminho
    return None


def _renomear_sem_sobrescrever(caminho: str, pasta_destino: str, nome: str) -> str:
    """Põe o arquivo no destino com o primeiro nome livre: nome, nome (1), nome (2)...

    No Windows, os.rename falha se o nome já existe. Por isso tentamos direto,
    em vez de olhar antes: ninguém consegue ocupar o nome entre olhar e gravar.
    """
    base, extensao = os.path.splitext(nome)
    numero = 0
    while True:
        candidato = nome if numero == 0 else f"{base} ({numero}){extensao}"
        final = os.path.join(pasta_destino, candidato)
        try:
            os.rename(caminho, final)
            return final
        except FileExistsError:
            numero += 1


def _apagar(caminho: str) -> None:
    try:
        os.remove(caminho)
    except PermissionError:
        # O Windows não apaga arquivo "somente leitura"; tiramos a marca e repetimos.
        modo = os.stat(caminho).st_mode
        if modo & stat.S_IWRITE:
            raise
        os.chmod(caminho, stat.S_IWRITE)
        try:
            os.remove(caminho)
        except OSError:
            os.chmod(caminho, modo)
            raise


def _gravar_no_disco(caminho: str) -> None:
    """Obriga o Windows a gravar de verdade o que ainda está na memória.

    Sem isto, uma queda de luz logo depois da cópia pode deixar o arquivo
    com o nome certo, mas vazio ou pela metade.
    """
    modo = os.stat(caminho).st_mode
    if not modo & stat.S_IWRITE:  # cópia de um arquivo "somente leitura"
        os.chmod(caminho, modo | stat.S_IWRITE)
    try:
        with open(caminho, "rb+") as arquivo:
            os.fsync(arquivo.fileno())
    finally:
        if not modo & stat.S_IWRITE:
            os.chmod(caminho, modo)


def copiar_arquivo(origem: str, pasta_destino: str) -> str:
    """Copia e devolve o caminho final.

    Copia primeiro com um nome .part e só no fim dá o nome certo. Assim, se
    faltar luz ou espaço, nunca sobra um arquivo pela metade parecendo pronto.
    """
    _conferir_destino(pasta_destino)
    temporario = os.path.join(pasta_destino, f"{PREFIXO_TEMPORARIO}{uuid.uuid4().hex}.part")
    antes = os.stat(origem)
    try:
        shutil.copy2(origem, temporario)
        _gravar_no_disco(temporario)
        depois = os.stat(origem)
        if (antes.st_size, antes.st_mtime_ns) != (depois.st_size, depois.st_mtime_ns):
            raise ArquivoEmUso("o arquivo mudou durante a cópia")
        if os.path.getsize(temporario) != antes.st_size:
            raise OSError("a cópia ficou incompleta no destino")
        return _renomear_sem_sobrescrever(temporario, pasta_destino, os.path.basename(origem))
    except BaseException:
        try:
            if os.path.exists(temporario):
                _apagar(temporario)
        except OSError:
            pass  # destino fora do ar: o resto é apagado quando ele voltar
        raise


def mover_arquivo(origem: str, pasta_destino: str) -> str:
    """Move e devolve o caminho final."""
    _conferir_destino(pasta_destino)
    try:
        # No mesmo disco, mover é só trocar o endereço: é imediato.
        return _renomear_sem_sobrescrever(origem, pasta_destino, os.path.basename(origem))
    except OSError as erro:
        if getattr(erro, "winerror", None) != ERRO_OUTRO_DISCO:
            raise
    # Entre discos diferentes: copia tudo, confere e só então apaga o original.
    final = copiar_arquivo(origem, pasta_destino)
    try:
        _apagar(origem)
    except OSError:
        _apagar(final)  # não deu para mover: desfaz, para não ficar duplicado
        raise
    return final


def processar_arquivo(origem: str, pasta_destino: str, acao: str) -> str:
    """Copia ou move. Se o destino já tem o mesmo conteúdo, não faz nada (JaExisteIgual)."""
    funcao = copiar_arquivo if acao == COPIAR else mover_arquivo
    try:
        _conferir_destino(pasta_destino)
        igual = procurar_igual(origem, pasta_destino)
        if igual is not None:
            raise JaExisteIgual(igual)
        return funcao(origem, pasta_destino)
    except (DestinoIndisponivel, JaExisteIgual):
        raise
    except OSError as erro:
        # A rede caiu, o disco encheu ou o pendrive saiu no meio: o arquivo espera, não falha.
        if erro_de_conexao(erro) or not _unidade_acessivel(pasta_destino):
            raise DestinoIndisponivel(explicar_erro(erro)) from erro
        raise


def limpar_temporarios(pasta_destino: str) -> int:
    """Apaga sobras de cópias interrompidas deste programa. Devolve quantas apagou.

    Só um programa roda por vez, então todo "~launcher-....part" que existir
    antes do primeiro envio é sobra de uma vez em que ele foi interrompido.
    """
    apagados = 0
    padrao = os.path.join(glob.escape(pasta_destino), f"{PREFIXO_TEMPORARIO}*.part")
    for caminho in glob.glob(padrao):
        try:
            _apagar(caminho)
            apagados += 1
        except OSError:
            pass
    return apagados


def explicar_erro(erro: Exception) -> str:
    """Troca os erros mais comuns por uma frase em português."""
    if isinstance(erro, DestinoIndisponivel):
        return str(erro) or "a pasta de destino não está acessível"
    if isinstance(erro, ArquivoEmUso) or getattr(erro, "winerror", None) == ERRO_EM_USO:
        return "o arquivo está em uso por outro programa"
    if isinstance(erro, PermissionError):
        return "sem permissão para ler o arquivo ou gravar no destino"
    if isinstance(erro, FileNotFoundError):
        return "arquivo ou pasta não encontrado"
    if isinstance(erro, OSError) and erro.errno == errno.ENOSPC:
        return "não há espaço livre no disco de destino"
    if isinstance(erro, OSError) and erro_de_conexao(erro):
        return "a rede ou a unidade de destino não está respondendo"
    return str(erro) or type(erro).__name__
