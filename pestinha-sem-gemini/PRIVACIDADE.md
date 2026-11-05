# Privacidade no Pestinha

O Pestinha roda inteiramente no seu computador e **não faz nenhuma conexão com a internet**. Nada é enviado para servidores externos, telemetria ou serviços em nuvem.

## O que o programa lê por padrão

| Leitura | Para que serve | O que NUNCA é lido |
|---|---|---|
| **Nome do executável ativo** (ex.: `code.exe`, `firefox`) | Reconhecer a categoria geral de atividade (`PROGRAMMING`, `WEB`, `PLAY`, `IDLE`) para alimentar os canais sensoriais da rede. | Títulos de janelas, URLs, documentos abertos, conversas ou o conteúdo da tela. |
| **Tempo sem usar teclado ou mouse** | Saber se você está ativo ou ausente (`AWAY`) e distinguir digitação de movimento do cursor. | Quais teclas foram digitadas (não há keylogger). |
| **Posição do cursor** | Permitir que o pet olhe para o cursor, reaja a aproximações rápidas, chute a bolinha e receba carinho. | Cliques ou interações dentro de outros programas. |
| **Retângulos das janelas visíveis** | Saber onde ficam as barras de título para o pet pousar em cima delas e detectar se há tela cheia. | Conteúdo visual, texto ou captura de tela das janelas. |

## Integração opcional com o Laboratório Crome (servidor privado local)

Por padrão, o personagem **Tibinha** joga apenas a **Caçada**, um minigame 10x10 interno ao próprio Pestinha, sem ler nenhum jogo do seu computador.

Se você marcar a opção **Ligar ao Laboratório Crome** em Configurações e escolher a pasta do seu servidor privado local (`Crome_Laboratorio_100`), o Tibinha passa a ler e escrever **apenas dentro da pasta que você escolheu**:

- **Leitura (Torcedor e Cérebro):**
  - `data/crome_race/tibinha_bridge/<ator>_state.json` e `<ator>_outcomes.jsonl`: estado discreto do personagem Crome e metas candidatas enviadas pelo script Lua do seu servidor.
  - `data/crome_race/leaderboard.json`, `DADOS_100.csv` / `DADOS_50.csv` e `runs/<rodada>/events.jsonl`: eventos do seu laboratório (`XP_CHANGED`, `DEATH_CONFIRMED`, `LOOT_CONFIRMED`, `FINISH_LEVEL4`) para o Tibinha reagir com alegria, frustração ou fogos de artifício.
- **Escrita (Cérebro e Ensino pelo Carinho):**
  - `data/crome_race/tibinha_bridge/<ator>_decision.json`, `<ator>_q.tsv` e `<ator>_feedback.tsv`: a meta escolhida pelo Tibinha, a tabela Q atualizada e as recompensas humanas de carinho (`+`) ou dispensa (`-`).
  - `memory/pets/tibinha/crome_cerebro.json`: a memória aprendida pelo Tibinha no laboratório.

Essa integração nunca lê memória de processos externos, não injeta pacotes de rede nem interage com clientes oficiais de jogos. Pode ser desligada a qualquer momento em **Configurações**.

## Onde os dados ficam salvos e como apagar

Tudo o que o Pestinha grava fica na pasta `memory/` ao lado do programa:

- `memory/permissions.json`: suas escolhas da tela de configurações.
- `memory/timeline.csv`: 1 linha por minuto com a categoria de atividade (apenas se **Aprender minha rotina** estiver ligado). Botão **Apagar histórico** em Configurações remove esse arquivo na hora.
- `memory/pets/<personagem>/`: estado da rede neural, homeostase, memória episódica, condicionamento, cantinho do castigo, `aprendiz.json` (Caçada) e `crome_cerebro.json` (Laboratório Crome).

Para apagar absolutamente tudo, clique em **Apagar todos os dados do Pestinha** na tela de Configurações: a pasta `memory/` inteira é removida e o programa se encerra sem gravar mais nada.
