"""Email sign-in through the config flow and the library's puzzle, with GAC's replies faked."""
import asyncio
import base64
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from gac_connect import client as library
from homeassistant.core import HomeAssistant

from custom_components.gac_connect import app_version
from custom_components.gac_connect.api import GacClient
from custom_components.gac_connect.captcha_view import flow_state
from custom_components.gac_connect.config_flow import GacConfigFlow

EMAIL = "owner@example.com"
SEND_EMAIL = "/support/api/message/verify-code/email/send-verify-code/sec"
SEND_SMS = "/support/api/message/verify-code/sms/send-verify-code/sec"
LOGIN = "/iam/api/user/login/code/sec"


def _gac(calls, refuse):
    image = base64.b64encode(b"x").decode()
    replies = {
        "/support/api/captcha/v1/get/sec": {"originalImageBase64": image, "jigsawImageBase64": image, "token": "t",
                                            "secretKey": "0123456789abcdef0123456789abcdef@DS@0123456789abcdef"},
        "/support/api/captcha/v1/check/sec": {},
        SEND_EMAIL: {"verifyCodeTicket": "ticket"}, SEND_SMS: {"verifyCodeTicket": "ticket"},
        LOGIN: {"token": "main", "refreshToken": "mainr"},
        "/iam/sso/login/sec": "sso",
        "/iam/api/user/token/refresh/sec": {"token": "main2", "refreshToken": "mainr2"},
        "/icv/api/my-vehicle/list/sec": {"bindVehicles": [{"vin": "VIN1", "vehStyleName": "AION V"}]},
    }

    async def main(self, path, body, *, authorization=None):
        calls[path] = body
        if path in refuse:
            return {"success": False, "msg": refuse[path]}
        return {"success": True, "data": replies[path]}

    async def iov(self, path, body, **kwargs):
        later = int(time.time() * 1000) + 3_600_000
        return {"success": True, "data": {"token": "iov", "refreshToken": "r", "expireTime": later, "rexpireTime": later}}

    return patch.multiple(GacClient, _main_call=main, _iov_call=iov)


def _flow(tmp_path):
    flow = GacConfigFlow()
    flow.hass = HomeAssistant(str(tmp_path))
    flow.hass.http = SimpleNamespace(register_view=Mock())
    flow.flow_id, flow.context = "flow", {"source": "user"}

    async def unique(vin):
        return None
    flow.async_set_unique_id, flow._abort_if_unique_id_configured = unique, Mock()
    return flow


def _run(tmp_path, test, refuse=None):
    calls = {}

    async def run():
        flow = _flow(tmp_path)
        with _gac(calls, refuse if refuse is not None else {}), \
             patch("custom_components.gac_connect.config_flow.async_create_clientsession", return_value=Mock()), \
             patch("custom_components.gac_connect.config_flow.get_url", return_value="http://ha.local"):
            try:
                await test(flow, calls)
            finally:
                flow._clear_puzzle()
                await flow.hass.async_stop(force=True)
    asyncio.run(run())


@pytest.mark.parametrize("typed, send, login, stored", [
    (f" {EMAIL} ", SEND_EMAIL, {"type": 2, "email": EMAIL, "mobile": "", "countryTelCode": ""},
     {"email": EMAIL, "mobile": None}),
    ("0917 123 4567", SEND_SMS, {"type": 1, "email": "", "mobile": "9171234567", "countryTelCode": "+63"},
     {"email": None, "mobile": "0917 123 4567"}),
])
def test_sign_in_by_email_or_mobile(tmp_path, typed, send, login, stored):
    async def test(flow, calls):
        shown = await flow.async_step_user({"region": "PH", "mobile": typed})
        assert shown["type"] == "external"
        assert (await flow_state(flow.hass)["flow"]["session"].submit(100)).get("verified")
        assert send in calls and ({SEND_EMAIL, SEND_SMS} - {send}).isdisjoint(calls)
        assert (await flow.async_step_sms({"code": "123456"}))["step_id"] == "remote_controls"
        assert {key: calls[LOGIN][key] for key in login} == login
        cards = await flow.async_step_remote_controls({})
        entry = await flow.async_step_cards(cards["data_schema"]({}))
        assert entry["type"] == "create_entry"
        assert {key: entry["data"][key] for key in stored} == stored
        assert entry["data"]["session"]["token"] == "iov"
    _run(tmp_path, test)


@pytest.mark.parametrize("region", ["PH", "TH"])
def test_a_malformed_email_sends_nothing(tmp_path, region):
    async def test(flow, calls):
        form = await flow.async_step_user({"region": region, "mobile": "owner@example"})
        assert form["errors"] == {"mobile": "invalid_email"} and calls == {}
    _run(tmp_path, test)


def test_an_unregistered_email_shows_the_reason(tmp_path):
    async def test(flow, calls):
        await flow.async_step_user({"region": "PH", "mobile": EMAIL})
        session = flow_state(flow.hass)["flow"]["session"]
        assert (await session.submit(100)).get("failed")
        assert "email not registered" in session.state()["msg"]
    _run(tmp_path, test, {SEND_EMAIL: "email not registered"})


def test_a_wrong_code_can_be_entered_again(tmp_path):
    refuse = {}

    async def test(flow, calls):
        await flow.async_step_user({"region": "PH", "mobile": EMAIL})
        await flow_state(flow.hass)["flow"]["session"].submit(100)
        refuse[LOGIN] = "wrong code"
        assert (await flow.async_step_sms({"code": "1"}))["errors"] == {"base": "invalid_code"}
        refuse.clear()
        assert (await flow.async_step_sms({"code": "2"}))["step_id"] == "remote_controls"
    _run(tmp_path, test, refuse)


@pytest.mark.parametrize("data, account", [
    ({"region": "PH", "email": EMAIL, "mobile": None}, EMAIL),
    ({"region": "PH", "mobile": "09171234567"}, "09171234567"),     # made before email sign-in existed
])
def test_signing_in_again_uses_the_same_account(tmp_path, data, account):
    async def test(flow, calls):
        await flow.async_step_reauth(data)
        assert flow._mobile == account
    _run(tmp_path, test)


@pytest.mark.parametrize("library_version, reported", [
    ("2.0.25", app_version.APP_VERSION), ("99.0.0", "99.0.0")])
def test_an_old_app_version_is_raised_and_a_newer_one_kept(monkeypatch, library_version, reported):
    monkeypatch.setattr(library, "APP_VERSION", library_version)
    app_version.use_current_app_version()
    assert library.APP_VERSION == reported


def test_requests_carry_the_current_app_version(tmp_path, monkeypatch):
    from custom_components.gac_connect.helpers import async_build_client

    monkeypatch.setattr(library, "APP_VERSION", "2.0.25")
    seen = []

    async def post(self, host, path, wrapper, headers, kind="request"):
        seen.append(headers["fnc-fnc-os-version-type"])
        return {"success": False}

    async def run():
        hass = HomeAssistant(str(tmp_path))
        with patch.object(GacClient, "_post", post):
            client = await async_build_client(hass, "PH", Mock())
            with pytest.raises(Exception, match="captcha"):
                await client.start_captcha()
        await hass.async_stop(force=True)
    asyncio.run(run())
    assert seen == [app_version.APP_VERSION]
