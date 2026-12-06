"""Observable ordering of posts for one reader and ranking time."""
from copy import deepcopy

import pytest

from campus_backend.community import ranking


DAY = 24 * 60 * 60
AS_OF = 2_000_000_000


def post(post_id, *, age=0, **changes):
    return {
        'post_id': post_id,
        'author_id': post_id,
        'created_at': AS_OF - age,
        'post_type': None,
        'topic_tags': [],
        'like_count': 0,
        'comment_count': 0,
        'bookmark_count': 0,
        'notice_title': None,
        'contest_name': None,
    } | changes


def context(posts, preferences=None, *, interactions=(), following_ids=(), reader=None, authors=None):
    return ranking.build_ranking_context(
        posts, preferences or {}, as_of=AS_OF, interactions=list(interactions),
        following_ids=set(following_ids), reader=reader or {}, authors=authors or {},
    )


def recommended(posts, preferences=None, **signals):
    ranked = ranking.DeterministicRanking().order(posts, 'recommended', context(posts, preferences, **signals))
    return [row['post_id'] for row in ranked]


def test_recent_posts_outrank_old_posts_with_the_same_signals():
    posts = [post('a-five-days', age=5 * DAY), post('b-three-days', age=3 * DAY),
             post('c-one-day', age=DAY)]
    assert recommended(posts) == ['c-one-day', 'b-three-days', 'a-five-days']


def test_relevant_high_quality_answers_can_still_rank_ahead_after_three_to_five_days():
    preferences = {'topic_tags': ['course', 'research'], 'preferred_post_types': ['answer']}
    posts = [
        post('one-day', age=DAY),
        post('three-days', age=3 * DAY, post_type='answer', topic_tags=['course', 'research'],
             like_count=7, comment_count=3, bookmark_count=2),
        post('five-days', age=5 * DAY, post_type='answer', topic_tags=['course', 'research'],
             like_count=20, comment_count=8, bookmark_count=10, notice_title='课程通知'),
    ]
    assert recommended(posts, preferences) == ['three-days', 'five-days', 'one-day']


def test_even_a_hot_highly_relevant_post_loses_priority_over_time():
    stale = post('a-old-viral', age=30 * DAY, topic_tags=['course', 'research'],
                 post_type='answer', notice_title='通知', contest_name='赛事',
                 like_count=800_000, comment_count=120_000, bookmark_count=250_000)
    posts = [stale, post('e-one-day', age=DAY), post('c-five-days', age=5 * DAY),
             post('d-three-days', age=3 * DAY)]
    assert recommended(posts, {'topic_tags': ['course', 'research'], 'preferred_post_types': ['answer']},
                       following_ids={stale['author_id']}, reader={'grade': 1, 'college_id': 'c'},
                       authors={stale['author_id']: {'grade': 1, 'college_id': 'c'}}) == [
        'e-one-day', 'd-three-days', 'c-five-days', 'a-old-viral',
    ]


def test_quality_weights_bookmarks_above_comments_above_likes():
    posts = [post('a-like', like_count=1), post('b-comment', comment_count=1),
             post('c-bookmark', bookmark_count=1)]
    assert recommended(posts) == ['c-bookmark', 'b-comment', 'a-like']


def test_quality_bonus_is_capped():
    posts = [post('a-hot', like_count=100_000), post('z-viral', like_count=800_000)]
    assert recommended(posts) == ['a-hot', 'z-viral']


@pytest.mark.parametrize('interaction, expected', [
    ({'liked': True}, ['z-overlap', 'a-unrelated']),
    ({'bookmarked': True}, ['z-overlap', 'a-unrelated']),
    ({'liked': False, 'bookmarked': False}, ['a-unrelated', 'z-overlap']),
    ({'liked': True, 'bookmarked': True, 'status': 'removed'}, ['a-unrelated', 'z-overlap']),
    ({'liked': True, 'bookmarked': True, 'status': 'pending'}, ['a-unrelated', 'z-overlap']),
])
def test_interaction_interest_uses_visible_likes_and_bookmarks(interaction, expected):
    posts = [post('a-unrelated', topic_tags=['course']), post('z-overlap', topic_tags=['research'])]
    history = [post('history', topic_tags=['research'], **interaction)]
    assert recommended(posts, interactions=history) == expected


def test_bookmarked_topic_outweighs_liked_topic_of_same_age():
    history = [post('liked', topic_tags=['course'], liked=True),
               post('saved', topic_tags=['research'], bookmarked=True)]
    posts = [post('a-course', topic_tags=['course']), post('z-research', topic_tags=['research'])]
    assert recommended(posts, interactions=history) == ['z-research', 'a-course']


def test_interest_signal_decays_with_interacted_post_age():
    history = [post('old', age=30 * DAY, topic_tags=['course'], bookmarked=True),
               post('recent', age=DAY, topic_tags=['research'], liked=True)]
    posts = [post('a-course', topic_tags=['course']), post('z-research', topic_tags=['research'])]
    assert recommended(posts, interactions=history) == ['z-research', 'a-course']


def test_explicit_topic_bonus_rewards_two_distinct_matches_and_caps_there():
    posts = [post('a-one', topic_tags=['course', 'course']),
             post('b-two', topic_tags=['course', 'research']),
             post('z-three', topic_tags=['course', 'research', 'competition'])]
    assert recommended(posts, {'topic_tags': ['course', 'research', 'competition']}) == [
        'b-two', 'z-three', 'a-one',
    ]


def test_many_implicit_interactions_do_not_outweigh_two_explicit_matches():
    posts = [post('a-history', topic_tags=['research', 'competition', 'campus_life']),
             post('z-explicit', topic_tags=['course', 'aid'])]
    history = [post(f'past-{i}', topic_tags=['research', 'competition', 'campus_life'], bookmarked=True)
               for i in range(25)]
    assert recommended(posts, {'topic_tags': ['course', 'aid']}, interactions=history) == [
        'z-explicit', 'a-history',
    ]


def test_answer_bonus_depends_on_a_preference_for_answers():
    posts = [post('a-help', post_type='help'), post('z-answer', post_type='answer')]
    assert recommended(posts, {'preferred_post_types': ['answer']}) == ['z-answer', 'a-help']
    assert recommended(posts) == ['a-help', 'z-answer']


def test_valid_associations_earn_a_bonus():
    posts = [post('a-unavailable', notice_id='n', contest_id='c'),
             post('b-notice', notice_title='可见通知'), post('c-contest', contest_name='已知赛事')]
    assert set(recommended(posts)[:2]) == {'b-notice', 'c-contest'}


def test_recent_post_from_followed_author_outranks_an_equal_post():
    posts = [post('a-ordinary'), post('z-followed')]
    assert recommended(posts, following_ids={'z-followed'}) == ['z-followed', 'a-ordinary']


def test_campus_affinity_rewards_matching_grade_and_college():
    posts = [post('a-no-match'), post('b-grade'), post('c-college'), post('z-both')]
    reader = {'grade': 1, 'college_id': 'c'}
    authors = {'a-no-match': {'grade': 2, 'college_id': 'd'}, 'b-grade': {'grade': 1, 'college_id': 'd'},
               'c-college': {'grade': 2, 'college_id': 'c'}, 'z-both': reader}
    result = recommended(posts, reader=reader, authors=authors)
    assert result[0] == 'z-both'
    assert set(result[1:3]) == {'b-grade', 'c-college'}
    assert result[-1] == 'a-no-match'


def test_missing_campus_fields_do_not_count_as_affinity():
    posts = [post('a-known'), post('z-missing')]
    assert recommended(posts, reader={'grade': None, 'college_id': None},
                       authors={'a-known': {'grade': 1, 'college_id': 'c'}}) == ['a-known', 'z-missing']


def test_author_discount_follows_base_score_order_without_mutating_inputs():
    posts = [post('b-third', author_id='frequent', like_count=1), post('other'),
             post('a-second', author_id='frequent', like_count=1),
             post('z-first', author_id='frequent', like_count=6)]
    original = deepcopy(posts)
    expected = ['z-first', 'other', 'a-second', 'b-third']
    assert recommended(posts) == expected
    assert recommended(list(reversed(posts))) == expected
    assert posts == original


def test_key_agrees_with_order_and_resolves_ties_by_id():
    posts = [post('b'), post('a'), post('x', author_id='b', like_count=1)]
    strategy = ranking.DeterministicRanking()
    inputs = context(posts)
    keyed = sorted(posts, key=lambda row: strategy.key(row, 'recommended', inputs))
    assert [row['post_id'] for row in keyed] == ['x', 'a', 'b']
    assert strategy.order(posts, 'recommended', inputs) == keyed


def test_latest_ignores_recommendation_signals_and_resolves_ties_by_id():
    posts = [post('b'), post('a'),
             post('old', age=DAY, topic_tags=['course'], post_type='answer', bookmark_count=50)]
    strategy = ranking.DeterministicRanking()
    inputs = context(posts, {'topic_tags': ['course'], 'preferred_post_types': ['answer']})
    assert strategy.key(posts[0], 'latest', inputs) == (-AS_OF, 'b')
    assert [row['post_id'] for row in strategy.order(posts, 'latest', inputs)] == ['a', 'b', 'old']
