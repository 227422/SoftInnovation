from datetime import datetime, timedelta, timezone
import json
import httpx
import pytest
from test_collector_storage import stores


@pytest.fixture(autouse=True)
def short_source_interval(monkeypatch):
    """巡检间隔默认 3 小时；用例需要靠时间推进触发重扫，这里缩到 20 分钟。"""
    import campus_backend.sources.persistence.repository as source_repo
    monkeypatch.setattr(source_repo, 'DEFAULT_INTERVAL', 1200)
    # 用例里的样本公告是 10 月底的固定日期，与「只收 11 月以后」的采集下限无关。
    monkeypatch.setenv('CAMPUS_PUBLISH_SINCE', '')


def test_worker_recovers_after_thirty_seconds_and_keeps_old_content(tmp_path):
    from campus_backend.collection.http import PublicHTTPClient
    from campus_backend.collection.worker import CollectorWorker
    from campus_backend.core.artifacts import AssetStore
    jobs,sources,notices=stores(tmp_path)
    current=[datetime(2026,10,31,tzinfo=timezone.utc)]
    state={'offline':True,'body':'本科生竞赛报名截止2026年11月5日。比赛结束时间2026年11月10日。'}
    source={'source_id':'s1','school_id':'csu','school':'中南大学','name':'本科生院','url':'https://csu.edu.cn/list.htm',
            'allowed_hosts':['csu.edu.cn'],'status':'enabled','article_url_pattern':r'/info/\d+/\d+\.htm'}
    sources.sync([source],current[0])
    def handler(req):
        if state['offline']: raise httpx.ConnectError('offline')
        if req.url.path=='/list.htm': return httpx.Response(200,text='<li><a href="/info/1/2.htm">本科生竞赛报名通知</a>2026-10-30</li>')
        return httpx.Response(200,text='<h1>本科生竞赛报名通知</h1><div id="vsb_content">'+state['body']+'</div>')
    worker=CollectorWorker(sources,jobs,notices,AssetStore(tmp_path/'assets'),
                           PublicHTTPClient(transport=httpx.MockTransport(handler),min_interval=0,clock=lambda:current[0].timestamp()),clock=lambda:current[0])
    worker.tick(max_jobs=20)
    assert sources.get('s1')['state']=='network_error'
    assert sources.get('s1')['last_success_at'] is None
    state['offline']=False
    current[0]+=timedelta(seconds=29)
    assert worker.tick(max_jobs=20)['processed']==0
    current[0]+=timedelta(seconds=1)
    worker.tick(max_jobs=20)
    assert sources.get('s1')['state']=='ready'
    found=notices.list()[0]
    assert '本科生竞赛' in found['document']['payload']['content']
    saved=found['current_version']
    state['offline']=True
    current[0]+=timedelta(seconds=1200)
    worker.tick(max_jobs=20)
    assert notices.get(found['notice_id'])['current_version']==saved
    state['offline']=False
    state['body']='本科生竞赛报名延期至2026年11月8日。比赛结束时间2026年11月10日。'
    current[0]+=timedelta(seconds=30)
    worker.tick(max_jobs=20)
    assert notices.get(found['notice_id'])['current_version']!=saved


def test_history_pages_persist_for_restart_without_thirty_day_cutoff(tmp_path):
    from campus_backend.collection.http import PublicHTTPClient
    from campus_backend.collection.worker import CollectorWorker
    from campus_backend.core.artifacts import AssetStore
    jobs,sources,notices=stores(tmp_path)
    now=datetime(2026,10,31,tzinfo=timezone.utc)
    source={'source_id':'s1','school_id':'csu','name':'政策','url':'https://csu.edu.cn/list.htm','status':'enabled','allowed_hosts':['csu.edu.cn']}
    sources.sync([source],now)
    def handler(req):
        if req.url.path=='/list.htm': return httpx.Response(200,text='<a href="/info/1/1.htm">2020学生政策</a><a href="/list/1.htm">下页</a>')
        if req.url.path=='/list/1.htm': return httpx.Response(200,text='<a href="/info/1/2.htm">2019学生政策</a>')
        return httpx.Response(200,text='<div id="vsb_content">本科生管理办法，自2019年9月1日起施行。</div>')
    http=PublicHTTPClient(transport=httpx.MockTransport(handler),min_interval=0)
    worker=CollectorWorker(sources,jobs,notices,AssetStore(tmp_path/'assets'),http,clock=lambda:now)
    worker.tick(max_jobs=1)
    assert jobs.counts()['pending']>=2
    restarted=CollectorWorker(sources,jobs,notices,AssetStore(tmp_path/'assets'),http,clock=lambda:now)
    restarted.tick(max_jobs=20)
    assert len(notices.list())==2
    assert sources.get('s1')['history_status']=='complete'
    later=now+timedelta(seconds=1200)
    calls=[]
    def changed(req):
        calls.append(req.url.path)
        if req.url.path=='/info/1/2.htm': return httpx.Response(200,text='<div id="vsb_content">本科生管理办法，现行有效。最新修订版本。</div>')
        return handler(req)
    restarted.http=PublicHTTPClient(transport=httpx.MockTransport(changed),min_interval=0)
    restarted.collection.http=restarted.http
    restarted.clock=lambda:later
    restarted.tick(max_jobs=20)
    assert '/info/1/2.htm' in calls
    assert sources.get('s1')['history_status']=='complete'


@pytest.mark.parametrize('error_code', ['ocr_unavailable', 'ocr_timeout', 'ocr_failed'])
def test_transient_ocr_failure_is_retried_without_source_change(tmp_path,monkeypatch,error_code):
    from campus_backend.core.artifacts import AssetStore,make_artifact
    from campus_backend.collection.worker import CollectorWorker
    from campus_backend.collection.http import PublicHTTPClient
    jobs,sources,notices=stores(tmp_path)
    now=[datetime(2026,10,31,tzinfo=timezone.utc)]
    sources.sync([{'source_id':'s','school_id':'csu','name':'公告','url':'https://csu.edu.cn','status':'enabled','allowed_hosts':['csu.edu.cn']}],now[0])
    raw=make_artifact('raw','n','v',{'title':'本科生竞赛通知','source_id':'s','school_id':'csu','source_url':'https://csu.edu.cn/n','body_status':'full','published_at':'2026-10-31'},now=now[0])
    notices.save_raw(raw,now[0])
    count=[0]
    def extract(raw,*args,**kwargs):
        count[0]+=1
        bad=count[0]==1
        return make_artifact('document','n','v',raw['payload']|{'body_status':'title_only' if bad else 'complete','content':'' if bad else '本科生竞赛报名截止2026年11月5日。'},status='failed' if bad else 'complete',errors=[{'code':error_code,'message':'暂不可用'}] if bad else [],now=now[0])
    monkeypatch.setattr('campus_backend.collection.worker.extract_document',extract)
    worker=CollectorWorker(sources,jobs,notices,AssetStore(tmp_path/'assets'),PublicHTTPClient(transport=httpx.MockTransport(lambda r:httpx.Response(200)),min_interval=0),clock=lambda:now[0])
    worker.tick(schedule=False,max_jobs=10)
    assert jobs.counts()['pending']==1
    now[0]+=timedelta(seconds=60)
    worker.tick(schedule=False,max_jobs=10)
    assert '本科生竞赛' in notices.get('n')['document']['payload']['content']
    assert jobs.counts()['pending']==0


def test_unexpected_one_job_error_does_not_stop_other_sources(tmp_path,monkeypatch):
    from campus_backend.collection.worker import CollectorWorker
    from campus_backend.collection.http import PublicHTTPClient
    from campus_backend.core.artifacts import AssetStore
    jobs,sources,notices=stores(tmp_path)
    now=datetime(2026,10,31,tzinfo=timezone.utc)
    sources.sync([{'source_id':key,'school_id':'csu','name':'公告','url':'https://csu.edu.cn/'+key,'status':'enabled','allowed_hosts':['csu.edu.cn']} for key in ('a','b')],now)
    worker=CollectorWorker(sources,jobs,notices,AssetStore(tmp_path/'assets'),PublicHTTPClient(transport=httpx.MockTransport(lambda r:httpx.Response(200)),min_interval=0),clock=lambda:now)
    def process(source,job):
        if source['source_id']=='a': raise RuntimeError('unexpected internal detail')
    monkeypatch.setattr(worker,'_list',process)
    stats=worker.tick(max_jobs=2)
    assert stats['processed']==1 and stats['failed']==1
    assert jobs.counts()['pending']==1 and jobs.counts()['done']==1


def test_direct_article_cannot_claim_success_before_fetch(tmp_path):
    from campus_backend.collection.worker import CollectorWorker
    from campus_backend.collection.http import PublicHTTPClient
    from campus_backend.core.artifacts import AssetStore
    jobs,sources,notices=stores(tmp_path)
    now=datetime(2026,10,31,tzinfo=timezone.utc)
    sources.sync([{'source_id':'s','school_id':'csu','name':'学生手册','url':'https://csu.edu.cn/manual.pdf','status':'enabled','allowed_hosts':['csu.edu.cn'],'direct_article':True}],now)
    def offline(req): raise httpx.ConnectError('offline')
    worker=CollectorWorker(sources,jobs,notices,AssetStore(tmp_path/'assets'),PublicHTTPClient(transport=httpx.MockTransport(offline),min_interval=0),clock=lambda:now)
    worker.tick(max_jobs=10)
    assert sources.get('s')['last_success_at'] is None
    assert sources.get('s')['state']=='network_error'


def test_history_unknown_is_not_reported_complete(tmp_path):
    from campus_backend.collection.worker import CollectorWorker
    from campus_backend.collection.http import PublicHTTPClient
    from campus_backend.core.artifacts import AssetStore
    jobs,sources,notices=stores(tmp_path)
    now=datetime(2026,10,31,tzinfo=timezone.utc)
    sources.sync([{'source_id':'s','school_id':'csu','name':'首页','url':'https://csu.edu.cn/index.htm','status':'enabled','allowed_hosts':['csu.edu.cn'],'history_mode':'unknown'}],now)
    http=PublicHTTPClient(transport=httpx.MockTransport(lambda req:httpx.Response(200,text='<a href="/info/1/2.htm">学生通知标题</a>')),min_interval=0)
    worker=CollectorWorker(sources,jobs,notices,AssetStore(tmp_path/'assets'),http,clock=lambda:now)
    worker.tick(max_jobs=1)
    assert sources.get('s')['history_status']=='unknown'


def test_empty_ocr_keeps_partial_without_automatic_loop_and_can_reprocess(tmp_path, monkeypatch):
    from campus_backend.core.artifacts import AssetStore, make_artifact
    from campus_backend.collection.worker import CollectorWorker
    from campus_backend.collection.http import PublicHTTPClient
    jobs, sources, notices = stores(tmp_path)
    now = [datetime(2026, 10, 31, tzinfo=timezone.utc)]
    sources.sync([{'source_id': 's', 'school_id': 'csu', 'name': '公告', 'url': 'https://csu.edu.cn',
                   'status': 'enabled', 'allowed_hosts': ['csu.edu.cn']}], now[0])
    raw = make_artifact('raw', 'n', 'v1', {'title': '本科生竞赛通知', 'source_id': 's', 'school_id': 'csu',
                        'source_url': 'https://csu.edu.cn/n', 'body_status': 'full', 'published_at': '2026-10-31'}, now=now[0])
    notices.save_raw(raw, now[0])
    count = [0]
    empty = [True]
    def extract(source, *args, **kwargs):
        count[0] += 1
        return make_artifact('document', 'n', source['content_version'], source['payload'] | {
            'body_status': 'partial' if empty[0] else 'complete',
            'content': '本科生竞赛报名截止2026年11月5日。' + ('' if empty[0] else '图片附加条件。')},
            status='partial' if empty[0] else 'complete',
            errors=[{'code': 'ocr_empty', 'message': '未识别出文字'}] if empty[0] else [], now=now[0])
    monkeypatch.setattr('campus_backend.collection.worker.extract_document', extract)
    worker = CollectorWorker(sources, jobs, notices, AssetStore(tmp_path / 'assets'),
        PublicHTTPClient(transport=httpx.MockTransport(lambda r: httpx.Response(200)), min_interval=0), clock=lambda: now[0])
    worker.tick(schedule=False, max_jobs=10)
    saved = notices.get('n')['document']
    assert saved['status'] == 'partial'
    assert saved['errors'][0]['code'] == 'ocr_empty'
    assert '本科生竞赛' in saved['payload']['content']
    assert jobs.counts().get('pending', 0) == 0
    now[0] += timedelta(seconds=1200)
    notices.save_raw(raw, now[0])
    worker.tick(schedule=False, max_jobs=10)
    assert count[0] == 1
    # Explicit reprocess after an extractor change is still supported.
    empty[0] = False
    jobs.enqueue('document:n:v1', 'document', 's', {'notice_id': 'n', 'content_version': 'v1'}, now[0], repeat=True)
    worker.tick(schedule=False, max_jobs=10)
    assert count[0] == 2
    assert notices.get('n')['document']['status'] == 'complete'
    # A changed original version is a new independent processing job.
    changed = make_artifact('raw', 'n', 'v2', raw['payload'], now=now[0])
    notices.save_raw(changed, now[0])
    worker.tick(schedule=False, max_jobs=10)
    assert count[0] == 3
    assert notices.get('n')['current_version'] == 'v2'


def test_same_article_published_in_two_columns_is_stored_once(tmp_path):
    """同一篇公告同时挂在两个栏目下时，库里只留一条通知，两条来源关联。"""
    from campus_backend.collection.http import PublicHTTPClient
    from campus_backend.collection.worker import CollectorWorker
    from campus_backend.core.artifacts import AssetStore
    jobs, sources, notices = stores(tmp_path)
    now = datetime(2026, 10, 31, tzinfo=timezone.utc)
    base = {'school_id': 'csu', 'status': 'enabled', 'allowed_hosts': ['csu.edu.cn'],
            'article_url_pattern': r'/info/\d+/\d+\.htm'}
    sources.sync([base | {'source_id': 's1', 'name': '学院—通知公告', 'url': 'https://csu.edu.cn/a.htm'},
                  base | {'source_id': 's2', 'name': '学院—学生工作', 'url': 'https://csu.edu.cn/b.htm'}], now)
    list_page = '<li><a href="/info/1/9.htm">2026年奖学金评定工作的通知</a>2026-10-30</li>'
    article = '<h1>2026年奖学金评定工作的通知</h1><div id="vsb_content">本科生奖学金评定工作自2026年10月30日开始。</div>'

    def handler(req):
        if req.url.path in ('/a.htm', '/b.htm'):
            return httpx.Response(200, text=list_page)
        return httpx.Response(200, text=article)

    worker = CollectorWorker(sources, jobs, notices, AssetStore(tmp_path / 'assets'),
                             PublicHTTPClient(transport=httpx.MockTransport(handler), min_interval=0),
                             clock=lambda: now)
    worker.tick(max_jobs=20)
    found = notices.list()
    assert len(found) == 1
    assert sorted(found[0]['source_ids']) == ['s1', 's2']
    assert '奖学金' in found[0]['document']['payload']['content']


def test_amended_notice_keeps_previous_version_readable(tmp_path):
    """公告改版后重发：当前版本换成新的，旧版本仍能从库里取回。"""
    from campus_backend.collection.http import PublicHTTPClient
    from campus_backend.collection.worker import CollectorWorker
    from campus_backend.core.artifacts import AssetStore
    jobs, sources, notices = stores(tmp_path)
    current = [datetime(2026, 10, 31, tzinfo=timezone.utc)]
    state = {'body': '报名截止2026年11月5日17时。'}
    source = {'source_id': 's1', 'school_id': 'csu', 'name': '本科生院', 'url': 'https://csu.edu.cn/list.htm',
              'allowed_hosts': ['csu.edu.cn'], 'status': 'enabled', 'article_url_pattern': r'/info/\d+/\d+\.htm'}
    sources.sync([source], current[0])

    def handler(req):
        if req.url.path == '/list.htm':
            return httpx.Response(200, text='<li><a href="/info/1/2.htm">本科生竞赛报名通知</a>2026-10-30</li>')
        return httpx.Response(200, text='<h1>本科生竞赛报名通知</h1><div id="vsb_content">' + state['body'] + '</div>')

    worker = CollectorWorker(sources, jobs, notices, AssetStore(tmp_path / 'assets'),
                             PublicHTTPClient(transport=httpx.MockTransport(handler), min_interval=0),
                             clock=lambda: current[0])
    worker.tick(max_jobs=20)
    found = notices.list()[0]
    first = found['current_version']
    assert '11月5日' in found['document']['payload']['content']

    state['body'] = '报名截止延期至2026年11月8日17时。'
    current[0] += timedelta(minutes=30)
    worker.tick(max_jobs=20)

    updated = notices.get(found['notice_id'])
    assert updated['current_version'] != first
    assert '11月8日' in updated['document']['payload']['content']
    assert '11月5日' not in updated['document']['payload']['content']
    previous = notices.raw(found['notice_id'], first)
    assert previous is not None
    assert '11月5日' in json.dumps(previous, ensure_ascii=False)


def test_document_retry_stops_after_max_attempts(monkeypatch):
    """附件链接在源站内部就是错的（404、站外短链），重试多少次都不会成功。

    无上限重试只会让同一个僵尸任务在每轮巡检里反复失败；到达上限后应落终态，
    保留已抓到的正文，不再占用队列。
    """
    from campus_backend.collection import worker as worker_mod
    from campus_backend.collection.worker import CollectorWorker, MAX_DOCUMENT_ATTEMPTS

    class Notices:
        def get(self, notice_id):
            return {'latest_version': 'v1', 'current_version': 'v1'}

        def raw(self, notice_id, version):
            return {'payload': {}}

        def publish(self, document, analysis, now, job=None):
            return True

    class Jobs:
        def __init__(self):
            self.retried = 0

        def retry(self, *args, **kwargs):
            self.retried += 1

    monkeypatch.setattr(worker_mod, 'extract_document',
                        lambda *args, **kwargs: {'status': 'partial', 'errors': [{'code': 'asset_unavailable'}]})
    monkeypatch.setattr(worker_mod, 'analyze_collected_document', lambda *args, **kwargs: {})

    class Assets:
        root = None

    now = datetime(2026, 10, 31, tzinfo=timezone.utc)
    worker = CollectorWorker.__new__(CollectorWorker)
    worker.notices, worker.jobs = Notices(), Jobs()
    worker.assets, worker.ocr = Assets(), None
    worker.clock = lambda: now

    job = {'payload': {'notice_id': 'n1', 'content_version': 'v1'}, 'attempts': 0}
    assert worker._document(None, job) is False
    assert worker.jobs.retried == 1

    job['attempts'] = MAX_DOCUMENT_ATTEMPTS
    assert worker._document(None, job) is True
    assert worker.jobs.retried == 1


@pytest.mark.parametrize('failure', ['access_restricted', 'network_error'])
def test_official_failure_is_reported_without_blocking_campus_source(tmp_path, failure):
    from campus_backend.collection.http import PublicHTTPClient
    from campus_backend.collection.worker import CollectorWorker
    from campus_backend.core.artifacts import AssetStore

    now = [datetime(2026, 12, 8, tzinfo=timezone.utc)]
    jobs, sources, notices = stores(tmp_path)
    official = {'source_id': 'a-official', 'school_id': 'csu', 'name': '赛事官网 · 测试',
                'unit_type': 'contest_official', 'status': 'enabled', 'url': 'https://example.com/list',
                'allowed_hosts': ['example.com']}
    campus = {'source_id': 'b-campus', 'school_id': 'csu', 'name': '测试学院', 'status': 'enabled',
              'url': 'https://csu.edu.cn/list', 'allowed_hosts': ['csu.edu.cn']}
    sources.sync([official, campus], now[0])

    def handler(request):
        if request.url.host == 'example.com':
            if failure == 'network_error':
                raise httpx.ConnectError('temporarily offline')
            return httpx.Response(200, text='<meta name="aliyun_waf_aa" content="challenge">')
        return httpx.Response(200, text='<a href="/info/1010/2020.htm">测试学院公告</a>')

    client = PublicHTTPClient(transport=httpx.MockTransport(handler), min_interval=0)
    worker = CollectorWorker(sources, jobs, notices, AssetStore(tmp_path/'assets'), client, clock=lambda: now[0])
    try:
        stats = worker.tick(max_jobs=2, kinds=['source'])
        assert stats == {'scheduled': 2, 'processed': 1, 'failed': 1}
        assert sources.get('a-official')['state'] == failure
        assert sources.get('a-official')['last_success_at'] is None
        assert sources.get('b-campus')['state'] == 'ready'
        now[0] += timedelta(minutes=20)
        assert worker.tick(max_jobs=2, kinds=['source'], schedule=False) == {
            'scheduled': 0, 'processed': 0, 'failed': 0,
        }
    finally:
        client.close()


def test_collects_and_extracts_the_verified_csp_notice(tmp_path):
    from pathlib import Path
    from campus_backend.collection.http import PublicHTTPClient
    from campus_backend.collection.worker import CollectorWorker
    from campus_backend.core.artifacts import AssetStore
    from campus_backend.sources.service import load_all_registries

    now = datetime(2026, 12, 8, tzinfo=timezone.utc)
    jobs, sources, notices = stores(tmp_path)
    source = next(row for row in load_all_registries()['sources'] if row['source_id'] == 'contest-official-csp')
    sources.sync([source], now)
    samples = Path(__file__).parent / 'fixtures' / 'contest_official'
    responses = {source['url']: 'csp-list.html', source['sample_urls'][0]: 'csp-notice.html'}

    def handler(request):
        return httpx.Response(200, text=(samples/responses[str(request.url)]).read_text(encoding='utf-8'))

    client = PublicHTTPClient(transport=httpx.MockTransport(handler), min_interval=0)
    worker = CollectorWorker(sources, jobs, notices, AssetStore(tmp_path/'assets'), client, clock=lambda: now)
    try:
        assert worker.tick(max_jobs=4) == {'scheduled': 1, 'processed': 3, 'failed': 0}
    finally:
        client.close()
    assert sources.get(source['source_id'])['next_check_at'] == (now + timedelta(hours=6)).isoformat()
    document = notices.list()[0]['document']['payload']
    assert document['source_name'] == '赛事官网 · CCF CSP 软件能力认证'
    assert document['published_at'] == '2026-11-13'
    assert '2026年12月13日（周日） 13:30 - 17:30' in document['content']
    assert '2026年12月6日 23:59' in document['content']


@pytest.mark.parametrize('restriction', ['http_403', 'waf_html'])
@pytest.mark.parametrize('official', [True, False])
def test_attachment_restriction_stops_only_official_source(tmp_path, monkeypatch, official, restriction):
    from campus_backend.collection.http import PublicHTTPClient
    from campus_backend.collection.worker import CollectorWorker
    from campus_backend.core.artifacts import AssetStore
    from campus_backend.sources.service import load_all_registries
    now = datetime(2026, 12, 8, tzinfo=timezone.utc)
    jobs, sources, notices = stores(tmp_path)
    registered = next(s for s in load_all_registries()['sources'] if s['source_id'] == 'contest-official-fwwb')
    source = registered if official else registered | {'unit_type': 'education', 'source_id': 'campus'}
    sid = source['source_id']
    sources.sync([source], now)
    page = source['sample_urls'][0]
    jobs.enqueue('first', 'detail', sid, dict(title='服创比赛报名', url=page), now)
    jobs.enqueue('second', 'detail', sid, dict(title='另一篇赛事通知', url=page+'&other=1'), now)
    paths = []
    def handler(request):
        paths.append(str(request.url))
        if request.url.path.endswith('rules.pdf'):
            return (httpx.Response(403) if restriction == 'http_403' else httpx.Response(200,
                headers={'content-type': 'text/html'}, text='<meta name="aliyun_waf_aa" content="challenge">'))
        if request.url.path.endswith('registration.pdf'):
            return httpx.Response(200, headers={'content-type': 'application/pdf'}, content=b'%PDF-fake')
        return httpx.Response(200, text='<h1>服创比赛报名</h1><div class="show-content">本科生参赛'
            '<a href="/rules.pdf">章程附件</a><a href="/registration.pdf">报名附件</a></div>')
    http = PublicHTTPClient(transport=httpx.MockTransport(handler), min_interval=0)
    monkeypatch.setattr(http, '_pace', lambda *args: None)
    try:
        worker = CollectorWorker(sources, jobs, notices, AssetStore(tmp_path/'assets'), http, clock=lambda: now)
        stats = worker.tick(max_jobs=2, schedule=False, kinds=['detail'])
    finally:
        http.close()
    if official:
        assert stats['failed'] == 1
        assert sources.get(sid)['state'] == 'access_restricted'
        assert len(paths) == 2 and paths[1].endswith('/rules.pdf')
    else:
        assert stats['failed'] == 0
        assert sources.get(sid)['state'] != 'access_restricted'
        assert sum(p.endswith('/registration.pdf') for p in paths) == 2
