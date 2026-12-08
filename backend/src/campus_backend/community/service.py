"""Community rules through storage ports; no ORM or persistence imports."""
from datetime import datetime, timezone
from functools import wraps
from uuid import uuid4

from campus_backend.core.errors import AppError
from campus_backend.notice_decisions.contests import is_known_contest
from campus_backend.schedule.catalog import legacy_names
from campus_backend.profile.service import require_complete_profile
from campus_backend.questionnaire.catalog import load_questionnaire_catalog
from campus_backend.questionnaire.projection import project
from campus_backend.questionnaire.schemas import UNICODE_WHITE_SPACE

from .associations import association_fields
from .cursor import CommunityCursor, fingerprint
from .ports import CommunityStore
from .ranking import DeterministicRanking, RankingStrategy, build_ranking_context
from .schemas import AVATAR_KEYS, clean_text

_AUTHOR_FIELDS = ('author_id', 'nickname', 'avatar_key', 'grade', 'education_stage', 'region_name')
_POST_FIELDS = ('post_id', 'body', 'topic_tags', 'post_type', 'notice_id', 'contest_id', 'status',
                'version', 'liked', 'like_count', 'bookmarked', 'bookmark_count', 'comment_count')


def missing():
    return AppError(404, 'community_not_found', '内容或用户不存在，或当前不可见')


def invalid(message):
    return AppError(422, 'validation_error', message)


def timestamp(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat()


def consistent_read(method):
    """One read snapshot for parent visibility, counts, previews and authors."""
    @wraps(method)
    def read(self, *args, **kwargs):
        with self.store.read_transaction():
            return method(self, *args, **kwargs)
    return read


class CommunityService:
    def __init__(self, store: CommunityStore, questionnaires=None, notice_reader=None, *, clock=None,
                 cursor_key=None, ranking: RankingStrategy | None = None):
        self.store = store
        self.questionnaires, self.notice_reader = questionnaires, notice_reader
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.cursors = CommunityCursor(cursor_key)
        self.ranking = ranking or DeterministicRanking()
        self.catalog = load_questionnaire_catalog()

    def _user(self, user_id):
        user = self.store.get_user(user_id)
        if user is None:
            raise missing()
        return user

    def _author(self, user_id):
        user = self._user(user_id)
        result = {key: user.get(key) for key in _AUTHOR_FIELDS}
        result['nickname'] = (user.get('nickname') or '').strip(UNICODE_WHITE_SPACE) or '校园同学'
        return result

    @consistent_read
    def public_profile(self, user_id):
        user = self._user(user_id)
        return dict(nickname=user['nickname'], avatar_key=user['avatar_key'], available_avatar_keys=list(AVATAR_KEYS))

    def update_public_profile(self, user_id, payload):
        with self.store.transaction():
            self._user(user_id)
            self.store.update_public_profile(user_id, payload.model_dump(exclude_unset=True))
            return self.public_profile(user_id)

    def _visible_post(self, post_id, viewer):
        post = self.store.get_post(post_id, viewer)
        if post is None or post['status'] != 'visible':
            raise missing()
        return post

    def _visible_comment(self, comment_id, viewer, post_id=None):
        comment = self.store.get_comment(comment_id)
        if (comment is None or comment['status'] != 'visible'
                or (post_id is not None and comment['post_id'] != post_id)):
            raise missing()
        self._visible_post(comment['post_id'], viewer)
        return comment

    @staticmethod
    def _owned(row, user_id):
        if row['author_id'] != user_id:
            raise AppError(403, 'not_author', '只能修改或撤回自己发布的内容')

    def _post_view(self, row, viewer, *, preview=False, associations=None):
        result = {key: row[key] for key in _POST_FIELDS}
        result.update(author=self._author(row['author_id']), created_at=timestamp(row['created_at']))
        result.update(association_fields(row, viewer, self.notice_reader) if associations is None else associations)
        if preview:
            comments = sorted((comment for comment in self.store.list_comments(row['post_id'])
                               if comment['status'] == 'visible'),
                              key=lambda comment: (-comment['created_at'], comment['comment_id']))[:2]
            result['preview_comments'] = [dict(comment_id=comment['comment_id'], author_id=comment['author_id'],
                nickname=self._author(comment['author_id'])['nickname'], body=comment['body'],
                created_at=timestamp(comment['created_at']))
                for comment in comments]
        return result

    def _comment_view(self, row):
        reply = self.store.get_comment(row['reply_to_comment_id']) if row['reply_to_comment_id'] else None
        reply_nickname = (self._author(reply['author_id'])['nickname'] if reply is not None
                          and reply['status'] == 'visible' and reply['post_id'] == row['post_id'] else None)
        return dict(comment_id=row['comment_id'], post_id=row['post_id'], author=self._author(row['author_id']),
                    body=row['body'], status=row['status'], created_at=timestamp(row['created_at']),
                    reply_to_comment_id=row['reply_to_comment_id'], reply_to_nickname=reply_nickname)

    def _replay(self, user_id, scope, key, body):
        if not isinstance(key, str) or not 8 <= len(key) <= 128:
            raise invalid('Idempotency-Key 长度须为 8–128')
        digest = fingerprint(body)
        replay = self.store.get_replay(user_id, scope, key)
        if replay is not None and replay['request_hash'] != digest:
            raise AppError(409, 'key_payload_conflict', '该提交标识已用于其他内容，请使用新的提交标识')
        return digest, replay['result'] if replay is not None else None

    def create_post(self, user_id, payload, key):
        body = payload.model_dump()
        with self.store.transaction():
            require_complete_profile(self.store.get_profile(user_id))
            digest, replay = self._replay(user_id, 'posts', key, body)
            if replay is not None:
                self._visible_post(replay['post_id'], user_id)
                # Old replay JSON can contain a now-private title or lack these fields.
                return replay | association_fields(replay, user_id, self.notice_reader)
            if body['contest_id'] is not None and not is_known_contest(body['contest_id']):
                raise invalid('赛事编号不在现有竞赛目录中')
            if body['notice_id'] is not None:
                if self.notice_reader is None:
                    raise missing()
                self.notice_reader.visible_context(user_id, body['notice_id'])
            post_id = str(uuid4())
            self.store.add_post(dict(post_id=post_id, author_id=user_id, **body,
                                     status='visible', version=1, created_at=self.clock().timestamp()))
            result = self._post_view(self._visible_post(post_id, user_id), user_id)
            self.store.put_replay(user_id, 'posts', key, digest, result)
            return result

    def update_post(self, user_id, post_id, payload):
        with self.store.transaction():
            row = self._visible_post(post_id, user_id)
            self._owned(row, user_id)
            changes = payload.model_dump(exclude_unset=True)
            version = changes.pop('expected_version')
            if row['version'] != version:
                raise AppError(409, 'version_conflict', '帖子已更新，请重新读取后再保存')
            if all(row[field] == value for field, value in changes.items()):
                return self._post_view(row, user_id)
            if not self.store.update_post(post_id, changes, version):
                raise AppError(409, 'version_conflict', '帖子已更新，请重新读取后再保存')
            return self._post_view(self._visible_post(post_id, user_id), user_id)

    def delete_post(self, user_id, post_id):
        with self.store.transaction():
            row = self.store.get_post(post_id, user_id)
            if row is None or (row['status'] != 'visible' and row['author_id'] != user_id):
                raise missing()
            self._owned(row, user_id)
            self.store.set_post_status(post_id, 'removed')

    @consistent_read
    def detail(self, user_id, post_id):
        return self._post_view(self._visible_post(post_id, user_id), user_id)

    def _preferences(self, user_id):
        saved = self.questionnaires.get_questionnaire(user_id) if self.questionnaires else None
        return project(self.catalog, saved.answers if saved else {}, {'user_id': user_id})['for_community']

    @consistent_read
    def page(self, user_id, *, sort='recommended', topic_tag=None, post_type=None, notice_id=None,
             contest_id=None, following_only=False, bookmarked_only=False, author_id=None, q=None,
             cursor=None, limit=20):
        if sort not in ('recommended', 'latest') or not 1 <= limit <= 50:
            raise invalid('排序或分页大小无效')
        if topic_tag is not None and topic_tag not in self.catalog.catalogs['topic_tags']:
            raise invalid('话题不存在')
        if post_type is not None and post_type not in ('help', 'answer'):
            raise invalid('内容类型无效')
        if contest_id is not None and not (is_known_contest(contest_id) or contest_id in legacy_names()):
            raise invalid('赛事编号不在现有竞赛目录中')
        if q is not None:
            try:
                q = clean_text(q, 0, 50).casefold() or None
            except ValueError:
                raise invalid('关键词最多 50 个 Unicode 码点') from None
        filters = dict(sort=sort, topic_tag=topic_tag, post_type=post_type, notice_id=notice_id,
                       contest_id=contest_id, following_only=following_only, bookmarked_only=bookmarked_only,
                       author_id=author_id, q=q)
        preferences = self._preferences(user_id)
        query = fingerprint(dict(user_id=user_id, resource='posts', preferences=preferences, **filters))
        previous = self.cursors.decode(cursor, query) if cursor is not None else None
        as_of = previous['as_of'] if previous else int(self.clock().timestamp())
        following = self.store.following_ids(user_id) if following_only or sort == 'recommended' else set()
        visible = self.store.list_posts(user_id)
        rows = [row for row in visible
                if (previous is None or row['sequence'] <= previous['boundary'])
                and (notice_id is None or notice_id == row['notice_id'])
                and (contest_id is None or contest_id == row['contest_id'])
                and (author_id is None or author_id == row['author_id'])
                and (topic_tag is None or topic_tag in row['topic_tags'])
                and (post_type is None or post_type == row['post_type'])
                and (q is None or q in row['body'].casefold())
                and (not following_only or row['author_id'] in following)
                and (not bookmarked_only or row['bookmarked'])]
        associations = {}
        ranking_context = preferences
        if sort == 'recommended':
            associations = {row['post_id']: association_fields(row, user_id, self.notice_reader) for row in rows}
            rows = [row | associations[row['post_id']] for row in rows]
            # Compute diversity over the whole bounded candidate set, before last-key paging.
            authors = {author_id: self._user(author_id) for author_id in {row['author_id'] for row in rows}}
            ranking_context = build_ranking_context(rows, preferences, as_of=as_of, interactions=visible,
                following_ids=following, reader=self._user(user_id), authors=authors)
        items, next_cursor = self.cursors.page(rows, query, limit, cursor,
                                              as_of=as_of, key=lambda row: self.ranking.key(row, sort, ranking_context))
        return dict(items=[self._post_view(row, user_id, preview=True, associations=associations.get(row['post_id']))
                           for row in items], next_cursor=next_cursor)

    def create_comment(self, user_id, post_id, payload, key):
        body, scope = payload.model_dump(), f'comments:{post_id}'
        with self.store.transaction():
            require_complete_profile(self.store.get_profile(user_id))
            self._visible_post(post_id, user_id)
            digest, replay = self._replay(user_id, scope, key, body)
            if replay is not None:
                self._visible_comment(replay['comment_id'], user_id, post_id)
                # A removed reply must not reappear via an old replay nickname.
                reply_id = replay.get('reply_to_comment_id')
                reply = self.store.get_comment(reply_id) if reply_id else None
                if reply is None or reply['status'] != 'visible':
                    replay = replay | {'reply_to_nickname': None}
                return replay
            if body['reply_to_comment_id'] is not None:
                self._visible_comment(body['reply_to_comment_id'], user_id, post_id)
            comment_id = str(uuid4())
            self.store.add_comment(dict(comment_id=comment_id, post_id=post_id, author_id=user_id, **body,
                                        status='visible', created_at=self.clock().timestamp()))
            result = self._comment_view(self._visible_comment(comment_id, user_id, post_id))
            self.store.put_replay(user_id, scope, key, digest, result)
            return result

    @consistent_read
    def comments(self, user_id, post_id, *, limit=10, cursor=None):
        self._visible_post(post_id, user_id)
        if not 1 <= limit <= 50:
            raise invalid('分页大小须为 1–50')
        query = fingerprint(dict(user_id=user_id, resource='comments', post_id=post_id, sort='oldest'))
        rows = sorted((row for row in self.store.list_comments(post_id) if row['status'] == 'visible'),
                      key=lambda row: (row['created_at'], row['comment_id']))
        items, next_cursor = self.cursors.page(rows, query, limit, cursor,
                                              as_of=int(self.clock().timestamp()),
                                              key=lambda row: (row['created_at'], row['comment_id']))
        return dict(items=[self._comment_view(row) for row in items], next_cursor=next_cursor)

    def delete_comment(self, user_id, comment_id):
        with self.store.transaction():
            row = self.store.get_comment(comment_id)
            if row is None or (row['status'] != 'visible' and row['author_id'] != user_id):
                raise missing()
            self._visible_post(row['post_id'], user_id)
            self._owned(row, user_id)
            self.store.set_comment_status(comment_id, 'removed')

    def set_like(self, user_id, post_id, liked):
        with self.store.transaction():
            self._visible_post(post_id, user_id)
            self.store.set_like(user_id, post_id, liked)
            row = self._visible_post(post_id, user_id)
            return dict(post_id=post_id, liked=row['liked'], like_count=row['like_count'])

    def set_bookmark(self, user_id, post_id, bookmarked):
        with self.store.transaction():
            self._visible_post(post_id, user_id)
            self.store.set_bookmark(user_id, post_id, bookmarked)
            row = self._visible_post(post_id, user_id)
            return dict(post_id=post_id, bookmarked=row['bookmarked'], bookmark_count=row['bookmark_count'])

    def _target(self, target_type, target_id, viewer):
        return (self._visible_post(target_id, viewer) if target_type == 'post'
                else self._visible_comment(target_id, viewer))

    def report(self, user_id, payload, key):
        body = payload.model_dump()
        with self.store.transaction():
            self._target(body['target_type'], body['target_id'], user_id)
            digest, replay = self._replay(user_id, 'reports', key, body)
            if replay is not None:
                return replay
            report = self.store.find_open_report(user_id, body['target_type'], body['target_id'])
            if report is None:
                report = dict(report_id=str(uuid4()), reporter_id=user_id, **body,
                              status='open', created_at=self.clock().timestamp())
                self.store.add_report(report)
            result = dict(report_id=report['report_id'], status='open')
            self.store.put_replay(user_id, 'reports', key, digest, result)
            return result

    @consistent_read
    def user_page(self, viewer, user_id):
        user = self._user(user_id)
        return self._author(user_id) | self.store.user_counts(user_id) | dict(
            signature=user['signature'], is_following=user_id in self.store.following_ids(viewer),
            is_self=viewer == user_id)

    def set_follow(self, user_id, target_user_id, following):
        with self.store.transaction():
            self._user(target_user_id)
            if user_id == target_user_id:
                raise invalid('不能关注自己')
            self.store.set_follow(user_id, target_user_id, following)
            return dict(user_id=target_user_id, following=following,
                        follower_count=self.store.user_counts(target_user_id)['follower_count'])

    def moderate_report(self, report_id, action='remove', *, moderator_id, reason, expected_version):
        """Trusted module 7 port only; HTTP callers cannot invoke moderation.

        Module 7 authenticates its maintainer before calling. Keep never revives a
        withdrawal. The report stores who decided, why, and when, in the same tx.
        """
        if action not in ('remove', 'keep') or not isinstance(moderator_id, str) or not moderator_id.strip():
            raise invalid('审核动作或操作人无效')
        if type(expected_version) is not int or expected_version < 1:
            raise invalid('审核版本须为正整数')
        if not isinstance(reason, str):
            raise invalid('审核理由须为 1–200 码点')
        try:
            reason = clean_text(reason, 1, 200)
        except ValueError:
            raise invalid('审核理由须为 1–200 码点') from None
        with self.store.transaction():
            report = self.store.get_report(report_id)
            if report is None:
                raise missing()
            if report['version'] != expected_version:
                raise AppError(409, 'version_conflict', '举报已更新，请重新读取后再处理')
            if report['status'] != 'open':
                if report['action'] == action:
                    return report
                raise AppError(409, 'report_resolved', '该举报已处理')
            if action == 'remove':
                if report['target_type'] == 'post':
                    self.store.set_post_status(report['target_id'], 'removed')
                else:
                    self.store.set_comment_status(report['target_id'], 'removed')
            if not self.store.resolve_report(report_id, action, moderator_id, reason, self.clock().timestamp(),
                                             expected_version=expected_version, change_id=str(uuid4())):
                raise AppError(409, 'version_conflict', '举报已更新，请重新读取后再处理')
            return self.store.get_report(report_id)
