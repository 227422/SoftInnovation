"""Read and validate administrator-owned source configuration."""
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

DEFAULT_REGISTRY=Path(__file__).parent/'data/runtime_registry.json'
CONTEST_REGISTRY = DEFAULT_REGISTRY.with_name('contest_sources_registry.json')


def load_registry(path=None):
    registry=json.loads(Path(path or DEFAULT_REGISTRY).read_text(encoding='utf-8'))
    if registry.get('schema_version')!='1.0' or not isinstance(registry.get('sources'),list):
        raise ValueError('来源清单版本或格式不支持')
    seen=set()
    for source in registry['sources']:
        source_id=source['source_id']
        if source_id in seen:
            raise ValueError('来源编号重复')
        seen.add(source_id)
        parsed=urlsplit(source['url'])
        if parsed.scheme not in ('https','http') or parsed.hostname not in source['allowed_hosts']:
            raise ValueError(f'来源链接与允许域名不一致：{source_id}')
        if source.get('article_url_pattern'):
            pattern=re.compile(source['article_url_pattern'])
            samples=source.get('sample_urls',[])
            if samples and not any(pattern.search(url) for url in samples):
                raise ValueError(f'文章规则不能匹配核验样本：{source_id}')
    return registry


def load_all_registries() -> dict:
    """Load the supported campus and official source lists as one sync snapshot."""
    campus = load_registry()
    official = load_registry(CONTEST_REGISTRY)
    units = campus['units'] + official['units']
    sources = campus['sources'] + official['sources']
    if len({unit['unit_id'] for unit in units}) != len(units):
        raise ValueError('来源单位编号重复')
    if len({source['source_id'] for source in sources}) != len(sources):
        raise ValueError('来源编号重复')
    official_ids = set()
    for unit in official['units']:
        if unit['unit_type'] != 'contest_official' or not unit['bound_contest_ids']:
            raise ValueError('官网来源单位必须绑定赛事')
        official_ids.add(unit['unit_id'])
    for source in official['sources']:
        if source['unit_id'] not in official_ids or source['school_id'] != campus['school_id']:
            raise ValueError('官网来源未绑定登记单位或部署学校')
    return campus | {'units': units, 'sources': sources}


def public_source(row):
    fields=('source_id','school_id','unit_id','name','url','channel_description','status','state',
            'content_access','last_attempt_at','last_success_at','next_check_at','last_error',
            'checks','history_status','history_mode','history_note','audited_at','notes')
    return {key:row.get(key) for key in fields}
