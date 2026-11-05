# Validacao inicial da corrida de 20 bots

Foram executados tres segmentos iniciais, com 20 jogadores simultaneos, XP original e retomada dos personagens salvos. Os segmentos terminaram normalmente (limite ou parada solicitada para corrigir rotas), sem restaurar HP, itens ou XP entre eles.

Resultados anteriores a rodada prolongada: 16335 passos confirmados, 186 travessias de andar confirmadas, 88 coletas de loot, 137 consumos de comida, 5 compras confirmadas, 13 recuperacoes observadas no NPC e 5 mortes. Nenhum personagem chegou ao nivel 3 ou 4 nesse intervalo. As mortes foram registradas com posicao e agressor; nao foram descartadas da classificacao.

Falhas encontradas e mudancas:
- Escolha de saida apenas pela proximidade: agora exige caminho alcancavel.
- Conhecimento de retorno perdido entre execucoes: acessos e destinos observados passam a ser persistidos, separados por personagem e dominio do mapa.
- Metas sem caminho repetidas: intervalo crescente de nova tentativa, com limite; estouro do orcamento de busca passa a ter resultado terminal.
- NPC anda para fora de sua posicao inicial: a aproximacao passa a usar a posicao visivel atual.
- Rotas ignoravam a proximidade de monstros fortes: bloqueio local temporario de tiles perigosos e avaliacao de um unico atacante forte antes de esperar HP muito baixo.

Testes automatizados passaram: desvio de parede, separacao por andar, passo pendente, visita apenas confirmada, timeout, persistencia de visitas/Q/acessos/destinos, isolamento por mapa, selecao de saida alcancavel, expiracao de ameaca e conversa exclusiva por NPC com yes e confirmacao por deltas de itens/dinheiro. A verificacao de sintaxe Lua/Python passou.

Esses testes nao demonstram ausencia de loops nem autonomia completa. Persistem rendimento de XP baixo, falhas de rota em determinadas metas e risco de morte. A rodada prolongada testa as ultimas correcoes; o ranking vivo esta em PAINEL_CORRIDA.html e RESULTADO_CORRIDA.md.

O mapa original manteve o hash verificado e nenhum Aventureiro foi criado no banco original. O Crome Interno do laboratorio anterior permaneceu com 45 XP, 68 HP, posicao 32097,32206,7.
