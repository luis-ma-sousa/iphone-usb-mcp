# iphone-usb-mcp

Servidor MCP local que vê e controla um iPhone por USB, sem root e sem instalar nenhuma app no telemóvel.
Usa os serviços de programador da Apple através do `pymobiledevice3`.

## Requisitos

- iOS 27 ou posterior (o toque depende de um serviço que só existe a partir daí)
- Cabo USB-C com dados, ligado diretamente ao Mac
- iPhone desbloqueado e com "Confiar neste computador" aceite
- Modo de programador ligado: Definições > Privacidade e segurança > Modo de programador (reinicia o iPhone)

Primeira utilização: `iphone_status`, depois `iphone_mount_developer_image`, depois `iphone_screen`.
Depois de reiniciar o iPhone, volta a correr `iphone_mount_developer_image`.

## O que faz

Ver o ecrã com texto e posições, tocar, tocar duas vezes, toque longo, deslizar, beliscar, arrastar ícones (também
entre páginas e para criar pastas), escrever com acentos, teclas, volume, abrir apps, seletor de apps, Central de
Notificações, Central de Controlo, voltar atrás, e ler as apps e a disposição do ecrã principal.

## Proteções

- Não há ferramentas para apagar, desinstalar ou transferir ficheiros.
- Antes de cada toque há uma captura e OCR local. Botões como Eliminar, Remover, Enviar, Comprar ou Instalar são recusados.
- Deslizes laterais longos são recusados, porque numa lista podem apagar uma linha.
- A tecla Return é recusada em ecrãs onde pode enviar uma mensagem.

## Limites conhecidos

- O OCR não reconhece ícones sem texto, como um caixote do lixo. O modelo tem de olhar para a imagem antes de tocar.
- `iphone_home_layout` não mostra espaços vazios entre ícones. Depois de mover algo, confirma também pela imagem.
- Largar um ícone numa página cheia empurra o último para a página seguinte.
- O iOS ignora alguns toques, sobretudo os muito curtos. `iphone_tap` dura 0,15 s; se o ecrã não mudou, repete com
  `seconds` entre 0,2 e 0,3. Confirma sempre no ecrã antes de repetir, para não tocar duas vezes.
- Num campo de texto, um toque de 0,3 s pode abrir o menu em vez do teclado: aí usa 0,15 s.
- Só funciona com o iPhone desbloqueado e não responde a pedidos de código ou Face ID.

As capturas de ecrã são enviadas ao modelo que usa o MCP. O OCR é feito no Mac.

## Testes

    .venv/bin/python -m pytest
