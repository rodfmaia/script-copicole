-------------------------
# SCRIPT COPICOLE by Rod
-------------------------


Programa para Windows que copia ou move arquivos entre pastas, seguindo várias regras ao mesmo tempo.

## Jeito rápido: usar o .exe

Abra SCRIPT COPICOLE.exe com dois cliques.

Como o programa não tem assinatura digital, o Windows pode mostrar um aviso azul na primeira vez. Se foi você quem gerou o arquivo, clique em **Mais informações** e depois em **Executar assim mesmo**.


## Como usar

1. Clique em **Adicionar regra** e escolha a pasta de origem e a de destino.
2. Escolha **Copiar** (o original fica) ou **Mover** (o original sai da origem).
3. Se quiser, limite os tipos, como `.pdf, .jpg`. Em branco, a regra aceita todos.
4. Deixe **Envio automático** marcado, para enviar sempre que a origem receber um arquivo, e clique em **Salvar**. Desmarcado, a regra fica desligada, inclusive para o **Executar agora**.

Na lista, clique na caixinha da coluna **Envio automático** para ligar ou desligar uma regra. Clique duas vezes na linha para editar.

- **Arquivos novos** vão sozinhos para o destino, mesmo com a janela fechada.
- **Executar agora** processa os arquivos que já estavam nas origens das regras ligadas.
- **Registro** mostra o horário, a regra, o arquivo e os erros (em vermelho).



### Funcionar com a janela fechada

Clicar no **X** fecha só a janela. O programa continua enviando os arquivos em segundo plano, e um ícone azul com uma seta fica ao lado do relógio. Se não o vir, clique na setinha **^** para mostrar os ícones ocultos.

- **Abrir a janela:** clique no ícone, ou abra o programa de novo.
- **Outras opções:** clique no ícone com o botão direito para **Executar agora** ou **Encerrar programa**.
- **Encerrar de verdade:** use o botão **Encerrar programa**, na janela ou no ícone. O envio automático para até você abrir o programa de novo.
- **Erros:** com a janela fechada, eles aparecem como notificação do Windows.



### Iniciar com o Windows

Marque a caixinha **Iniciar com o Windows**, no canto de baixo da janela. Com ela marcada:

- O programa começa sozinho quando você entra no Windows, sem abrir a janela. Só o ícone aparece ao lado do relógio.
- Toda vez que ele abre, as regras ligadas de **Mover** levam **tudo o que já estiver na origem**, inclusive arquivos antigos.
- As regras de **Copiar** não fazem isso, porque copiariam tudo de novo a cada abertura. Se uma regra de Mover e uma de Copiar usam a mesma origem, as duas esperam o **Executar agora**.

Para desligar, desmarque a caixinha. Se mudar o `.exe` de pasta, abra-o uma vez no lugar novo para o endereço ser corrigido. Desmarque a caixinha antes de apagar o programa.



### Bom saber

- O programa trabalha com a janela fechada, mas não depois de **encerrado** nem com o computador desligado ou suspenso. Para o que chegou nesse período, use **Executar agora** (ou veja a seção acima).
- **Arquivo repetido:** se o destino já tem um arquivo com o mesmo nome **e o mesmo conteúdo**, ele não é enviado de novo. O Registro mostra "já existe igual no destino". Numa regra de **Mover**, o original fica na origem, para você decidir o que fazer com ele. Isso vale também para clicar duas vezes em **Executar agora**.
- Mesmo nome com conteúdo **diferente** continua chegando como `nome (1).ext`, sem substituir nada.
- Subpastas não são processadas, só os arquivos que estão direto na origem.
- Renomear um arquivo dentro da origem conta como arquivo novo.
- O arquivo só é levado cerca de 2 segundos depois de parar de mudar, e quando nenhum programa está gravando nele.
- São ignorados: `.tmp`, `.crdownload`, `.part`, `.partial`, `.opdownload`, `desktop.ini`, `thumbs.db` e os arquivos `~$...` do Office.
- O programa recusa regras em círculo (A → B e B → A), porque os arquivos ficariam indo e voltando sem parar.
- Se a cópia for interrompida (falta de luz, por exemplo), pode sobrar um `~launcher-....part` no destino. O programa apaga sozinho na próxima vez que enviar para lá, e o original continua na origem.
- Se o destino sair do ar (rede caída, pendrive desconectado, disco cheio), os arquivos **esperam na fila** e seguem sozinhos quando ele voltar. A barra de baixo mostra quantos estão esperando. Se passar de 5 minutos, aparece um erro em vermelho.
- A fila é guardada: se o programa fechar com arquivos esperando, eles voltam para a fila quando ele abrir de novo.
- Se uma regra de **Mover** e uma de **Copiar** usam a mesma origem, o arquivo só é movido depois de copiado.
- Atalhos (links) na origem são ignorados.
- Tudo o que aparece no **Registro** também fica salvo em `%APPDATA%\LauncherArquivos\registro.log`, para conferir o que aconteceu com a janela fechada.
- Só uma cópia do programa funciona por vez. Se ele fechar sozinho ao abrir, outra cópia já está aberta (veja o ícone ao lado do relógio).

