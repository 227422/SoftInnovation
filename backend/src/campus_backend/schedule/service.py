"""Read-only personalized schedules assembled from catalog and verified stored facts."""
from campus_backend.core.errors import AppError
from campus_backend.subscriptions.query import student_visible, time_key
from .catalog import competitions, entries_by_id
from .flame import BEIJING, as_datetime, days_left, flame_level, pending_nodes

CATEGORIES = ('benefit', 'professional', 'broad')
FLAME_ORDER = {'intense': 0, 'medium': 1, 'mild': 2, 'none': 3}


def categories_filter(value):
    if value is None:
        return None
    if value == '':
        return []
    result = value.split(',')
    if any(item not in CATEGORIES for item in result):
        raise AppError(422, 'validation_error', '日程偏好筛选无效')
    return list(dict.fromkeys(result))


class ScheduleService:
    def __init__(self, repository, notice_reader, *, clock):
        self.repository, self.notice_reader, self.clock = repository, notice_reader, clock

    def _context(self, user_id, now):
        identity = self.notice_reader.identity(user_id)
        snapshot = self.repository.snapshot()
        visible = {row['notice_id']: row for row in snapshot['contexts'] if
            student_visible(row['decision'], identity, row['payload'], corrected=row['corrected'])}
        nodes = []
        for node in snapshot['nodes']:
            notice_id = node['source_notice_id']
            if notice_id is None and node['source_origin'] == 'manual_override':
                nodes.append(node)
                continue
            context = visible.get(notice_id)
            if context is None:
                continue
            # Old-version evidence vanishes until this source's current version
            # verifies the same node. A saved decision correction also hides it.
            signature = [node.get(key) for key in ('contest_id','edition_key','track_key','stage_type',
                'source_notice_id','evidence_quote','start_at','end_at')]
            if context['synced_before'] and signature not in context['synced_keys']:
                continue
            nodes.append(node)
        nodes.extend(self.repository.visible_alternatives(visible.values(), nodes))
        return identity, snapshot, visible, nodes

    def _item(self, contest, snapshot, visible, nodes, now):
        contest_id = contest['contest_id']
        candidates = [node for node in nodes if node['contest_id'] == contest_id]
        upcoming_starts = [n for n in candidates if not n['end_at'] and n['start_at']
                           and as_datetime(n['start_at']) >= now]
        active_groups = {(n['edition_key'], n['track_key']) for n in pending_nodes(candidates, now) + upcoming_starts}
        live = [node for node in candidates if (node['edition_key'], node['track_key']) in active_groups]
        live.sort(key=lambda node: (as_datetime(node['end_at'] or node['start_at']).timestamp()
                                   if node.get('end_at') or node.get('start_at') else float('inf'),
                                   node['track_key'], node['stage_type']))
        pending = pending_nodes(live, now)
        upcoming = min(pending, key=lambda node: as_datetime(node['end_at'])) if pending else None
        source = ('live_llm' if any(node['priority_rank'] > 10 for node in live) else 'live_regex') \
            if live else 'historical_baseline'
        related_ids = {key for key, row in visible.items() if contest_id in row['contest_ids']}
        related_ids.update(node['source_notice_id'] for node in live if node['source_notice_id'] in visible)
        related = [visible[key] for key in related_ids]
        related.sort(key=lambda row: time_key(row['payload'].get('published_at'), row['notice_id']))
        schedule, policy = contest['schedule'], contest['policy']
        anchor = upcoming or min(upcoming_starts, key=lambda n: as_datetime(n['start_at']), default=None)
        edition = snapshot['editions'].get((contest_id, anchor['edition_key'], anchor['track_key'])) if anchor else None
        edition_label = anchor.get('edition_label') if anchor else None
        if edition_label is None and edition:
            edition_label = edition['edition_label']
        result = {key: contest[key] for key in ('contest_id','name','short_name','categories','stars',
                                               'tier','user_note','overview','registration_and_team')}
        result.update(policy=dict(status=policy['default_policy_status'],
            bonus_summary=policy['bonus_summary'], disclaimer=policy['disclaimer']),
            schedule_source=source, edition_label=edition_label,
            flame_level=flame_level(source, live, now),
            next_deadline_at=upcoming['end_at'] if upcoming else None,
            next_deadline_label=upcoming['stage'] if upcoming else None,
            days_until_deadline=days_left(upcoming['end_at'], now) if upcoming else None,
            primary_anchor_month=as_datetime(anchor['end_at'] or anchor['start_at']).month if anchor else schedule['anchor_month'],
            past_period_summary=schedule['past_period_summary'], key_nodes_summary=schedule['key_nodes_summary'],
            live_nodes=[{key: node[key] for key in ('stage','stage_type','track_key','start_at','end_at',
                         'source_origin','source_notice_id','evidence_quote')} | dict(
                is_active=bool(node['end_at'] and as_datetime(node['end_at']) >= now and
                    (not node['start_at'] or as_datetime(node['start_at']) <= now)),
                days_left=days_left(node['end_at'], now) if node['end_at'] else None) for node in live],
            typical_spans=schedule['typical_spans'],
            homepage_url=contest['official_sources']['homepage_url'],
            notice_board_url=contest['official_sources']['notice_board_url'],
            qq_groups=contest['archive_guide']['qq_groups'], tips=contest['archive_guide']['tips'],
            related_notice_count=len(related), latest_notice_id=related[0]['notice_id'] if related else None,
            related_post_count=snapshot['post_counts'].get(contest_id, 0))
        return result, related

    def page(self, user_id, *, categories=None, starred_only=False):
        selected = categories_filter(categories)
        now = self.clock().astimezone(BEIJING)
        identity, snapshot, visible, nodes = self._context(user_id, now)
        preferences = [key for key in identity['competition_preferences'] if key in CATEGORIES]
        applied = selected if selected is not None else (preferences or list(CATEGORIES))
        catalog = [contest for contest in competitions() if set(applied).intersection(contest['categories'])
                   and (not starred_only or contest['stars'] is not None)]
        items = [self._item(contest, snapshot, visible, nodes, now)[0] for contest in catalog]
        seqs = {contest['contest_id']: int(contest['seq']) for contest in catalog}
        items.sort(key=lambda item: ((item['primary_anchor_month']-now.month) % 12,
            FLAME_ORDER[item['flame_level']], -(item['stars'] or 0), seqs[item['contest_id']]))
        urgent = sorted((item for item in items if item['flame_level'] in ('intense','medium')),
                        key=lambda item: (as_datetime(item['next_deadline_at']), seqs[item['contest_id']]))
        return dict(as_of=now.isoformat(), user_preferences=preferences, categories_applied=applied,
                    urgent_items=[item['contest_id'] for item in urgent], items=items)

    def detail(self, user_id, contest_id):
        contest = entries_by_id().get(contest_id)
        if contest is None:
            raise AppError(404, 'contest_not_found', '未找到该赛事')
        now = self.clock().astimezone(BEIJING)
        _, snapshot, visible, nodes = self._context(user_id, now)
        item, related = self._item(contest, snapshot, visible, nodes, now)
        return item | dict(observed_history=contest['schedule']['observed_history'],
            archive_guide=contest['archive_guide'], related_notices=[dict(notice_id=row['notice_id'],
                title=row['payload']['title'], published_at=row['payload'].get('published_at'),
                source_name=row['payload'].get('source_name') or '', source_url=row['payload']['source_url'])
                for row in related[:5]])
