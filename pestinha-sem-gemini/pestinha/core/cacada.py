"""
CACADA - o minigame que o Tibinha aprende a jogar.

Um mapa em grade visto de cima, no estilo dos RPGs de caça: um herói com vida, monstros que
perseguem, poções que caem dos monstros e um depot onde a carga vira ponto. As regras e os nomes
são originais; nada aqui copia, lê ou controla nenhum jogo de verdade. É só um tabuleiro dentro do
Pestinha, e é por isso que o Tibinha pode jogar sem ler nada do seu computador.

O núcleo é puro (sem Qt, sem sistema): recebe um `random.Random` e é totalmente determinístico.

Regras de um passo:
    1. O herói faz uma ação: andar, atacar um monstro vizinho ou beber uma poção.
    2. Se estiver no depot com carga, a carga é guardada e vira ponto.
    3. Cada monstro vizinho ataca (60% das vezes); os que estão a até 5 casas se aproximam.
    4. Acabando os monstros, aparecem outros. O episódio termina na morte ou em PASSOS_MAX.
Carga que não chegou ao depot até o fim é perdida: é isso que ensina a voltar.
"""

import random
from dataclasses import dataclass

TAM = 10                       # o mapa é TAM x TAM
VIDA_MAX = 10
PASSOS_MAX = 150
POCOES_MAX = 2
CURA_POCAO = 5
CHANCE_ATAQUE = 0.6            # chance de um monstro vizinho acertar o herói a cada passo
ALCANCE_PERSEGUICAO = 5        # a partir de quantas casas o monstro vai atrás do herói
CHANCE_DROP_POCAO = 0.3
MONSTROS_POR_LEVA = 3

ACOES = ("cima", "baixo", "esquerda", "direita", "atacar", "pocao")
N_ACOES = len(ACOES)
_PASSO = {0: (0, -1), 1: (0, 1), 2: (-1, 0), 3: (1, 0)}

# nome -> (vida, dano). Monstros genéricos de fantasia; nada de personagens de outro jogo.
ESPECIES = {"rato": (1, 1), "troll": (3, 2)}

# recompensas
R_PASSO = -0.02
R_MATAR = 1.0
R_GUARDAR = 2.0                # por unidade de carga guardada no depot
R_MORRER = -3.0
R_POCAO_BOA = 0.2
R_POCAO_RUIM = -0.1            # bebeu sem precisar, ou sem ter


def sinal(n):
    """-1, 0 ou 1."""
    return (n > 0) - (n < 0)


@dataclass
class Monstro:
    """Um monstro no mapa."""
    x: int
    y: int
    especie: str
    vida: int
    dano: int

    @property
    def forte(self):
        """Troll e afins: mais de um ponto de vida."""
        return self.vida > 1


class Cacada:
    """Um episódio do jogo. `reiniciar()` começa outro; `passo(acao)` avança e devolve o resultado."""

    def __init__(self, rng=None):
        self.rng = rng if rng is not None else random.Random()
        self.reiniciar()

    # ----- início do episódio -----

    def reiniciar(self):
        """Sorteia herói, depot e monstros e devolve o estado inicial."""
        self.heroi = self.depot = None          # as posições do episódio anterior não ocupam célula
        self.monstros = []
        self.heroi = self._celula_livre()
        self.depot = self._celula_livre()
        self.vida = VIDA_MAX
        self.pocoes = 0
        self.carga = 0
        self.guardado = 0           # pontos: carga que chegou ao depot
        self.mortes_de_monstro = 0
        self.passos = 0
        self.morreu = False
        self.fim = False
        self.monstros = []
        self._nova_leva()
        return self.estado()

    def _ocupadas(self):
        celulas = {(m.x, m.y) for m in getattr(self, "monstros", [])}
        for nome in ("heroi", "depot"):                  # ainda não existem no meio do reiniciar()
            c = getattr(self, nome, None)
            if c is not None:
                celulas.add(c)
        return celulas

    def _celula_livre(self, longe_de=None, distancia_min=0):
        """Uma célula sem ninguém; se `longe_de` vier, a pelo menos `distancia_min` casas dela."""
        ocupadas = self._ocupadas()
        for _ in range(200):
            c = (self.rng.randrange(TAM), self.rng.randrange(TAM))
            if c in ocupadas:
                continue
            if longe_de is not None and abs(c[0] - longe_de[0]) + abs(c[1] - longe_de[1]) < distancia_min:
                continue
            return c
        livres = [(x, y) for x in range(TAM) for y in range(TAM) if (x, y) not in ocupadas]
        return self.rng.choice(livres)

    def _nova_leva(self):
        for _ in range(MONSTROS_POR_LEVA):
            x, y = self._celula_livre(longe_de=self.heroi, distancia_min=3)
            especie = "troll" if self.rng.random() < 0.3 else "rato"
            vida, dano = ESPECIES[especie]
            self.monstros.append(Monstro(x, y, especie, vida, dano))

    # ----- o que o jogador enxerga -----

    def _mais_proximo(self):
        hx, hy = self.heroi
        melhor, dist = None, None
        for m in self.monstros:
            d = abs(m.x - hx) + abs(m.y - hy)
            if dist is None or d < dist:
                melhor, dist = m, d
        return melhor, dist

    def estado(self):
        """
        O estado que o aprendiz vê, como tupla de 8 inteiros (pequena de propósito, para aprender rápido):
            direção do monstro mais próximo (sinal de dx, de dy), distância (0 vizinho, 1 perto, 2 longe),
            se ele é forte, faixa de vida (0-2), se tem poção, direção do depot (só se estiver com carga).
        """
        hx, hy = self.heroi
        m, d = self._mais_proximo()
        if m is None:
            msx = msy = mdist = mforte = 0
        else:
            msx, msy = sinal(m.x - hx), sinal(m.y - hy)
            mdist = 0 if d <= 1 else (1 if d <= 4 else 2)
            mforte = 1 if m.forte else 0
        faixa = 0 if self.vida <= 3 else (1 if self.vida <= 6 else 2)
        dsx, dsy = (sinal(self.depot[0] - hx), sinal(self.depot[1] - hy)) if self.carga > 0 else (0, 0)
        return (msx, msy, mdist, mforte, faixa, 1 if self.pocoes > 0 else 0, dsx, dsy)

    # ----- um passo -----

    def _vizinhos(self):
        hx, hy = self.heroi
        return [m for m in self.monstros if abs(m.x - hx) + abs(m.y - hy) == 1]

    def _celula_ocupada_por_monstro(self, x, y, ignorar=None):
        return any(m is not ignorar and m.x == x and m.y == y for m in self.monstros)

    def passo(self, acao):
        """Executa uma ação (0 a 5). Devolve (estado, recompensa, fim)."""
        if self.fim:
            raise RuntimeError("episódio terminado: chame reiniciar()")
        if not isinstance(acao, int) or isinstance(acao, bool) or not 0 <= acao < N_ACOES:
            raise ValueError(f"ação inválida: {acao!r}")
        self.passos += 1
        recompensa = R_PASSO

        if acao in _PASSO:
            dx, dy = _PASSO[acao]
            nx, ny = self.heroi[0] + dx, self.heroi[1] + dy
            if 0 <= nx < TAM and 0 <= ny < TAM and not self._celula_ocupada_por_monstro(nx, ny):
                self.heroi = (nx, ny)
        elif acao == 4:
            recompensa += self._atacar()
        else:
            recompensa += self._beber()

        if self.heroi == self.depot and self.carga > 0:
            recompensa += R_GUARDAR * self.carga
            self.guardado += self.carga
            self.carga = 0

        self._turno_dos_monstros()

        if self.vida <= 0:
            self.morreu = self.fim = True
            recompensa += R_MORRER
        elif self.passos >= PASSOS_MAX:
            self.fim = True
        elif not self.monstros:
            self._nova_leva()
        return self.estado(), recompensa, self.fim

    def _atacar(self):
        alvos = self._vizinhos()
        if not alvos:
            return 0.0
        alvo = min(alvos, key=lambda m: m.vida)         # acaba com o mais fraco primeiro
        alvo.vida -= 1
        if alvo.vida > 0:
            return 0.0
        self.monstros.remove(alvo)
        self.mortes_de_monstro += 1
        self.carga += 1
        if self.rng.random() < CHANCE_DROP_POCAO and self.pocoes < POCOES_MAX:
            self.pocoes += 1
        return R_MATAR

    def _beber(self):
        if self.pocoes <= 0 or self.vida > VIDA_MAX - CURA_POCAO:
            return R_POCAO_RUIM
        self.pocoes -= 1
        self.vida = min(VIDA_MAX, self.vida + CURA_POCAO)
        return R_POCAO_BOA

    def _turno_dos_monstros(self):
        hx, hy = self.heroi
        for m in self.monstros:
            d = abs(m.x - hx) + abs(m.y - hy)
            if d == 1:
                if self.rng.random() < CHANCE_ATAQUE:
                    self.vida -= m.dano
            elif d <= ALCANCE_PERSEGUICAO:
                self._aproximar(m, hx, hy)
            elif self.rng.random() < 0.3:
                self._andar_ao_acaso(m)

    def _aproximar(self, m, hx, hy):
        dx, dy = hx - m.x, hy - m.y
        eixo_x = abs(dx) > abs(dy) or (abs(dx) == abs(dy) and self.rng.random() < 0.5)
        passos = [(sinal(dx), 0), (0, sinal(dy))] if eixo_x else [(0, sinal(dy)), (sinal(dx), 0)]
        for sx, sy in passos:
            if (sx, sy) == (0, 0):
                continue
            nx, ny = m.x + sx, m.y + sy
            if (0 <= nx < TAM and 0 <= ny < TAM and (nx, ny) != (hx, hy)
                    and not self._celula_ocupada_por_monstro(nx, ny, ignorar=m)):
                m.x, m.y = nx, ny
                return

    def _andar_ao_acaso(self, m):
        sx, sy = _PASSO[self.rng.randrange(4)]
        nx, ny = m.x + sx, m.y + sy
        if (0 <= nx < TAM and 0 <= ny < TAM and (nx, ny) != self.heroi
                and not self._celula_ocupada_por_monstro(nx, ny, ignorar=m)):
            m.x, m.y = nx, ny
