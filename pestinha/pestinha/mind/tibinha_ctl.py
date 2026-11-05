"""
TIBINHA CONTROLLER - liga o jogo da Caçada e o Laboratório Crome à mente, emoções, notebook e fogos do pet.

Três funções num controlador só:
    1. Caçada: avança a partida do minigame interno (`Cacada` + `Aprendiz`), mostra o progresso na
       plaquinha embaixo do pet e no terminal, e solta fogos de artifício quando quebra o recorde.
    2. Cérebro e Torcedor Crome / OTC: detecta quando o servidor Crome ou o cliente OTC está ativo,
       faz o Tibinha sentar no notebook enquanto trabalha no Crome, sincroniza a ponte `tibinha_bridge/`
       e reage a XP, mortes e níveis novos.
    3. Ensino direto pelo mouse (Você é o professor):
       - Passar o mouse nele (Carinho) = "Está certo! Continue assim!" (+1,5 Q na meta atual do Crome
         e +0,5 Q no passo atual da Caçada).
       - Clicar nele (Cutucada) = "Está errado! Troque de meta!" (-1,5 Q na meta atual do Crome,
         -0,5 Q no passo da Caçada e envia `POKE_WRONG` para o Crome abortar a meta na hora).
"""

import random
import time
from pathlib import Path

from ..body.pet import cursor_pos
from ..core.aprendiz import Aprendiz
from ..core.cacada import ACOES, Cacada
from ..core.crome_cerebro import (
    PUNICAO_DISPENSA_META,
    RECOMPENSA_CARINHO_META,
    CromeCerebro,
)
from ..core.gemini_coach import GeminiCoach
from ..core.emotion import PRIORITY
from ..log import log
from ..sense import senses

INTERVALO_PASSO_CACADA_S = 0.20     # velocidade da partida ao vivo
INTERVALO_PONTE_CROME_S = 0.25      # frequência de leitura/resposta da ponte com o servidor Lua
COOLDOWN_CARINHO_ENSINO_S = 1.5     # evita inundar a ponte durante um mesmo gesto contínuo de carinho
JANELA_SERVIDOR_VIVO_S = 25.0       # segundos desde a última atualização do servidor para contar como ativo
PUNICAO_CLIQUE_META = -1.5          # punição na meta do Crome quando você clica no Tibinha ("está errado!")


def _procurar_pasta_crome(raiz_app):
    """Procura automaticamente a pasta `Crome_Laboratorio_100` pelo processo ativo ou em pastas do usuário."""
    # 1. Se o servidor crome-internal-bot.exe estiver aberto, descobre a pasta exata pelo processo
    try:
        import psutil
        for proc in psutil.process_iter(["name", "exe", "cwd"]):
            nome = (proc.info.get("name") or "").lower()
            if "crome-internal-bot" in nome:
                for p_str in (proc.info.get("exe"), proc.info.get("cwd")):
                    if p_str:
                        cand = Path(p_str)
                        if cand.is_file():
                            cand = cand.parent
                        if (cand / "data" / "crome_race").exists():
                            return cand
    except Exception:
        pass

    # 2. Locais comuns (incluindo OneDrive e subpastas em Downloads/Documents/Desktop)
    home = Path.home()
    candidatos = [
        raiz_app.parent / "Crome_Laboratorio_100",
        raiz_app.parent.parent / "Crome_Laboratorio_100",
        home / "Downloads" / "Crome_Laboratorio_100",
        home / "Downloads" / "Crome_Laboratorio_100" / "Crome_Laboratorio_100",
        home / "Documents" / "Codex" / "Crome_Laboratorio_100",
        home / "Desktop" / "Crome_Laboratorio_100",
        home / "OneDrive" / "Documentos" / "Codex" / "Crome_Laboratorio_100",
        home / "OneDrive" / "Documents" / "Codex" / "Crome_Laboratorio_100",
        home / "OneDrive" / "Área de Trabalho" / "Crome_Laboratorio_100",
        home / "OneDrive" / "Desktop" / "Crome_Laboratorio_100",
    ]
    bases_busca = [
        home / "Downloads",
        home / "Documents",
        home / "Desktop",
        home / "OneDrive" / "Documentos",
        home / "OneDrive" / "Documents",
        home / "OneDrive" / "Área de Trabalho",
        home / "OneDrive" / "Desktop",
    ]
    for base in bases_busca:
        try:
            if base.exists():
                for sub in base.glob("*Crome*"):
                    candidatos.append(sub)
                    candidatos.append(sub / "Crome_Laboratorio_100")
        except OSError:
            continue

    for c in candidatos:
        try:
            if (c / "data" / "crome_race").exists():
                return c
        except OSError:
            continue
    return None


def _arquivos_recentes_crome(pasta_crome, janela_s=JANELA_SERVIDOR_VIVO_S):
    """Diz se o servidor Crome gravou estado, leaderboard ou eventos nos últimos `janela_s` segundos."""
    if not pasta_crome:
        return False
    raiz = Path(pasta_crome)
    agora_wall = time.time()
    alvos = [
        raiz / "data" / "crome_race" / "leaderboard.json",
        raiz / "data" / "crome_race" / "events.jsonl",
    ]
    ponte = raiz / "data" / "crome_race" / "tibinha_bridge"
    if ponte.exists():
        alvos.extend(ponte.glob("*_state.json"))
        alvos.extend(ponte.glob("*_outcomes.jsonl"))
    runs = raiz / "runs"
    if runs.exists():
        alvos.extend(runs.glob("*/events.jsonl"))
    for arq in alvos:
        try:
            if arq.exists() and (agora_wall - arq.stat().st_mtime) <= janela_s:
                return True
        except OSError:
            continue
    return False


class TibinhaController:
    """Controla o aprendizado da Caçada, a ponte Cérebro/Torcedor com o Crome e os sinais visuais do Tibinha."""

    def __init__(self, app, seed=2077, debug=lambda: False):
        """Carrega as tabelas Q da Caçada e do Crome e anuncia o estado inicial no terminal."""
        self.app = app
        self.debug = debug
        self.jogo = Cacada(random.Random(seed))
        self.aprendiz = Aprendiz(seed=seed)
        self.aprendiz.carregar(app.pet_paths.aprendiz)
        self.crome = CromeCerebro(seed=seed)
        self.crome.carregar(app.pet_paths.crome_cerebro)
        self.gemini = GeminiCoach()
        self.gemini.carregar_chave(app.paths.gemini_key)
        if app.perms.get("crome_ator"):
            self.crome.ator_foco = app.perms["crome_ator"]

        # Auto-detecta a pasta do laboratório se ainda não estiver configurada
        if not (app.perms.get("crome_pasta") or "").strip():
            achada = _procurar_pasta_crome(app.paths.root)
            if achada is not None:
                app.store.update({"crome_pasta": str(achada), "crome_ativo": True})

        self._importar_politica_inicial_se_vazio()

        self.pausado_jogo = False
        self.trabalhando_no_crome = False
        self._ultimo_passo_jogo = 0.0
        self._ultima_ponte = 0.0
        self._ultimo_carinho_ensino = -1e9
        self._ultimo_pedido_mesa = -1e9
        self._ultimo_postit_otc = -1e9
        self._ultima_busca_pasta = -1e9
        self.ultimo_humor_cacada = "neutro"
        self.ultimo_humor_crome = "neutro"
        self._aviso_temporario = ""
        self._cor_temporaria = "#ffd84d"
        self._aviso_ate = 0.0

        if self.ativo_para_pet():
            pasta = app.perms.get("crome_pasta") or "nenhuma (só Caçada interna)"
            log(f"[tibinha] Pronto! Caçada: {self.aprendiz.episodios} partidas, "
                f"recorde {self.aprendiz.recorde} pts, {len(self.aprendiz.q)} estados Q | "
                f"Crome: {self.crome.updates} decisões Q | Pasta: {pasta}")
            log("[tibinha] Como ensinar pelo mouse: "
                "PASSAR O MOUSE (carinho) = 'Está certo!' (+Q) | CLICAR NELE = 'Está errado, troque de meta!' (-Q)")

    def _importar_politica_inicial_se_vazio(self):
        """Se o cérebro Crome ainda estiver vazio e houver `*_policy.tsv` na pasta do Crome, importa o histórico."""
        if self.crome.q:
            return
        pasta = (self.app.perms.get("crome_pasta") or "").strip()
        if not pasta:
            return
        raiz = Path(pasta) / "data" / "crome_race"
        if not raiz.exists():
            return
        tsvs = sorted(raiz.glob("*/*_policy.tsv"), key=lambda p: p.stat().st_mtime, reverse=True)
        if tsvs and self.crome.carregar_tsv(tsvs[0]):
            log(f"[tibinha] Histórico inicial importado de {tsvs[0].name}: "
                f"{len(self.crome.q)} estados, {self.crome.updates} decisões Q.")

    def ativo_para_pet(self):
        """A Caçada automática e o Crome rodam quando o personagem é o Tibinha ou `crome_ativo` está marcado."""
        return self.app.perms.get("pet") == "tibinha" or bool(self.app.perms.get("crome_ativo"))

    def mostrar_aviso(self, texto, cor="#ffd84d", duracao=4.5, now=None):
        """Exibe uma mensagem temporária em destaque na plaquinha embaixo do Tibinha."""
        now = time.monotonic() if now is None else now
        self._aviso_temporario = texto
        self._cor_temporaria = cor
        self._aviso_ate = now + duracao

    def tick(self, now, caressing=False):
        """Chamado a cada ciclo de `think` (100 ms): avança ponte Crome, Caçada e sinais visuais."""
        if not self.ativo_para_pet():
            self.app.pet_state.legenda_tibinha = ""
            return

        if caressing and now - self._ultimo_carinho_ensino >= COOLDOWN_CARINHO_ENSINO_S:
            self._ultimo_carinho_ensino = now
            self.registrar_carinho(now)

        # 0. Colhe recomendações prontas do Gemini Coach (assíncrono)
        conselho_ia = self.gemini.colher_resultado()
        if conselho_ia is not None:
            self.crome.aplicar_conselho_ia(conselho_ia, agora=now)
            self._ultima_ponte = 0.0
            tag_origem = "GEMINI 2.5" if conselho_ia.get("origem") == "gemini" else "IA LOCAL"
            log(f"[tibinha-ia] 🧠 ({tag_origem}) {conselho_ia.get('dica', '')} | Regras: {conselho_ia.get('regras', {})}")
            self.mostrar_aviso(f"🧠 {tag_origem}: {conselho_ia.get('dica', '')[:22]}", "#ffd84d", 5.0, now)
            if conselho_ia.get("fala_tibinha"):
                log(f"[tibinha-ia] 💬 Tibinha: '{conselho_ia['fala_tibinha']}'")

        # 1. Verifica se está trabalhando no OTC / Crome e sincroniza a ponte
        pasta_crome = (self.app.perms.get("crome_pasta") or "").strip()
        if not pasta_crome and now - self._ultima_busca_pasta >= 5.0:
            self._ultima_busca_pasta = now
            achada = _procurar_pasta_crome(self.app.paths.root)
            if achada is not None:
                pasta_crome = str(achada)
                self.app.store.update({"crome_pasta": pasta_crome, "crome_ativo": True})
                self._importar_politica_inicial_se_vazio()
                log(f"[tibinha] Pasta do Laboratório Crome detectada automaticamente: {pasta_crome}")
        if self.app.perms.get("crome_ativo") and pasta_crome and now - self._ultima_ponte >= INTERVALO_PONTE_CROME_S:
            self._ultima_ponte = now
            ator = (self.app.perms.get("crome_ator") or self.crome.ator_foco or "Crome Novo 001").strip()
            res = self.crome.sincronizar_ponte(pasta_crome, ator=ator, agora=now)
            if self.crome.ator_foco and self.crome.ator_foco != ator:
                self.app.perms["crome_ator"] = self.crome.ator_foco
            if res.get("ativo"):
                if res.get("decisao"):
                    d = res["decisao"]
                    log(f"[tibinha-crome] Meta escolhida para {d['actor']}: {d['action']} "
                        f"(Q={d['q']:+.2f}, {'explorando' if d['exploratory'] else 'aprendido'})")
                if res.get("resultados_lidos", 0) > 0:
                    log(f"[tibinha-crome] Aprendeu com {res['resultados_lidos']} resultado(s) do Crome! "
                        f"Total de atualizações Q: {self.crome.updates}")
                humor_c = self.crome.humor()
                if humor_c != self.ultimo_humor_crome or humor_c == "recorde":
                    self.ultimo_humor_crome = humor_c
                    self._reagir_humor(humor_c, now, origem="crome")
                if (self.crome.morreu_recente or self.crome.subiu_nivel) and self.gemini.pode_auto_analisar(now):
                    self.gemini.marcar_auto_analise(now)
                    self.gemini.solicitar_analise_async("", self.crome.status_ator, self.crome.ultimas_candidatas)

        otc_focado = senses.is_otc_app(senses.get_active_app())
        servidor_vivo = bool(self.app.perms.get("crome_ativo") and _arquivos_recentes_crome(pasta_crome))
        trabalhando_agora = otc_focado or servidor_vivo
        self._atualizar_modo_trabalho(trabalhando_agora, now)

        # 2. Passo da Caçada interna (continua treinando quando está fora do Crome ou em paralelo)
        if not self.pausado_jogo and now - self._ultimo_passo_jogo >= INTERVALO_PASSO_CACADA_S:
            self._ultimo_passo_jogo = now
            _acao, _r, fim, resumo = self.aprendiz.passo_unico(self.jogo, treinar=True)
            if fim and resumo is not None:
                ep = self.aprendiz.episodios
                humor_j = self.aprendiz.humor()
                if self.aprendiz.bateu_recorde:
                    log(f"[tibinha-cacada] ★ NOVO RECORDE na partida #{ep}: {resumo['pontos']} pontos! "
                        f"(média 50: {self.aprendiz.media_recente():.1f} | {len(self.aprendiz.q)} estados Q)")
                    self.mostrar_aviso(f"★ RECORDE: {resumo['pontos']} pts! (Q:{len(self.aprendiz.q)})", "#ffd84d", 5.0, now)
                    self._colar_postit_evento(f"RECORDE NA CAÇADA!\n{resumo['pontos']} PONTOS NA PARTIDA #{ep}!")
                elif ep % 10 == 0:
                    log(f"[tibinha-cacada] Partida #{ep} | pontos: {resumo['pontos']} | "
                        f"média(50): {self.aprendiz.media_recente():.1f} | recorde: {self.aprendiz.recorde} | "
                        f"estados Q: {len(self.aprendiz.q)} | explora ε={self.aprendiz.epsilon:.2f}")
                if humor_j != self.ultimo_humor_cacada or humor_j == "recorde":
                    self.ultimo_humor_cacada = humor_j
                    self._reagir_humor(humor_j, now, origem="cacada")

        # 3. Atualiza a plaquinha embaixo do Tibinha
        self._atualizar_legenda(now)

    def _atualizar_modo_trabalho(self, trabalhando_agora, now):
        """Quando entra no OTC/Crome, senta no notebook e avisa; quando sai, levanta e volta à Caçada."""
        if trabalhando_agora and not self.trabalhando_no_crome:
            self.trabalhando_no_crome = True
            st = self.crome.status_ator
            log(f"[tibinha] 🟢 TRABALHANDO NO OTC/CROME! Comandando {st.get('name', self.crome.ator_foco)} "
                f"(Nv.{st.get('level', 1)}, XP {st.get('xp', 0)}, {self.crome.updates} decisões Q)")
            self.mostrar_aviso(f"🟢 CONECTADO AO CROME ({st.get('name', 'OTC')})", "#5fe07a", 5.0, now)
            if now - self._ultimo_postit_otc >= 300.0:
                self._ultimo_postit_otc = now
                self._colar_postit_evento(f"TRABALHANDO NO OTC/CROME!\n{st.get('name', self.crome.ator_foco)} · Nv.{st.get('level', 1)}")
        elif not trabalhando_agora and self.trabalhando_no_crome:
            self.trabalhando_no_crome = False
            log("[tibinha] ⚪ OTC/Crome inativo -> Tibinha voltou para o modo Caçada solo.")
            self.mostrar_aviso("⚪ FORA DO OTC · MODO CAÇADA SOLO", "#7dffd0", 4.0, now)
            if self.app.mesa.sentado and self.app.activity not in ("PROGRAMMING", "DESIGNING"):
                self.app.mesa.decisao.at_desk = False
                self.app.mesa.ancora = None
                self.app.mesa.caderno.set_working(False)

        # Enquanto estiver trabalhando no OTC/Crome, mantém estímulo de foco/trabalho para ele sentar no notebook
        if self.trabalhando_no_crome:
            self.app.senses.kick("WORK", 0.8)
            if not self.app.mesa.sentado and now - self._ultimo_pedido_mesa > 15.0:
                self._ultimo_pedido_mesa = now
                self.app.mesa.pedir(now)

    def _atualizar_legenda(self, now):
        """Define o texto e a cor da faixa desenhada embaixo do Tibinha."""
        st_pet = self.app.pet_state
        if now < self._aviso_ate and self._aviso_temporario:
            st_pet.legenda_tibinha = self._aviso_temporario[:30]
            st_pet.cor_legenda_tibinha = self._cor_temporaria
            return

        if self.trabalhando_no_crome:
            st = self.crome.status_ator
            meta = str(st.get("goal", "NONE") or "NONE").split("@")[0]
            if len(meta) > 14:
                meta = meta[:14]
            st_pet.legenda_tibinha = f"🟢 OTC Nv.{st.get('level', 1)} · {meta}"
            st_pet.cor_legenda_tibinha = "#5fe07a"
        else:
            ep = self.aprendiz.episodios
            rec = self.aprendiz.recorde
            nq = len(self.aprendiz.q)
            st_pet.legenda_tibinha = f"CAÇADA #{ep} · Rec:{rec} · Q:{nq}"
            st_pet.cor_legenda_tibinha = "#7dffd0"

    def _colar_postit_evento(self, texto):
        """Cola um post-it no canto da tela se o pet estiver visível e bilhetes permitidos."""
        if not self.app.pet.isVisible() or self.app.fullscreen:
            return
        if self.app.perms.get("bilhetes", True):
            self.app.mischief.colar_recado(texto, self.app.bounds(), cursor_pos())

    def _reagir_humor(self, humor, now, origem="cacada"):
        """Traduz o resultado da partida ou do Crome em emoção, sentido e fogos de artifício."""
        if humor == "recorde":
            self.app.senses.kick("PLAY", 1.0)
            self.app.senses.kick("NOVELTY", 0.8)
            self.app.emotion.force("feliz", 1.5, now, PRIORITY["carinho"])
            self.app.festa.euforia = 1.2
            if self.app._pode_soltar_fogo():
                self.app.festa.fogos.launch(self.app.pet.body.x, self.app.pet.body.y - 30)
            if origem == "crome":
                nv = self.crome.status_ator.get("level", 1)
                log(f"[tibinha-crome] ★ NÍVEL NOVO NO CROME (Nv.{nv})! Soltando fogos!")
                self.mostrar_aviso(f"★ CROME SUBIU Nv.{nv}!", "#ffd84d", 5.0, now)
                self._colar_postit_evento(f"LEVEL UP NO CROME!\n{self.crome.ator_foco} CHEGOU AO NÍVEL {nv}!")
        elif humor == "empolgado":
            self.app.senses.kick("PLAY", 0.6)
            self.app.emotion.force("contente", 0.8, now, PRIORITY["carinho"])
        elif humor == "frustrado":
            self.app.senses.dismissed()
            self.app.emotion.force("bravo" if origem == "crome" else "triste", 1.0, now, PRIORITY["protesto"])
            if origem == "crome":
                log(f"[tibinha-crome] ☠️ Morte confirmada de {self.crome.ator_foco}! Tibinha ficou bravo.")
                self.mostrar_aviso("☠ MORTE NO CROME! (-30 Q)", "#ff6b6b", 4.5, now)

    def registrar_carinho(self, now=None):
        """Passar o mouse nele (Carinho) = 'Está certo! Continue assim!' (+Q na meta do Crome e passo da Caçada)."""
        now = time.monotonic() if now is None else now
        aprendeu_cacada = self.aprendiz.ensinar_humano(0.5)
        reg = self.crome.ensinar_humano(RECOMPENSA_CARINHO_META, tipo="carinho", agora=now)
        if reg:
            meta_curta = reg["meta"].split("@")[0][:14]
            log(f"[tibinha-ensino] ❤️ CERTO (Carinho)! Meta Crome '{reg['meta']}' premiada "
                f"(+{reg['valor']:.2f} -> Q subiu de {reg['q_antes']:+.2f} para {reg['q_depois']:+.2f})")
            self.mostrar_aviso(f"♥ CERTO! +1.5 -> {meta_curta}", "#ffd84d", 4.0, now)
        elif aprendeu_cacada and self.aprendiz.ultimo_passo:
            est, ac = self.aprendiz.ultimo_passo
            nome_ac = ACOES[ac]
            val_q = self.aprendiz.valores(est)[ac]
            log(f"[tibinha-ensino] ❤️ CERTO (Carinho)! Ação '{nome_ac}' na Caçada premiada (Q atual: {val_q:+.2f})")
            self.mostrar_aviso(f"♥ CERTO! +{nome_ac} (Q:{val_q:+.1f})", "#ffd84d", 3.5, now)
        return reg

    def registrar_clique_errado(self, now=None):
        """Clicar rápido nele (Cutucada) = 'Está errado! Mude de meta/ação!' (-Q e aborta a meta atual no Crome)."""
        now = time.monotonic() if now is None else now
        aprendeu_cacada = self.aprendiz.ensinar_humano(-0.6)
        reg = self.crome.ensinar_humano(PUNICAO_CLIQUE_META, tipo="poke_wrong", agora=now)
        # Força recalcular a decisão do estado atual no próximo ciclo da ponte
        self.crome._last_state_req_id = None
        if reg:
            meta_curta = reg["meta"].split("@")[0][:14]
            log(f"[tibinha-ensino] ✖ ERRADO (Clique)! Meta Crome '{reg['meta']}' punida e abortada "
                f"({reg['valor']:+.2f} -> Q caiu de {reg['q_antes']:+.2f} para {reg['q_depois']:+.2f})")
            self.mostrar_aviso(f"✖ ERRADO! -1.5 -> {meta_curta}", "#ff6b6b", 4.0, now)
            pasta_crome = (self.app.perms.get("crome_pasta") or "").strip()
            if self.app.perms.get("crome_ativo") and pasta_crome:
                self.crome.sincronizar_ponte(pasta_crome, ator=self.crome.ator_foco, agora=now)
        elif aprendeu_cacada and self.aprendiz.ultimo_passo:
            est, ac = self.aprendiz.ultimo_passo
            nome_ac = ACOES[ac]
            val_q = self.aprendiz.valores(est)[ac]
            log(f"[tibinha-ensino] ✖ ERRADO (Clique)! Ação '{nome_ac}' na Caçada punida (Q atual: {val_q:+.2f})")
            self.mostrar_aviso(f"✖ ERRADO! -{nome_ac} (Q:{val_q:+.1f})", "#ff6b6b", 3.5, now)
        return reg

    def registrar_dispensa(self, now=None):
        """Você dispensou uma travessura ou clicou em Reprovar no painel: pune a última meta."""
        now = time.monotonic() if now is None else now
        aprendeu_cacada = self.aprendiz.ensinar_humano(-0.4)
        reg = self.crome.ensinar_humano(PUNICAO_DISPENSA_META, tipo="dispensa", agora=now)
        self.crome._last_state_req_id = None
        if reg:
            meta_curta = reg["meta"].split("@")[0][:14]
            log(f"[tibinha-ensino] 💔 DISPENSA! Meta Crome '{reg['meta']}' repreendida "
                f"({reg['valor']:+.2f} -> Q caiu de {reg['q_antes']:+.2f} para {reg['q_depois']:+.2f})")
            self.mostrar_aviso(f"✖ -1.0 Q em {meta_curta}", "#ff6b6b", 4.0, now)
        elif aprendeu_cacada and self.aprendiz.ultimo_passo:
            est, ac = self.aprendiz.ultimo_passo
            nome_ac = ACOES[ac]
            val_q = self.aprendiz.valores(est)[ac]
            log(f"[tibinha-ensino] 💔 DISPENSA! Ação '{nome_ac}' na Caçada repreendida (Q atual: {val_q:+.2f})")
            self.mostrar_aviso(f"✖ Dispensa: -{nome_ac} (Q:{val_q:+.1f})", "#ff6b6b", 3.5, now)
        return reg

    def enviar_ordem_ia(self, ordem_texto="", now=None):
        """Envia uma ordem em português (ou pede análise automática) para o Gemini Coach."""
        now = time.monotonic() if now is None else now
        self.gemini.solicitar_analise_async(
            ordem_texto=ordem_texto,
            status_ator=self.crome.status_ator,
            candidatas=self.crome.ultimas_candidatas,
        )
        modo = "Gemini 2.5 Flash" if self.gemini.tem_chave() else "IA Tática Local"
        log(f"[tibinha-ia] Solicitando análise ({modo}): {ordem_texto or 'análise automática do estado atual'}")
        self.mostrar_aviso(f"🧠 Consultando {modo}...", "#7dffd0", 2.5, now)

    def configurar_chave_gemini(self, chave):
        """Salva ou remove a GEMINI_API_KEY em `memory/gemini_key.txt`."""
        ok = self.gemini.salvar_chave(chave, self.app.paths.gemini_key)
        if ok:
            log("[tibinha-ia] 🔑 Chave GEMINI_API_KEY salva! O estrategista Gemini 2.5 Flash está ativo.")
            self.mostrar_aviso("🔑 GEMINI 2.5 FLASH ATIVO!", "#5fe07a", 4.5)
            self.enviar_ordem_ia("")
        else:
            log("[tibinha-ia] Chave Gemini removida; usando interpretador tático local.")
            self.mostrar_aviso("IA em modo local (sem chave)", "#ffb347", 3.5)
        return ok

    def treinar_rapido(self, episodios=100):
        """Treina `episodios` partidas da Caçada instantaneamente (botão do painel)."""
        media = self.aprendiz.treinar(self.jogo, episodios)
        self.jogo.reiniciar()
        log(f"[tibinha-cacada] +{episodios} partidas treinadas! Total: {self.aprendiz.episodios} | "
            f"Média(50): {media:.1f} | Recorde: {self.aprendiz.recorde} | Estados Q: {len(self.aprendiz.q)}")
        self.mostrar_aviso(f"⚡ +{episodios} treinos! Média:{media:.1f} Rec:{self.aprendiz.recorde}", "#ffd84d", 4.5)
        return media

    def salvar(self):
        """Grava o aprendizado da Caçada e do Cérebro Crome na pasta do pet."""
        try:
            if self.aprendiz.episodios > 0 or self.aprendiz.q:
                self.aprendiz.salvar(self.app.pet_paths.aprendiz)
        except OSError as error:
            log(f"[tibinha] não salvou aprendiz: {error}")
        try:
            if self.crome.updates > 0 or self.crome.q:
                self.crome.salvar(self.app.pet_paths.crome_cerebro)
        except OSError as error:
            log(f"[tibinha] não salvou crome_cerebro: {error}")
