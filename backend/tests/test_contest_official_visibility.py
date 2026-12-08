"""Publication and student visibility for registered contest websites."""
from test_subscriptions import IDENTITY, insert, service


def test_official_contest_ids_ignore_unregistered_publication_claims():
    from campus_backend.sources.visibility import publication_contest_official_ids, publication_matches

    payload = {'source_id': 'unknown', 'source_ids': ['contest-official-fwwb', 'contest-official-mcm'],
               'bound_contest_ids': ['A08'], 'school_id': 'csu'}
    assert publication_matches(payload, IDENTITY) == (False, False)
    assert publication_contest_official_ids(payload) == {'C10', 'C11', 'C01'}
    assert publication_contest_official_ids(payload | {'source_ids': []}) == set()


def test_eligible_official_contest_appears_in_subscription(app):
    insert(app, 'official', source_id='contest-official-mcm', category='competition', contest_id='C01')
    insert(app, 'official-review', source_id='contest-official-mcm', category='competition', admission='review')
    insert(app, 'official-daily', source_id='contest-official-mcm')
    assert [item['notice_id'] for item in service(app).subscribed('u')['items']] == ['official']


def test_official_contest_respects_college_catalog_and_audience(monkeypatch):
    from campus_backend.subscriptions import query

    payload = dict(source_id='contest-official-mcm', school_id='csu', title='全国公告', content='报名见正文')
    decision = dict(admission='eligible', category='competition', audience=None)
    monkeypatch.setitem(query.COLLEGE_CONTESTS, 'different-catalog', {})
    assert not query.student_visible(decision, IDENTITY | {'college_id': 'different-catalog'}, payload)
    assert query.student_visible(decision, IDENTITY | {'college_id': 'no-catalog'}, payload)
    assert query.student_visible(decision, IDENTITY | {'college_id': None}, payload)
    assert not query.student_visible(decision, IDENTITY | {'school_id': 'elsewhere'}, payload)
    audience = [dict(school_id='csu', college_ids=['other'], major_ids=[], grades=[], admission_years=[])]
    assert not query.student_visible(decision | {'audience': audience}, IDENTITY, payload)
    for category in ('daily', 'employment', 'further_study'):
        assert not query.student_visible(decision | {'category': category}, IDENTITY, payload)
    for admission in ('review', 'excluded'):
        assert not query.student_visible(decision | {'admission': admission}, IDENTITY, payload)
