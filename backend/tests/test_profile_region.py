"""Region dictionary and the optional profile field that only the community reads."""
from test_profile import BASE, account, profile_catalog, save  # noqa: F401

REGIONS = "/v1/catalog/regions"
PROFILE = "/v1/me/profile"


def with_region(**overrides):
    payload = dict(BASE)
    payload.update(overrides)
    return payload


def test_region_dictionary_requires_a_session_and_lists_the_controlled_set(client):
    assert client.get(REGIONS).status_code == 401
    account(client)
    payload = client.get(REGIONS).json()
    provinces = payload["items"]
    assert len(provinces) == 34
    assert provinces[0]["short"] == "北京"
    hunan = next(p for p in provinces if p["name"] == "湖南省")
    assert [c["short"] for c in hunan["cities"]][:2] == ["长沙", "株洲"]
    assert payload["message"]


def test_region_is_optional_and_can_be_kept_or_cleared(client, profile_catalog):
    auth = account(client)
    saved = save(client, auth, with_region(region_id="430100"), key="profile-region-0001")
    assert saved.status_code == 200, saved.text
    assert saved.json()["profile"]["region_id"] == "430100"
    assert saved.json()["profile"]["region_name"] == "湖南长沙"

    # 省略字段：保留原值
    kept = save(client, auth, with_region(expected_version=1), key="profile-region-0002")
    assert kept.status_code == 200, kept.text
    assert kept.json()["profile"]["region_name"] == "湖南长沙"

    # 显式 null：清除
    cleared = save(client, auth, with_region(expected_version=2, region_id=None), key="profile-region-0003")
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["profile"]["region_id"] is None
    assert cleared.json()["profile"]["region_name"] is None


def test_profile_without_region_still_saves(client, profile_catalog):
    auth = account(client)
    assert save(client, auth, key="profile-region-0004").status_code == 200
    assert client.get(PROFILE).json()["profile"]["region_name"] is None


def test_unknown_region_is_rejected(client, profile_catalog):
    auth = account(client)
    response = save(client, auth, with_region(region_id="atlantis"), key="profile-region-0005")
    assert response.status_code == 422, response.text
    assert response.json()["error"]["details"][0]["field"] == "body.region_id"


def test_region_is_not_read_by_the_questionnaire_projection():
    """地域不进推送：问卷投影只取身份四项与订阅，不含地域。"""
    import inspect
    from campus_backend.questionnaire import projection

    source = inspect.getsource(projection.project)
    assert "region" not in source


def test_municipalities_offer_their_own_name_only(client, profile_catalog):
    """直辖市不再往下拆区，选中就是「北京」这一级。"""
    account(client)
    provinces = client.get(REGIONS).json()["items"]
    beijing = next(p for p in provinces if p["short"] == "北京")
    assert [c["short"] for c in beijing["cities"]] == ["北京"]

    auth = account(client, email="region-municipality@example.com")
    saved = save(client, auth, with_region(region_id=beijing["cities"][0]["id"]), key="profile-region-0100")
    assert saved.status_code == 200, saved.text
    assert saved.json()["profile"]["region_name"] == "北京"
