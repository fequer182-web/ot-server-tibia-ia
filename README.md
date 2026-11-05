# OT Server Tibia com implementação em IA

Backup privado do Laboratório Crome em Rookgaard, do aplicativo Pestinha/Tibinha e dos experimentos registrados. Estado arquivado em 5 de novembro de 2026.

| Pasta | Conteúdo |
| --- | --- |
| `servidor/` | Laboratório Windows, executável e DLLs, mapa, scripts, painel, tabelas de aprendizado e lançadores de 50 e 100 bots |
| `motor-tfs/` | Fonte do motor TFS usado no laboratório, bindings dos bots e arquivos históricos de compilação |
| `pestinha/` | Aplicativo desktop com Tibinha, Caçada, ponte com o Crome, treinador local/Gemini e testes |
| `pestinha-sem-gemini/` | Variante local do aplicativo sem Gemini |
| `dados/` | Eventos e metadados de 50 rodadas, compilado da geração 001, arquivos históricos da ponte e memória do Tibinha |
| `banco/` | Estrutura MariaDB/MySQL e exportação sanitizada dos 150 bots das duas gerações |

## Retomar o projeto

1. Restaure `banco/01-estrutura.sql` e depois `banco/02-progresso-150-bots.sql` em um banco **novo** e isolado. A importação foi verificada com 150 personagens, 150 contas e 2.343 registros de inventário. As contas recebem hashes novos de teste. Crie sua própria conta de observador se for usar OTC.
2. Dentro de `servidor/`, copie `config.lua.exemplo` para `config.lua` e configure o usuário, senha e nome do banco. Coloque localmente um `key.pem` compatível com seu OTC, ou gere um novo par e configure o cliente para a chave pública correspondente. O servidor usa `127.0.0.1`, login **7201**, jogo **7202** e protocolo **772**.
3. Abra `servidor/PAINEL_50.html` para ver a última fotografia arquivada. Os lançadores de execução estão em `servidor/`. Antes de retomar personagens acima do nível 7 ou usar os atalhos de reset, confira as pendências abaixo.
4. Para abrir o Pestinha a partir do código, crie um ambiente Python conforme seu README, instale `requirements.txt` e execute `python main.py` dentro de `pestinha/`. Escolha Tibinha e aponte o painel para a pasta `servidor/`. Consulte a variante `pestinha-sem-gemini/` se quiser usar apenas os recursos locais. A memória histórica está em `dados/tibinha/memoria-pestinha/`.
5. O binário Windows foi arquivado com suas dependências de runtime. Os arquivos históricos de compilação em `motor-tfs/` ainda requerem ajuste de caminhos e instalação do SDK e das dependências para recompilar em outra máquina.

## Estado do teste

A última rodada foi de 3 de novembro. O último evento foi às 19h18. Dos 50 personagens, 39 chegaram ao nível 5 ou acima e 9 ao nível 8 ou acima. O Crome Novo 004 terminou no nível 13, com 24.927 XP. O servidor confirmou 24 compras, 36 vendas e 32 ações de equipar.

O Tibinha teve 348 escolhas externas aceitas em 4.114 decisões acompanhadas pela ponte, nos personagens 001 e 004. Rat e Cave Rat responderam por 84,4% dos eventos de dano causado. Também houve combate contra aranhas, trolls, cobras, lobos, bugs e esqueletos. A rodada comprova integração em jogo e fornece uma base de diagnóstico. Medir o efeito do Tibinha em XP, sobrevivência e tempo parado exige grupos equivalentes e uma rodada controlada.

Os `events.jsonl.gz` guardam os fluxos de eventos originais, compactados por rodada. Para conferir o arquivo ou descompactar com Python, use `gzip.open(..., "rt", encoding="utf-8")`. O manifesto registra SHA-256 dos arquivos. Os CSVs, metadados e painéis são fotografias históricas. Arquivos brutos de console e dados pessoais de contas ficaram fora do backup.

## Pendências para a próxima sessão

1. Vincular decisão e feedback à rodada, ao personagem e à meta em execução. Consumir cada mensagem uma vez e preservar a decisão local como alternativa quando o Pestinha estiver fechado.
2. Definir um único escritor para a tabela Q confirmada. Separar as memórias por personagem e domínio, impedir reprocessamento de resultados após reiniciar e corrigir a leitura incremental do Torcedor.
3. Restringir resets à lista de IDs da rodada. Corrigir a retomada de bots de nível 8 ou maior sem rebaixamento no banco. Os lançadores atuais foram arquivados como parte do experimento.
4. Validar primeiro em um personagem. Depois comparar grupos com e sem Tibinha usando XP por minuto, mortes, tempo parado e variedade de caça, com as mesmas condições de respawn, alimentação e equipamentos.

Na revisão local, a variante com Gemini passou 396 testes e a variante sem Gemini passou 394, com quatro ignorados em cada. Os problemas de integração acima foram reproduzidos separadamente no Lua/Python.

O servidor usa dados e componentes de terceiros. Preserve os avisos existentes e revise as licenças antes de redistribuir. Credenciais de banco, chave RSA, login do observador e chave de API são configurados localmente.
