"""适用对象：把原文里的"面向谁"翻成交付契约里的 audience 数组。

契约里的每一项是一组同时满足的资格，组与组之间任意一组满足即可；某一项
为空数组表示官网明确对这一项不设限。因此这里有一条硬规矩：**没查清的
不能填空数组冒充全校可参加**——查不出对象就交 null 并写明原因。

学院、专业要换成目录编号而不是名称，所以映射不到目录的一律交 null，
不拿名字凑数。
"""
import json
import re
from functools import lru_cache
from pathlib import Path

from .simple_audiences import target_groups
from campus_backend.notice_decisions.audience import admission_year_values, grade_values

CATALOG_FILE = Path(__file__).resolve().parents[1] / 'catalog' / 'data' / 'csu.json'
RULES_VERSION = '1.1'
_DECLARED_IN_TITLE = re.compile(r'面向|针对|仅限|全体|全校|对象|范围|招生|招募|参赛要求')
_UNRESTRICTED = re.compile(r'全校|全体(?:在校)?(?:本科|研究生|本专科)?学生|所有(?:在校)?学生|在校学生均可')
_CLAUSE = re.compile(r'[。；;\n]')


@lru_cache(maxsize=1)
def _catalog():
    data = json.loads(CATALOG_FILE.read_text(encoding='utf-8'))
    colleges = {item['name']: item['id'] for item in data['colleges']}
    majors = {item['name']: item['id'] for item in data['majors']}
    return data['school']['id'], colleges, majors


def _map_college(name):
    _, colleges, _ = _catalog()
    if name in colleges:
        return colleges[name]
    # 原文常写简称或全称：双向包含且唯一时才算匹配。
    candidates = [key for key in colleges if key.endswith(name) or name.endswith(key)]
    return colleges[candidates[0]] if len(candidates) == 1 else None


def _map_major(name):
    _, _, majors = _catalog()
    if name in majors:
        return majors[name]
    candidates = [key for key in majors if key == name or (len(name) >= 4 and key.startswith(name))]
    return majors[candidates[0]] if len(candidates) == 1 else None


def _clauses(text):
    return [part.strip() for part in _CLAUSE.split(text or '') if part.strip()]


def _clause_groups(notice):
    """正文里的对象声明优先；标题只在出现明确的指向词时才看。"""
    groups = []
    for clause in _clauses(notice.get('content')):
        groups.extend(target_groups(clause))
    title = notice.get('title') or ''
    if _DECLARED_IN_TITLE.search(title):
        groups.extend(target_groups(title, title=True))
    return list(dict.fromkeys(groups))


def evaluate_audience(notice, *, school_id=None):
    """返回契约形状的 audience 与给人看的明细。"""
    school_id = school_id or _catalog()[0]
    if notice.get('body_status') == 'title_only':
        return {'audience': None, 'groups': [], 'reason': '只有标题，未取得对象信息',
                'warnings': [], 'rules_version': RULES_VERSION}

    groups = _clause_groups(notice)
    if not groups:
        if _UNRESTRICTED.search(notice.get('content') or '') or _UNRESTRICTED.search(notice.get('title') or ''):
            return {'audience': [{'school_id': school_id, 'college_ids': [], 'major_ids': [], 'grades': [],
                                 'admission_years': []}],
                    'groups': [], 'reason': '原文写明全校学生均可参加',
                    'warnings': [], 'rules_version': RULES_VERSION}
        return {'audience': None, 'groups': [], 'reason': '未找到明确的适用对象声明',
                'warnings': [], 'rules_version': RULES_VERSION}

    audience, detail, warnings = [], [], []
    for group in groups:
        college_ids, major_ids, major_name = [], [], None
        if group.college:
            mapped = _map_college(group.college)
            if mapped:
                college_ids.append(mapped)
            else:
                warnings.append(f'学院名称未在目录中匹配：{group.college}')
                return {'audience': None, 'groups': detail, 'rules_version': RULES_VERSION,
                        'reason': f'学院「{group.college}」未在目录中匹配，不能编造编号',
                        'warnings': list(dict.fromkeys(warnings))}
        if group.audience:
            mapped = _map_major(group.audience)
            if mapped:
                major_ids.append(mapped)
                major_name = group.audience
        population = group.audience or ''
        if re.search(r'\d{4}\s*届|毕业生|应届|往届', population):
            return {'audience': None, 'groups': detail, 'rules_version': RULES_VERSION,
                    'reason': '毕业届次不能当作入学年份或在读年级', 'warnings': warnings}
        grades = grade_values(population)
        admission_years = admission_year_values(population)
        detail.append({'audience': group.audience, 'college': group.college, 'major': major_name})
        audience.append({'school_id': school_id, 'college_ids': college_ids,
                         'major_ids': major_ids, 'grades': grades, 'admission_years': admission_years})
    unique = []
    for row in audience:
        if row not in unique:
            unique.append(row)
    # 有具体约束时，泛称的"全体本科生"这类组不再并列：组之间是"任意一组即可"，
    # 留着它会把学院/年级限制整体放宽成全校。
    dimensions = ('college_ids', 'major_ids', 'grades', 'admission_years')
    if any(any(row[key] for key in dimensions) for row in unique):
        unique = [row for row in unique if any(row[key] for key in dimensions)]
    return {'audience': unique, 'groups': detail, 'reason': '按原文对象声明解析',
            'warnings': list(dict.fromkeys(warnings)), 'rules_version': RULES_VERSION}
