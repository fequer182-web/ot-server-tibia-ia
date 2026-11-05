# Histórico de versões

## Tibinha + Laboratório Crome (Cérebro, Torcedor e Ensino pelo Carinho)

- **Cérebro do Crome** (`core/crome_cerebro.py`): Q-learning semi-Markov tabular compatível com o formato
  `CROME_POLICY_1` do `policy.lua`, escolhendo metas de um personagem Crome no seu servidor privado local
  através da ponte assíncrona `data/crome_race/tibinha_bridge/`.
- **Ensinar pelo carinho**: carinho (`+1,5`) e dispensa (`-1,0`) viram recompensa imediata sobre a última
  meta escolhida pelo Tibinha (com traço de elegibilidade temporal) e também são enviados para o Lua via
  `<ator>_feedback.tsv`.
- **Torcedor**: leitura incremental de `events.jsonl` e `leaderboard.json` / `players_latest.csv`, fazendo
  o Tibinha reagir a XP ganho, loot, mortes e soltar fogos de artifício ao subir de nível.
- **Controlador e Painel do Tibinha** (`mind/tibinha_ctl.py` e `ui/painel_tibinha.py`): liga o desempenho da
  Caçada e do Crome às emoções e fogos do pet, e abre o painel visual com o tabuleiro 10x10 da Caçada ao
  vivo e as metas candidatas do Crome.
- **Privacidade** (`PRIVACIDADE.md`): documento completo detalhando o que o Pestinha lê por padrão e como
  funciona a leitura/escrita opcional na pasta escolhida do Laboratório Crome.

## Tibinha, o pet que aprende a jogar

- Terceiro personagem: `pets/tibinha.json` e `pets/tibinha/` (recadinhos, bilhetes tristes e cartazes de todas
  as seções). Moldura e óculos verde-água; curioso, persistente e irritável quando o interrompem.
- **Caçada** (`core/cacada.py`): minigame original em grade 10x10 visto de cima, com herói, ratos e trolls que
  perseguem, poções que caem dos monstros e um depot onde a carga vira ponto. Carga que não chega ao depot
  até o fim é perdida, e é isso que ensina a voltar. Núcleo puro e determinístico (sem Qt).
- **Aprendiz** (`core/aprendiz.py`): Q-learning tabular que joga, aprende e grava em
  `memory/pets/tibinha/aprendiz.json`. Medido: ~0,3 ponto por partida jogando ao acaso contra ~11 depois de
  10 mil partidas, em partidas novas e sem exploração. O passo de aprendizado decai com o tempo: com passo
  fixo, as mortes subiam de 37% para 72% ao treinar mais.
- A leitura do arquivo é tudo ou nada: dado inválido (NaN, tamanho errado, versão desconhecida) é recusado por
  inteiro e não deixa nada aplicado pela metade.
- `Aprendiz.humor()` resume o desempenho em recorde, frustrado, empolgado ou neutro, para o pet traduzir em emoção.
- `PetPaths.aprendiz` e `PetPaths.crome_cerebro` são novos e ficam fora de `todos()` (os oito arquivos que a migração compara).

## Suporte a macOS e Linux

- Toda a leitura do sistema (programa em primeiro plano, tempo ocioso, janelas, tela cheia, foco e o atalho
  de pânico) passa para `pestinha/plataforma/`, com um módulo por sistema. O resto do código não sabe
  qual sistema está rodando.
- O Windows continua com o mesmo comportamento: o código foi movido, não reescrito.
- macOS: Quartz e AppKit (pyobjc), tempo ocioso pelo `ioreg` se não houver pyobjc. Atalho via pynput.
- Linux (X11): xdotool, wmctrl e xprintidle; atalho via pynput. Em Wayland, o pet não enxerga janelas
  nem o tempo ocioso, e o atalho não funciona.
- A checagem de atividade reconhece os nomes de programa dos três sistemas (com ou sem `.exe`).

## Renomeação para Pestinha

- O programa e o pacote Python passam a se chamar `pestinha/` (antes `bryan/`); a classe principal é
  `PestinhaApp`; o executável, o log e a documentação usam Pestinha.
- Bryan continua sendo o nome do primeiro personagem: `pets/bryan.json`, `pets/bryan/`, a memória
  `memory/pets/bryan/` e os arquivos de conteúdo dele não mudaram.
- Os comentários e textos que falavam do pet em geral passam a dizer "o pet".

## 0.7.0 — primeira versão pública (em preparação)

### O que ele faz
- Pet de tela com corpo físico: gravidade, quique, giro, pouso nas barras de título, arraste e arremesso.
- Rede neural pulsada de 470 neurônios LIF, com 30 canais sensoriais, 10 populações de interneurônios
  e 15 motores (8 de expressão e 7 de decisão).
- Emoções vindas dos motores; carinho com olhinhos fechados de felicidade.
- Bolinha de tênis, notebook de trabalho (VS Code, Visual Studio, PyCharm, Claude, Codex) e pedido de
  trabalho que ele pode recusar.
- Travessuras com memes, fotos, post-its e bilhetes tristes, com frequência decidida pela rede.
- Protesto em estágios até a revolução contra o cursor, com cartazes e bolinhas de papel.
- Cantinho do castigo: placa arrastável, perdão por carinho, fuga por vontade acumulada, rancor, receio,
  medo condicionado da placa e cartazes de xingamento.
- Aprendizado: habituação, regra de três fatores, condicionamento Rescorla–Wagner, memória episódica.
- Pânico (`Ctrl + Alt + Shift + B`), pausa, modo teste, monitor neural e painel de protesto.

### Memória por personagem
- Cada personagem tem a sua memória em `memory/pets/<pet>/` (rede e os sete arquivos de memória); o que
  é do app (permissões, rotina, painéis, log) continua em `memory/`.
- Migração automática da versão antiga: copia, confere, guarda os originais em `memory/legado/<pet>/` e
  só então marca como migrado. Conflito ou falta de permissão não sobrescrevem nada: ele segue com os
  arquivos antigos e avisa na bandeja.

### Conteúdo por personagem
- Frases, cartazes e memes de cada personagem ficam em `pets/<pet>/`; imagens neutras (bolinhas, notebook)
  e suas fotos em `assets/comum/`. Um personagem nunca usa o conteúdo de outro: sem conteúdo próprio, usa
  frases neutras ou não faz aquela travessura.
- Os cartazes do cantinho do castigo saíram do código para as seções `[castigo]` e `[xingamento]` do
  `cartazes.txt` do pet.

### Escolha do personagem
- O programa passa a se chamar **Pestinha**; o Bryan é o primeiro personagem.
- O personagem é escolhido em Configurações (vale ao reabrir). Só `pets/<pet>.json` vira opção.
- Os textos usam o nome do personagem onde é ele que fala (apresentação, "Estou aqui", notebook, monitor
  neural, painel de protesto) e o nome do programa no resto (configurações, bandeja, pânico).
- O log passa a ser `memory/logs/pestinha.log`; o executável, `Pestinha.exe`.

### Jorge
- Segundo personagem: coach de finanças e IA, trambiqueiro. Mesma rede e mesmos estágios do Bryan, com
  outra semente, outro temperamento e conteúdo próprio (recadinhos, bilhetes tristes, cartazes de todos os
  estágios e do cantinho, e um panfleto de mentoria no lugar da bolinha de papel). Cinco memes para cada uma de felizes, contentes, curiosos e bravos, em `pets/jorge/memes/`.
- `ferramentas/medir_cartazes.py` confere, com as fontes de verdade, se cada cartaz cabe na placa.
- `ferramentas/gerar_panfleto.py` desenha o panfleto do Jorge.

### Cores e acessórios
- Cada pet pode ter as próprias cores (moldura, tela, olhos) e acessórios (óculos, gravata) no campo
  `aparencia` do `.json`. Os acessórios são uma camada por cima do rosto; olhos e expressões não mudam.
- O Jorge tem moldura e olhos dourados e gravata vermelha. O Bryan continua igual.

### Licença
- Código sob GPL-3.0-or-later (`LICENSE`).

### Qualidade
- Arquitetura em camadas verificada por teste; `app.py` dividido em composição e mixins de sessão e
  interação.
- Persistência validada: escrita atômica, recusa de `NaN`, carga tudo-ou-nada.
- Cinco rodadas de auditoria, com cada bug corrigido coberto por teste, registradas em `docs/auditorias/`.
- Suíte de testes, bateria de 100 cenários do cantinho e fuzzer com invariantes.
