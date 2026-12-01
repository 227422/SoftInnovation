"""竞赛主表：加载表格、在原文里认出赛事与赛道。

主表由 `tools/build_competitions.py` 从学院那张 Excel 生成，本模块只做两件事：
认出通知讲的是哪一行，以及按 Q4 三列给出方向命中。认不出或认出多行就
不猜——保留竞赛主类、编号留空，让维护者决定。
"""
import json
import re
from functools import lru_cache
from pathlib import Path

TABLE_VERSION = '1.0'
DATA_FILE = Path(__file__).with_name('data') / 'competitions.json'
# 表里写"纳入｜限技术赛道"的，要原文能证实当前赛道属于技术方向才算命中。
_TECHNICAL = re.compile(
    r'软件|程序|算法|编程|代码|系统|开发|数据|人工智能|AI|机器学习|网络安全|信息安全|'
    r'嵌入式|集成电路|芯片|机器人|仿真|建模|视觉|平台|应用开发|技术',
    re.I)


@lru_cache(maxsize=1)
def _table():
    return json.loads(DATA_FILE.read_text(encoding='utf-8'))


def entries():
    """主表全部行，按表格顺序。"""
    return _table()['entries']


def entries_by_id():
    return {entry['id']: entry for entry in entries()}


def _hits(text):
    found = []
    for entry in entries():
        for alias in entry['aliases']:
            match = re.search(alias, text, re.I)
            if match:
                found.append((entry, alias, match.start()))
                break
    return found


def _technical(text):
    return bool(_TECHNICAL.search(text))


def directions(entry, text):
    """按 Q4 三列给出方向命中，未核定的认定不产生方向。

    "不优先""可考虑"不触发；"限技术赛道"需要原文证实赛道后才能命中。
    """
    if entry['policy'] != 'confirmed':
        return []
    matches = []
    if entry['matches']['benefit'] == 'yes':
        matches.append('benefit')
    professional = entry['matches']['professional']
    if professional == 'yes' or (professional == 'conditional' and _technical(text)):
        matches.append('professional')
    if entry['matches']['broad'] == 'yes':
        matches.append('broad')
    return matches


def recognize(title, content=''):
    """在标题里认出赛事。

    只看标题：正文里提到某赛事，多半是把它当加分依据、往届战绩或材料清单，
    拿它定编号会把奖学金评定认成数学建模竞赛。标题没写就往正文找，等于
    自找误判，所以不做。
    """
    title = title or ''
    text = f'{title}\n{(content or "")[:4000]}'
    hits = _hits(title)
    if not hits:
        listed = bool(re.search(r'竞赛|比赛|大赛|赛事', title))
        return {'status': 'unlisted' if listed else 'unknown', 'contest_id': None, 'candidates': [],
                'policy': 'not_applicable', 'matches': [], 'table_version': TABLE_VERSION,
                'reason': '标题提到赛事，但主表没有对应行' if listed else '标题未出现主表内赛事名称'}
    in_title = {entry['id'] for entry, _, _ in hits if _in_hits_title(entry, title)}
    pool = [hit for hit in hits if hit[0]['id'] in in_title] or hits
    ids = [entry['id'] for entry, _, _ in pool]
    if len(set(ids)) > 1:
        narrowed = [hit for hit in pool
                    if not hit[0]['requirement'] or re.search(hit[0]['requirement'], text)]
        if len({entry['id'] for entry, _, _ in narrowed}) == 1:
            pool = narrowed
        elif not narrowed:
            # 谁都没给出可区分的阶段，只能承认分不清——不靠位置硬猜。
            candidates = sorted({entry['id'] for entry, _, _ in pool})
            return {'status': 'ambiguous', 'contest_id': None, 'candidates': candidates,
                    'policy': 'unverified', 'matches': [], 'table_version': TABLE_VERSION,
                    'reason': '命中多个表内行，原文未给出可区分的赛道或阶段'}
        else:
            # 标题里"校赛暨国赛选拔赛"这种并列，先出现的那个才是本次事项的主体。
            first = _first_in_title(narrowed, title)
            if first:
                pool = [hit for hit in narrowed if hit[0]['id'] == first]
            else:
                candidates = sorted({entry['id'] for entry, _, _ in narrowed})
                return {'status': 'ambiguous', 'contest_id': None, 'candidates': candidates,
                        'policy': 'unverified', 'matches': [], 'table_version': TABLE_VERSION,
                        'reason': '命中多个表内行，原文未给出可区分的赛道或阶段'}
    entry = pool[0][0]
    if entry['requirement'] and not re.search(entry['requirement'], text):
        # 主表只收了该赛事的某一赛道/阶段，本通知说的不是那一个。
        return {'status': 'unlisted', 'contest_id': None, 'candidates': [entry['id']],
                'policy': 'not_applicable', 'matches': [], 'table_version': TABLE_VERSION,
                'reason': f'主表 {entry["id"]} 只覆盖该赛事的特定赛道或阶段，本通知不匹配'}
    return {'status': 'matched', 'contest_id': entry['id'], 'candidates': [entry['id']],
            'policy': entry['policy'], 'matches': directions(entry, text),
            'name': entry['name'], 'edition': entry['edition'], 'table_version': TABLE_VERSION,
            'reason': f'命中主表 {entry["id"]}：{entry["name"]}'}


def _in_hits_title(entry, title):
    return any(re.search(alias, title, re.I) for alias in entry['aliases'])


def _first_in_title(hits, title):
    """标题里最早出现的那个编号；并列或都没出现在标题里就返回 None。"""
    positions = {}
    for entry, alias, _ in hits:
        for pattern in entry['aliases']:
            match = re.search(pattern, title, re.I)
            if match:
                positions.setdefault(entry['id'], match.start())
                break
    if not positions:
        return None
    ordered = sorted(positions.items(), key=lambda item: item[1])
    if len(ordered) > 1 and ordered[0][1] == ordered[1][1]:
        return None
    return ordered[0][0]
