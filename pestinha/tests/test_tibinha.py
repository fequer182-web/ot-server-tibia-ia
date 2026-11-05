"""
O Tibinha, terceiro personagem: o pet que aprende a jogar.

Quatro frentes testadas aqui (núcleo puro, sem Qt):
    1. O personagem (configuração e conteúdo, como o Jorge).
    2. O jogo interno (Caçada 10x10).
    3. O aprendiz da Caçada (Q-learning tabular + passo único + ensino por carinho).
    4. O Cérebro e Torcedor do Laboratório Crome (`CromeCerebro`: escolha de metas, Q-learning
       semi-Markov, compatibilidade TSV com `policy.lua`, ensino por carinho/dispensa e leitura
       de `events.jsonl` e `tibinha_bridge/`).
"""
import json
import math
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pytest  # noqa: E402

from pestinha import config  # noqa: E402
from pestinha.core import cacada  # noqa: E402
from pestinha.core.aprendiz import JANELA, TAM_ESTADO, Aprendiz  # noqa: E402
from pestinha.core.cacada import (ACOES, N_ACOES, PASSOS_MAX, TAM, VIDA_MAX, Cacada,  # noqa: E402
                                  Monstro)
from pestinha.core.crome_cerebro import (CABECALHO_TSV, CromeCerebro,  # noqa: E402
                                         PUNICAO_DISPENSA_META, RECOMPENSA_CARINHO_META,
                                         slug_ator)
from pestinha.core.nervous_system import CONNECTIONS, SENSORY_SPEC  # noqa: E402
from pestinha.core.protesto import DEFAULT_SIGNS, load_signs  # noqa: E402
from pestinha.paths import Paths  # noqa: E402

PATHS = Paths(root=ROOT)
POOLS = {post for _pre, post, _w, _d in CONNECTIONS}


# ---------------- o personagem ----------------

def test_tibinha_existe_e_e_selecionavel():
    assert "tibinha" in config.list_pets(PATHS)
    tibinha = config.load_pet(PATHS, "tibinha")
    assert tibinha["nome"] == "Tibinha"
    assert tibinha["seed"] not in (config.load_pet(PATHS, p)["seed"] for p in ("bryan", "jorge"))
    assert len(tibinha["temperamento"]) >= 6            # nenhum campo descartado por tipo errado
    assert tibinha["reacao_notebook"] in ("bravo", "triste")


def test_temperamento_do_tibinha_so_mexe_em_ligacoes_que_existem():
    validas = {f"{pre}->{post}" for pre, post, _w, _d in CONNECTIONS if pre in SENSORY_SPEC} | POOLS
    chaves = set(config.load_pet(PATHS, "tibinha")["temperamento"])
    assert chaves <= validas, chaves - validas


def test_json_do_tibinha_nao_perde_nenhum_campo_na_validacao():
    cru = json.loads((PATHS.pets / "tibinha.json").read_text(encoding="utf-8"))
    carregado = config.load_pet(PATHS, "tibinha")
    for campo in ("nome", "seed", "temperamento", "brincadeira", "reacao_notebook", "aparencia"):
        assert carregado[campo] == cru[campo], campo


def test_cartazes_do_tibinha_tem_todas_as_secoes_e_nada_vazio():
    secoes = load_signs(PATHS.conteudo("tibinha").signs)
    for nome in DEFAULT_SIGNS:
        assert secoes.get(nome), f"seção sem frases: {nome}"


def test_frases_do_tibinha_existem_e_nao_vazam_para_outros_pets():
    c = PATHS.conteudo("tibinha")
    assert c.notes.exists() and c.notes_sad.exists()
    def com_letras(conteudo):
        """Só frases com letras: os xingamentos em símbolos e as reticências são convenção de todos os pets."""
        return {t for lista in load_signs(conteudo.signs).values() for t in lista if any(ch.isalpha() for ch in t)}

    tibinha = com_letras(c)
    assert tibinha
    for outro in ("bryan", "jorge"):
        deles = com_letras(PATHS.conteudo(outro))
        assert not (tibinha & deles), f"frase repetida com {outro}: {tibinha & deles}"


def test_aprendizado_do_tibinha_fica_na_pasta_dele_e_fora_do_todos():
    pet = PATHS.pet("tibinha")
    assert pet.aprendiz == PATHS.memory / "pets" / "tibinha" / "aprendiz.json"
    assert pet.crome_cerebro == PATHS.memory / "pets" / "tibinha" / "crome_cerebro.json"
    assert pet.aprendiz not in pet.todos()                     # `todos()` continua sendo os oito da migração
    assert pet.crome_cerebro not in pet.todos()
    assert PATHS.pet("bryan").aprendiz != pet.aprendiz         # cada pet aprende por conta própria


# ---------------- o jogo ----------------

def jogo(seed=1):
    return Cacada(random.Random(seed))


def test_estado_e_uma_tupla_de_inteiros_do_tamanho_certo():
    s = jogo().estado()
    assert isinstance(s, tuple) and len(s) == TAM_ESTADO
    assert all(type(x) is int for x in s)


def test_mesma_semente_e_mesmas_acoes_dao_o_mesmo_jogo():
    def rodar():
        j = jogo(7)
        sorteio = random.Random(3)
        trilha = []
        while not j.fim:
            trilha.append(j.passo(sorteio.randrange(N_ACOES)))
        return trilha, j.guardado
    assert rodar() == rodar()


def test_acao_invalida_e_rejeitada_e_nao_avanca_o_jogo():
    j = jogo()
    for ruim in (-1, N_ACOES, 2.5, "cima", None, True):
        with pytest.raises(ValueError):
            j.passo(ruim)
    assert j.passos == 0


def test_passo_depois_do_fim_e_erro():
    j = jogo()
    j.fim = True
    with pytest.raises(RuntimeError):
        j.passo(0)


def test_andar_respeita_as_bordas():
    j = jogo()
    j.monstros.clear()
    j.heroi = (0, 0)
    j.passo(ACOES.index("cima"))
    j.passo(ACOES.index("esquerda"))
    assert j.heroi == (0, 0)
    j.passo(ACOES.index("direita"))
    assert j.heroi == (1, 0)


def test_nao_anda_por_cima_de_monstro():
    j = jogo()
    j.heroi, j.depot = (5, 5), (0, 0)
    j.monstros = [Monstro(6, 5, "troll", 3, 2)]
    j.passo(ACOES.index("direita"))
    assert j.heroi == (5, 5)


def test_atacar_mata_o_monstro_e_da_carga():
    j = jogo()
    j.heroi, j.depot = (5, 5), (0, 0)
    j.monstros = [Monstro(6, 5, "rato", 1, 1), Monstro(0, 9, "rato", 1, 1)]
    _, recompensa, _ = j.passo(ACOES.index("atacar"))
    assert j.mortes_de_monstro == 1 and j.carga == 1
    assert recompensa > cacada.R_MATAR - 0.5


def test_atacar_no_vazio_nao_faz_nada():
    j = jogo()
    j.heroi, j.depot = (5, 5), (0, 0)
    j.monstros = [Monstro(0, 9, "rato", 1, 1)]
    j.passo(ACOES.index("atacar"))
    assert j.carga == 0 and j.mortes_de_monstro == 0


def test_depot_guarda_a_carga_e_vira_ponto():
    j = jogo()
    j.heroi, j.depot = (4, 5), (5, 5)
    j.monstros = [Monstro(0, 9, "rato", 1, 1)]
    j.carga = 2
    _, recompensa, _ = j.passo(ACOES.index("direita"))
    assert j.guardado == 2 and j.carga == 0
    assert recompensa > cacada.R_GUARDAR * 2 - 0.5


def test_carga_nao_guardada_no_fim_nao_vira_ponto():
    j = jogo()
    j.monstros = [Monstro(0, 9, "rato", 1, 1)]
    j.carga = 3
    j.passos = PASSOS_MAX - 1
    j.passo(ACOES.index("atacar"))
    assert j.fim and j.guardado == 0


def test_pocao_cura_so_quando_precisa():
    j = jogo()
    j.heroi, j.depot = (5, 5), (0, 0)
    j.monstros = [Monstro(0, 9, "rato", 1, 1)]
    j.pocoes = 1
    j.vida = VIDA_MAX
    _, r_inutil, _ = j.passo(ACOES.index("pocao"))
    assert j.pocoes == 1 and r_inutil < 0                       # bebeu à toa: não gasta e é punido
    j.vida = 3
    _, r_util, _ = j.passo(ACOES.index("pocao"))
    assert j.pocoes == 0 and j.vida == 3 + cacada.CURA_POCAO and r_util > 0
    _, r_sem, _ = j.passo(ACOES.index("pocao"))                  # sem poção
    assert r_sem < 0


def test_morrer_termina_o_episodio_com_punicao():
    j = jogo()
    j.heroi, j.depot = (5, 5), (0, 0)
    j.monstros = [Monstro(6, 5, "troll", 3, 2)]
    j.vida = 1
    j.rng = random.Random()
    j.rng.random = lambda: 0.0                                   # o monstro sempre acerta
    _, recompensa, fim = j.passo(ACOES.index("atacar"))          # fica parado, ao alcance do troll
    assert fim and j.morreu and recompensa < cacada.R_MORRER + 0.5


def test_o_episodio_termina_no_limite_de_passos():
    j = jogo()
    j.vida = 10 ** 6                                             # ninguém morre: só o relógio acaba
    for _ in range(PASSOS_MAX):
        j.passo(ACOES.index("atacar"))
    assert j.fim and not j.morreu and j.passos == PASSOS_MAX


def test_monstros_novos_aparecem_quando_acabam():
    j = jogo()
    j.heroi, j.depot = (5, 5), (0, 0)
    j.monstros = [Monstro(6, 5, "rato", 1, 1)]
    j.passo(ACOES.index("atacar"))
    assert len(j.monstros) == cacada.MONSTROS_POR_LEVA


def test_reiniciar_nao_herda_posicoes_do_episodio_anterior():
    j = jogo(11)
    for _ in range(300):
        j.reiniciar()
        celulas = [j.heroi, j.depot] + [(m.x, m.y) for m in j.monstros]
        assert len(set(celulas)) == len(celulas)


def test_invariantes_em_milhares_de_passos_aleatorios():
    """O jogo nunca sai do mapa, nunca empilha ninguém e nunca deixa vida, carga ou poção fora dos limites."""
    sorteio = random.Random(2024)
    j = jogo(5)
    for _ in range(150):
        j.reiniciar()
        while not j.fim:
            estado, r, _ = j.passo(sorteio.randrange(N_ACOES))
            celulas = [j.heroi] + [(m.x, m.y) for m in j.monstros]
            assert len(set(celulas)) == len(celulas)
            assert all(0 <= x < TAM and 0 <= y < TAM for x, y in celulas)
            assert j.vida <= VIDA_MAX and j.carga >= 0 and 0 <= j.pocoes <= cacada.POCOES_MAX
            assert len(estado) == TAM_ESTADO and math.isfinite(r)


# ---------------- o aprendiz ----------------

def media_de_pontos(jogador, partidas=200, seed=999):
    """Média de pontos em partidas novas (mesmas para quem for medido), sem treinar."""
    j = jogo(seed)
    total = 0
    for _ in range(partidas):
        total += jogador(j)
    return total / partidas


def jogador_aleatorio(j):
    sorteio = random.Random(1)
    j.reiniciar()
    while not j.fim:
        j.passo(sorteio.randrange(N_ACOES))
    return j.guardado


def test_o_tibinha_aprende_a_jogar_muito_melhor_que_o_acaso():
    base = media_de_pontos(jogador_aleatorio)
    ap = Aprendiz(seed=3)
    ap.treinar(jogo(5), 1500)
    treinado = media_de_pontos(lambda j: ap.jogar(j, treinar=False)["pontos"])
    assert treinado > 5 * max(base, 0.5), (base, treinado)       # medido: ~0,3 contra ~10


def test_o_aprendizado_e_estavel_com_mais_treino():
    """Com passo fixo, 10 mil episódios pioravam o jogo; com o passo decaindo, ele não regride."""
    ap = Aprendiz(seed=3)
    j = jogo(5)
    ap.treinar(j, 1500)
    antes = media_de_pontos(lambda g: ap.jogar(g, treinar=False)["pontos"])
    ap.treinar(j, 4500)
    depois = media_de_pontos(lambda g: ap.jogar(g, treinar=False)["pontos"])
    assert depois > antes * 0.85, (antes, depois)


def test_mesma_semente_aprende_a_mesma_coisa():
    def treinado():
        ap = Aprendiz(seed=9)
        ap.treinar(jogo(2), 150)
        return ap.q
    assert treinado() == treinado()


def test_epsilon_e_alfa_so_diminuem_e_respeitam_o_piso():
    ap = Aprendiz()
    anteriores = (ap.epsilon, ap.alfa)
    for episodios in (10, 100, 1000, 10 ** 5):
        ap.episodios = episodios
        atuais = (ap.epsilon, ap.alfa)
        assert atuais[0] <= anteriores[0] and atuais[1] <= anteriores[1]
        anteriores = atuais
    assert ap.epsilon == ap.eps_min and ap.alfa == ap.alfa_min


def test_desempate_nao_prefere_sempre_a_primeira_acao():
    ap = Aprendiz(seed=1)
    escolhas = {ap.melhor_acao((0,) * TAM_ESTADO) for _ in range(200)}
    assert len(escolhas) == N_ACOES                              # tabela zerada: todas empatam, todas aparecem


def test_gravar_e_ler_devolve_o_mesmo_jogador(tmp_path):
    ap = Aprendiz(seed=3)
    ap.treinar(jogo(5), 300)
    arquivo = tmp_path / "pets" / "tibinha" / "aprendiz.json"   # a pasta ainda não existe: a gravação cria
    ap.salvar(arquivo)
    outro = Aprendiz(seed=99)
    assert outro.carregar(arquivo)
    assert outro.q == {e: [round(x, 6) for x in v] for e, v in ap.q.items()}
    assert (outro.episodios, outro.recorde, list(outro.recentes)) == (ap.episodios, ap.recorde, list(ap.recentes))
    for estado in list(ap.q)[:200]:                              # decide igual (greedy, sem empate artificial)
        assert max(outro.q[estado]) == pytest.approx(max(ap.q[estado]), abs=1e-5)


def test_arquivo_ausente_ou_ilegivel_nao_derruba_nem_muda_nada(tmp_path):
    ap = Aprendiz(seed=3)
    ap.treinar(jogo(5), 50)
    antes = (dict(ap.q), ap.episodios)
    assert ap.carregar(tmp_path / "nao_existe.json") is False
    ruim = tmp_path / "ruim.json"
    ruim.write_text("{isto não é json", encoding="utf-8")
    assert ap.carregar(ruim) is False
    assert (ap.q, ap.episodios) == antes


def _valido():
    ap = Aprendiz(seed=3)
    ap.treinar(jogo(5), 60)
    return json.loads(json.dumps(ap.para_dict()))


@pytest.mark.parametrize("estraga", [
    lambda d: d.update(versao=2),
    lambda d: d.update(episodios=-1),
    lambda d: d.update(episodios=1.5),
    lambda d: d.update(episodios=True),
    lambda d: d.update(recorde="muito"),
    lambda d: d.update(recentes=[1] * (JANELA + 1)),
    lambda d: d.update(recentes=["x"]),
    lambda d: d.update(q=[]),
    lambda d: d["q"].update({"1,2,3": [0.0] * N_ACOES}),                      # estado curto
    lambda d: d["q"].update({"a,b,c,d,e,f,g,h": [0.0] * N_ACOES}),            # estado não numérico
    lambda d: d["q"].update({",".join(["0"] * TAM_ESTADO): [0.0] * (N_ACOES - 1)}),   # ações a menos
    lambda d: d["q"].update({",".join(["0"] * TAM_ESTADO): [float("nan")] + [0.0] * (N_ACOES - 1)}),
    lambda d: d["q"].update({",".join(["0"] * TAM_ESTADO): [1e9] + [0.0] * (N_ACOES - 1)}),
    lambda d: d["q"].update({",".join(["0"] * TAM_ESTADO): ["x"] * N_ACOES}),
    lambda d: d.pop("q"),
])
def test_dado_invalido_e_recusado_por_inteiro(estraga):
    """Tudo ou nada: uma parte ruim no fim do arquivo não pode deixar o começo aplicado."""
    ap = Aprendiz(seed=1)
    ap.treinar(jogo(5), 40)
    estado_antes = (dict(ap.q), ap.episodios, ap.recorde, list(ap.recentes), ap.mortes_seguidas)
    dados = _valido()
    estraga(dados)
    assert ap.carregar_dict(dados) is False
    assert (dict(ap.q), ap.episodios, ap.recorde, list(ap.recentes), ap.mortes_seguidas) == estado_antes


def test_dado_que_nao_e_dict_e_recusado():
    ap = Aprendiz()
    for lixo in (None, [], "texto", 7):
        assert ap.carregar_dict(lixo) is False


def test_humor_recorde_frustrado_empolgado_e_neutro():
    ap = Aprendiz()
    assert ap.humor() == "neutro"                                # ainda não jogou

    ap._registrar({"pontos": 5, "morreu": False})
    ap._registrar({"pontos": 9, "morreu": False})
    assert ap.humor() == "recorde"
    ap._registrar({"pontos": 3, "morreu": False})
    assert ap.humor() == "neutro"

    for _ in range(5):
        ap._registrar({"pontos": 0, "morreu": True})
    assert ap.humor() == "frustrado"
    ap._registrar({"pontos": 0, "morreu": False})                # uma sem morrer quebra a sequência
    assert ap.humor() == "neutro"

    novo = Aprendiz()
    for p in [0] * 10 + [4] * 10:
        novo._registrar({"pontos": p, "morreu": False})
    novo.bateu_recorde = False
    assert novo.humor() == "empolgado"


def test_recorde_so_conta_se_for_maior():
    ap = Aprendiz()
    ap._registrar({"pontos": 4, "morreu": False})
    ap._registrar({"pontos": 4, "morreu": False})
    assert ap.recorde == 4 and ap.bateu_recorde is False


def test_passo_unico_e_ensino_humano_na_cacada():
    ap = Aprendiz(seed=5)
    j = jogo(5)
    acao, r, fim, resumo = ap.passo_unico(j, treinar=True)
    assert 0 <= acao < N_ACOES and math.isfinite(r)
    assert ap.ultimo_passo is not None
    est, ac = ap.ultimo_passo
    antes = ap.valores(est)[ac]
    assert ap.ensinar_humano(1.0) is True
    assert ap.valores(est)[ac] > antes


# ---------------- o Cérebro e Torcedor do Laboratório Crome ----------------

def test_crome_cerebro_escolhe_aprende_e_respeita_prior():
    cb = CromeCerebro(seed=42, epsilon=0.0)
    estado = "r1:7:2006:2013:1:4:1:2:1"
    metas = [
        {"id": "EXPLORE:32097,32215,7", "kind": "EXPLORE", "score": 1.0},
        {"id": "HUNT:rat@4011,4027,8", "kind": "HUNT", "score": 12.0},
    ]
    escolhida, exp, q0 = cb.escolher_meta(estado, metas, explorar=False)
    assert escolhida["id"] == "HUNT:rat@4011,4027,8" and not exp and q0 == 0.0

    # Se EXPLORE tiver Q alto aprendido, supera o prior inicial de HUNT
    for _ in range(15):
        cb.aprender_meta(estado, "EXPLORE:32097,32215,7", recompensa=8.0,
                         proximo_estado=estado, proximas_permitidas=metas, duracao_s=5.0)
    escolhida2, _, q2 = cb.escolher_meta(estado, metas, explorar=False)
    assert escolhida2["id"] == "EXPLORE:32097,32215,7" and q2 > 3.0


def test_crome_cerebro_ensinar_pelo_carinho_e_dispensa():
    cb = CromeCerebro(seed=10)
    estado = "r1:8:2005:2014:2:3:2:3:1"
    metas = [{"id": "HUNT:rat@4010,4028,8", "kind": "HUNT", "score": 10.0}]
    cb.escolher_meta(estado, metas, explorar=False, agora=100.0)

    reg_pos = cb.ensinar_humano(RECOMPENSA_CARINHO_META, tipo="carinho", agora=102.0)
    assert reg_pos is not None and reg_pos["q_depois"] > reg_pos["q_antes"]
    assert cb.valor(estado, "HUNT:rat@4010,4028,8") > 0.0

    reg_neg = cb.ensinar_humano(PUNICAO_DISPENSA_META, tipo="dispensa", agora=103.0)
    assert reg_neg is not None and reg_neg["q_depois"] < reg_pos["q_depois"]

    # Fora da janela de elegibilidade (ex.: 100 s depois) não altera mais a meta antiga
    assert cb.ensinar_humano(RECOMPENSA_CARINHO_META, tipo="carinho", agora=200.0) is None


def test_crome_cerebro_exporta_e_importa_tsv_compativel_com_policy_lua(tmp_path):
    cb = CromeCerebro(seed=7, domain="dom_teste_123")
    cb.aprender_meta("r1:7:1:1:1:4:1:1:1", "HUNT:rat@1,1,7", 4.5, duracao_s=5.0)
    cb.aprender_meta("r1:7:1:1:1:4:1:1:1", "FORAGE:32097,32218,7", 1.2, duracao_s=10.0)
    tsv = tmp_path / "Crome_001_policy.tsv"
    cb.salvar_tsv(tsv)
    linhas = tsv.read_text(encoding="utf-8").splitlines()
    assert linhas[0] == f"{CABECALHO_TSV}\tdom_teste_123"
    assert linhas[1] == "U\t2"
    assert any(l.startswith("Q\tr1:7:1:1:1:4:1:1:1\tHUNT:rat@1,1,7\t") for l in linhas)

    outro = CromeCerebro()
    assert outro.carregar_tsv(tsv) is True
    assert outro.domain == "dom_teste_123" and outro.updates == 2
    assert outro.valor("r1:7:1:1:1:4:1:1:1", "HUNT:rat@1,1,7") == pytest.approx(
        cb.valor("r1:7:1:1:1:4:1:1:1", "HUNT:rat@1,1,7"), abs=1e-6
    )


def test_crome_cerebro_sincroniza_ponte_completa_e_torcedor(tmp_path):
    raiz = tmp_path / "Crome_Laboratorio_100"
    ponte = raiz / "data" / "crome_race" / "tibinha_bridge"
    run_dir = raiz / "runs" / "20261031_120000"
    ponte.mkdir(parents=True)
    run_dir.mkdir(parents=True)

    ator = "Crome 001"
    slug = slug_ator(ator)
    # 1. Simula estado enviado pelo Lua
    (ponte / f"{slug}_state.json").write_text(json.dumps({
        "actor": ator,
        "domain": "lab_dom",
        "ms": 123456,
        "state": "r1:7:2006:2013:1:4:1:2:1",
        "level": 1,
        "xp": 50,
        "hp": 140,
        "maxHp": 150,
        "money": 12,
        "position": {"x": 32097, "y": 32218, "z": 7},
        "allowed": [
            {"id": "HUNT:rat@4012,4027,7", "kind": "HUNT", "score": 14.0},
            {"id": "EXPLORE:32100,32220,7", "kind": "EXPLORE", "score": 2.0},
        ],
    }), encoding="utf-8")

    # 2. Simula outcome de meta terminada pelo Lua
    (ponte / f"{slug}_outcomes.jsonl").write_text(json.dumps({
        "domain": "lab_dom",
        "state": "r1:7:2006:2013:1:4:1:2:1",
        "action": "HUNT:rat@4012,4027,7",
        "status": "COMPLETED",
        "reward": 3.5,
        "nextState": "r1:7:2006:2013:1:4:1:2:1",
        "allowed": [{"id": "HUNT:rat@4012,4027,7"}],
        "duration": 4.0,
        "terminal": False,
    }) + "\n", encoding="utf-8")

    # 3. Simula events.jsonl do servidor com ganho de XP e subida de nível
    (run_dir / "events.jsonl").write_text(
        json.dumps({"actor": ator, "event": "XP_CHANGED", "data": {"delta": 50, "xp": 100, "level": 2}}) + "\n",
        encoding="utf-8",
    )

    cb = CromeCerebro(seed=3)
    res = cb.sincronizar_ponte(raiz, ator=ator, agora=50.0)
    assert res["ativo"] is True
    assert res["resultados_lidos"] == 1
    assert res["decisao"]["action"] in ("HUNT:rat@4012,4027,7", "EXPLORE:32100,32220,7")
    assert (ponte / f"{slug}_decision.json").exists()
    assert (ponte / f"{slug}_q.tsv").exists()
    assert cb.humor() == "recorde"                      # subiu do nível 1 para o 2!

    # Carinho gera arquivo de feedback para o Lua ler
    cb.ensinar_humano(RECOMPENSA_CARINHO_META, tipo="carinho", agora=51.0)
    cb.sincronizar_ponte(raiz, ator=ator, agora=52.0)
    fb = (ponte / f"{slug}_feedback.tsv").read_text(encoding="utf-8")
    assert "CARINHO" in fb


# ============================================================
# 5. GEMINI COACH & ORDENS EM PORTUGUÊS
# ============================================================


def test_gemini_coach_ordem_local_portugues():
    from pestinha.core.gemini_coach import interpretar_ordem_local
    cands = [
        {"id": "HUNT:spider_north@32090,32200,7", "score": 3.0},
        {"id": "HUNT:rat_sewer@32097,32215,8", "score": 1.0},
    ]
    res = interpretar_ordem_local("fique nos ratos e fuja de spider", {"level": 1, "hp": 120, "maxHp": 150}, cands)
    assert res["regras"]["rat"] > 0
    assert res["regras"]["spider"] < 0
    assert res["meta_preferida"] == "HUNT:rat_sewer@32097,32215,8"
    assert res["abortar_atual"] is True


def test_crome_cerebro_aplica_conselho_ia():
    from pestinha.core.crome_cerebro import CromeCerebro
    from pestinha.core.gemini_coach import interpretar_ordem_local
    c = CromeCerebro(seed=42, epsilon=0.0)
    metas = [
        {"id": "HUNT:spider_north@32090,32200,7", "score": 2.0},
        {"id": "HUNT:rat_sewer@32097,32215,8", "score": 1.0},
    ]
    # Sem IA, escolhe spider porque tem prior maior (2.0 vs 1.0)
    escolhida1, _, _ = c.escolher_meta("S_TESTE", metas, explorar=False)
    assert escolhida1["id"].startswith("HUNT:spider")

    # Com ordem IA para focar em ratos e fugir de spider, muda a decisão para rat_sewer
    conselho = interpretar_ordem_local("foque nos ratos e fuja de spider", c.status_ator, c.ultimas_candidatas)
    c.aplicar_conselho_ia(conselho)
    escolhida2, _, _ = c.escolher_meta("S_TESTE", metas, explorar=False)
    assert escolhida2["id"] == "HUNT:rat_sewer@32097,32215,8"
    assert len(c.recompensa_humana_pendente) == 1
