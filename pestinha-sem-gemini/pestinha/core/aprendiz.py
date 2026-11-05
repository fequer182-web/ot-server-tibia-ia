"""
APRENDIZ - como o Tibinha aprende a jogar a Caçada.

Q-learning tabular: para cada situação (o estado pequeno de `Cacada.estado()`), guarda quanto vale
cada uma das seis ações e vai corrigindo esses valores com o que acontece. Começa explorando quase
tudo ao acaso e, conforme joga, passa a escolher o que já sabe que funciona.

Escolhi uma tabela, e não outra rede, de propósito: dá para ler (o painel pode mostrar o que ele
aprendeu), aprende em segundos, grava em JSON pequeno e não depende de nada além do Python.

Puro: sem Qt, sem sistema. O que ele aprende fica em memory/pets/<pet>/aprendiz.json.
"""

import math
import random
from collections import deque

from ..store import read_json, write_json
from .cacada import N_ACOES

VERSAO = 1
TAM_ESTADO = 8                  # tamanho da tupla de Cacada.estado()
MAX_ESTADOS = 100_000           # um arquivo maior que isso é lixo, não aprendizado
LIMITE_Q = 1e4                  # valor de ação fora disso é lixo
JANELA = 50                     # quantos episódios recentes entram na média


class Aprendiz:
    """Joga, aprende e lembra. Uma instância por pet."""

    def __init__(self, seed=0, alfa=0.2, alfa_min=0.02, alfa_decaimento=0.9995, gama=0.95,
                 eps_min=0.05, eps_decaimento=0.997):
        self.rng = random.Random(seed)
        self.alfa_inicial = alfa
        self.alfa_min = alfa_min
        self.alfa_decaimento = alfa_decaimento
        self.gama = gama
        self.eps_min = eps_min
        self.eps_decaimento = eps_decaimento
        self.q = {}                                 # estado (tupla) -> [valor de cada ação]
        self.episodios = 0
        self.recorde = 0                            # melhor pontuação (carga guardada) num episódio
        self.recentes = deque(maxlen=JANELA)        # pontuações dos últimos episódios
        self.mortes_seguidas = 0
        self.bateu_recorde = False                  # o último episódio quebrou o recorde?
        self.ultimo_passo = None                    # (estado, acao) mais recente (para ensino por carinho)

    # ----- decisão -----

    @property
    def epsilon(self):
        """Quanto ele ainda explora: cai com o número de episódios, até `eps_min`."""
        return max(self.eps_min, self.eps_decaimento ** self.episodios)

    @property
    def alfa(self):
        """O tamanho de cada correção: grande no começo, pequeno depois. Com passo fixo, o que ele aprendeu
        oscilava com o tempo (medido: as mortes subiam de 37% para 72% em 10 mil episódios)."""
        return max(self.alfa_min, self.alfa_inicial * self.alfa_decaimento ** self.episodios)

    def valores(self, estado):
        """Os valores das seis ações nesse estado (cria a linha se for a primeira vez)."""
        return self.q.setdefault(estado, [0.0] * N_ACOES)

    def melhor_acao(self, estado):
        """A ação de maior valor; empate é decidido no sorteio (senão ele sempre empataria em 'cima')."""
        v = self.valores(estado)
        topo = max(v)
        return self.rng.choice([a for a, x in enumerate(v) if x == topo])

    def escolher(self, estado, explorar=True):
        """Explora ao acaso com probabilidade `epsilon`; senão, a melhor ação conhecida."""
        if explorar and self.rng.random() < self.epsilon:
            return self.rng.randrange(N_ACOES)
        return self.melhor_acao(estado)

    def aprender(self, estado, acao, recompensa, proximo, fim):
        """Uma correção de Q-learning: aproxima o valor da ação do que ela rendeu."""
        v = self.valores(estado)
        alvo = recompensa if fim else recompensa + self.gama * max(self.valores(proximo))
        v[acao] = max(-LIMITE_Q, min(LIMITE_Q, v[acao] + self.alfa * (alvo - v[acao])))
        self.ultimo_passo = (estado, acao)

    def ensinar_humano(self, recompensa):
        """Aplica reforço humano (carinho > 0 ou dispensa < 0) ao último passo jogado na Caçada."""
        if self.ultimo_passo is None or not math.isfinite(recompensa):
            return False
        estado, acao = self.ultimo_passo
        v = self.valores(estado)
        passo = max(0.1, self.alfa)
        v[acao] = max(-LIMITE_Q, min(LIMITE_Q, v[acao] + passo * float(recompensa)))
        return True

    # ----- jogar -----

    def passo_unico(self, jogo, treinar=True):
        """
        Avança um único passo na partida atual (reinicia se a partida anterior já terminou).
        Devolve `(acao, recompensa, fim, resumo_se_fim)`.
        """
        if jogo.fim:
            jogo.reiniciar()
        estado = jogo.estado()
        acao = self.escolher(estado, explorar=treinar)
        proximo, r, fim = jogo.passo(acao)
        if treinar:
            self.aprender(estado, acao, r, proximo, fim)
        else:
            self.ultimo_passo = (estado, acao)
        resumo = None
        if fim:
            resumo = {"pontos": jogo.guardado, "mortes_de_monstro": jogo.mortes_de_monstro,
                      "morreu": jogo.morreu, "passos": jogo.passos}
            if treinar:
                self._registrar(resumo)
        return acao, r, fim, resumo

    def jogar(self, jogo, treinar=True):
        """
        Joga um episódio inteiro (o jogo é reiniciado antes). Com `treinar`, aprende e conta o episódio;
        sem, só joga o que sabe (para medir). Devolve o resumo.
        """
        estado = jogo.reiniciar()
        retorno = 0.0
        while not jogo.fim:
            acao = self.escolher(estado, explorar=treinar)
            proximo, r, fim = jogo.passo(acao)
            if treinar:
                self.aprender(estado, acao, r, proximo, fim)
            retorno += r
            estado = proximo
        resumo = {"pontos": jogo.guardado, "mortes_de_monstro": jogo.mortes_de_monstro,
                  "morreu": jogo.morreu, "passos": jogo.passos, "retorno": retorno}
        if treinar:
            self._registrar(resumo)
        return resumo

    def treinar(self, jogo, episodios):
        """Joga `episodios` episódios aprendendo. Devolve a média de pontos dos últimos `JANELA`."""
        for _ in range(int(episodios)):
            self.jogar(jogo, treinar=True)
        return self.media_recente()

    def _registrar(self, resumo):
        self.episodios += 1
        pontos = resumo["pontos"]
        self.bateu_recorde = pontos > self.recorde
        if self.bateu_recorde:
            self.recorde = pontos
        self.recentes.append(pontos)
        self.mortes_seguidas = self.mortes_seguidas + 1 if resumo["morreu"] else 0

    # ----- o que o resto do pet quer saber -----

    def media_recente(self):
        """Média de pontos dos últimos episódios (0 se ainda não jogou)."""
        return sum(self.recentes) / len(self.recentes) if self.recentes else 0.0

    def humor(self):
        """
        Como o jogo está indo, em uma palavra (o pet traduz isso em emoção):
            'recorde'   o último episódio quebrou o recorde
            'frustrado' morreu várias vezes seguidas
            'empolgado' as últimas partidas estão claramente melhores que as anteriores
            'neutro'    o resto
        """
        if self.bateu_recorde and self.episodios > 1:
            return "recorde"
        if self.mortes_seguidas >= 5:
            return "frustrado"
        r = list(self.recentes)
        if len(r) >= 20:
            antes, depois = r[-20:-10], r[-10:]
            if sum(depois) / 10 > sum(antes) / 10 + 0.5:
                return "empolgado"
        return "neutro"

    # ----- gravar e ler -----

    def para_dict(self):
        """Tudo o que ele aprendeu, em tipos de JSON."""
        return {
            "versao": VERSAO,
            "episodios": self.episodios,
            "recorde": self.recorde,
            "recentes": list(self.recentes),
            "mortes_seguidas": self.mortes_seguidas,
            "q": {",".join(map(str, estado)): [round(x, 6) for x in v] for estado, v in self.q.items()},
        }

    def carregar_dict(self, dados):
        """
        Aplica um dict gravado, tudo ou nada: se qualquer parte for inválida, não muda nada e devolve False
        (a lição aprendida na rede: validar antes de aplicar, para não deixar estado pela metade).
        """
        try:
            novo = self._validar(dados)
        except (TypeError, ValueError, KeyError, OverflowError):
            return False
        self.q, self.episodios, self.recorde, self.mortes_seguidas = (
            novo["q"], novo["episodios"], novo["recorde"], novo["mortes_seguidas"])
        self.recentes = deque(novo["recentes"], maxlen=JANELA)
        self.bateu_recorde = False
        return True

    @staticmethod
    def _inteiro(valor, minimo=0):
        if isinstance(valor, bool) or not isinstance(valor, int) or valor < minimo:
            raise ValueError(f"inteiro inválido: {valor!r}")
        return valor

    @classmethod
    def _validar(cls, dados):
        if not isinstance(dados, dict) or dados.get("versao") != VERSAO:
            raise ValueError("formato desconhecido")
        brutos = dados["q"]
        if not isinstance(brutos, dict) or len(brutos) > MAX_ESTADOS:
            raise ValueError("tabela inválida")
        q = {}
        for chave, valores in brutos.items():
            partes = chave.split(",")
            if len(partes) != TAM_ESTADO:
                raise ValueError("estado com tamanho errado")
            estado = tuple(int(p) for p in partes)
            if (not isinstance(valores, list) or len(valores) != N_ACOES
                    or any(isinstance(x, bool) or not isinstance(x, (int, float))
                           or not math.isfinite(x) or abs(x) > LIMITE_Q for x in valores)):
                raise ValueError("valores inválidos")
            q[estado] = [float(x) for x in valores]
        recentes = dados["recentes"]
        if not isinstance(recentes, list) or len(recentes) > JANELA:
            raise ValueError("recentes inválidos")
        return {"q": q,
                "episodios": cls._inteiro(dados["episodios"]),
                "recorde": cls._inteiro(dados["recorde"]),
                "mortes_seguidas": cls._inteiro(dados["mortes_seguidas"]),
                "recentes": [cls._inteiro(p) for p in recentes]}

    def salvar(self, caminho):
        """Grava de forma atômica (ver store.write_json)."""
        write_json(caminho, self.para_dict())

    def carregar(self, caminho):
        """Lê o arquivo; ausente ou inválido deixa o aprendiz como está e devolve False."""
        dados = read_json(caminho, default=None)
        return dados is not None and self.carregar_dict(dados)
