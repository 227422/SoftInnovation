"""Local rule replay refreshes snapshots without recollection or user-state writes."""
from copy import deepcopy
from datetime import datetime, timezone

from campus_backend.classification.service import analyze_document
from campus_backend.core.artifacts import make_artifact
from campus_backend.notice_decisions.persistence.models import DecisionRow
from campus_backend.notices.persistence.models import Notice, NoticeVersion
from campus_backend.notices.persistence.repository import SQLAlchemyNoticeStore

NOW = datetime(2026, 12, 6, 1, tzinfo=timezone.utc)


def seed(app, key='old', *, corrected=False):
    payload = dict(title='教职工集中体检安排', source_id='csu-zgyy-test',
                   school_id='csu', source_url='https://zgyy.csu.edu.cn/test',
                   published_at='2026-12-05', body_status='complete',
                   content='本次体检仅面向在职教职工。请各单位安排工作人员登记个人信息，'
                           '按照统一的体检批次办理相关手续。具体检查项目由医院负责解释，'
                           '参检人员请携带工作证到指定地点完成身份核验。')
    doc = make_artifact('document', key, 'v1', payload, now=NOW)
    store = SQLAlchemyNoticeStore(app.state.session_factory)
    store.save_raw(make_artifact('raw', key, 'v1', payload, now=NOW), NOW)
    store.publish(doc, analyze_document(doc, now=NOW), NOW)
    with app.state.session_factory.begin() as db:
        row = db.get(DecisionRow, (key, 'v1'))
        row.decision = row.decision | {'admission': 'eligible', 'category': 'daily',
                                      'reason': '旧宽松规则', 'version': 4}
        row.topic = ['eligible', 'daily', '旧宽松规则', ['title']]
        row.corrected = corrected
        version = db.get(NoticeVersion, (key, 'v1'))
        analysis = deepcopy(version.analysis)
        analysis['payload']['admission']['status'] = 'eligible'
        analysis['payload']['lifecycle']['admitted'] = True
        analysis['payload']['visibility']['visible'] = True
        version.analysis = analysis
    return store


def snapshot(app, key='old'):
    with app.state.session_factory() as db:
        n = db.get(Notice, key)
        v = db.get(NoticeVersion, (key, 'v1'))
        d = db.get(DecisionRow, (key, 'v1'))
        return deepcopy(dict(raw=v.raw, document=v.document, analysis=v.analysis,
                             processed=v.processed_at, first=n.first_seen_at,
                             current=n.current_version, latest=n.latest_version,
                             decision=d.decision, topic=d.topic, corrected=d.corrected))


def test_rejudge_recomputes_old_topic_and_legacy_admission_without_recollection(app):
    from campus_backend.notice_decisions.persistence.rejudge import rejudge_current
    seed(app)
    before = snapshot(app)
    result = rejudge_current(app.state.session_factory, now=NOW)
    after = snapshot(app)
    assert result['changed'] == 1
    assert after['decision']['admission'] == 'excluded'
    assert after['decision']['version'] == 5
    assert after['topic'][0] == 'excluded'
    assert after['analysis']['payload']['admission']['status'] == 'excluded'
    assert after['analysis']['payload']['lifecycle']['admitted'] is False
    assert after['analysis']['payload']['visibility']['visible'] is False
    for key in ('raw', 'document', 'processed', 'first', 'current', 'latest'):
        assert after[key] == before[key]
    assert rejudge_current(app.state.session_factory, now=NOW)['changed'] == 0
    assert snapshot(app) == after


def test_dry_run_reports_changes_without_writing_and_supports_selection(app):
    from campus_backend.notice_decisions.persistence.rejudge import rejudge_current
    seed(app)
    seed(app, 'other')
    before = snapshot(app)
    result = rejudge_current(app.state.session_factory, now=NOW, dry_run=True, notice_ids=['old'])
    assert result['dry_run'] is True
    assert result['scanned'] == result['changed'] == 1
    assert snapshot(app) == before
    assert snapshot(app, 'other')['decision']['version'] == 4


def test_rejudge_skips_manual_corrections_and_historical_versions(app):
    from campus_backend.notice_decisions.persistence.rejudge import rejudge_current
    seed(app, corrected=True)
    before = snapshot(app)
    with app.state.session_factory.begin() as db:
        version = db.get(NoticeVersion, ('old', 'v1'))
        old_doc = deepcopy(version.document)
        old_doc['content_version'] = 'v0'
        db.add(NoticeVersion(notice_id='old', content_version='v0', raw=old_doc,
                             document=old_doc, analysis=version.analysis, created_at=0))
    result = rejudge_current(app.state.session_factory, now=NOW)
    assert result['skipped_corrected'] == 1
    assert result['changed'] == 0
    assert snapshot(app) == before
    with app.state.session_factory() as db:
        assert db.get(DecisionRow, ('old', 'v0')) is None


def test_rejudge_cli_defaults_to_rules_even_when_model_backend_is_configured(app, monkeypatch, capsys):
    import json
    from campus_backend.notice_decisions.__main__ import main
    seed(app)
    monkeypatch.setenv('CAMPUS_DATABASE_URL', str(app.state.engine.url))
    monkeypatch.setenv('CAMPUS_NOTICE_TOPICS', 'cascade')
    main(['rejudge', '--dry-run', '--notice-id', 'old', '--at', NOW.isoformat()])
    result = json.loads(capsys.readouterr().out)
    assert result['changed'] == 1
    assert result['backend'] == 'rules'
    assert snapshot(app)['decision']['version'] == 4
    main(['rejudge', '--notice-id', 'old', '--at', NOW.isoformat()])
    assert json.loads(capsys.readouterr().out)['changed'] == 1
    assert snapshot(app)['decision']['admission'] == 'excluded'


def test_rejudge_preserves_read_follow_and_contest_policy(app):
    from campus_backend.auth.persistence.models import User
    from campus_backend.follows.persistence.models import NoticeFollow
    from campus_backend.notices.persistence.models import NoticeRead
    from campus_backend.notice_decisions.persistence.models import PolicyRow
    from campus_backend.notice_decisions.persistence.rejudge import rejudge_current
    seed(app)
    policy = dict(contest_id='C01', edition='2026', basis='comprehensive_assessment',
                  policy_status='unverified', source_url=None, reason='待核')
    with app.state.session_factory.begin() as db:
        db.add(User(id='rejudge-user', email='rejudge@example.test', password_hash='test-only', created_at=0))
        db.flush()
        db.add(NoticeFollow(user_id='rejudge-user', notice_id='old', starred=True,
                            version=7, followed_at=1, updated_at=2))
        db.add(NoticeRead(user_id='rejudge-user', notice_id='old', read=True, updated_at=3))
        db.add(PolicyRow(contest_id='C01', edition='2026', basis_key='comprehensive_assessment',
                         version=8, record=policy))
    rejudge_current(app.state.session_factory, now=NOW)
    with app.state.session_factory() as db:
        follow = db.get(NoticeFollow, ('rejudge-user', 'old'))
        read = db.get(NoticeRead, ('rejudge-user', 'old'))
        saved = db.get(PolicyRow, ('C01', '2026', 'comprehensive_assessment'))
        assert (follow.starred, follow.version, follow.followed_at, follow.updated_at) == (True, 7, 1, 2)
        assert (read.read, read.updated_at) == (True, 3)
        assert (saved.record, saved.version) == (policy, 8)


def test_rejudge_creates_missing_pre_migration_decision(app):
    from campus_backend.notice_decisions.persistence.rejudge import rejudge_current
    seed(app)
    with app.state.session_factory.begin() as db:
        db.delete(db.get(DecisionRow, ('old', 'v1')))
    assert rejudge_current(app.state.session_factory, now=NOW)['changed'] == 1
    assert snapshot(app)['decision']['version'] == 1


def test_rejudge_does_not_overwrite_new_manual_correction(app, monkeypatch):
    from campus_backend.notice_decisions.persistence import rejudge
    seed(app)
    infer = rejudge.infer_topics
    def concurrent_correction(documents, **kwargs):
        result = infer(documents, **kwargs)
        with app.state.session_factory.begin() as db:
            row = db.get(DecisionRow, ('old', 'v1'))
            row.corrected = True
            row.decision = row.decision | {'reason': '刚刚人工复核', 'version': 5}
        return result
    monkeypatch.setattr(rejudge, 'infer_topics', concurrent_correction)
    result = rejudge.rejudge_current(app.state.session_factory, now=NOW)
    assert result['skipped_corrected'] == 1
    assert snapshot(app)['decision']['reason'] == '刚刚人工复核'


def test_rejudge_keeps_original_admission_time_for_competition_retention(app):
    from campus_backend.notice_decisions.persistence.rejudge import rejudge_current
    admitted = datetime.fromisoformat('2026-09-30T12:00:00+08:00')
    later = datetime.fromisoformat('2026-10-05T12:00:00+08:00')
    payload = dict(title='全国大学生数学建模竞赛报名通知', published_at='2026-09-30',
                   source_id='test-retention', source_url='https://csu.edu.cn/test', school_id='csu',
                   body_status='complete', content='面向中南大学全体本科生。学生报名截止2026年10月1日。'
                   '比赛于2026年10月3日结束。请各参赛同学按照竞赛要求填写报名表，准备个人身份证明，'
                   '并在规定时间内完成报名手续，学校将统一组织赛前培训。')
    doc = make_artifact('document', 'retained', 'v1', payload, now=admitted)
    store = SQLAlchemyNoticeStore(app.state.session_factory)
    store.save_raw(make_artifact('raw', 'retained', 'v1', payload, now=admitted), admitted)
    store.publish(doc, analyze_document(doc, now=admitted), admitted)
    rejudge_current(app.state.session_factory, now=later)
    with app.state.session_factory() as db:
        version = db.get(NoticeVersion, ('retained', 'v1'))
        assert version.analysis['payload']['lifecycle']['admitted'] is True
        assert version.analysis['payload']['visibility']['visible'] is True
        assert version.document == doc
    assert len(store.refresh_candidates('test-retention')) == 1
