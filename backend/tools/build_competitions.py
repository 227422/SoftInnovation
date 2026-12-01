"""从《计算机学院--三类竞赛分类表单.xlsx》生成竞赛主表 JSON。

表格是人工维护的权威来源；这个脚本只做机械转换，不替人做判断：
编号、赛事名、方向、三个 Q4 列、综测认定依据原样保留，中文标注翻成
可判定的取值，别名与消歧规则单列在 ALIASES 里，便于人工校对。

    PYTHONPATH=src ./.venv/Scripts/python.exe tools/build_competitions.py
"""
import json
import re
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / '计算机学院--三类竞赛分类表单.xlsx'
TARGET = Path(__file__).resolve().parents[1] / 'src/campus_backend/classification/data/competitions.json'

# 别名用于在通知原文里认出赛事；同一个别名可能对应多个编号（校赛/国赛、
# 挑战杯大小挑、服务外包 A/B 类），此时用 requirement 里的条件消歧，
# 消不掉就保留竞赛主类、编号留空，不猜。
ALIASES = {
    'A02': {'aliases': ['ICPC', 'ACM-ICPC', '国际大学生程序设计竞赛']},
    'A06': {'aliases': ['蓝桥杯']},
    'A08': {'aliases': ['大学生软件创新大赛', '软件创新大赛'],
            'requirement': r'校级|校赛|校内|本校|中南大学'},
    'A09': {'aliases': ['全国大学生软件创新大赛', '软件创新大赛'],
            'requirement': r'全国'},
    'A11': {'aliases': ['信息安全竞赛'], 'requirement': r'作品赛|作品(?:类|赛)'},
    'A12': {'aliases': ['信息安全竞赛'], 'requirement': r'创新实践|实践能力|CTF|攻防'},
    'A13': {'aliases': ['华为ICT大赛', 'ICT大赛']},
    'A15': {'aliases': ['计算机设计大赛']},
    'AS01': {'aliases': ['中国软件杯', '软件杯']},
    'AS05': {'aliases': ['大数据挑战赛', '高校计算机大赛']},
    'C05': {'aliases': ['中国国际大学生创新大赛', '互联网+']},
    'C06': {'aliases': ['挑战杯'], 'requirement': r'大挑|课外学术科技作品|科技作品竞赛'},
    'C07': {'aliases': ['挑战杯', '升华杯'], 'requirement': r'小挑|创业计划'},
    'C10': {'aliases': ['服务外包创新创业大赛'], 'requirement': r'企业命题|A\s*类'},
    'C11': {'aliases': ['服务外包创新创业大赛'], 'requirement': r'创业实践|B\s*类'},
    'C14': {'aliases': ['中国机器人大赛', 'RoboCup', '机器人世界杯']},
    'C15': {'aliases': ['智能汽车竞赛']},
    'C16': {'aliases': ['工程实践与创新能力大赛']},
    'N03': {'aliases': ['嵌入式芯片与系统设计竞赛', '嵌入式芯片']},
    'N05': {'aliases': ['集成电路创新创业大赛']},
    'N07': {'aliases': ['机器人及人工智能大赛']},
    'B01': {'aliases': ['全国大学生英语竞赛', 'NECCS']},
    'B04': {'aliases': ['全国大学生数学竞赛', '大学生数学竞赛']},
    'C08': {'aliases': ['三创赛', '电子商务.{0,8}(?:创新创业|三创)']},
    'C12': {'aliases': ['商业精英挑战赛'], 'requirement': r'品牌策划'},
    'C01': {'aliases': ['数学建模竞赛', 'CUMCM', '数学建模']},
    'C03': {'aliases': ['统计建模']},
    'C04': {'aliases': ['市场调查与分析大赛', '正大杯']},
}

# 三个 Q4 列的中文标注翻成判定值。只有"纳入"算命中：
# "不优先""可考虑"不触发，"纳入｜限技术赛道"需要原文能证实当前赛道符合。
def benefit(raw):
    if raw.startswith('纳入'):
        return 'yes'
    return 'no'          # 不纳入 / 不优先 / 可考虑


def professional(raw):
    if raw.startswith('纳入'):
        return 'conditional' if '限技术赛道' in raw else 'yes'
    return 'no'


def policy(raw):
    """综测认定依据：只有当期综测口径明确列名的才算已核实。

    "综测待核：…推免旧目录明确列名" 这类要先按分号切开，不能因为后半句
    提到旧目录列名就当成已核实。
    """
    segment = re.split(r'[；;]', raw)[0]
    if segment.startswith('明确依据') or segment.startswith('综测明确列名'):
        return 'confirmed'
    if '明确列名' in segment and '待核' not in segment:
        return 'confirmed'
    return 'unverified'


def main():
    book = openpyxl.load_workbook(SOURCE, data_only=True)
    sheet = book['竞赛分类']
    rows = list(sheet.iter_rows(values_only=True))
    header = next(i for i, row in enumerate(rows) if row and row[0] == '编号')
    entries = []
    for row in rows[header + 1:]:
        if not row or not row[0]:
            continue
        cells = ['' if cell is None else str(cell).strip() for cell in row]
        code, name = cells[0], cells[1]
        base, _, stage = name.partition('—')
        extra = ALIASES.get(code) or {}
        aliases = extra.get('aliases') or [base]
        entries.append({
            'id': code,
            'name': name,
            'base_name': base.strip(),
            'stage': stage.strip() or None,
            'direction': cells[2],
            'labels': {'benefit': cells[3], 'professional': cells[4], 'broad': cells[5]},
            'matches': {'benefit': benefit(cells[3]),
                        'professional': professional(cells[4]),
                        'broad': benefit(cells[5])},
            'policy': policy(cells[9]),
            'policy_evidence': cells[9],
            'edition': cells[11],
            'sources': cells[12],
            'aliases': aliases,
            'requirement': extra.get('requirement'),
        })
    payload = {
        'schema': 'campus-competitions/1',
        'source': '计算机学院--三类竞赛分类表单.xlsx · 竞赛分类',
        'checked_at': '2026-11-29',
        'note': '仅保留综测或推免文件明确列名项目；公开旧目录列名不等于现届自动认可。',
        'entries': entries,
    }
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    hit = sum(1 for entry in entries if entry['policy'] == 'confirmed')
    print(f'写入 {TARGET.relative_to(ROOT)}：{len(entries)} 条赛事，已核实 {hit} 条')


if __name__ == '__main__':
    main()
