from datetime import datetime, timezone
from fastapi.testclient import TestClient


def seed_notice(app, *, school_id='csu', notice_id='test-notice', source_id='csu-cse-eabf451238db', title='本科生竞赛报名通知', content='中南大学本科生竞赛，报名截止2026年11月5日。比赛结束时间2026年11月10日。请各位有意参赛的同学组队报名，填写报名信息后提交至学院办公室。'):
    from campus_backend.core.artifacts import make_artifact
    from campus_backend.notices.persistence.repository import SQLAlchemyNoticeStore
    from campus_backend.sources.persistence.repository import SQLAlchemySourceStore
    from campus_backend.classification.service import analyze_document
    now=datetime(2026,10,31,tzinfo=timezone.utc)
    app.state.clock=lambda:now
    sources=SQLAlchemySourceStore(app.state.session_factory)
    sources.sync([{'source_id':source_id,'school_id':school_id,'name':'测试官方栏目','url':'https://csu.edu.cn/notice.htm',
                   'allowed_hosts':['csu.edu.cn'],'status':'enabled','channel_description':'发布学生学习与竞赛事项'}],now)
    payload={'title':title,'source_id':source_id,'source_name':'学校','school_id':school_id,'school':'中南大学',
             'source_url':'https://csu.edu.cn/info/1/2.htm','published_at':'2026-10-30','body_status':'full','content':content}
    store=SQLAlchemyNoticeStore(app.state.session_factory)
    store.save_raw(make_artifact('raw',notice_id,'v1',payload,now=now),now)
    doc=make_artifact('document',notice_id,'v1',payload,now=now)
    store.publish(doc,analyze_document(doc,now=now),now)
    return store


def register(client,email='notice@example.com'):
    response=client.post('/v1/auth/register',json={'email':email,'password':'long secure password 123'})
    assert response.status_code==201,response.text


def test_notice_list_detail_and_source_contract(app,client):
    seed_notice(app, source_id='csu-bksy-26e95e730347')
    assert client.get('/v1/me/notices').status_code==401
    register(client)
    result=client.get('/v1/me/notices')
    assert result.status_code==200,result.text
    data=result.json()
    assert data['total']==1
    assert data['items'][0]['category'] in ('research_innovation','financial_aid','daily')
    detail=client.get('/v1/me/notices/test-notice').json()
    assert '本科生竞赛' in detail['content']
    assert detail['sources'][0]['name']
    assert detail['body_status']=='full'
    assert 'raw' not in detail and 'html' not in detail


def test_api_does_not_hide_old_notices(app,client):
    """推送只按时间排序，不再按发布时长隐藏。"""
    seed_notice(app, source_id='csu-bksy-26e95e730347')
    register(client)
    # 26 天后：已远超旧的隐藏边界，但会话仍在有效期内。
    app.state.clock=lambda:datetime(2026,11,25,tzinfo=timezone.utc)
    assert client.get('/v1/me/notices').json()['total']==1


def test_account_cannot_read_another_school_or_override_identity(app,client):
    seed_notice(app,school_id='other-school')
    register(client)
    assert client.get('/v1/me/notices',params={'school_id':'other-school','user_id':'other'}).json()['total']==0
    assert client.get('/v1/me/notices/test-notice').status_code==404


def test_feed_sorts_by_published_at_desc():
    from campus_backend.notices.service import sort_key
    older={'published_at':'2026-10-01','notice_id':'a'}
    newer={'published_at':'2026-10-30','notice_id':'b'}
    assert sort_key(newer)<sort_key(older)


def test_feed_falls_back_to_last_updated_when_unpublished():
    from campus_backend.notices.service import sort_key
    undated={'published_at':None,'last_updated_at':'2026-11-02T00:00:00+00:00','notice_id':'c'}
    older={'published_at':'2026-10-30','notice_id':'d'}
    assert sort_key(undated)<sort_key(older)

def test_four_category_reading_filters_before_paging_and_shares_detail_category(app, client, monkeypatch):
    # 这些断言固定规则判定的口径（接口分页/过滤），与本地模型包是否存在无关。
    monkeypatch.setenv('CAMPUS_NOTICE_TOPICS', 'rules')
    seed_notice(app, notice_id='contest', source_id='csu-bksy-26e95e730347')
    seed_notice(app, notice_id='aid', source_id='csu-bksy-26e95e730347', title='本科生奖学金评定通知')
    seed_notice(app, notice_id='thin', content='正文待发布')
    seed_notice(app, notice_id='staff', title='教职工出国手续办理通知', content='本次办理仅限在职教职工。')
    register(client)
    all_items = client.get('/v1/me/notices').json()['items']
    assert {item['notice_id']: item['student_category'] for item in all_items} == {
        'contest': 'competition', 'aid': 'daily',
    }
    assert client.get('/v1/me/notices', params={'category': 'employment'}).json()['total'] == 0
    page = client.get('/v1/me/notices', params={'category': 'competition', 'limit': 1}).json()
    assert page['total'] == 1
    assert [item['notice_id'] for item in page['items']] == ['contest']
    detail = client.get('/v1/me/notices/contest').json()
    assert detail['student_category'] == 'competition'
    for hidden in ('thin', 'staff'):
        assert client.get(f'/v1/me/notices/{hidden}').status_code == 404


def test_follow_writes_and_existing_stars_obey_admission(app, client):
    from campus_backend.follows.persistence.repository import SQLAlchemyFollowStore

    seed_notice(app, source_id='csu-bksy-26e95e730347')
    seed_notice(app, notice_id='staff', title='教职工出国手续办理通知', content='本次办理仅限在职教职工。')
    register(client)
    session = client.get('/v1/auth/session').json()
    headers = {'X-CSRF-Token': session['csrf_token'], 'Idempotency-Key': 'follow-gate-test'}
    # 模拟历史收藏：变更准入规则后，读收藏也要过滤。
    with app.state.session_factory() as db:
        SQLAlchemyFollowStore(db).set(session['user']['id'], 'staff', True, 0, app.state.clock().timestamp())
    assert client.put('/v1/me/notices/test-notice/follow', json={'starred': True}, headers=headers).status_code == 200
    assert client.put('/v1/me/notices/staff/follow', json={'starred': True}, headers=headers).status_code == 404
    follows = client.get('/v1/me/follows').json()
    assert [(item['notice_id'], item['student_category']) for item in follows['items']] == [('test-notice', 'competition')]


def test_module3_report_counts_only_admitted_topics(app, capsys):
    import json
    import runpy
    from pathlib import Path

    seed_notice(app)
    seed_notice(app, notice_id='staff', title='教职工出国手续办理通知', content='本次办理仅限在职教职工。')
    report = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'tools/module3_report.py'))
    report['run'](['--database', app.state.engine.url.database])
    assert json.loads(capsys.readouterr().out)['categories'] == {
        'competition': 1, 'further_study': 0, 'employment': 0, 'daily': 0,
    }


def test_offline_snapshot_shares_analysis_categories_for_feed_and_detail():
    import json
    from pathlib import Path
    from campus_backend.classification.admission import assess_admission
    from campus_backend.classification.student_categories import student_category

    offline = Path(__file__).resolve().parents[2] / 'android/app/src/main/assets/offline'
    for item in json.loads((offline / 'feed.json').read_text())['items']:
        detail = json.loads((offline / 'details' / f"{item['notice_id']}.json").read_text())
        category = student_category(detail, assess_admission(detail)['status'])
        assert category is not None
        assert item.get('student_category') == detail.get('student_category') == category


def test_daily_filter_finds_research_beyond_first_hundred(app, client, monkeypatch):
    # 同上：这里验证分页与日常类过滤，固定用规则判定口径。
    monkeypatch.setenv('CAMPUS_NOTICE_TOPICS', 'rules')
    for number in range(100):
        seed_notice(app, notice_id=f'contest-{number:03d}', source_id='csu-bksy-26e95e730347')
    seed_notice(app, notice_id='research', source_id='csu-bksy-26e95e730347', title='实验室面向本科生招募科研项目成员')
    register(client)
    first = client.get('/v1/me/notices', params={'limit': 100}).json()
    assert first['total'] == 101
    assert all(item['notice_id'] != 'research' for item in first['items'])
    assert client.get('/v1/me/notices', params={'offset': 100}).json()['items'][0]['notice_id'] == 'research'
    daily = client.get('/v1/me/notices', params={'category': 'daily', 'limit': 1}).json()
    assert daily['total'] == 1
    assert daily['items'][0]['notice_id'] == 'research'
