"""The whole sign-in, in Home Assistant, with GAC's replies faked at the client's transport."""
from __future__ import annotations

import base64
import time
from unittest.mock import patch

import pytest
from gac_connect.client import GacClient
from gac_connect.limits import DEFAULT_LIMITER
from homeassistant.config_entries import SOURCE_USER
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

DOMAIN = "gac_connect"
EMAIL = "owner@example.com"
SEND_EMAIL = "/support/api/message/verify-code/email/send-verify-code/sec"
SEND_SMS = "/support/api/message/verify-code/sms/send-verify-code/sec"
LOGIN = "/iam/api/user/login/code/sec"
VIN = "LTESTVIN000000001"


@pytest.fixture
async def gac(hass):
    assert await async_setup_component(hass, "http", {})
    calls: list[tuple[str, dict]] = []
    refuse: dict[str, str] = {}

    async def main(self, path, body, *, authorization=None):
        calls.append((path, body))
        if path in refuse:
            return {"success": False, "msg": refuse[path]}
        img = base64.b64encode(b"x").decode()
        data = {
            "/support/api/captcha/v1/get/sec": {
                "originalImageBase64": img, "jigsawImageBase64": img, "token": "t",
                "secretKey": "0123456789abcdef0123456789abcdef@DS@0123456789abcdef"},
            "/support/api/captcha/v1/check/sec": {},
            SEND_EMAIL: {"verifyCodeTicket": "ticket"},
            SEND_SMS: {"verifyCodeTicket": "ticket"},
            LOGIN: {"token": "main", "refreshToken": "mainr"},
            "/iam/sso/login/sec": "sso",
            "/iam/api/user/token/refresh/sec": {"token": "main2", "refreshToken": "mainr2"},
            "/icv/api/my-vehicle/list/sec": {"bindVehicles": [{"vin": VIN, "vehStyleName": "AION V"}]},
        }[path]
        return {"success": True, "data": data}

    async def iov(self, path, body, **kwargs):
        calls.append((path, body))
        assert path == "/sso/login"
        exp = int(time.time() * 1000) + 3_600_000
        return {"success": True, "data": {"token": "iov", "refreshToken": "iovr",
                                          "expireTime": exp, "rexpireTime": exp}}

    with (
        patch.object(GacClient, "_main_call", main),
        patch.object(GacClient, "_iov_call", iov),
        patch(f"custom_components.{DOMAIN}.async_setup_entry", return_value=True),
        patch(f"custom_components.{DOMAIN}.config_flow.get_url", return_value="http://ha.local"),
    ):
        yield calls, refuse
    DEFAULT_LIMITER.on_change = None


async def _start(hass, account, region="PH"):
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    return await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"region": region, "account": account})


async def _solve(hass, hass_client_no_auth, flow):
    http = await hass_client_no_auth()
    reply = await http.post(f"/api/gac_connect/captcha?flow_id={flow['flow_id']}", json={"x": 100})
    await hass.async_block_till_done()
    return await reply.json()


@pytest.mark.parametrize(("typed", "send", "fields", "stored"), [
    (f" {EMAIL} ", SEND_EMAIL, {"type": 2, "email": EMAIL, "mobile": "", "countryTelCode": ""},
     {"email": EMAIL, "mobile": None}),
    ("0917 123 4567", SEND_SMS, {"type": 1, "email": "", "mobile": "9171234567", "countryTelCode": "+63"},
     {"mobile": "0917 123 4567", "email": None}),
])
async def test_sign_in(hass, hass_client_no_auth, gac, typed, send, fields, stored):
    calls, _ = gac
    flow = await _start(hass, typed)
    assert flow["type"] is FlowResultType.EXTERNAL_STEP
    assert await _solve(hass, hass_client_no_auth, flow) == {"ok": True}
    form = await hass.config_entries.flow.async_configure(flow["flow_id"])
    assert form["step_id"] == "sms"
    done = await hass.config_entries.flow.async_configure(flow["flow_id"], {"code": "123456"})
    assert done["type"] is FlowResultType.CREATE_ENTRY
    sent = dict(calls)
    assert send in sent
    assert ({SEND_EMAIL, SEND_SMS} - {send}).isdisjoint(sent)
    login = sent[LOGIN]
    assert {k: login[k] for k in fields} == fields
    assert login["verifyCodeTicket"] == "ticket"
    assert {k: done["data"][k] for k in stored} == stored
    assert done["data"]["session"]["token"] == "iov"


async def test_malformed_email_sends_nothing(hass, gac):
    calls, _ = gac
    form = await _start(hass, "owner@example")
    assert form["errors"] == {"account": "invalid_email"}
    assert calls == []


async def test_unregistered_email_shows_the_reason(hass, hass_client_no_auth, gac):
    _, refuse = gac
    refuse[SEND_EMAIL] = "email not registered"
    flow = await _start(hass, EMAIL)
    assert (await _solve(hass, hass_client_no_auth, flow)).get("failed")
    http = await hass_client_no_auth()
    state = await (await http.get(f"/api/gac_connect/captcha?flow_id={flow['flow_id']}&state=1")).json()
    assert state["status"] == "failed"
    assert "email not registered" in state["msg"]


async def test_wrong_code_can_be_retried(hass, hass_client_no_auth, gac):
    _, refuse = gac
    flow = await _start(hass, EMAIL)
    await _solve(hass, hass_client_no_auth, flow)
    refuse[LOGIN] = "wrong code"
    form = await hass.config_entries.flow.async_configure(flow["flow_id"], {"code": "1"})
    assert form["errors"] == {"base": "invalid_code"}
    refuse.clear()
    done = await hass.config_entries.flow.async_configure(flow["flow_id"], {"code": "2"})
    assert done["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.parametrize(("data", "send"), [
    ({"email": EMAIL, "mobile": None}, SEND_EMAIL),
    ({"mobile": "0917 123 4567"}, SEND_SMS),        # an entry made before email sign-in existed
])
async def test_signing_in_again_uses_the_same_account(hass, hass_client_no_auth, gac, data, send):
    calls, _ = gac
    entry = MockConfigEntry(domain=DOMAIN, unique_id=VIN, data={
        "region": "PH", "vin": VIN, "model": "AION V", "session": {}, **data})
    entry.add_to_hass(hass)
    flow = await entry.start_reauth_flow(hass)
    flow = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
    await _solve(hass, hass_client_no_auth, flow)
    done = await hass.config_entries.flow.async_configure(flow["flow_id"], {"code": "123456"})
    assert done["reason"] == "reauth_successful"
    assert send in dict(calls)
    assert entry.data["session"]["token"] == "iov"
    await hass.async_block_till_done()
