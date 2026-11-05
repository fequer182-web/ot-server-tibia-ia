"""
CROME CÉREBRO - a ponte entre o Tibinha (Python) e um personagem Crome no servidor Lua.

Junta os três papéis do Tibinha no laboratório privado:
    1. Cérebro: escolhe as metas de navegação/caça de um Crome (entre as metas já filtradas
       por segurança e rota pelo Lua), usando Q-learning semi-Markov tabular compatível com
       o `policy.lua` do servidor (`CROME_POLICY_1`).
    2. Professor pelo carinho: carinho (+) e dispensa (-) do usuário viram recompensa imediata
       sobre a meta em andamento ou a última meta escolhida (traço de elegibilidade), e também
       são gravados na ponte para o servidor Lua registrar no `events.jsonl`.
    3. Torcedor: lê apenas as linhas novas de `events.jsonl` e o estado de `players_latest.csv`
       ou `leaderboard.json`, traduzindo XP, mortes, loot e níveis novos em humor e estímulos
       para a rede neural do pet.

Puro: sem Qt e sem API de sistema operacional (respeita `tests/test_arquitetura.py`).
"""

import csv
import json
import math
import os
import random
import re
import time
from collections import deque
from pathlib import Path

from ..store import read_json, write_json, write_lines

VERSAO_CROME = 1
CABECALHO_TSV = "CROME_POLICY_1"
MAX_ESTADOS = 100_000
MAX_ACOES_POR_ESTADO = 500
LIMITE_Q = 1e6
JANELA_HISTORICO = 50
JANELA_ENSINO_S = 45.0          # até quantos segundos após a escolha o carinho ainda premia a meta
RECOMPENSA_CARINHO_META = 1.5   # reforço positivo no Q da meta quando você faz carinho
PUNICAO_DISPENSA_META = -1.0    # reforço negativo no Q da meta quando você dispensa/repreende


def slug_ator(nome):
    """Converte 'Crome 001' ou 'Crome Novo 001' num sufixo seguro de arquivo ('Crome_001')."""
    if not isinstance(nome, str) or not nome.strip():
        return "Crome_001"
    limpo = re.sub(r"[^A-Za-z0-9_]", "_", nome.strip())
    return limpo[:60] or "Crome_001"


def nome_equivalente_crome(nome):
    """Converte 'Crome 001' <-> 'Crome Novo 001' para compatibilidade automática entre Lab 50 e Lab 100."""
    if not isinstance(nome, str):
        return None
    s = nome.strip()
    m = re.match(r"^Crome Novo (\d+)$", s, re.IGNORECASE)
    if m:
        return f"Crome {m.group(1)}"
    m = re.match(r"^Crome (\d+)$", s, re.IGNORECASE)
    if m:
        return f"Crome Novo {m.group(1)}"
    return None


def texto_limpo(s):
    """Mesma invariante de `clean(s)` no `policy.lua`: string não vazia sem tab nem quebra de linha."""
    return isinstance(s, str) and bool(s) and not any(ch in s for ch in "\t\r\n")


class CromeCerebro:
    """
    Política Q semi-Markov do Tibinha para escolher metas de um Crome e reagir aos logs.

    Compatível byte a byte com o formato `CROME_POLICY_1\\t<domain>` do `policy.lua`,
    mas com decaimento suave de alfa e suporte a reforço humano (carinho e dispensa).
    """

    def __init__(self, seed=2077, domain="tibinha", alfa=0.2, alfa_min=0.03,
                 alfa_decaimento=0.9995, gama=0.95, epsilon=0.08, eps_min=0.03,
                 eps_decaimento=0.999, peso_prior=0.25):
        self.rng = random.Random(seed)
        self.domain = domain
        self.alfa_inicial = float(alfa)
        self.alfa_min = float(alfa_min)
        self.alfa_decaimento = float(alfa_decaimento)
        self.gama = float(gama)
        self.eps_inicial = float(epsilon)
        self.eps_min = float(eps_min)
        self.eps_decaimento = float(eps_decaimento)
        self.peso_prior = float(peso_prior)

        self.q = {}                 # estado (str) -> {acao_id (str): float}
        self.counts = {}            # estado (str) -> {acao_id (str): int}
        self.updates = 0
        self.metas_concluidas = 0
        self.metas_incertas = 0
        self.recompensas_humanas = 0
        self.ultimo_ensino = None   # {"tipo": "carinho"|"dispensa", "valor": float, "meta": str, "em": float}

        # Meta ativa ou última escolhida (para o carinho premiar a decisão certa)
        self.ultima_escolha = None  # {"estado": str, "acao": str, "em": float, "exploratoria": bool, "q": float}
        self.ultimas_candidatas = []
        self.recompensa_humana_pendente = []  # [(tipo, valor, acao, timestamp)]
        self.regras_ia = {}                   # {trecho_lower: bonus_float} vindo do Gemini Coach / Ordem IA
        self.meta_preferida_ia = ""
        self.ultima_dica_ia = ""
        self.origem_ia = ""

        # Estado de torcedor (lido dos logs do servidor)
        self.ator_foco = "Crome 001"
        self.status_ator = {
            "name": "Crome 001",
            "level": 1,
            "xp": 0,
            "hp": 150,
            "maxHp": 150,
            "money": 0,
            "deaths": 0,
            "goal": "NONE",
            "position": {"x": 32097, "y": 32218, "z": 7},
            "xpPerMinute": 0.0,
        }
        self.recentes_recompensa = deque(maxlen=JANELA_HISTORICO)
        self.mortes_seguidas = 0
        self.ultimo_nivel = 1
        self.subiu_nivel = False
        self.ganhou_xp_recente = False
        self.morreu_recente = False
        self.ganhou_loot_recente = False

        # Cursores de leitura incremental para nunca reler arquivos grandes do zero
        self._events_path = None
        self._events_offset = 0
        self._outcomes_path = None
        self._outcomes_offset = 0
        self._last_state_req_id = None

    # ---------------- hiperparâmetros dinâmicos ----------------

    @property
    def alfa(self):
        """Taxa de aprendizado atual: decai suavemente até `alfa_min` conforme acumula atualizações."""
        return max(self.alfa_min, self.alfa_inicial * (self.alfa_decaimento ** self.updates))

    @property
    def epsilon(self):
        """Taxa de exploração atual: decai suavemente até `eps_min`."""
        return max(self.eps_min, self.eps_inicial * (self.eps_decaimento ** self.updates))

    # ---------------- Q-learning sobre metas ----------------

    def valor(self, estado, acao):
        """Valor Q(estado, acao) atual (0.0 se ainda não visitado)."""
        return float(self.q.get(estado, {}).get(acao, 0.0))

    def bonus_ia(self, acao_id):
        """Bônus ou penalidade estratégica definida pelo Gemini Coach / Ordem IA para `acao_id`."""
        if not isinstance(acao_id, str) or not acao_id:
            return 0.0
        low = acao_id.lower()
        soma = 0.0
        for termo, peso in self.regras_ia.items():
            if termo and termo in low:
                soma += float(peso)
        if self.meta_preferida_ia and acao_id == self.meta_preferida_ia:
            soma += 2.5
        return max(-15.0, min(15.0, soma))

    def aplicar_conselho_ia(self, conselho, agora=None):
        """Aplica as regras estratégicas vindas do Gemini Coach na escolha de metas e na tabela Q atual."""
        if not isinstance(conselho, dict):
            return False
        agora = time.monotonic() if agora is None else float(agora)
        regras = conselho.get("regras")
        if isinstance(regras, dict):
            self.regras_ia = {str(k).lower(): float(v) for k, v in regras.items() if isinstance(v, (int, float))}
        self.meta_preferida_ia = str(conselho.get("meta_preferida") or "").strip()
        self.ultima_dica_ia = str(conselho.get("dica") or "").strip()
        self.origem_ia = str(conselho.get("origem") or "local")

        # Se já conhecemos o estado atual do Crome e suas metas candidatas, grava o ajuste na tabela Q
        # para que o servidor Lua também receba os novos valores em `<slug>_q.tsv`
        if self.ultima_escolha and texto_limpo(self.ultima_escolha.get("estado", "")):
            est = self.ultima_escolha["estado"]
            for cand in self.ultimas_candidatas:
                cid = cand.get("id") if isinstance(cand, dict) else None
                if texto_limpo(cid):
                    b = self.bonus_ia(cid)
                    if abs(b) >= 0.05:
                        self._garantir(est, cid)
                        self.q[est][cid] = max(-LIMITE_Q, min(LIMITE_Q, self.q[est][cid] + 0.5 * b))
                        cand["q"] = self.q[est][cid]
            self.updates += 1

        if conselho.get("abortar_atual"):
            acao_atual = (
                self.ultima_escolha["acao"]
                if self.ultima_escolha and texto_limpo(self.ultima_escolha.get("acao", ""))
                else str(self.status_ator.get("goal") or "META_ATUAL")
            )
            self.recompensa_humana_pendente.append(("POKE_WRONG", -1.5, acao_atual, int(time.time())))

        self._last_state_req_id = None
        return True

    def _garantir(self, estado, acao):
        if estado not in self.q:
            self.q[estado] = {}
            self.counts[estado] = {}
        if acao not in self.q[estado]:
            self.q[estado][acao] = 0.0
            self.counts[estado][acao] = 0

    def escolher_meta(self, estado, permitidas, explorar=True, agora=None):
        """
        Escolhe uma meta entre as `permitidas` (lista de dicts `{"id": ..., "score": ...}`).

        Combina o valor Q aprendido pelo Tibinha com a utilidade heurística (`peso_prior * score`),
        exatamente como o `policy.lua`, mas desempatando no sorteio quando os scores empatam.
        Devolve `(meta_escolhida, exploratoria, valor_q)`.
        """
        if not texto_limpo(estado):
            raise ValueError(f"estado inválido: {estado!r}")
        if not isinstance(permitidas, list) or not permitidas:
            raise ValueError("lista de metas permitidas vazia")

        validas = []
        for item in permitidas:
            if isinstance(item, str):
                item = {"id": item, "score": 0.0}
            if not isinstance(item, dict) or not texto_limpo(item.get("id")):
                raise ValueError(f"meta inválida: {item!r}")
            validas.append(item)

        agora = time.monotonic() if agora is None else float(agora)
        exploratoria = bool(explorar and self.rng.random() < self.epsilon)

        if exploratoria:
            escolhida = self.rng.choice(validas)
        else:
            melhor_pontuacao = None
            empatadas = []
            for m in validas:
                prior = float(m.get("score", 0.0) or 0.0)
                total = self.valor(estado, m["id"]) + self.peso_prior * prior + self.bonus_ia(m["id"])
                chave = (round(total, 9), round(prior, 9))
                if melhor_pontuacao is None or chave > melhor_pontuacao:
                    melhor_pontuacao = chave
                    empatadas = [m]
                elif chave == melhor_pontuacao:
                    empatadas.append(m)
            escolhida = self.rng.choice(empatadas)

        acao_id = escolhida["id"]
        q_atual = self.valor(estado, acao_id)
        self.ultima_escolha = {
            "estado": estado,
            "acao": acao_id,
            "kind": escolhida.get("kind", acao_id.split(":")[0]),
            "em": agora,
            "exploratoria": exploratoria,
            "q": q_atual,
        }
        self.ultimas_candidatas = [
            {
                "id": m["id"],
                "kind": m.get("kind", m["id"].split(":")[0]),
                "score": float(m.get("score", 0.0) or 0.0),
                "q": self.valor(estado, m["id"]),
            }
            for m in validas[:8]
        ]
        return escolhida, exploratoria, q_atual

    def aprender_meta(self, estado, acao, recompensa, proximo_estado=None,
                      proximas_permitidas=None, duracao_s=5.0, status="COMPLETED", terminal=False):
        """
        Atualização semi-Markov de Q-learning ao fim de uma meta:
            alvo = r + gamma^(duracao_s / 5) * max_{a' in permitidas} Q(s', a')
        """
        if not texto_limpo(estado) or not texto_limpo(acao):
            raise ValueError("estado ou ação inválidos")
        recompensa = float(recompensa)
        if not math.isfinite(recompensa) or abs(recompensa) > LIMITE_Q:
            raise ValueError(f"recompensa inválida: {recompensa!r}")
        duracao_s = max(0.0, float(duracao_s))

        futuro = 0.0
        if not terminal and proximo_estado and texto_limpo(proximo_estado) and proximas_permitidas:
            ids = [m["id"] if isinstance(m, dict) else str(m) for m in proximas_permitidas]
            ids = [i for i in ids if texto_limpo(i)]
            if ids:
                futuro = max(self.valor(proximo_estado, i) for i in ids)

        self._garantir(estado, acao)
        antigo = self.q[estado][acao]
        desconto = (self.gama ** (duracao_s / 5.0)) if not terminal else 0.0
        alvo = recompensa + desconto * futuro
        novo = max(-LIMITE_Q, min(LIMITE_Q, antigo + self.alfa * (alvo - antigo)))
        self.q[estado][acao] = novo
        self.counts[estado][acao] = self.counts[estado].get(acao, 0) + 1
        self.updates += 1

        if status == "COMPLETED":
            self.metas_concluidas += 1
        else:
            self.metas_incertas += 1
        self.recentes_recompensa.append(recompensa)
        return {
            "state": estado,
            "action": acao,
            "status": status,
            "reward": recompensa,
            "old": antigo,
            "value": novo,
            "duration": duracao_s,
            "updates": self.updates,
        }

    # ---------------- ensinar pelo carinho / dispensa ----------------

    def ensinar_humano(self, recompensa, tipo="carinho", agora=None):
        """
        Aplica o reforço do usuário (carinho > 0 ou dispensa < 0) à meta atual ou mais recente.

        Além de atualizar o Q do Tibinha imediatamente com peso proporcional ao traço de
        elegibilidade temporal, empilha o feedback para o Lua somar à meta em andamento.
        Devolve um dict com o ajuste aplicado, ou None se não houver meta recente.
        """
        if not self.ultima_escolha:
            return None
        agora = time.monotonic() if agora is None else float(agora)
        idade = max(0.0, agora - self.ultima_escolha["em"])
        if idade > JANELA_ENSINO_S:
            return None

        recompensa = float(recompensa)
        if not math.isfinite(recompensa) or recompensa == 0.0:
            return None

        # Decaimento de elegibilidade: carinho logo após escolher a meta pesa 100%; perto de 45s pesa ~22%
        elegibilidade = math.exp(-idade / 30.0)
        delta_efetivo = recompensa * elegibilidade
        estado = self.ultima_escolha["estado"]
        acao = self.ultima_escolha["acao"]

        self._garantir(estado, acao)
        antigo = self.q[estado][acao]
        # Passo direto sobre a meta elogiada/repreendida (mais forte que um tick comum para você sentir efeito)
        passo = max(0.15, self.alfa)
        novo = max(-LIMITE_Q, min(LIMITE_Q, antigo + passo * delta_efetivo))
        self.q[estado][acao] = novo
        self.counts[estado][acao] = self.counts[estado].get(acao, 0) + 1
        self.updates += 1
        self.recompensas_humanas += 1
        self.ultima_escolha["q"] = novo
        for c in self.ultimas_candidatas:
            if c["id"] == acao:
                c["q"] = novo

        registro = {
            "tipo": tipo,
            "valor": round(delta_efetivo, 4),
            "estado": estado,
            "meta": acao,
            "q_antes": round(antigo, 4),
            "q_depois": round(novo, 4),
            "em": agora,
        }
        self.ultimo_ensino = registro
        self.recompensa_humana_pendente.append((tipo.upper(), round(delta_efetivo, 4), acao, int(time.time())))
        return registro

    # ---------------- formato TSV do Crome (`CROME_POLICY_1`) ----------------

    def exportar_tsv_linhas(self, domain=None):
        """Gera as linhas no formato exato de `policy.lua` (`CROME_POLICY_1\\t<domain>`)."""
        dom = domain or self.domain
        linhas = [f"{CABECALHO_TSV}\t{dom}", f"U\t{self.updates}"]
        for estado in sorted(self.q):
            acoes = self.q[estado]
            contagens = self.counts.get(estado, {})
            for acao in sorted(acoes):
                val = acoes[acao]
                cnt = contagens.get(acao, 1)
                linhas.append(f"Q\t{estado}\t{acao}\t{val:.12g}\t{cnt}")
        return linhas

    def salvar_tsv(self, caminho, domain=None):
        """Salva a tabela Q no formato TSV nativo do Crome de forma atômica."""
        write_lines(caminho, self.exportar_tsv_linhas(domain=domain))

    def carregar_tsv(self, caminho, aceitar_qualquer_dominio=True):
        """
        Carrega um arquivo `*_policy.tsv` do Crome. Tudo ou nada: se houver linha corrompida,
        não altera o estado atual e devolve False.
        """
        caminho = Path(caminho)
        if not caminho.exists():
            return False
        try:
            linhas = caminho.read_text(encoding="utf-8").splitlines()
        except OSError:
            return False
        if not linhas or not linhas[0].startswith(f"{CABECALHO_TSV}\t"):
            return False
        dom = linhas[0].split("\t", 1)[1]
        if not aceitar_qualquer_dominio and dom != self.domain:
            return False

        novo_q = {}
        novo_counts = {}
        novo_updates = 0
        try:
            for linha in linhas[1:]:
                if not linha.strip():
                    continue
                partes = linha.split("\t")
                if partes[0] == "U" and len(partes) == 2:
                    novo_updates = int(partes[1])
                    if novo_updates < 0:
                        return False
                elif partes[0] == "Q" and len(partes) == 5:
                    _, est, acao, val_s, cnt_s = partes
                    if not texto_limpo(est) or not texto_limpo(acao):
                        return False
                    val = float(val_s)
                    cnt = int(cnt_s)
                    if not math.isfinite(val) or abs(val) > LIMITE_Q or cnt < 0:
                        return False
                    novo_q.setdefault(est, {})[acao] = val
                    novo_counts.setdefault(est, {})[acao] = cnt
                else:
                    return False
        except (ValueError, IndexError):
            return False

        self.domain = dom
        self.q = novo_q
        self.counts = novo_counts
        self.updates = novo_updates
        return True

    # ---------------- ponte de arquivos com o Lua (`tibinha_bridge/`) ----------------

    def sincronizar_ponte(self, pasta_crome, ator=None, agora=None):
        """
        Sincroniza o Cérebro e o Torcedor com a pasta do Laboratório Crome:
            1. Processa resultados de metas terminadas em `tibinha_bridge/<slug>_outcomes.jsonl`.
            2. Responde pedidos de decisão em `tibinha_bridge/<slug>_state.json` gravando
               `<slug>_decision.json` e atualizando `<slug>_q.tsv`.
            3. Despacha recompensas humanas pendentes (carinho/dispensa) em `<slug>_feedback.tsv`.
            4. Lê eventos novos da corrida ativa (`events.jsonl` e `leaderboard.json`).
        """
        if not pasta_crome:
            return {"ativo": False}
        raiz = Path(pasta_crome)
        if not raiz.exists():
            return {"ativo": False}

        if ator:
            self.ator_foco = ator
        slug = slug_ator(self.ator_foco)
        alt_nome = nome_equivalente_crome(self.ator_foco)
        alt_slug = slug_ator(alt_nome) if alt_nome else None
        ponte = raiz / "data" / "crome_race" / "tibinha_bridge"
        ponte.mkdir(parents=True, exist_ok=True)

        # Se o arquivo de estado/resultado existir apenas com o nome equivalente (ex.: Crome Novo 001 vs Crome 001), usa-o
        outcomes_file = ponte / f"{slug}_outcomes.jsonl"
        if not outcomes_file.exists() and alt_slug and (ponte / f"{alt_slug}_outcomes.jsonl").exists():
            outcomes_file = ponte / f"{alt_slug}_outcomes.jsonl"
        resultados_lidos = self._ler_outcomes_ponte(outcomes_file)

        # 2. Pedido de escolha de meta vindo do Lua
        state_file = ponte / f"{slug}_state.json"
        if not state_file.exists() and alt_slug and (ponte / f"{alt_slug}_state.json").exists():
            state_file = ponte / f"{alt_slug}_state.json"
        decisao = self._responder_estado_ponte(state_file, ponte, slug, agora=agora, alt_slug=alt_slug)

        # 3. Recompensas humanas (carinho / dispensa / clique) para o Lua aplicar na meta em curso
        if self.recompensa_humana_pendente:
            alvos_fb = [ponte / f"{slug}_feedback.tsv"]
            if alt_slug and alt_slug != slug:
                alvos_fb.append(ponte / f"{alt_slug}_feedback.tsv")
            for fb_file in alvos_fb:
                linhas_fb = []
                if fb_file.exists():
                    try:
                        linhas_fb = [l for l in fb_file.read_text(encoding="utf-8").splitlines() if l.strip()]
                    except OSError:
                        linhas_fb = []
                for tipo, valor, acao, ts in self.recompensa_humana_pendente:
                    linhas_fb.append(f"{ts}\t{tipo}\t{valor}\t{acao}")
                write_lines(fb_file, linhas_fb[-50:])
            self.recompensa_humana_pendente.clear()

        # 4. Sempre mantém a tabela Q em TSV disponível para o Lua usar sem esperar
        if resultados_lidos > 0 or decisao is not None or not (ponte / f"{slug}_q.tsv").exists():
            self.salvar_tsv(ponte / f"{slug}_q.tsv")
            if alt_slug and alt_slug != slug:
                self.salvar_tsv(ponte / f"{alt_slug}_q.tsv")

        # 5. Leitura Torcedor: leaderboard.json e events.jsonl mais recente
        resumo_eventos = self.atualizar_torcedor(raiz)
        return {
            "ativo": True,
            "ator": self.ator_foco,
            "resultados_lidos": resultados_lidos,
            "decisao": decisao,
            "eventos": resumo_eventos,
        }

    def _ler_outcomes_ponte(self, arquivo):
        if not arquivo.exists():
            return 0
        try:
            tamanho = arquivo.stat().st_size
        except OSError:
            return 0
        if self._outcomes_path != str(arquivo) or tamanho < self._outcomes_offset:
            self._outcomes_path = str(arquivo)
            self._outcomes_offset = 0
        if tamanho == self._outcomes_offset:
            return 0

        lidos = 0
        try:
            with open(arquivo, "r", encoding="utf-8", errors="replace") as f:
                f.seek(self._outcomes_offset)
                for linha in f:
                    if not linha.endswith("\n"):
                        break
                    self._outcomes_offset += len(linha.encode("utf-8"))
                    try:
                        item = json.loads(linha)
                    except ValueError:
                        continue
                    est = item.get("state")
                    acao = item.get("action")
                    rew = item.get("reward", 0.0)
                    prox = item.get("nextState")
                    perm = item.get("allowed") or []
                    dur = item.get("duration", 5.0)
                    st = item.get("status", "UNCERTAIN")
                    term = bool(item.get("terminal", False))
                    if item.get("domain") and texto_limpo(item["domain"]):
                        self.domain = item["domain"]
                    if texto_limpo(est) and texto_limpo(acao):
                        try:
                            self.aprender_meta(est, acao, rew, prox, perm, dur, st, term)
                            lidos += 1
                        except ValueError:
                            pass
        except OSError:
            pass
        return lidos

    def _responder_estado_ponte(self, state_file, ponte, slug, agora=None, alt_slug=None):
        dados = read_json(state_file, default=None)
        if not isinstance(dados, dict):
            return None
        estado = dados.get("state")
        permitidas = dados.get("allowed")
        if not texto_limpo(estado) or not isinstance(permitidas, list) or not permitidas:
            return None
        if dados.get("domain") and texto_limpo(dados["domain"]):
            self.domain = dados["domain"]

        # Atualiza vitais do ator vindos direto do estado do Lua
        for campo in ("level", "xp", "hp", "maxHp", "money", "position", "goal"):
            if campo in dados and dados[campo] is not None:
                self.status_ator[campo] = dados[campo]

        req_id = (dados.get("ms"), estado, tuple(m.get("id") for m in permitidas if isinstance(m, dict)))
        if req_id == self._last_state_req_id and (ponte / f"{slug}_decision.json").exists():
            return None
        self._last_state_req_id = req_id

        try:
            escolhida, exploratoria, valor_q = self.escolher_meta(estado, permitidas, explorar=True, agora=agora)
        except ValueError:
            return None

        resposta = {
            "actor": self.ator_foco,
            "state": estado,
            "action": escolhida["id"],
            "kind": escolhida.get("kind", escolhida["id"].split(":")[0]),
            "exploratory": exploratoria,
            "q": round(valor_q, 6),
            "reqMs": dados.get("ms", 0),
            "at": int(time.time()),
            "updates": self.updates,
        }
        write_json(ponte / f"{slug}_decision.json", resposta)
        if alt_slug and alt_slug != slug:
            write_json(ponte / f"{alt_slug}_decision.json", resposta)
        return resposta

    # ---------------- Torcedor: leitura de runs/ e leaderboard.json ----------------

    def atualizar_torcedor(self, pasta_crome):
        """Lê o estado do Crome em `leaderboard.json` (ou `players_latest.csv`) e os novos eventos em `events.jsonl`."""
        raiz = Path(pasta_crome)
        self.subiu_nivel = False
        self.ganhou_xp_recente = False
        self.morreu_recente = False
        self.ganhou_loot_recente = False

        # 1. Leaderboard ao vivo
        board = read_json(raiz / "data" / "crome_race" / "leaderboard.json", default=None)
        if isinstance(board, dict) and isinstance(board.get("players"), list):
            self._atualizar_ator_da_lista(board["players"])

        # 2. Descobre o arquivo events.jsonl ativo
        ev_file = self._achar_events_jsonl(raiz)
        eventos_lidos = []
        if ev_file and ev_file.exists():
            eventos_lidos = self._ler_novos_eventos(ev_file)

        # 3. Se não achou no leaderboard, tenta o CSV mais recente
        if not board:
            csv_file = self._achar_csv_recente(raiz)
            if csv_file:
                self._atualizar_ator_do_csv(csv_file)

        return eventos_lidos

    def _atualizar_ator_da_lista(self, players):
        escolhido = None
        alt_nome = nome_equivalente_crome(self.ator_foco)
        for p in players:
            if isinstance(p, dict) and p.get("name") == self.ator_foco:
                escolhido = p
                break
        if escolhido is None and alt_nome:
            for p in players:
                if isinstance(p, dict) and p.get("name") == alt_nome:
                    escolhido = p
                    self.ator_foco = alt_nome
                    break
        if escolhido is None and players and isinstance(players[0], dict):
            escolhido = players[0]
            self.ator_foco = escolhido.get("name", self.ator_foco)
        if escolhido:
            nivel_antigo = self.status_ator.get("level", 1)
            xp_antigo = self.status_ator.get("xp", 0)
            self.status_ator.update({
                "name": escolhido.get("name", self.ator_foco),
                "level": int(escolhido.get("level", 1) or 1),
                "xp": int(escolhido.get("xp", 0) or 0),
                "hp": int(escolhido.get("hp", 150) or 150),
                "maxHp": int(escolhido.get("maxHp", 150) or 150),
                "money": int(escolhido.get("money", 0) or 0),
                "deaths": int(escolhido.get("deaths", 0) or 0),
                "goal": str(escolhido.get("goal", "NONE") or "NONE"),
                "position": escolhido.get("position") or self.status_ator.get("position"),
                "xpPerMinute": float(escolhido.get("xpPerMinute", 0.0) or 0.0),
            })
            if self.status_ator["level"] > nivel_antigo and xp_antigo > 0:
                self.subiu_nivel = True
            self.ultimo_nivel = self.status_ator["level"]

    def _atualizar_ator_do_csv(self, csv_path):
        try:
            with open(csv_path, "r", encoding="utf-8-sig", errors="replace") as f:
                leitor = list(csv.DictReader(f))
        except OSError:
            return
        if not leitor:
            return
        alvo = next((r for r in leitor if r.get("name") == self.ator_foco), leitor[0])
        self.ator_foco = alvo.get("name", self.ator_foco)
        try:
            self.status_ator.update({
                "name": self.ator_foco,
                "level": int(alvo.get("level") or 1),
                "xp": int(alvo.get("xp") or 0),
                "hp": int(alvo.get("hp") or 150),
                "maxHp": int(alvo.get("maxHp") or 150),
                "money": int(alvo.get("money") or 0),
                "deaths": int(alvo.get("deaths") or 0),
                "goal": alvo.get("goal") or "NONE",
                "position": {
                    "x": int(alvo.get("x") or 32097),
                    "y": int(alvo.get("y") or 32218),
                    "z": int(alvo.get("z") or 7),
                },
                "xpPerMinute": float(alvo.get("xpPerMinuteThisRun") or 0.0),
            })
        except ValueError:
            pass

    @staticmethod
    def _achar_events_jsonl(raiz):
        direto = raiz / "data" / "crome_race" / "events.jsonl"
        runs_dir = raiz / "runs"
        candidatos = []
        if direto.exists():
            candidatos.append(direto)
        if runs_dir.exists():
            for p in runs_dir.glob("*/events.jsonl"):
                candidatos.append(p)
        if not candidatos:
            return None
        return max(candidatos, key=lambda p: p.stat().st_mtime)

    @staticmethod
    def _achar_csv_recente(raiz):
        for nome in ("DADOS_100.csv", "DADOS_50.csv"):
            p = raiz / nome
            if p.exists():
                return p
        runs_dir = raiz / "runs"
        if runs_dir.exists():
            csvs = list(runs_dir.glob("*/players_latest.csv"))
            if csvs:
                return max(csvs, key=lambda p: p.stat().st_mtime)
        return None

    def _ler_novos_eventos(self, ev_file):
        try:
            tamanho = ev_file.stat().st_size
        except OSError:
            return []
        if self._events_path != str(ev_file) or tamanho < self._events_offset:
            self._events_path = str(ev_file)
            # Na primeira abertura de um log grande já existente, lê só os últimos 32 KB
            self._events_offset = max(0, tamanho - 32768)

        if tamanho == self._events_offset:
            return []

        lidos = []
        try:
            with open(ev_file, "r", encoding="utf-8", errors="replace") as f:
                f.seek(self._events_offset)
                if self._events_offset > 0:
                    f.readline()  # descarta possível linha cortada no meio
                for linha in f:
                    if not linha.endswith("\n"):
                        break
                    try:
                        ev = json.loads(linha)
                    except ValueError:
                        continue
                    ator = ev.get("actor")
                    if ator not in (self.ator_foco, "RACE"):
                        continue
                    lidos.append(ev)
                    self._processar_evento_torcedor(ev)
                self._events_offset = f.tell()
        except OSError:
            pass
        return lidos

    def _processar_evento_torcedor(self, ev):
        tipo = ev.get("event", "")
        dados = ev.get("data") if isinstance(ev.get("data"), dict) else {}
        if tipo == "XP_CHANGED":
            delta = float(dados.get("delta", 0) or 0)
            nivel = int(dados.get("level", self.status_ator["level"]) or self.status_ator["level"])
            if delta > 0:
                self.ganhou_xp_recente = True
                self.mortes_seguidas = 0
            if nivel > self.ultimo_nivel:
                self.subiu_nivel = True
            self.ultimo_nivel = max(self.ultimo_nivel, nivel)
            self.status_ator["level"] = nivel
            if "xp" in dados:
                self.status_ator["xp"] = int(dados["xp"])
        elif tipo in ("CHECKPOINT_LEVEL3", "FINISH_LEVEL4", "FINISH_LEVEL8") or tipo.startswith("FINISH_LEVEL"):
            self.subiu_nivel = True
            self.mortes_seguidas = 0
        elif tipo == "DEATH_CONFIRMED":
            self.morreu_recente = True
            self.mortes_seguidas += 1
            self.status_ator["deaths"] = self.status_ator.get("deaths", 0) + 1
        elif tipo in ("LOOT_CONFIRMED", "QUEST_REWARD_CONFIRMED", "TRADE_CONFIRMED", "HARVEST_PICKUP_CONFIRMED"):
            self.ganhou_loot_recente = True
        elif tipo in ("META_CHOSEN", "TIBINHA_META_CHOSEN"):
            if dados.get("id"):
                self.status_ator["goal"] = str(dados["id"])

    def humor(self):
        """
        Traduz o que aconteceu com o Crome em uma palavra para o Tibinha:
            'recorde'    subiu de nível ou atingiu marco da corrida (solta fogos!)
            'frustrado'  acabou de morrer ou acumulou mortes seguidas
            'empolgado'  ganhou XP ou loot recentemente
            'neutro'     sem novidades
        """
        if self.subiu_nivel:
            return "recorde"
        if self.morreu_recente or self.mortes_seguidas >= 2:
            return "frustrado"
        if self.ganhou_xp_recente or self.ganhou_loot_recente:
            return "empolgado"
        return "neutro"

    # ---------------- persistência JSON do pet ----------------

    def para_dict(self):
        return {
            "versao": VERSAO_CROME,
            "domain": self.domain,
            "ator_foco": self.ator_foco,
            "updates": self.updates,
            "metas_concluidas": self.metas_concluidas,
            "metas_incertas": self.metas_incertas,
            "recompensas_humanas": self.recompensas_humanas,
            "mortes_seguidas": self.mortes_seguidas,
            "q": {est: {a: round(v, 6) for a, v in acoes.items()} for est, acoes in self.q.items()},
            "counts": {est: dict(cnts) for est, cnts in self.counts.items()},
        }

    def carregar_dict(self, dados):
        try:
            novo = self._validar(dados)
        except (TypeError, ValueError, KeyError, OverflowError):
            return False
        self.domain = novo["domain"]
        self.ator_foco = novo["ator_foco"]
        self.updates = novo["updates"]
        self.metas_concluidas = novo["metas_concluidas"]
        self.metas_incertas = novo["metas_incertas"]
        self.recompensas_humanas = novo["recompensas_humanas"]
        self.mortes_seguidas = novo["mortes_seguidas"]
        self.q = novo["q"]
        self.counts = novo["counts"]
        return True

    @staticmethod
    def _inteiro(valor, minimo=0):
        if isinstance(valor, bool) or not isinstance(valor, int) or valor < minimo:
            raise ValueError(f"inteiro inválido: {valor!r}")
        return valor

    @classmethod
    def _validar(cls, dados):
        if not isinstance(dados, dict) or dados.get("versao") != VERSAO_CROME:
            raise ValueError("versão inválida")
        domain = dados.get("domain", "tibinha")
        ator_foco = dados.get("ator_foco", "Crome 001")
        if not texto_limpo(domain) or not texto_limpo(ator_foco):
            raise ValueError("domain ou ator_foco inválido")
        bruto_q = dados.get("q")
        bruto_c = dados.get("counts", {})
        if not isinstance(bruto_q, dict) or not isinstance(bruto_c, dict) or len(bruto_q) > MAX_ESTADOS:
            raise ValueError("tabela q inválida")
        q = {}
        counts = {}
        for est, acoes in bruto_q.items():
            if not texto_limpo(est) or not isinstance(acoes, dict) or len(acoes) > MAX_ACOES_POR_ESTADO:
                raise ValueError("estado inválido na tabela q")
            q[est] = {}
            counts[est] = {}
            c_est = bruto_c.get(est, {})
            if not isinstance(c_est, dict):
                raise ValueError("counts inválido")
            for acao, val in acoes.items():
                if (not texto_limpo(acao) or isinstance(val, bool) or not isinstance(val, (int, float))
                        or not math.isfinite(val) or abs(val) > LIMITE_Q):
                    raise ValueError("valor Q inválido")
                cnt = c_est.get(acao, 1)
                cnt = cls._inteiro(cnt, 0)
                q[est][acao] = float(val)
                counts[est][acao] = cnt
        return {
            "domain": domain,
            "ator_foco": ator_foco,
            "updates": cls._inteiro(dados.get("updates", 0)),
            "metas_concluidas": cls._inteiro(dados.get("metas_concluidas", 0)),
            "metas_incertas": cls._inteiro(dados.get("metas_incertas", 0)),
            "recompensas_humanas": cls._inteiro(dados.get("recompensas_humanas", 0)),
            "mortes_seguidas": cls._inteiro(dados.get("mortes_seguidas", 0)),
            "q": q,
            "counts": counts,
        }

    def salvar(self, caminho):
        write_json(caminho, self.para_dict())

    def carregar(self, caminho):
        dados = read_json(caminho, default=None)
        return dados is not None and self.carregar_dict(dados)
