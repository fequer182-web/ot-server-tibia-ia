from pathlib import Path
import argparse, json, subprocess, socket, time, datetime, shutil, csv, sys

w = Path(__file__).resolve().parent
m = json.loads((w / 'control.json').read_text(encoding='utf-8'))
_rt = Path(m.get('runtime', ''))
root = _rt if _rt.exists() and (_rt / 'data/crome_race').exists() else w.parent
d = root / 'data/crome_race'

a = argparse.ArgumentParser()
a.add_argument('--minutes', type=int, default=60)
a.add_argument('--unlimited', action='store_true')
a.add_argument('--until-level', type=int, default=None, help='Define meta de nivel opcional (se omitido, roda sem meta de nivel)')
a.add_argument('--no-level-goal', action='store_true', default=True, help='Desativa logout por meta de nivel (padrao)')
a.add_argument('--reset-level1', action='store_true', help='Reinicia todos os Crome para o nivel 1 (0 XP) no templo ao iniciar')
a.add_argument('--resume', action='store_true')
a.add_argument('--tibinha', type=str, default='Crome Novo 001',
               help='Nome do Crome controlado pelo Cerebro do Tibinha (ex.: "Crome Novo 001")')
a.add_argument('--stop', action='store_true')
a.add_argument('--report', action='store_true')
args = a.parse_args()


def label_grupo(variant):
    if variant == 'tibinha':
        return 'C Tibinha (Cerebro)'
    if variant == 'candidate':
        return 'B conhecimento'
    return 'A waypoints'


def report(run=None):
    p = d / 'leaderboard.json'
    if not p.exists():
        return
    try:
        b = json.loads(p.read_text(encoding='utf-8'))
    except json.JSONDecodeError:
        return
    rows = b.get('players', [])
    seconds = max(1, b.get('elapsedThisSegment', 0) / 1000)
    fields = ['name', 'variant', 'level', 'xp', 'hp', 'maxHp', 'money', 'deaths', 'goal', 'x', 'y', 'z', 'netXpThisRun', 'xpPerMinuteThisRun']
    normalized = []
    for row in rows:
        q = dict(row)
        q.update(row.get('position', {}))
        q['netXpThisRun'] = row.get('xp', 0) - row.get('baselineXp', 0)
        q['xpPerMinuteThisRun'] = round(q['netXpThisRun'] * 60 / seconds, 2)
        normalized.append(q)
    with (root / 'DADOS_50.csv').open('w', newline='', encoding='utf-8-sig') as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(normalized)
    import html
    table = ''.join(
        '<tr>' + ''.join(
            '<td>' + html.escape(str(v)) + '</td>'
            for v in (
                q['name'],
                label_grupo(q.get('variant')),
                q.get('level', 0),
                q.get('xp', 0),
                str(q.get('hp', 0)) + '/' + str(q.get('maxHp', 0)),
                q.get('deaths', 0),
                q.get('xpPerMinuteThisRun', 0),
                str(q.get('x', '?')) + ',' + str(q.get('y', '?')) + ',' + str(q.get('z', '?')),
                q.get('goal', 'NONE'),
            )
        ) + '</tr>'
        for q in normalized
    )
    gl = b.get('goalLevel', 0)
    meta_txt = 'Sem meta de nivel (continuo)' if (b.get('noLevelGoal') or not gl or gl >= 999) else f'Meta nivel {gl}'
    page = (
        '<meta charset="utf-8"><meta http-equiv="refresh" content="5"><title>Crome 50</title>'
        '<style>body{font:15px Segoe UI;background:#14232f;color:#eee;padding:24px}'
        'td,th{padding:8px;border-bottom:1px solid #456;text-align:left}'
        'table{width:100%;border-collapse:collapse}</style>'
        '<h1>Laboratorio: 50 jogadores internos</h1>'
        '<p>Grupos: A (waypoints), B (conhecimento) e C (Tibinha Cerebro). ' +
        meta_txt + '; ' +
        ('sem limite de tempo' if b.get('secondsLimit') == 0 else 'com limite de tempo') +
        '. Atualizado ' + datetime.datetime.now().strftime('%H:%M:%S') +
        ' | Controladores ativos: ' + str(b.get('active', 0)) +
        ' | Online: ' + str(b.get('online', '?')) +
        ' | Tempo desta rodada: ' + str(round(seconds)) + 's</p>'
        '<p>Cliente OTC: 127.0.0.1, login 7201, jogo 7202, protocolo 772. Use <b>/goto 1</b> (ou <b>/goto Crome Novo 001</b>) para acompanhar.</p>'
        '<table><tr>' + ''.join('<th>' + x + '</th>' for x in ('Nome', 'Grupo', 'Nivel', 'XP', 'HP', 'Mortes', 'XP/min rodada', 'Posicao', 'Meta')) +
        '</tr>' + table + '</table>'
    )
    (root / 'PAINEL_50.html').write_text(page, encoding='utf-8')
    if run:
        shutil.copy2(root / 'DADOS_50.csv', run / 'players_latest.csv')


if args.report:
    report()
    raise SystemExit
if args.stop:
    (d / 'STOP.flag').write_text('OPERATOR_STOP', encoding='utf-8')
    print('Parada solicitada; os jogadores serao salvos.')
    raise SystemExit
if not args.unlimited and not 1 <= args.minutes <= 1440:
    raise SystemExit('Use entre 1 e 1440 minutos.')
for port in m['ports']:
    try:
        with socket.socket() as s:
            s.bind(('127.0.0.1', port))
    except OSError:
        raise SystemExit('Laboratorio aberto ou porta ocupada. Consulte o painel.')

cfg = json.loads((w / 'config.json').read_text(encoding='utf-8'))
cfg['seconds'] = 0 if args.unlimited else args.minutes * 60
if args.until_level:
    cfg['goalLevel'] = args.until_level
    cfg['noLevelGoal'] = False
else:
    cfg['goalLevel'] = 999
    cfg['noLevelGoal'] = True

cfg['requireFreshAtBoot'] = False
if args.reset_level1:
    cfg['resetLevel1AtBoot'] = True
    (d / 'RESET_LEVEL1.flag').write_text('RESET_TO_LEVEL_1\n', encoding='utf-8')

if args.tibinha:
    alvos = [x.strip() for x in args.tibinha.split(',') if x.strip()]
    tib_map = {}
    for nome in alvos:
        tib_map[nome] = True
        if nome.startswith('Crome Novo '):
            tib_map[nome.replace('Crome Novo ', 'Crome ', 1)] = True
        elif nome.startswith('Crome '):
            tib_map[nome.replace('Crome ', 'Crome Novo ', 1)] = True
    cfg['tibinhaActors'] = tib_map
    for i, nome in enumerate(cfg.get('names', [])):
        if nome in cfg['tibinhaActors'] and i < len(cfg.get('groups', [])):
            cfg['groups'][i] = 'tibinha'

run = root / 'runs' / datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
run.mkdir(parents=True)
cfg['eventPath'] = run.relative_to(root).as_posix() + '/events.jsonl'


def lua(v):
    if v is None:
        return 'nil'
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=True)
    if isinstance(v, list):
        return '{' + ','.join(map(lua, v)) + '}'
    return '{' + ','.join('[' + lua(k) + ']=' + lua(x) for k, x in v.items()) + '}'


(d / 'config.lua').write_text('return ' + lua(cfg), encoding='utf-8')
(d / 'STOP.flag').unlink(missing_ok=True)
(run / 'metadata.json').write_text(json.dumps({
    'groups': cfg.get('groups', m['groups']),
    'arms': m['arms'],
    'rawQImported': False,
    'knowledgeTransfer': m['knowledgeTransfer'],
    'names': m['names'],
    'players': cfg['players'],
    'seconds': cfg['seconds'],
    'tibinhaActors': cfg.get('tibinhaActors', {}),
    'unlimited': cfg['seconds'] == 0,
    'goalLevel': cfg['goalLevel'],
    'noLevelGoal': cfg.get('noLevelGoal', True),
    'resetLevel1AtBoot': cfg.get('resetLevel1AtBoot', False),
    'controllerBuild': cfg.get('controllerBuild'),
    'xp': 'unchanged',
    'source': 'generation2-fresh50-waypoints-knowledge',
    'xpCurve': cfg.get('xpCurve'),
    'trainingRespawnMultiplier': cfg.get('trainingRespawnMultiplier', 1),
    'motionMode': cfg.get('motionMode', 'LEGACY_BUCKETED_STEP'),
    'experimentCondition': cfg.get('experimentCondition', 'NORMAL'),
    'infiniteFood': cfg.get('infiniteFood', False),
    'healthRegenMultiplier': cfg.get('healthRegenMultiplier', 1),
}, indent=2), encoding='utf-8')
log = run / 'server.log'
if sys.platform == 'win32':
    import ctypes
    ctypes.windll.kernel32.SetThreadExecutionState.argtypes = [ctypes.c_uint32]
    ctypes.windll.kernel32.SetThreadExecutionState.restype = ctypes.c_uint32
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
with log.open('wb') as out:
    p = subprocess.Popen([str(root / 'crome-internal-bot.exe')], cwd=root, stdout=out, stderr=subprocess.STDOUT,
                         creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    (w / 'process.json').write_text(json.dumps({'pid': p.pid, 'runtime': str(root), 'run': str(run)}), encoding='utf-8')
    print('LAB50_STARTED', p.pid, 'seconds', cfg['seconds'], 'noLevelGoal', cfg.get('noLevelGoal'), 'resetLevel1', cfg.get('resetLevel1AtBoot', False), flush=True)
    nextReport = time.monotonic() + 10
    deadline = None if cfg['seconds'] == 0 else time.monotonic() + cfg['seconds'] + 80
    try:
        while p.poll() is None and (deadline is None or time.monotonic() < deadline):
            if time.monotonic() > nextReport:
                nextReport = time.monotonic() + 5
                report(run)
            time.sleep(1)
    except KeyboardInterrupt:
        (d / 'STOP.flag').write_text('CONSOLE_INTERRUPT', encoding='utf-8')
    if p.poll() is None:
        (d / 'STOP.flag').write_text('SUPERVISOR_TIME_LIMIT', encoding='utf-8')
        try:
            p.wait(timeout=25)
        except subprocess.TimeoutExpired:
            p.terminate()
            p.wait(timeout=15)
            print('FORCED_STOP_OWN_LAB', flush=True)
    report(run)
    if (d / 'leaderboard.json').exists():
        shutil.copy2(d / 'leaderboard.json', run / 'leaderboard_final.json')
    print('LAB50_EXIT', p.returncode, flush=True)
if sys.platform == 'win32':
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
