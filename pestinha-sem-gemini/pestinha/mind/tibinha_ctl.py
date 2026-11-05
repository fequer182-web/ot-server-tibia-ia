"""
TIBINHA CONTROLLER - liga o jogo da Caçada e o Laboratório Crome à mente, emoções e fogos do pet.

Três funções num controlador só:
    1. Caçada: avança a partida do minigame interno (`Cacada` + `Aprendiz`) e traduz o desempenho
       (`humor()`) em emoções e fogos de artifício quando quebra o recorde.
    2. Cérebro e Torcedor Crome: quando `crome_ativo` e `crome_pasta` estão ligados, sincroniza
       a ponte de arquivos `tibinha_bridge/` (escolhe metas para o Crome em Lua e lê `events.jsonl`),
       reagindo a XP, mortes e níveis novos.
    3. Ensino pelo carinho: carinho (+) e dispensa (-) viram recompensa imediata na última meta
       escolhida pelo Tibinha no Crome e no último passo da Caçada.
"""

import random
import time

from ..core.aprendiz import Aprendiz
from ..core.cacada import Cacada
from ..core.crome_cerebro import (
    PUNICAO_DISPENSA_META,
    RECOMPENSA_CARINHO_META,
    CromeCerebro,
)
from ..core.emotion import PRIORITY
from ..log import log

INTERVALO_PASSO_CACADA_S = 0.25     # velocidade da partida ao vivo
INTERVALO_PONTE_CROME_S = 0.25      # frequência de leitura/resposta da ponte com o servidor Lua
COOLDOWN_CARINHO_ENSINO_S = 1.5     # evita inundar a ponte durante um mesmo gesto contínuo de carinho


class TibinhaController:
    """Controla o aprendizado da Caçada e a ponte Cérebro/Torcedor com o Laboratório Crome."""

    def __init__(self, app, seed=2077, debug=lambda: False):
        """Carrega as tabelas Q da Caçada e do Crome da pasta de memória do pet."""
        self.app = app
        self.debug = debug
        self.jogo = Cacada(random.Random(seed))
        self.aprendiz = Aprendiz(seed=seed)
        self.aprendiz.carregar(app.pet_paths.aprendiz)
        self.crome = CromeCerebro(seed=seed)
        self.crome.carregar(app.pet_paths.crome_cerebro)
        if app.perms.get("crome_ator"):
            self.crome.ator_foco = app.perms["crome_ator"]

        self.pausado_jogo = False
        self._ultimo_passo_jogo = 0.0
        self._ultima_ponte = 0.0
        self._ultimo_carinho_ensino = -1e9
        self.ultimo_humor = "neutro"

    def ativo_para_pet(self):
        """A Caçada automática e o Crome rodam quando o personagem é o Tibinha ou `crome_ativo` está marcado."""
        return self.app.perms.get("pet") == "tibinha" or bool(self.app.perms.get("crome_ativo"))

    def tick(self, now, caressing=False):
        """Chamado a cada ciclo de `think` (100 ms): avança Caçada, ponte Crome e reações emocionais."""
        if not self.ativo_para_pet():
            return

        if caressing and now - self._ultimo_carinho_ensino >= COOLDOWN_CARINHO_ENSINO_S:
            self._ultimo_carinho_ensino = now
            self.registrar_carinho(now)

        # 1. Ponte com o servidor Crome (se ligada e com pasta configurada)
        pasta_crome = (self.app.perms.get("crome_pasta") or "").strip()
        if self.app.perms.get("crome_ativo") and pasta_crome and now - self._ultima_ponte >= INTERVALO_PONTE_CROME_S:
            self._ultima_ponte = now
            ator = (self.app.perms.get("crome_ator") or "Crome 001").strip()
            res = self.crome.sincronizar_ponte(pasta_crome, ator=ator, agora=now)
            if res.get("ativo"):
                self._reagir_humor(self.crome.humor(), now, origem="crome")

        # 2. Passo da Caçada interna
        if not self.pausado_jogo and now - self._ultimo_passo_jogo >= INTERVALO_PASSO_CACADA_S:
            self._ultimo_passo_jogo = now
            _acao, _r, fim, _resumo = self.aprendiz.passo_unico(self.jogo, treinar=True)
            if fim:
                self._reagir_humor(self.aprendiz.humor(), now, origem="cacada")

    def _reagir_humor(self, humor, now, origem="cacada"):
        """Traduz o resultado da partida ou do Crome em emoção, sentido e fogos de artifício."""
        self.ultimo_humor = humor
        if humor == "recorde":
            self.app.senses.kick("PLAY", 1.0)
            self.app.emotion.force("feliz", 1.5, now, PRIORITY["carinho"])
            self.app.festa.euforia = 1.2
            if self.app._pode_soltar_fogo():
                self.app.festa.fogos.launch(self.app.pet.body.x, self.app.pet.body.y - 30)
            if self.debug():
                log(f"[tibinha] {origem}: recorde / nível novo! Soltando fogos.")
        elif humor == "empolgado":
            self.app.senses.kick("PLAY", 0.6)
            self.app.emotion.force("contente", 0.8, now, PRIORITY["carinho"])
        elif humor == "frustrado":
            self.app.senses.dismissed()
            self.app.emotion.force("bravo" if origem == "crome" else "triste", 1.0, now, PRIORITY["protesto"])
            if self.debug():
                log(f"[tibinha] {origem}: frustrado com mortes seguidas.")

    def registrar_carinho(self, now=None):
        """Você fez carinho: premia a última meta escolhida no Crome e o último passo da Caçada."""
        now = time.monotonic() if now is None else now
        self.aprendiz.ensinar_humano(0.5)
        reg = self.crome.ensinar_humano(RECOMPENSA_CARINHO_META, tipo="carinho", agora=now)
        if reg and self.debug():
            log(f"[tibinha] carinho premiou meta {reg['meta']} ({reg['q_antes']} -> {reg['q_depois']})")
        return reg

    def registrar_dispensa(self, now=None):
        """Você dispensou ou repreendeu: pune a última meta escolhida no Crome e o último passo da Caçada."""
        now = time.monotonic() if now is None else now
        self.aprendiz.ensinar_humano(-0.4)
        reg = self.crome.ensinar_humano(PUNICAO_DISPENSA_META, tipo="dispensa", agora=now)
        if reg and self.debug():
            log(f"[tibinha] dispensa puniu meta {reg['meta']} ({reg['q_antes']} -> {reg['q_depois']})")
        return reg

    def treinar_rapido(self, episodios=100):
        """Treina `episodios` partidas da Caçada instantaneamente (botão do painel)."""
        media = self.aprendiz.treinar(self.jogo, episodios)
        self.jogo.reiniciar()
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
