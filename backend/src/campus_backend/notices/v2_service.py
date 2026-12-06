"""Version-coherent cards and account state, using module 4's shared query rules."""
from urllib.parse import urlsplit
from ipaddress import ip_address

from campus_backend.core.errors import AppError
from campus_backend.subscriptions.query import notice_identity, notice_ref, select_page, student_visible
from campus_backend.subscriptions.service import subscription_eligible


def not_found():
    return AppError(404, 'notice_not_found', '未找到该通知')


def body_status(payload):
    status = payload.get('body_status')
    if status in ('full', 'complete'):
        return 'complete'
    return 'partial' if status == 'partial' else 'title_only'


def public_attachments(payload):
    attachments = []
    for asset in payload.get('assets', []):
        if asset.get('role') != 'attachment':
            continue
        error = asset.get('error')
        if isinstance(error, dict) and error.get('code') == 'blocked_url':
            continue
        url = asset.get('url')
        try:
            parsed = urlsplit(url) if isinstance(url, str) else None
            host = (parsed.hostname or '').lower().rstrip('.') if parsed else ''
            public = (parsed and parsed.scheme in ('http', 'https') and host
                      and not parsed.username and not parsed.password and parsed.port in (None, 80, 443))
            if public:
                try:
                    public = ip_address(host).is_global
                except ValueError:
                    public = ('.' in host and not host.endswith(('.localhost', '.local'))
                              and not all(part.isdigit() for part in host.split('.')))
        except ValueError:
            public = False
        if not public:
            continue
        # Never expose collector paths, extraction traces or internal error text.
        filename = str(asset.get('filename') or '').replace('\\', '/').rsplit('/', 1)[-1]
        attachments.append(dict(filename=filename, url=url,
            status='available' if asset.get('status') in ('downloaded', 'complete', 'available', 'success') else 'unavailable'))
    return attachments


class NoticeReader:
    def __init__(self, subscriptions, follows, reads):
        self.subscriptions, self.follows, self.reads = subscriptions, follows, reads
        self.profiles, self.questionnaires = subscriptions.profiles, subscriptions.questionnaires
        self.notices, self.decisions = subscriptions.notices, subscriptions.decisions
        self.clock = subscriptions.clock

    def identity(self, user_id):
        profile = self.profiles.get_profile(user_id)
        saved = self.questionnaires.get_questionnaire(user_id)
        return notice_identity(profile, user_id, saved.answers if saved else {})

    def visible_context(self, user_id, notice_id, *, identity=None, now=None):
        identity = self.identity(user_id) if identity is None else identity
        context = self.decisions.subscription_context(notice_id, now=now or self.clock())
        if context is None or not student_visible(context['decision'], identity, context['document']['payload'],
                                                  corrected=context['corrected']):
            raise not_found()
        return context

    def cards(self, user_id, refs, contexts, *, follow_states=None):
        ids = [ref['notice_id'] for ref in refs]
        follows = self.follows.starred(user_id, ids) if follow_states is None else follow_states
        reads = self.reads.states(user_id, ids)
        result = []
        for ref in refs:
            context = contexts[ref['notice_id']]
            payload = context['document']['payload']
            follow = follows.get(ref['notice_id']) or {}
            result.append({k:v for k,v in ref.items() if k != 'decision_version'} | dict(
                title=payload['title'], source_name=payload.get('source_name') or '',
                source_url=payload['source_url'], published_at=payload.get('published_at'),
                body_status=body_status(payload), updating=context['latest_version'] != ref['content_version'],
                starred=bool(follow.get('starred')), follow_version=follow.get('version', 0),
                read=reads.get(ref['notice_id'], False)))
        return result

    def page(self, user_id, *, view='subscribed', cursor=None, limit=20, category=None, q4_match=None, contest_badge=None):
        options = dict(cursor=cursor, limit=limit, category=category, q4_match=q4_match, contest_badge=contest_badge)
        if view == 'subscribed':
            # A correction/publication between the module handoff and card assembly
            # must reselect the page, including replacement items and its cursor.
            for attempt in range(3):
                page = (self.subscriptions.subscribed(user_id, **options) if attempt == 0 else
                        self.subscriptions.reselect_subscribed(user_id, **options))
                identity, now, contexts = self.identity(user_id), self.clock(), {}
                for ref in page['items']:
                    context = self.decisions.subscription_context(ref['notice_id'], now=now)
                    if (context is None or not subscription_eligible(context['decision'], identity, context['document']['payload'], now,
                                                                      corrected=context['corrected'])
                            or notice_ref(identity, context) != ref):
                        break
                    contexts[ref['notice_id']] = context
                else:
                    return dict(items=self.cards(user_id, page['items'], contexts), next_cursor=page['next_cursor'])
            raise AppError(503, 'notice_updating', '通知正在更新，请稍后重试')
        identity = self.identity(user_id)
        follow_states = self.follows.followed(user_id) if view == 'following' else None
        page, contexts, _ = select_page(self.notices, self.decisions, self.subscriptions.cursors, identity,
            now=self.clock(), view=view,
            eligible=lambda decision, identity, payload, now, corrected=False: student_visible(
                decision, identity, payload, corrected=corrected),
            only_ids=set(follow_states) if follow_states is not None else None, **options)
        return dict(items=self.cards(user_id, page['items'], contexts, follow_states=follow_states),
                    next_cursor=page['next_cursor'])

    def detail(self, user_id, notice_id):
        identity = self.identity(user_id)
        context = self.visible_context(user_id, notice_id, identity=identity)
        ref = notice_ref(identity, context)
        card = self.cards(user_id, [ref], {notice_id: context})[0]
        payload = context['document']['payload']
        content = payload.get('content') or ''
        if card['body_status'] == 'title_only':
            content = ''
        reason = None
        if not content:
            reason = '正文暂不可用，请查看官方原文'
        elif card['body_status'] == 'partial' or payload.get('access_reason') or context['document'].get('errors'):
            reason = '部分正文或附件暂不可用，请查看官方原文'
        return card | dict(content=content, assets=public_attachments(payload), access_reason=reason)

    def set_read(self, user_id, notice_id, read):
        with self.reads.transaction():
            self.visible_context(user_id, notice_id)
            return self.reads.set(user_id, notice_id, read, self.clock().timestamp())
