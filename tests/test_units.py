"""Offline unit tests: parsing, district lookup, grant normalization, licensing."""

from __future__ import annotations

import pytest

from korea_data_mcp import config, licensing
from korea_data_mcp.formatting import eok, one_line
from korea_data_mcp.http import scrub
from korea_data_mcp.sources import grants, realestate, tourism

APT_XML = """<?xml version="1.0" encoding="utf-8"?>
<response><header><resultCode>000</resultCode><resultMsg>OK</resultMsg></header>
<body><items>
<item><aptDong>10</aptDong><aptNm>테스트아파트</aptNm><buildYear>2013</buildYear>
<dealAmount>378,000</dealAmount><dealDay>3</dealDay><dealMonth>11</dealMonth>
<dealYear>2025</dealYear><excluUseAr>84.97</excluUseAr><floor>12</floor>
<sggCd>11680</sggCd><umdNm>대치동</umdNm><dealingGbn>중개거래</dealingGbn>
<cdealType> </cdealType></item>
<item><aptNm>두번째아파트</aptNm><dealAmount> 1,250,000 </dealAmount><dealDay>7</dealDay>
<dealMonth>11</dealMonth><dealYear>2025</dealYear><excluUseAr>59.9</excluUseAr>
<floor>3</floor><sggCd>11680</sggCd><umdNm>역삼동</umdNm></item>
</items><totalCount>2</totalCount><pageNo>1</pageNo><numOfRows>10</numOfRows></body></response>
"""


def test_parse_apt_xml_converts_manwon_to_krw():
    records, total = realestate.parse_apt_xml(APT_XML)
    assert total == 2
    assert records[0]["complex"] == "테스트아파트"
    assert records[0]["priceManwon"] == 378000
    assert records[0]["priceKrw"] == 378000 * 10000
    assert records[0]["dealDate"] == "2025-11-03"
    assert records[0]["areaM2"] == pytest.approx(84.97)
    assert records[1]["priceManwon"] == 1250000
    assert records[1]["district"] == "서울특별시 강남구"


def test_parse_apt_xml_reports_portal_error():
    xml = (
        "<response><header><resultCode>03</resultCode>"
        "<resultMsg>NO_DATA</resultMsg></header><body/></response>"
    )
    with pytest.raises(Exception) as excinfo:
        realestate.parse_apt_xml(xml)
    assert "NO_DATA" in str(excinfo.value)


@pytest.mark.parametrize(
    "value,expected",
    [("강남구", "11680"), ("11680", "11680"), ("서울 서초구", "11650"), ("마포구", "11440")],
)
def test_resolve_district(value, expected):
    code, name = realestate.resolve_district(value)
    assert code == expected
    assert name


def test_resolve_district_rejects_unknown():
    with pytest.raises(ValueError, match="Could not find the district"):
        realestate.resolve_district("Atlantis")


def test_normalize_month():
    assert realestate.normalize_month("2025-11") == "202511"
    assert realestate.normalize_month("202511") == "202511"
    with pytest.raises(ValueError):
        realestate.normalize_month("November")


BIZINFO = {
    "pblancNm": "[전북] 2027년 스마트공장 구축지원 사업",
    "pblancId": "PBLN_1",
    "jrsdInsttNm": "중소벤처기업부",
    "pldirSportRealmLclasCodeNm": "기술",
    "trgetNm": "중소기업",
    "reqstBeginEndDe": "2026-12-07 ~ 2027-01-06",
    "pblancUrl": "https://www.bizinfo.go.kr/x",
    "bsnsSumryCn": "문의: 02-1234-5678 help@example.com",
}


def test_normalize_bizinfo_dates_region_and_contacts():
    item = grants.normalize_bizinfo(BIZINFO)
    assert item["startDate"] == "2026-12-07"
    assert item["endDate"] == "2027-01-06"
    assert item["region"] == "전북"
    assert item["status"] in {"open", "upcoming"}
    assert "help@example.com" not in item["title"]


def test_nationwide_hashtag_list_collapses_to_jeonguk():
    text = "#서울 #부산 #대구 #인천 #광주 #대전 #울산 #경기"
    assert grants._region_from_hashtags(text) == "전국"


def test_status_of_past_deadline_is_closed():
    assert grants.status_of("2026-01-01", "2026-01-31", "Y", today=grants.today_kst()) == "closed"


def test_kstartup_normalization():
    record = {
        "pbanc_sn": 123,
        "biz_pbanc_nm": "2026 예비창업패키지 모집",
        "pbanc_ntrp_nm": "창업진흥원",
        "supt_biz_clsfc": "사업화",
        "aply_trgt_ctnt": "예비창업자",
        "supt_regin": "서울",
        "pbanc_rcpt_bgng_dt": "20261201",
        "pbanc_rcpt_end_dt": "20261231",
        "rcrt_prgs_yn": "Y",
        "detl_pg_url": "https://www.k-startup.go.kr/x",
    }
    item = grants.normalize_kstartup(record)
    assert item["id"] == "kstartup:123"
    assert item["region"] == "서울"
    assert item["endDate"] == "2026-12-31"
    assert item["status"] == "open"
    assert item["url"].startswith("https://")


def test_tourism_region_codes():
    assert tourism.region_code("서울") == "11"
    assert tourism.region_code("Jeju") == "50"
    assert tourism.region_code("") is None


def test_formatting_helpers():
    assert eok(123400) == "12.34억"
    assert eok(8400) == "8,400만원"
    assert one_line("a" * 30, 10).endswith("…")


def test_scrub_hides_service_key(monkeypatch):
    monkeypatch.setenv("DATA_GO_KR_API_KEY", "SECRETKEY1234567890")
    message = "GET https://apis.data.go.kr/x?serviceKey=SECRETKEY1234567890&page=1 failed"
    cleaned = scrub(message)
    assert "SECRETKEY1234567890" not in cleaned
    assert "***" in cleaned


# --------------------------------------------------------------------------- #
# License gating (no network: post_json is replaced)
# --------------------------------------------------------------------------- #
ORG = "00000000-0000-4000-8000-000000000000"


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    monkeypatch.setenv("POLAR_ORGANIZATION_ID", ORG)
    monkeypatch.delenv("POLAR_LICENSE_KEY", raising=False)
    licensing.reset_cache()
    yield
    licensing.reset_cache()


@pytest.mark.asyncio
async def test_license_missing_key(monkeypatch):
    monkeypatch.setenv("POLAR_ORGANIZATION_ID", ORG)
    state = await licensing.verify("")
    assert state.licensed is False and state.reason == "missing"


@pytest.mark.asyncio
async def test_license_not_configured(monkeypatch):
    monkeypatch.delenv("POLAR_ORGANIZATION_ID", raising=False)
    state = await licensing.verify("ANY-KEY")
    assert state.licensed is False and state.reason == "not_configured"


@pytest.mark.asyncio
async def test_license_valid_key(monkeypatch):
    calls: list[dict] = []

    async def fake_post(url, body, headers=None):
        calls.append(body)
        return 200, {"status": "granted", "customer_id": "cus_1", "expires_at": "2027-01-01T00:00:00Z"}

    monkeypatch.setattr(licensing, "post_json", fake_post)
    state = await licensing.verify("KEY-1")
    assert state.licensed and state.reason == "ok"
    assert calls[0]["organization_id"] == ORG
    assert calls[0]["key"] == "KEY-1"


@pytest.mark.asyncio
async def test_license_cache_avoids_second_validation(monkeypatch):
    calls: list[dict] = []

    async def fake_post(url, body, headers=None):
        calls.append(body)
        return 200, {"status": "granted"}

    monkeypatch.setattr(licensing, "post_json", fake_post)
    await licensing.verify("KEY-2")
    second = await licensing.verify("KEY-2")
    assert second.licensed and second.cached is True
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_license_invalid_key(monkeypatch):
    async def fake_post(url, body, headers=None):
        return 404, {"detail": "License key not found"}

    monkeypatch.setattr(licensing, "post_json", fake_post)
    state = await licensing.verify("WRONG")
    assert state.licensed is False and state.reason == "invalid"
    assert "WRONG" not in state.detail


@pytest.mark.asyncio
async def test_license_server_error_fails_closed(monkeypatch):
    async def fake_post(url, body, headers=None):
        return 503, {"detail": "unavailable"}

    monkeypatch.setattr(licensing, "post_json", fake_post)
    state = await licensing.verify("KEY-3")
    assert state.licensed is False and state.reason == "unverified"


@pytest.mark.asyncio
async def test_upgrade_message_mentions_price_and_tools(monkeypatch):
    monkeypatch.setenv("POLAR_CHECKOUT_URL", "https://polar.sh/demo/store")
    message = licensing.upgrade_message("korea_data_bulk_export", await licensing.verify(""))
    assert "Pro tool" in message
    assert "$15/month" in message
    assert "https://polar.sh/demo/store" in message
    assert "korea_realestate_compare" in message


def test_httpx_logging_is_silenced_so_keys_never_reach_logs():
    """data.go.kr puts the service key in the URL; httpx must not log INFO."""
    import logging

    import korea_data_mcp.http  # noqa: F401  (import applies the log levels)

    for name in ("httpx", "httpcore", "httpx2"):
        assert logging.getLogger(name).level >= logging.WARNING
