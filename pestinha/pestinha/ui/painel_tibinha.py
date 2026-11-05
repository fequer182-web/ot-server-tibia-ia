"""
PAINEL DO TIBINHA - janela para assistir à Caçada ao vivo e controlar a ponte Cérebro/Torcedor + Gemini Coach com o Crome.

    esquerda   tabuleiro 10x10 da Caçada (herói, ratos, trolls, poções e depot),
               valores Q das 6 ações no estado atual, recorde, média e botões de treino
    direita    conexão com o Laboratório Crome (pasta do servidor e nome do Crome),
               sinais vitais do personagem, meta escolhida pelo Tibinha, tabela Q das
               metas candidatas, conselho tático do Gemini Coach e ensino por carinho/dispensa

Abre pelo menu do botão direito ou pela bandeja ("Painel do Tibinha").
"""

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from ..core.cacada import ACOES, TAM
from ..world.arrastavel import FloatingWidget

BG = QColor("#0d1513")
PANEL = QColor("#12211d")
GRID = QColor("#1f3831")
TEXT = QColor("#d6fff0")
MUTED = QColor("#7aa899")
ACCENT = QColor("#2fbf9b")
GOOD = QColor("#5fe07a")
WARN = QColor("#ffb347")
BAD = QColor("#ff6b6b")
DEPOT_COLOR = QColor("#4fb3ff")


class TibinhaPanel(FloatingWidget):
    """Painel do Tibinha: mostra o tabuleiro da Caçada e o Cérebro/Torcedor conectado ao Laboratório Crome."""

    def __init__(self, app, default_pos):
        """Cria a janela com os controles na base e o relógio de atualização."""
        super().__init__(app, "tibinha", f"{app.nome} · Caçada, Crome & Gemini IA", (1020, 580), (880, 500), default_pos)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update)
        self.timer.start(150)

        root = QVBoxLayout(self)
        root.addStretch(1)
        bar = QHBoxLayout()
        bar.setContentsMargins(16, 4, 16, 12)

        self.btn_pausa = QPushButton("Pausar Caçada")
        self.btn_pausa.clicked.connect(self._alternar_pausa)
        bar.addWidget(self.btn_pausa)

        btn_treino = QPushButton("+100 partidas")
        btn_treino.clicked.connect(self._treinar_100)
        bar.addWidget(btn_treino)

        bar.addStretch(1)

        btn_carinho = QPushButton("Carinho (+Q)")
        btn_carinho.clicked.connect(lambda: self.app.tibinha.registrar_carinho())
        bar.addWidget(btn_carinho)

        btn_dispensa = QPushButton("Errado (-Q)")
        btn_dispensa.clicked.connect(lambda: self.app.tibinha.registrar_clique_errado())
        bar.addWidget(btn_dispensa)

        btn_ordem_ia = QPushButton("Ordem IA (Gemini)...")
        btn_ordem_ia.clicked.connect(self._dar_ordem_ia)
        bar.addWidget(btn_ordem_ia)

        btn_chave_ia = QPushButton("Chave Gemini...")
        btn_chave_ia.clicked.connect(self._configurar_chave_gemini)
        bar.addWidget(btn_chave_ia)

        btn_pasta = QPushButton("Pasta do Crome...")
        btn_pasta.clicked.connect(self._escolher_pasta_crome)
        bar.addWidget(btn_pasta)

        btn_ator = QPushButton("Trocar Crome...")
        btn_ator.clicked.connect(self._escolher_ator_crome)
        bar.addWidget(btn_ator)

        for b in (self.btn_pausa, btn_treino, btn_carinho, btn_dispensa,
                  btn_ordem_ia, btn_chave_ia, btn_pasta, btn_ator):
            b.setStyleSheet(
                "QPushButton { background: #162b25; color: #d6fff0; border: 1px solid #2fbf9b; "
                "border-radius: 5px; padding: 5px 8px; font: 11px 'Consolas'; }"
                "QPushButton:hover { background: #1f3d35; }"
            )
        root.addLayout(bar)

    def _alternar_pausa(self):
        ctl = self.app.tibinha
        ctl.pausado_jogo = not ctl.pausado_jogo
        self.btn_pausa.setText("Continuar Caçada" if ctl.pausado_jogo else "Pausar Caçada")
        self.update()

    def _treinar_100(self):
        self.app.tibinha.treinar_rapido(100)
        self.update()

    def _dar_ordem_ia(self):
        modo = "Gemini 2.5 Flash" if self.app.tibinha.gemini.tem_chave() else "IA Tática Local"
        ordem, ok = QInputDialog.getText(
            self,
            f"Dar Ordem ao Tibinha ({modo})",
            "Digite sua ordem em português (ex.: 'fique nos ratos e fuja de spider', 'compre mace')\n"
            "ou deixe em branco para a IA analisar o estado atual sozinha:",
        )
        if ok:
            self.app.tibinha.enviar_ordem_ia(ordem.strip())
            self.update()

    def _configurar_chave_gemini(self):
        atual = self.app.tibinha.gemini.api_key
        chave, ok = QInputDialog.getText(
            self,
            "Chave da API do Gemini (Google AI Studio)",
            "Cole sua GEMINI_API_KEY (fica salva apenas localmente em memory/gemini_key.txt):",
            QLineEdit.Password,
            atual,
        )
        if ok:
            self.app.tibinha.configurar_chave_gemini(chave.strip())
            self.update()

    def _escolher_pasta_crome(self):
        atual = self.app.perms.get("crome_pasta") or ""
        pasta = QFileDialog.getExistingDirectory(self, "Escolher pasta do Crome_Laboratorio_100", atual)
        if pasta:
            self.app.apply_perms({"crome_pasta": pasta, "crome_ativo": True})
            self.update()

    def _escolher_ator_crome(self):
        atual = self.app.perms.get("crome_ator") or self.app.tibinha.crome.ator_foco or "Crome Novo 001"
        nome, ok = QInputDialog.getText(self, "Personagem Crome", "Nome do Crome (ex.: Crome Novo 001 ou Crome 001):", text=atual)
        if ok and nome.strip():
            self.app.apply_perms({"crome_ator": nome.strip(), "crome_ativo": True})
            self.app.tibinha.crome.ator_foco = nome.strip()
            self.update()

    def paintEvent(self, _event):
        """Desenha o tabuleiro da Caçada à esquerda e o painel do Crome à direita."""
        p = QPainter(self)
        p.fillRect(self.rect(), BG)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height() - 48
        meio = int(w * 0.45)
        self._desenhar_cacada(p, QRectF(16, 16, meio - 24, h - 24))
        self._desenhar_crome(p, QRectF(meio + 8, 16, w - meio - 24, h - 24))
        p.end()

    def _desenhar_cacada(self, p, area):
        ctl = self.app.tibinha
        jogo = ctl.jogo
        ap = ctl.aprendiz

        p.fillRect(area, PANEL)
        p.setPen(ACCENT)
        p.setFont(QFont("Consolas", 10, QFont.Bold))
        p.drawText(int(area.left() + 12), int(area.top() + 22), "MINIGAME INTERNO · CAÇADA (10x10)")

        lado = min(area.width() - 190, area.height() - 60)
        cel = max(16.0, lado / TAM)
        gx, gy = area.left() + 14, area.top() + 36

        # Grade 10x10
        p.setPen(QPen(GRID, 1))
        for y in range(TAM):
            for x in range(TAM):
                r = QRectF(gx + x * cel, gy + y * cel, cel - 1, cel - 1)
                p.fillRect(r, BG)
                p.drawRect(r)

        # Depot
        if jogo.depot:
            dx, dy = jogo.depot
            p.fillRect(QRectF(gx + dx * cel + 2, gy + dy * cel + 2, cel - 5, cel - 5), DEPOT_COLOR)

        # Monstros
        for m in jogo.monstros:
            cor = BAD if m.forte else WARN
            p.fillRect(QRectF(gx + m.x * cel + 3, gy + m.y * cel + 3, cel - 7, cel - 7), cor)

        # Herói
        if jogo.heroi:
            hx, hy = jogo.heroi
            p.fillRect(QRectF(gx + hx * cel + 2, gy + hy * cel + 2, cel - 5, cel - 5), GOOD)

        # Estatísticas e valores Q ao lado do tabuleiro
        sx = int(gx + TAM * cel + 14)
        sy = int(gy + 14)
        p.setPen(TEXT)
        p.setFont(QFont("Consolas", 9))
        linhas = [
            f"Episódios: {ap.episodios}",
            f"Recorde:   {ap.recorde} pts",
            f"Média(50): {ap.media_recente():.1f} pts",
            f"Vida:      {jogo.vida}/10",
            f"Carga:     {jogo.carga} (depot {jogo.guardado})",
            f"Poções:    {jogo.pocoes}",
            f"Explora ε: {ap.epsilon:.2f}",
            f"Passo α:   {ap.alfa:.3f}",
        ]
        for l in linhas:
            p.drawText(sx, sy, l)
            sy += 18

        sy += 8
        p.setPen(MUTED)
        p.drawText(sx, sy, "Q(estado atual):")
        sy += 16
        vals = ap.valores(jogo.estado())
        melhor = max(vals) if vals else 0.0
        for nome_acao, v in zip(ACOES, vals):
            p.setPen(GOOD if v == melhor and v != 0 else TEXT)
            p.drawText(sx, sy, f"{nome_acao:8s} {v:+6.2f}")
            sy += 16

    def _desenhar_crome(self, p, area):
        ctl = self.app.tibinha
        crome = ctl.crome
        st = crome.status_ator
        ativo = self.app.perms.get("crome_ativo")
        pasta = self.app.perms.get("crome_pasta") or "(nenhuma pasta escolhida)"

        p.fillRect(area, PANEL)
        p.setPen(ACCENT)
        p.setFont(QFont("Consolas", 10, QFont.Bold))
        status_txt = "LIGADO" if ativo and self.app.perms.get("crome_pasta") else "DESLIGADO (clique em Pasta do Crome...)"
        p.drawText(int(area.left() + 12), int(area.top() + 22), f"LABORATÓRIO CROME · CÉREBRO & TORCEDOR [{status_txt}]")

        x = int(area.left() + 14)
        y = int(area.top() + 42)
        p.setFont(QFont("Consolas", 9))
        p.setPen(MUTED)
        p.drawText(x, y, f"Pasta: {pasta[-58:]}")
        y += 18

        p.setPen(TEXT)
        pos = st.get("position") or {}
        pos_str = f"{pos.get('x', '?')},{pos.get('y', '?')},{pos.get('z', '?')}"
        linhas = [
            f"Personagem:   {st.get('name', crome.ator_foco)}   |   Nível {st.get('level', 1)}   |   XP {st.get('xp', 0)} ({st.get('xpPerMinute', 0.0):.1f}/min)",
            f"Vida (HP):    {st.get('hp', 150)}/{st.get('maxHp', 150)}   |   Gold: {st.get('money', 0)}   |   Mortes: {st.get('deaths', 0)}   |   Pos: {pos_str}",
            f"Meta ativa:   {st.get('goal', 'NONE')}",
            f"Decisões Q:   {crome.updates} atualizações ({crome.metas_concluidas} concluídas, {crome.recompensas_humanas} ensinos)",
        ]
        for l in linhas:
            p.drawText(x, y, l)
            y += 18

        # Status da IA Estrategista (Gemini 2.5 Flash ou IA Tática Local)
        modo_ia = "GEMINI 2.5 FLASH (API ativa)" if ctl.gemini.tem_chave() else "IA TÁTICA LOCAL (adicione Chave Gemini p/ LLM)"
        p.setPen(GOOD if ctl.gemini.tem_chave() else WARN)
        p.drawText(x, y, f"Estrategista: {modo_ia}")
        y += 17
        if crome.ultima_dica_ia:
            p.setPen(TEXT)
            p.drawText(x, y, f"Dica IA:      {crome.ultima_dica_ia[:66]}")
            y += 17

        if crome.ultimo_ensino:
            ens = crome.ultimo_ensino
            cor = GOOD if ens["valor"] > 0 else BAD
            p.setPen(cor)
            p.drawText(x, y, f"Ensino mouse: {ens['tipo'].upper()} ({ens['valor']:+.2f}) em {ens['meta'][:30]} -> Q={ens['q_depois']:+.2f}")
            y += 18

        y += 4
        p.setPen(ACCENT)
        p.drawText(x, y, "METAS CANDIDATAS ENVIADAS PELO LUA (Q + 0,25×prior + bônus IA):")
        y += 17
        p.setPen(TEXT)
        if not crome.ultimas_candidatas:
            p.setPen(MUTED)
            p.drawText(x, y, "Aguardando estado em data/crome_race/tibinha_bridge/...")
        else:
            escolhida_id = crome.ultima_escolha["acao"] if crome.ultima_escolha else ""
            for cand in crome.ultimas_candidatas[:6]:
                marca = "► " if cand["id"] == escolhida_id else "  "
                b_ia = crome.bonus_ia(cand["id"])
                ia_str = f" IA={b_ia:+4.1f}" if abs(b_ia) >= 0.05 else ""
                p.setPen(GOOD if cand["id"] == escolhida_id else TEXT)
                p.drawText(x, y, f"{marca}{cand['id'][:32]:32s} Q={cand['q']:+5.2f} prior={cand['score']:+4.1f}{ia_str}")
                y += 16
