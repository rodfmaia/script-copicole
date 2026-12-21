"""A janela do programa, feita com Tkinter."""

import os
import queue
import time
import tkinter as tk
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter import font as tkfont

from . import bandeja, inicializacao
from .arquivos import explicar_erro
from .config import anotar_no_registro, carregar_regras, salvar_regras
from .instancia import Instancia
from .monitor import Motor
from .regras import (
    COPIAR,
    MOVER,
    Regra,
    normalizar_tipos,
    origens_repetidas,
    tem_ciclo,
    validar_regra,
)

TITULO = "SCRIPT COPICOLE"
MAX_LINHAS_REGISTRO = 2000


def _tempo(segundos: float) -> str:
    """125 -> "2 min"; 3900 -> "1 h 05 min"."""
    minutos = int(segundos // 60)
    if minutos < 60:
        return f"{minutos} min"
    horas, minutos = divmod(minutos, 60)
    return f"{horas} h {minutos:02d} min"
AVISO_CICLO = (
    "Esta regra formaria um círculo com outra (por exemplo, A → B e B → A). "
    "O mesmo arquivo ficaria indo e voltando sem parar."
)


class JanelaRegra(tk.Toplevel):
    """Janelinha de adicionar/editar. O resultado fica em `self.resultado`."""

    def __init__(self, pai: tk.Tk, regra: Regra | None, outras: list[Regra]):
        super().__init__(pai)
        self.title("Editar regra" if regra else "Adicionar regra")
        self.transient(pai)
        self.resizable(True, False)
        self.resultado: Regra | None = None
        self._original = regra
        self._outras = outras

        regra = regra or Regra("", "", monitorar=True)
        self._origem = tk.StringVar(value=regra.origem)
        self._destino = tk.StringVar(value=regra.destino)
        self._acao = tk.StringVar(value=regra.acao)
        self._tipos = tk.StringVar(value=", ".join(regra.tipos))
        self._monitorar = tk.BooleanVar(value=regra.monitorar)

        quadro = ttk.Frame(self, padding=14)
        quadro.pack(fill="both", expand=True)
        quadro.columnconfigure(1, weight=1)

        self._linha_pasta(quadro, 0, "Pasta de origem:", self._origem)
        self._linha_pasta(quadro, 1, "Pasta de destino:", self._destino)

        ttk.Label(quadro, text="Ação:").grid(row=2, column=0, sticky="w", pady=5)
        acoes = ttk.Frame(quadro)
        acoes.grid(row=2, column=1, sticky="w")
        ttk.Radiobutton(acoes, text="Copiar", variable=self._acao, value=COPIAR).pack(side="left")
        ttk.Radiobutton(acoes, text="Mover", variable=self._acao, value=MOVER).pack(
            side="left", padx=14
        )

        ttk.Label(quadro, text="Tipos de arquivo:").grid(row=3, column=0, sticky="w", pady=5)
        ttk.Entry(quadro, textvariable=self._tipos).grid(row=3, column=1, sticky="ew", padx=8)
        ttk.Label(quadro, text="Ex.: .pdf, .jpg. Em branco aceita todos.").grid(
            row=4, column=1, sticky="w", padx=8
        )
        ttk.Label(quadro, text="Envio automático:").grid(row=5, column=0, sticky="w", pady=(12, 0))
        ttk.Checkbutton(
            quadro, text="Enviar sempre que a pasta de origem receber um arquivo",
            variable=self._monitorar,
        ).grid(row=5, column=1, sticky="w", padx=8, pady=(12, 0))
        ttk.Label(quadro, text="Desmarcado, a regra fica desligada.").grid(
            row=6, column=1, sticky="w", padx=8
        )

        botoes = ttk.Frame(quadro)
        botoes.grid(row=7, column=0, columnspan=3, sticky="e", pady=(8, 0))
        ttk.Button(botoes, text="Cancelar", command=self.destroy).pack(side="right")
        ttk.Button(botoes, text="Salvar", command=self._salvar).pack(side="right", padx=8)

        self.bind("<Escape>", lambda _: self.destroy())
        self.bind("<Return>", lambda _: self._salvar())
        self.update_idletasks()
        self.minsize(max(560, self.winfo_reqwidth()), self.winfo_reqheight())
        self.geometry(f"+{pai.winfo_rootx() + 50}+{pai.winfo_rooty() + 50}")
        self.grab_set()  # a janela principal espera esta fechar
        self.focus_set()

    def _linha_pasta(self, quadro: ttk.Frame, linha: int, rotulo: str, valor: tk.StringVar) -> None:
        def procurar() -> None:
            pasta = filedialog.askdirectory(
                parent=self, title=rotulo.rstrip(":"), initialdir=valor.get() or None
            )
            if pasta:
                valor.set(os.path.normpath(pasta))

        ttk.Label(quadro, text=rotulo).grid(row=linha, column=0, sticky="w", pady=5)
        ttk.Entry(quadro, textvariable=valor, width=50).grid(
            row=linha, column=1, sticky="ew", padx=8
        )
        ttk.Button(quadro, text="Procurar...", command=procurar).grid(row=linha, column=2)

    def _salvar(self) -> None:
        origem, destino = (
            os.path.normpath(texto) if texto else ""
            for texto in (self._origem.get().strip(), self._destino.get().strip())
        )
        campos = dict(
            origem=origem,
            destino=destino,
            acao=self._acao.get(),
            monitorar=self._monitorar.get(),
            tipos=normalizar_tipos(self._tipos.get()),
        )
        regra = replace(self._original, **campos) if self._original else Regra(**campos)
        erros = validar_regra(regra)
        if not erros and tem_ciclo([*self._outras, regra]):
            erros = [AVISO_CICLO]
        if erros:
            messagebox.showerror("Regra inválida", "\n".join(erros), parent=self)
            return
        self.resultado = regra
        self.destroy()


class JanelaPrincipal(tk.Tk):
    def __init__(self, arquivo_config: Path, instancia: Instancia, escondida: bool = False):
        super().__init__()
        if escondida:
            self.withdraw()
        self._instancia = instancia
        self._arquivo_config = arquivo_config
        # As threads do motor põem mensagens aqui; só a janela lê e mostra.
        self._mensagens: queue.Queue = queue.Queue()
        self._arquivo_registro = arquivo_config.with_name("registro.log")
        self._motor = Motor(self._registrar, arquivo_fila=arquivo_config.with_name("fila.json"))
        self._regras: list[Regra] = []
        # O mesmo para os cliques no ícone ao lado do relógio, que tem thread própria.
        self._pedidos: queue.Queue = queue.Queue()
        self._bandeja = bandeja.Bandeja(TITULO, self._pedidos.put)
        self._ja_explicou = False
        self._encerrando = False

        self.title(TITULO)
        self._imagem_icone = tk.PhotoImage(data=bandeja.icone_em_png())
        self.iconphoto(True, self._imagem_icone)
        self._montar_tela()
        self.protocol("WM_DELETE_WINDOW", self._esconder)  # o X não encerra o programa

        try:
            self._regras, avisos = carregar_regras(arquivo_config)
        except OSError as erro:
            avisos = [f"Não consegui ler as regras salvas: {explicar_erro(erro)}"]
        for aviso in avisos:
            self._registrar(aviso, True)
        self._mostrar_regras()
        self._motor.definir_regras(self._regras)
        self._motor.retomar_fila()
        self._motor.iniciar()
        self._preparar_inicializacao()
        self._bandeja.iniciar()
        self._mostrar_mensagens()
        self._atender_pedidos()

    # ---- montagem da tela ----

    def _montar_tela(self) -> None:
        altura = tkfont.nametofont("TkDefaultFont").metrics("linespace")
        ttk.Style(self).configure("Treeview", rowheight=altura + 8)
        # `altura` cresce com o zoom do Windows, então a janela cresce junto.
        self.geometry(f"{altura * 62}x{altura * 36}")
        self.minsize(altura * 44, altura * 24)

        barra = ttk.Frame(self, padding=(10, 10, 10, 6))
        barra.pack(fill="x")
        ttk.Button(barra, text="Adicionar regra", command=self._adicionar).pack(side="left")
        self._botao_editar = ttk.Button(barra, text="Editar", command=self._editar)
        self._botao_editar.pack(side="left", padx=6)
        self._botao_remover = ttk.Button(barra, text="Remover", command=self._remover)
        self._botao_remover.pack(side="left")
        ttk.Button(barra, text="Executar agora", command=self._executar).pack(side="right")

        rodape = ttk.Frame(self, padding=(10, 4))
        rodape.pack(side="bottom", fill="x")
        self._status = ttk.Label(rodape)
        self._status.pack(side="left")
        self._com_windows = tk.BooleanVar(value=False)
        ttk.Button(rodape, text="Encerrar programa", command=self._encerrar).pack(side="right")
        ttk.Checkbutton(
            rodape, text="Iniciar com o Windows", variable=self._com_windows,
            command=self._alternar_inicializacao,
        ).pack(side="right", padx=12)

        divisor = ttk.PanedWindow(self, orient="vertical")
        divisor.pack(fill="both", expand=True, padx=10)

        parte_regras = ttk.Frame(divisor)
        divisor.add(parte_regras, weight=1)
        self._aviso = ttk.Label(parte_regras, foreground="#9a4b00", padding=(0, 4))
        self._aviso.pack(side="bottom", fill="x")
        colunas = {
            "numero": ("Nº", 3, "center"),
            "monitorar": ("Envio automático", 8, "center"),
            "origem": ("Origem", 18, "w"),
            "destino": ("Destino", 18, "w"),
            "acao": ("Ação", 5, "w"),
            "tipos": ("Tipos", 8, "w"),
        }
        self._lista = ttk.Treeview(
            parte_regras, columns=list(colunas), show="headings", height=7, selectmode="browse"
        )
        for nome, (titulo, largura, alinhamento) in colunas.items():
            self._lista.heading(nome, text=titulo, anchor=alinhamento)
            self._lista.column(
                nome, width=largura * altura, anchor=alinhamento, stretch=largura > 8
            )
        self._com_rolagem(parte_regras, self._lista)
        self._lista.bind("<Button-1>", self._clique)
        self._lista.bind("<Double-1>", self._duplo_clique)
        self._lista.bind("<space>", lambda _: self._alternar(self._selecionada()))
        self._lista.bind("<Delete>", lambda _: self._remover())
        self._lista.bind("<<TreeviewSelect>>", lambda _: self._atualizar_botoes())

        parte_registro = ttk.LabelFrame(divisor, text="Registro", padding=6)
        divisor.add(parte_registro, weight=1)
        self._registro = tk.Text(
            parte_registro, height=9, wrap="word", state="disabled", relief="flat",
            font="TkDefaultFont",
        )
        self._registro.tag_configure("erro", foreground="#b00020")
        self._com_rolagem(parte_registro, self._registro)

    # ---- iniciar com o Windows ----

    def _preparar_inicializacao(self) -> None:
        try:
            inicializacao.atualizar_caminho()
            ligado = inicializacao.esta_ligado()
        except OSError as erro:
            self._registrar(f"Iniciar com o Windows: {explicar_erro(erro)}", True)
            return
        self._com_windows.set(ligado)
        if ligado:
            self._motor.recuperar_atrasados()

    def _alternar_inicializacao(self) -> None:
        ligar = self._com_windows.get()
        try:
            inicializacao.ligar() if ligar else inicializacao.desligar()
        except OSError as erro:
            self._com_windows.set(not ligar)  # a caixinha volta a mostrar a verdade
            messagebox.showerror(
                TITULO, f"Não consegui mudar a inicialização: {explicar_erro(erro)}", parent=self
            )
            return
        self._registrar(f"Iniciar com o Windows: {'ligado' if ligar else 'desligado'}", False)

    @staticmethod
    def _com_rolagem(pai: tk.Misc, componente) -> None:
        rolagem = ttk.Scrollbar(pai, command=componente.yview)
        componente.configure(yscrollcommand=rolagem.set)
        rolagem.pack(side="right", fill="y")
        componente.pack(side="left", fill="both", expand=True)

    # ---- lista de regras ----

    def _selecionada(self) -> int | None:
        selecao = self._lista.selection()
        return self._lista.index(selecao[0]) if selecao else None

    def _mostrar_regras(self, selecionar: int | None = None) -> None:
        self._lista.delete(*self._lista.get_children())
        for posicao, regra in enumerate(self._regras):
            self._lista.insert("", "end", iid=regra.id, values=(
                posicao + 1,
                "☑" if regra.monitorar else "☐",
                regra.origem,
                regra.destino,
                "Copiar" if regra.acao == COPIAR else "Mover",
                ", ".join(regra.tipos) or "todos",
            ))
        if selecionar is not None and selecionar < len(self._regras):
            item = self._regras[selecionar].id
            self._lista.selection_set(item)
            self._lista.focus(item)
        grupos = origens_repetidas(self._regras)
        self._aviso.configure(text="\n".join(
            f"⚠ As regras {self._listar(grupo)} usam a mesma origem: "
            "uma pode mover o arquivo antes da outra copiar."
            for grupo in grupos
        ))
        self._atualizar_botoes()

    @staticmethod
    def _listar(grupo: list[int]) -> str:
        numeros = [str(posicao + 1) for posicao in grupo]
        return ", ".join(numeros[:-1]) + " e " + numeros[-1]

    def _atualizar_botoes(self) -> None:
        estado = "normal" if self._lista.selection() else "disabled"
        self._botao_editar.configure(state=estado)
        self._botao_remover.configure(state=estado)

    def _regras_alteradas(self, selecionar: int | None = None) -> None:
        self._mostrar_regras(selecionar)
        self._motor.definir_regras(self._regras)
        try:
            salvar_regras(self._regras, self._arquivo_config)
        except OSError as erro:
            messagebox.showerror(TITULO, f"Não consegui salvar as regras: {explicar_erro(erro)}")

    def _avisar_origem_repetida(self, posicao: int) -> None:
        for grupo in origens_repetidas(self._regras):
            if posicao in grupo:
                messagebox.showwarning(
                    "Mesma origem em duas regras",
                    f"As regras {self._listar(grupo)} usam a mesma pasta de origem.\n\n"
                    "Se uma delas mover um arquivo, a outra pode não encontrá-lo mais.",
                    parent=self,
                )

    def _adicionar(self) -> None:
        dialogo = JanelaRegra(self, None, self._regras)
        self.wait_window(dialogo)
        if dialogo.resultado:
            self._regras.append(dialogo.resultado)
            posicao = len(self._regras) - 1
            self._regras_alteradas(posicao)
            self._avisar_origem_repetida(posicao)

    def _editar(self) -> None:
        posicao = self._selecionada()
        if posicao is None:
            return
        outras = self._regras[:posicao] + self._regras[posicao + 1:]
        dialogo = JanelaRegra(self, self._regras[posicao], outras)
        self.wait_window(dialogo)
        if dialogo.resultado:
            self._regras[posicao] = dialogo.resultado
            self._regras_alteradas(posicao)
            self._avisar_origem_repetida(posicao)

    def _remover(self) -> None:
        posicao = self._selecionada()
        if posicao is None:
            return
        if messagebox.askyesno(
            "Remover regra",
            f"Remover a regra {posicao + 1}? Os arquivos das pastas não são apagados.",
            parent=self,
        ):
            del self._regras[posicao]
            self._regras_alteradas()

    def _clique(self, evento: tk.Event) -> None:
        if self._lista.identify_column(evento.x) == "#2":
            item = self._lista.identify_row(evento.y)
            if item:
                self._alternar(self._lista.index(item))

    def _duplo_clique(self, evento: tk.Event) -> None:
        na_caixa = self._lista.identify_column(evento.x) == "#2"
        if self._lista.identify_row(evento.y) and not na_caixa:
            self._editar()

    def _alternar(self, posicao: int | None) -> None:
        """Liga ou desliga o "Envio automático" de uma regra."""
        if posicao is None:
            return
        regra = replace(self._regras[posicao], monitorar=not self._regras[posicao].monitorar)
        if regra.monitorar:
            outras = self._regras[:posicao] + self._regras[posicao + 1:]
            erros = validar_regra(regra)
            if not erros and tem_ciclo([*outras, regra]):
                erros = [AVISO_CICLO]
            if erros:
                messagebox.showerror("Não é possível ligar a regra", "\n".join(erros), parent=self)
                return
        self._regras[posicao] = regra
        self._regras_alteradas(posicao)

    def _executar(self) -> None:
        if any(regra.monitorar for regra in self._regras):
            self._motor.executar_agora()
        else:
            messagebox.showinfo(
                TITULO,
                'Nenhuma regra está ligada. Marque "Envio automático" em pelo menos uma.',
                parent=self,
            )

    # ---- registro ----

    def _registrar(self, texto: str, erro: bool) -> None:
        """Pode ser chamado de qualquer thread: só guarda a mensagem na fila."""
        self._mensagens.put((datetime.now(), texto, erro))

    def _mostrar_mensagens(self) -> None:
        """Roda na janela a cada 150 ms e mostra o que chegou na fila."""
        novas = []
        while len(novas) < 500:
            try:
                novas.append(self._mensagens.get_nowait())
            except queue.Empty:
                break
        erros = [texto for _, texto, erro in novas if erro]
        if erros and self.state() == "withdrawn":  # com a janela fechada ninguém veria
            outros = f" (e mais {len(erros) - 1})" if len(erros) > 1 else ""
            self._bandeja.avisar(erros[0][:200] + outros)
        if novas:
            no_fim = self._registro.yview()[1] >= 0.999
            self._registro.configure(state="normal")
            for hora, texto, erro in novas:
                self._registro.insert("end", f"{hora:%H:%M:%S}  {texto}\n", "erro" if erro else "")
            linhas = int(self._registro.index("end-1c").split(".")[0])
            if linhas > MAX_LINHAS_REGISTRO:
                self._registro.delete("1.0", f"{linhas - MAX_LINHAS_REGISTRO}.0")
            self._registro.configure(state="disabled")
            if no_fim:  # se a pessoa rolou para ler algo antigo, não a tira de lá
                self._registro.see("end")
            # Também guarda em arquivo: com a janela fechada por dias, é lá que se confere.
            anotar_no_registro(self._arquivo_registro, [
                f"{hora:%d/%m/%Y %H:%M:%S}  {'ERRO  ' if erro else ''}{texto}"
                for hora, texto, erro in novas
            ])
        self._status.configure(text=self._texto_status())
        self.after(150, self._mostrar_mensagens)

    def _texto_status(self) -> str:
        ligadas = sum(regra.monitorar for regra in self._regras)
        na_fila, mais_antigo, destinos_fora = self._motor.resumo
        if not na_fila:
            atividade = "Aguardando arquivos"
        else:
            atividade = f"{na_fila} arquivo(s) na fila"
            espera = time.monotonic() - mais_antigo
            if espera >= 60:
                atividade += f", o mais antigo há {_tempo(espera)}"
            if destinos_fora:
                atividade += f"  |  {destinos_fora} destino(s) fora do ar, tentando de novo"
        return f"{ligadas} regra(s) ligada(s)  |  {atividade}"

    # ---- segundo plano ----

    def _atender_pedidos(self) -> None:
        """Roda na janela a cada 150 ms: cliques no ícone e programa aberto de novo."""
        self.after(150, self._atender_pedidos)  # antes, pois uma pergunta pode demorar
        if self._instancia.foi_chamada():
            self._mostrar()
        try:
            pedido = self._pedidos.get_nowait()
        except queue.Empty:
            return
        if pedido == bandeja.ABRIR:
            self._mostrar()
        elif pedido == bandeja.EXECUTAR:
            self._executar()
        elif pedido == bandeja.ENCERRAR:
            self._encerrar()

    def _mostrar(self) -> None:
        self.deiconify()
        self.lift()
        self.focus_force()

    def _esconder(self) -> None:
        """Fecha só a janela; as regras ligadas continuam trabalhando."""
        self.withdraw()
        if not self._ja_explicou:
            self._ja_explicou = True
            self._bandeja.avisar(
                "Continuo enviando os arquivos com a janela fechada. "
                "Para abrir ou encerrar, use o ícone ao lado do relógio."
            )

    def _encerrar(self) -> None:
        if self._encerrando:  # a pergunta já está na tela
            return
        self._encerrando = True
        if self._motor.processando:
            pergunta = (
                "Ainda há arquivos sendo processados. Encerrar mesmo assim?\n\n"
                "Os arquivos que faltam continuam na pasta de origem."
            )
        else:
            pergunta = (
                "Encerrar o programa?\n\n"
                "O envio automático para até você abrir o programa de novo."
            )
        if messagebox.askyesno(TITULO, pergunta, parent=self):
            self._motor.parar()
            self._bandeja.parar()
            self.destroy()
        else:
            self._encerrando = False
