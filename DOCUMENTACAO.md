# Documentação do SCRIPT COPICOLE

Este documento explica como o programa funciona por dentro e onde mexer para mudá-lo. Para instalar, usar ou gerar o `.exe`, veja o [README](README.md).

## 1. O que o programa faz

O SCRIPT COPICOLE copia ou move arquivos entre pastas do Windows, seguindo regras criadas na janela. Os arquivos podem ser enviados de três formas:

| Forma | Quando acontece | Regras que participam |
|---|---|---|
| **Envio automático** | Um arquivo novo chega na origem com o programa funcionando, mesmo com a janela fechada | Todas as ligadas |
| **Executar agora** | A pessoa clica no botão | Todas as ligadas |
| **Ao abrir** | O programa começa com "Iniciar com o Windows" marcado | Só as ligadas de Mover, e só se nenhuma regra ligada de Copiar usar a mesma origem |

"Ligada" é a regra com a caixinha **Envio automático** marcada.

## 2. Tecnologias

| Ferramenta | Para quê |
|---|---|
| Python 3.13 | Linguagem do programa |
| Tkinter (vem com o Python) | Janela |
| watchdog 6 | Receber do Windows o aviso de arquivo novo |
| pystray e Pillow | Ícone ao lado do relógio |
| pytest | Testes |
| PyInstaller | Gerar o `.exe` |

O programa só funciona no Windows, porque usa funções próprias dele para saber se um arquivo está em uso, impedir duas cópias abertas e iniciar junto com o sistema.

## 3. Organização do código

```
main.py                  abre o programa
launcher/
  janela.py              telas
  monitor.py             vigilância das pastas e fila de arquivos
  arquivos.py            copiar, mover e renomear
  regras.py              o que é uma regra e quando ela é válida
  config.py              salvar e carregar as regras
  inicializacao.py       "Iniciar com o Windows"
  bandeja.py             ícone ao lado do relógio
  instancia.py           um programa aberto por vez
tests/                   testes automáticos
```

`regras.py` não depende de nenhum outro módulo do projeto. `janela.py` usa todos os outros, e nenhum deles conhece a janela. Por isso, dá para testar tudo sem abrir a tela.

### Nomes diferentes na tela e no código

| Na tela | No código | Motivo |
|---|---|---|
| Envio automático | `monitorar` | A caixinha se chamava "Monitorar" |
| SCRIPT COPICOLE | `LauncherArquivos` (pasta das regras e nome usado em `instancia.py`) e `launcher` (pasta do código) | Nome antigo, mantido para não perder as regras já salvas |

## 4. O caminho de um arquivo

```
Arquivo chega na origem
        │
        ▼
watchdog avisa  ──►  fila de chegadas
                            │
                            ▼
   Temporário, link ou tipo não aceito? ── sim ──► ignorado
                            │ não
                            ▼
         lista de pendentes (também gravada em fila.json)
                            │
                            ▼
                Está pronto? ── não ──► confere de novo em 0,5 s
                            │ sim
                            ▼
     Destino fora do ar? ── sim ──► espera e tenta de novo (2 s ... 60 s)
                            │ não
                            ▼
   É Mover e outra regra ainda vai copiar? ── sim ──► espera a cópia
                            │ não
                            ▼
                     copia ou move
                            │
                            ▼
      mensagem no Registro da janela e em registro.log
```

### Quando um arquivo está pronto

As três condições precisam valer ao mesmo tempo (`Motor._esta_pronto`):

1. O tamanho e a data de alteração não mudam há 2 segundos.
2. Nenhum programa está com o arquivo aberto para gravação.
3. Não é um arquivo vazio com um temporário de mesmo nome ao lado. O Firefox cria esse arquivo vazio só para guardar o lugar do download.

Depois de 30 segundos de espera, o Registro avisa que o arquivo ainda está sendo gravado. A espera não tem limite, então downloads longos funcionam.

### Arquivo repetido

Antes de copiar ou mover, `procurar_igual` confere no destino `nome.ext`, `nome (1).ext`, `nome (2).ext`... até o primeiro nome livre. Se algum deles tem **exatamente o mesmo conteúdo** do arquivo da origem, nada é feito (`JaExisteIgual`):

- o Registro mostra "já existe igual no destino", sem vermelho;
- numa regra de **Mover**, o original **fica na origem**. Nada é apagado sem a pessoa ver;
- o arquivo sai da fila e não conta como erro.

A comparação olha o tamanho primeiro, que é instantâneo. Só se for igual ela lê os dois arquivos, em pedaços de 1 MB, e para no primeiro pedaço diferente. Por isso só custa tempo quando existe um arquivo de mesmo nome e mesmo tamanho. Se um dos dois não puder ser lido, o arquivo é tratado como diferente e enviado como `nome (1).ext`.

### Como a cópia é feita

1. Copia para um nome provisório no destino: `~launcher-....part`.
2. Obriga o Windows a gravar a cópia no disco (`os.fsync`), para uma queda de luz não deixar um arquivo vazio com o nome certo.
3. Confere se o original não mudou durante a cópia e se a cópia tem o mesmo tamanho dele.
4. Dá o nome final. Se ele já existe, tenta `nome (1).ext`, `nome (2).ext` e assim por diante.

Assim, uma cópia interrompida nunca parece um arquivo pronto. Na primeira vez que usa cada destino, o programa apaga os `~launcher-....part` que sobraram de uma vez em que foi interrompido (`limpar_temporarios`). Só um programa roda por vez, então nenhum desses é de uma cópia em andamento.

### Como o arquivo é movido

- **No mesmo disco:** o Windows só troca o endereço do arquivo, o que é imediato.
- **Entre discos:** copia como descrito acima e só então apaga o original. Se não conseguir apagar, desfaz a cópia, para não ficar duplicado.

### Quando dá erro

Se o arquivo está em uso ou sem permissão, o programa tenta até 5 vezes. Nos outros erros, desiste na primeira. Nos dois casos, o erro aparece em vermelho no Registro e o arquivo continua na origem. Para tentar de novo, use **Executar agora**.

### Quando o destino está fora do ar

Rede caída, pendrive desconectado ou disco cheio não são erros do arquivo, e sim do destino (`DestinoIndisponivel`). Nesses casos:

- o arquivo **fica na fila**, e isso não conta como tentativa;
- o programa tenta de novo depois de 2, 4, 8... segundos, no máximo a cada 60 (`ESPERA_MAXIMA_DESTINO`);
- o Registro avisa uma vez, sem vermelho. Se continuar fora por 5 minutos (`SEGUNDOS_ATE_ALERTAR_DESTINO`), vira erro em vermelho e, com a janela fechada, notificação;
- quando volta, o Registro mostra "Destino de volta" e os arquivos seguem.

Se só a pasta foi apagada e o disco está no ar, ela é criada de novo, como antes.

### Copiar e Mover da mesma origem

Se uma regra de Mover e uma de Copiar querem o mesmo arquivo, o Mover **espera** a cópia terminar (`_copia_pendente`). Antes, a cópia só ia primeiro quando as duas ficavam prontas juntas. Se o destino da cópia caísse, o Mover levaria o arquivo e a cópia nunca aconteceria.

### A fila sobrevive ao programa fechar

A lista de pendentes é gravada em `fila.json` sempre que muda. Ao abrir, `retomar_fila` põe de volta o que ainda está na origem, inclusive das regras de **Copiar**. Isso cobre o caso "a rede caiu, e depois desligaram o computador".

A regra é reconhecida pela origem, pelo destino e pela ação, porque o `id` muda a cada abertura. Se a regra foi apagada ou mudou, o arquivo não volta para a fila.

## 5. Por que a janela não trava

O trabalho é dividido em *threads*, partes do programa que rodam ao mesmo tempo:

| Thread | O que faz |
|---|---|
| Janela | Desenha a tela e responde aos cliques |
| Vigia | Liga e desliga a vigilância. Confere a cada 3 segundos se alguma pasta sumiu ou voltou, como a de um pendrive |
| Trabalhador | Espera os arquivos ficarem prontos e copia ou move, um de cada vez |
| watchdog | Cria as próprias threads para receber os avisos do Windows |
| Ícone | Mostra o ícone ao lado do relógio e recebe os cliques nele |

**Regra importante para quem for mexer:** só a thread da janela pode usar o Tkinter. As outras chamam `registrar(texto, erro)`, que guarda a mensagem numa fila. A janela lê essa fila a cada 150 milissegundos. Os cliques no ícone usam outra fila, do mesmo jeito.

### Janela fechada e programa encerrado

São coisas diferentes:

| Ação | O que acontece |
|---|---|
| Clicar no **X** | `_esconder`: a janela some, mas todas as threads continuam |
| **Encerrar programa** | `_encerrar`: para as threads, tira o ícone e termina |
| Abrir o programa de novo | O segundo programa avisa o primeiro e sai. O primeiro mostra a janela |

O aviso entre os dois programas usa um *evento* do Windows, que funciona como uma campainha (`instancia.py`).

Com a janela fechada, os erros também viram notificação do Windows.

## 6. Validação das regras

O programa **recusa** uma regra quando:

- falta uma pasta, ela não existe ou o caminho não é completo;
- a origem e o destino são a mesma pasta, mesmo escrita de outro jeito;
- o destino fica dentro da origem;
- ela fecha um círculo com outras (A → B e B → A). O filtro de tipos conta: se A → B só aceita `.pdf` e B → A só aceita `.jpg`, não há círculo.

O programa **avisa, mas aceita**, quando duas regras usam a mesma origem. A de Copiar sempre termina antes de a de Mover levar o arquivo (veja a seção 4).

Os **links** (atalhos simbólicos para arquivos de outro lugar) são ignorados, porque não são um arquivo da pasta de origem.

## 7. Onde os dados ficam

### Regras

Ficam em `%APPDATA%\LauncherArquivos\regras.json`. Exemplo:

```json
{
  "versao": 1,
  "regras": [
    {
      "origem": "C:\\Entrada",
      "destino": "D:\\PDFs",
      "acao": "mover",
      "monitorar": true,
      "tipos": [".pdf"]
    }
  ]
}
```

| Campo | Valores |
|---|---|
| `acao` | `"copiar"` ou `"mover"` |
| `monitorar` | `true` (ligada) ou `false` (desligada) |
| `tipos` | Lista de extensões; `[]` aceita todos os tipos |

Se for editar à mão, encerre o programa antes e escreva cada `\` como `\\`. Ao abrir:

- um arquivo ilegível é guardado como `regras.json.corrompido`, e o programa começa sem regras;
- uma regra inválida continua na lista, mas desligada.

### Iniciar com o Windows

É um valor chamado `SCRIPT COPICOLE` no Registro do Windows, só para o usuário atual, em:

`HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Run`

Ele começa o programa com a opção `--minimizado`, que não mostra a janela. Se a pessoa desativar o programa no Gerenciador de Tarefas, a caixinha aparece desmarcada.

### Mensagens do Registro

A tela guarda cerca de 2.000 linhas. Todas também são gravadas em `%APPDATA%\LauncherArquivos\registro.log`, com data e hora. É lá que se confere o que aconteceu com a janela fechada por dias. Passando de 512 KB, o arquivo antigo vira `registro.log.1` e um novo começa, então o espaço usado nunca passa de cerca de 1 MB.

### Fila

`%APPDATA%\LauncherArquivos\fila.json` guarda os arquivos que esperavam quando o programa fechou. Fica vazio quase sempre. Pode ser apagado com o programa encerrado: só se perde a retomada.

### Barra de status

Mostra quantos arquivos estão na fila, há quanto tempo o mais antigo espera (a partir de 1 minuto) e quantos destinos estão fora do ar. Os números vêm de `Motor.resumo`, que o trabalhador atualiza a cada volta.

## 8. Onde mexer

| Para mudar | Arquivo | O que procurar |
|---|---|---|
| Nome na janela e no ícone | `launcher/janela.py` | `TITULO` |
| Desenho do ícone | `launcher/bandeja.py` | `desenhar_icone` |
| Extensões temporárias ignoradas | `launcher/arquivos.py` | `EXTENSOES_TEMPORARIAS` |
| Arquivos do Windows ignorados | `launcher/arquivos.py` | `NOMES_IGNORADOS` |
| Tempo de espera (2 segundos) | `launcher/monitor.py` | `segundos_estavel` |
| Número de tentativas | `launcher/monitor.py` | `MAX_TENTATIVAS` |
| Espera entre tentativas com destino fora | `launcher/monitor.py` | `ESPERA_MAXIMA_DESTINO` |
| Quando avisar que o destino está fora | `launcher/monitor.py` | `SEGUNDOS_ATE_ALERTAR_DESTINO` |
| Erros de Windows que contam como "fora do ar" | `launcher/arquivos.py` | `ERROS_DE_CONEXAO` |
| Tamanho do `registro.log` | `launcher/config.py` | `TAMANHO_MAXIMO_REGISTRO` |
| Formato do nome repetido | `launcher/arquivos.py` | `_renomear_sem_sobrescrever` |
| Motivos para recusar uma regra | `launcher/regras.py` | `validar_regra` |

Depois de qualquer mudança, rode os testes e gere o `.exe` de novo, como explica o [README](README.md). O `.exe` não se atualiza sozinho.

## 9. Testes

| Arquivo | O que confere |
|---|---|
| `test_arquivos.py` | Copiar, mover, nomes repetidos, troca de disco (simulada), falhas, unidade desconectada, disco cheio, cópia incompleta, limpeza de sobras, links e arquivo repetido |
| `test_regras.py` | Validação, filtro de tipos, círculos, salvar e carregar |
| `test_monitor.py` | Envio automático com pastas reais, downloads, Executar agora, envio ao abrir, destino fora do ar (simulado), Mover esperando a cópia e fila retomada |
| `test_inicializacao.py` | Iniciar com o Windows, usando uma chave de teste do Registro |
| `test_instancia.py` | O segundo programa chama o primeiro |

A janela e o ícone não têm teste automático. Depois de mexer em `janela.py` ou `bandeja.py`, abra o programa e confira: adicionar, editar e remover uma regra, enviar um arquivo com a janela fechada, reabrir pelo ícone e encerrar.

## 10. Limitações conhecidas

- Só envia arquivos soltos na origem. Subpastas não são processadas.
- Trabalha com a janela fechada, mas não depois de encerrado nem com o computador desligado ou suspenso.
- Só trabalha depois que o usuário entra no Windows, e não na tela de senha.
- **Executar agora** não guarda uma lista do que já foi enviado: ele confere o destino. Se o arquivo enviado foi apagado ou renomeado lá, ou se mudou de conteúdo, ele é enviado de novo.
- Numa regra de **Mover**, um arquivo que já existe igual no destino fica na origem. Ele aparece de novo no Registro a cada **Executar agora**, e a cada vez que o programa abre com **Iniciar com o Windows**.
- Se uma pasta vigiada some e volta, o que chegou nesse intervalo precisa do **Executar agora**.
- O `.exe` não tem assinatura digital, então o Windows pode mostrar um aviso na primeira vez.

## 11. Problemas comuns

| Problema | O que conferir |
|---|---|
| O arquivo não foi enviado | O ícone está ao lado do relógio? **Envio automático** está marcado? O tipo é aceito? Há um erro em vermelho no Registro? |
| "Ainda está sendo gravado; aguardando" | Outro programa está com o arquivo aberto. Feche-o ou espere o download terminar |
| "Não consegui monitorar" | A pasta foi apagada, renomeada ou está num disco desconectado. O programa continua tentando |
| Aparecem arquivos com `(1)`, `(2)` | Já havia no destino um arquivo com o mesmo nome, mas com conteúdo diferente |
| "Já existe igual no destino" | O mesmo arquivo já estava lá. Numa regra de Mover, o original ficou na origem: apague-o se não precisar mais |
| A janela sumiu | O programa continua funcionando. Clique no ícone ao lado do relógio ou abra o programa de novo |
| O `.exe` não pode ser apagado ou trocado | O programa ainda está funcionando. Use **Encerrar programa** antes |
| Sobrou um `~launcher-....part` no destino | Uma cópia foi interrompida. O programa apaga sozinho na próxima vez que enviar para esse destino. Também pode apagar à mão: o original continua na origem |
| "Destino fora do ar, tentando de novo" na barra | A rede, o pendrive ou o disco do destino não responde, ou o disco encheu. Os arquivos esperam na fila e seguem sozinhos quando ele voltar |
| O programa fecha sozinho ao abrir | Outra cópia dele já está aberta, talvez de outra pasta. Encerre-a pelo ícone ao lado do relógio |
| O que aconteceu enquanto a janela estava fechada? | Abra `%APPDATA%\LauncherArquivos\registro.log` |
