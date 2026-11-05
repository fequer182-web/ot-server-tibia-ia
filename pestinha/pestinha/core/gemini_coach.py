"""
GEMINI COACH - estrategista assíncrono (Sistema 2) para o Cérebro do Tibinha no Laboratório Crome.

Usa a API oficial do Gemini (`gemini-2.5-flash`) via biblioteca padrão (`urllib.request`) em uma
thread separada para nunca travar o loop de 16 ms / 100 ms do pet:
    1. Traduz ordens suas em português ("fique nos ratos e fuja de spider", "compre uma mace")
       em pesos de regras sobre as metas candidatas e atualizações diretas na tabela Q.
    2. Analisa mortes (`DEATH_CONFIRMED`), subidas de nível e estados inéditos do Crome para
       ajustar a prioridade das metas e gerar comentários vivos do Tibinha.
    3. Funciona mesmo sem chave da API ou sem internet graças ao interpretador tático local
       em português (`interpretar_ordem_local`), ativando o modelo `gemini-2.5-flash` assim
       que você informar uma `GEMINI_API_KEY` (no painel ou variável de ambiente).

Puro: sem Qt e sem API de sistema operacional (respeita `tests/test_arquitetura.py`).
"""

import json
import os
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

MODELO_PADRAO = "gemini-2.5-flash"
URL_GEMINI = "https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent?key={chave}"
COOLDOWN_AUTO_ANALISE_S = 35.0
MAX_REGRAS = 20
LIMITE_PESO_REGRA = 10.0

# Mapa de palavras-chave em português/inglês para o interpretador tático local (fallback instantâneo)
MAPA_ALVOS_LOCAIS = {
    "rato": "rat",
    "ratos": "rat",
    "rat": "rat",
    "cave rat": "cave_rat",
    "bueiro": "rat",
    "esgoto": "rat",
    "aranha": "spider",
    "aranhas": "spider",
    "spider": "spider",
    "troll": "troll",
    "trolls": "troll",
    "lobo": "wolf",
    "lobos": "wolf",
    "wolf": "wolf",
    "cobra": "snake",
    "cobras": "snake",
    "snake": "snake",
    "esqueleto": "skeleton",
    "esqueletos": "skeleton",
    "skeleton": "skeleton",
    "besouro": "bug",
    "bug": "bug",
    "loja": "BUY:",
    "comprar": "BUY:",
    "compra": "BUY:",
    "equipamento": "BUY:",
    "escudo": "shield",
    "espada": "sword",
    "mace": "mace",
    "clava": "mace",
    "vender": "SELL:",
    "venda": "SELL:",
    "explorar": "EXPLORE:",
    "exploracao": "EXPLORE:",
    "exploração": "EXPLORE:",
    "waypoint": "WAYPOINT:",
    "templo": "TEMPLE",
    "curar": "TEMPLE",
    "quest": "QUEST:",
    "bau": "QUEST:",
    "baú": "QUEST:",
}

PALAVRAS_NEGATIVAS = (
    "fugir", "fuja", "foge", "evitar", "evite", "nao ", "não ", "nunca",
    "parar", "pare", "sair", "saia", "longe", "perigoso", "cuidado", "proibido",
)


def _limpar_regras(bruto):
    """Filtra e limita o dicionário `{termo: bonus}` entre -10.0 e +10.0."""
    if not isinstance(bruto, dict):
        return {}
    limpo = {}
    for k, v in list(bruto.items())[:MAX_REGRAS]:
        if not isinstance(k, str) or not k.strip():
            continue
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            continue
        val = max(-LIMITE_PESO_REGRA, min(LIMITE_PESO_REGRA, float(v)))
        if val == val and abs(val) >= 0.05:
            limpo[k.strip().lower()[:40]] = round(val, 2)
    return limpo


def interpretar_ordem_local(ordem_texto, status_ator=None, candidatas=None):
    """
    Interpretador tático local em português: funciona em 0 ms mesmo sem chave de API.
    Se `ordem_texto` estiver vazio, gera uma recomendação tática baseada no HP, nível e ouro do Crome.
    """
    status_ator = status_ator if isinstance(status_ator, dict) else {}
    candidatas = candidatas if isinstance(candidatas, list) else []
    texto = (ordem_texto or "").strip()
    lower = texto.lower()

    regras = {}
    abortar = False

    if not texto:
        # Análise tática automática baseada nos sinais vitais do Crome
        hp = int(status_ator.get("hp", 150) or 150)
        max_hp = max(1, int(status_ator.get("maxHp", 150) or 150))
        nivel = int(status_ator.get("level", 1) or 1)
        ouro = int(status_ator.get("money", 0) or 0)
        mortes = int(status_ator.get("deaths", 0) or 0)

        if hp / max_hp < 0.45:
            regras["rat"] = 2.0
            regras["spider"] = -4.0
            regras["troll"] = -4.0
            regras["skeleton"] = -5.0
            dica = f"HP baixo ({hp}/{max_hp}): evitando monstros fortes e priorizando ratos seguros."
            fala = "Tô com pouca vida! Vou ficar só nos ratos perto do templo."
        elif ouro >= 40 and any("buy" in str(c.get("id", "")).lower() for c in candidatas):
            regras["buy:"] = 3.5
            dica = f"Com {ouro} gold na mochila: priorizando compra de equipamento na loja."
            fala = f"Juntei {ouro} de ouro! Hora de comprar equipamento melhor!"
        elif nivel <= 2 or mortes >= 2:
            regras["rat"] = 2.5
            regras["spider"] = -2.5
            regras["skeleton"] = -4.0
            dica = f"Nível {nivel} ({mortes} mortes): focando em Rats/Cave Rats para subir com segurança."
            fala = "Foco total nos ratos do bueiro para ganhar nível sem morrer!"
        else:
            regras["hunt:"] = 1.5
            regras["buy:"] = 2.0
            dica = f"Nível {nivel} estável ({hp}/{max_hp} HP): liberado para caçar e progredir."
            fala = f"Nível {nivel} firme e forte! Bora caçar no Crome!"
    else:
        # Divide em cláusulas por "e", "mas", ",", ";" para entender ordens como "fique nos ratos e fuja de spider"
        partes = [p.strip() for p in lower.replace(";", ",").replace(" mas ", ",").replace(" e ", ",").split(",") if p.strip()]
        for parte in partes:
            negativo = any(neg in f" {parte} " or parte.startswith(neg.strip()) for neg in PALAVRAS_NEGATIVAS)
            peso = -3.5 if negativo else 3.0
            if negativo:
                abortar = True
            for chave_pt, token_meta in MAPA_ALVOS_LOCAIS.items():
                if chave_pt in parte:
                    regras[token_meta.lower()] = peso

        if any(p in lower for p in ("trocar", "troque", "abortar", "aborte", "mudar", "mude", "errado", "pare")):
            abortar = True

        if not regras:
            # Se digitou o nome direto de uma meta ou monstro
            palavras = [w for w in lower.split() if len(w) >= 3 and w not in ("para", "com", "nos", "nas", "dos", "das", "que", "uma")]
            if palavras:
                regras[palavras[-1]] = -3.0 if abortar else 2.5

        resumo_regras = ", ".join(f"{k}({v:+.1f})" for k, v in regras.items()) or "ajuste aplicado"
        dica = f"Ordem aplicada: {texto[:48]} -> {resumo_regras}"
        fala = f"Beleza! Ajustei minha estratégia no Crome: {texto[:45]}!"

    # Escolhe a melhor candidata segundo as regras novas
    meta_pref = ""
    melhor_val = -1e9
    for c in candidatas:
        cid = str(c.get("id", "")) if isinstance(c, dict) else str(c)
        cid_l = cid.lower()
        soma = sum(v for k, v in regras.items() if k in cid_l)
        if soma > melhor_val and soma > 0:
            melhor_val = soma
            meta_pref = cid

    return {
        "origem": "local",
        "ordem": texto or "auto",
        "regras": _limpar_regras(regras),
        "meta_preferida": meta_pref,
        "abortar_atual": abortar,
        "fala_tibinha": fala[:90],
        "dica": dica[:95],
        "em": time.time(),
    }


class GeminiCoach:
    """
    Cliente assíncrono do Gemini (`gemini-2.5-flash`) com fallback local imediato.
    """

    def __init__(self, api_key=None, modelo=MODELO_PADRAO):
        self.modelo = modelo
        self.api_key = (api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()
        self.ocupado = False
        self.chamadas_ok = 0
        self.ultimo_erro = ""
        self.ultimo_conselho = None
        self._ultima_auto_analise = -1e9
        self._lock = threading.Lock()
        self._fila_resultados = []

    def tem_chave(self):
        """Diz se há uma chave da API do Gemini configurada."""
        return bool(self.api_key and len(self.api_key) >= 15)

    def carregar_chave(self, caminho):
        """Carrega a chave salva em `memory/gemini_key.txt` (se existir)."""
        try:
            p = Path(caminho)
            if p.exists():
                lida = p.read_text(encoding="utf-8").strip()
                if lida:
                    self.api_key = lida
                    return True
        except OSError:
            pass
        return self.tem_chave()

    def salvar_chave(self, chave, caminho=None):
        """Define a chave em memória e grava em `memory/gemini_key.txt`."""
        self.api_key = (chave or "").strip()
        self.ultimo_erro = ""
        if caminho is not None:
            try:
                p = Path(caminho)
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(self.api_key + "\n", encoding="utf-8")
            except OSError:
                pass
        return self.tem_chave()

    def _montar_prompt(self, ordem_texto, status_ator, candidatas, eventos_recentes=None):
        st = status_ator if isinstance(status_ator, dict) else {}
        cands = [
            {
                "id": c.get("id"),
                "q": round(float(c.get("q", 0.0) or 0.0), 2),
                "prior": round(float(c.get("score", 0.0) or 0.0), 2),
            }
            for c in (candidatas or [])[:8]
            if isinstance(c, dict) and c.get("id")
        ]
        evs = (eventos_recentes or [])[-8:]
        contexto = {
            "personagem": {
                "nome": st.get("name", "Crome Novo 001"),
                "nivel": st.get("level", 1),
                "xp": st.get("xp", 0),
                "hp": st.get("hp", 150),
                "maxHp": st.get("maxHp", 150),
                "gold": st.get("money", 0),
                "mortes": st.get("deaths", 0),
                "meta_ativa": st.get("goal", "NONE"),
                "posicao": st.get("position", {}),
            },
            "metas_candidatas": cands,
            "eventos_recentes": evs,
            "ordem_do_usuario": ordem_texto or "Analise a situação atual e escolha a estratégia mais segura e eficiente de XP/ouro.",
        }
        instrucao = (
            "Você é o Cérebro Estratégico do Tibinha, um pet virtual que controla um personagem "
            "em Rookgaard no servidor privado Crome_Laboratorio_100 usando Q-learning semi-Markov.\n"
            "Analise o JSON do estado atual, as metas candidatas e a ordem do usuário.\n"
            "Responda APENAS um objeto JSON válido com exatamente estas chaves:\n"
            '- "regras": objeto mapeando trechos de IDs de metas (em minúsculas, ex.: "rat", "spider", "buy:", "troll", "explore:") '
            "para bônus ou penalidades numéricas entre -8.0 e +8.0.\n"
            '- "meta_preferida": string com o "id" exato da melhor meta entre metas_candidatas (ou "" se nenhuma).\n'
            '- "abortar_atual": booleano (true se a meta_ativa for perigosa agora ou contrariar a ordem do usuário).\n'
            '- "fala_tibinha": frase curta e divertida em 1ª pessoa do Tibinha em português (máx 85 caracteres).\n'
            '- "dica": explicação tática curta para o painel (máx 90 caracteres).\n\n'
            f"DADOS ATUAIS:\n{json.dumps(contexto, ensure_ascii=False)}"
        )
        return instrucao

    def consultar_sync(self, ordem_texto="", status_ator=None, candidatas=None, eventos_recentes=None, timeout=8.0):
        """
        Consulta a API do Gemini (`gemini-2.5-flash`) de forma síncrona; se não houver chave
        ou se a rede falhar, devolve imediatamente o resultado de `interpretar_ordem_local`.
        """
        if not self.tem_chave():
            res = interpretar_ordem_local(ordem_texto, status_ator, candidatas)
            self.ultimo_conselho = res
            return res

        prompt = self._montar_prompt(ordem_texto, status_ator, candidatas, eventos_recentes)
        url = URL_GEMINI.format(modelo=self.modelo, chave=self.api_key)
        corpo = json.dumps({
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.25,
                "maxOutputTokens": 350,
                "responseMimeType": "application/json",
            },
        }).encode("utf-8")

        req = urllib.request.Request(
            url,
            data=corpo,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                bruto = json.loads(resp.read().decode("utf-8", errors="replace"))
            partes = bruto.get("candidates", [{}])[0].get("content", {}).get("parts", [{}])
            texto_json = partes[0].get("text", "{}")
            dados = json.loads(texto_json)
            regras = _limpar_regras(dados.get("regras", {}))
            conselho = {
                "origem": "gemini",
                "ordem": ordem_texto or "auto",
                "regras": regras,
                "meta_preferida": str(dados.get("meta_preferida") or "").strip(),
                "abortar_atual": bool(dados.get("abortar_atual", False)),
                "fala_tibinha": str(dados.get("fala_tibinha") or "Estratégia Gemini atualizada!")[:90],
                "dica": str(dados.get("dica") or "Pesos Q ajustados pelo Gemini.")[:95],
                "em": time.time(),
            }
            self.chamadas_ok += 1
            self.ultimo_erro = ""
            self.ultimo_conselho = conselho
            return conselho
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError, KeyError, IndexError) as exc:
            self.ultimo_erro = str(exc)[:80]
            fallback = interpretar_ordem_local(ordem_texto, status_ator, candidatas)
            fallback["erro_api"] = self.ultimo_erro
            self.ultimo_conselho = fallback
            return fallback

    def solicitar_analise_async(self, ordem_texto="", status_ator=None, candidatas=None, eventos_recentes=None):
        """Dispara a consulta em background (sem travar a interface) e guarda o resultado na fila."""
        if not self.tem_chave():
            res = interpretar_ordem_local(ordem_texto, status_ator, candidatas)
            self.ultimo_conselho = res
            with self._lock:
                self._fila_resultados.append(res)
            return True

        if self.ocupado:
            return False
        self.ocupado = True
        st_copia = dict(status_ator) if isinstance(status_ator, dict) else {}
        cand_copia = [dict(c) if isinstance(c, dict) else {"id": str(c)} for c in (candidatas or [])]
        ev_copia = list(eventos_recentes or [])

        def _worker():
            try:
                res = self.consultar_sync(ordem_texto, st_copia, cand_copia, ev_copia)
                with self._lock:
                    self._fila_resultados.append(res)
            finally:
                self.ocupado = False

        t = threading.Thread(target=_worker, daemon=True)
        t.start()
        return True

    def pode_auto_analisar(self, agora_monotonic):
        """Respeita o intervalo mínimo entre análises automáticas para não gastar cota."""
        return (
            self.tem_chave()
            and not self.ocupado
            and (agora_monotonic - self._ultima_auto_analise) >= COOLDOWN_AUTO_ANALISE_S
        )

    def marcar_auto_analise(self, agora_monotonic):
        self._ultima_auto_analise = agora_monotonic

    def colher_resultado(self):
        """Retorna o próximo conselho pronto da fila assíncrona (ou `None` se não houver)."""
        with self._lock:
            if self._fila_resultados:
                return self._fila_resultados.pop(0)
        return None
