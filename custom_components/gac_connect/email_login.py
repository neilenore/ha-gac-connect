"""Sign-in with a code sent by email, for accounts registered with an email address.

The gac-connect library signs in with a mobile number only. The service takes the
same steps for an email address: solve the slide puzzle, ask for a code, send the
code back. Only the endpoint that sends the code and a few fields differ, so this
module makes those two requests through the library's client and leaves the rest
(encryption, signing, request limits, the vehicle session) to it.

It relies on client internals, so it can go once the library offers the same thing.
"""
from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from gac_connect.errors import LoginError

if TYPE_CHECKING:
    from gac_connect.client import GacClient

_SEND_CODE = "/support/api/message/verify-code/email/send-verify-code/sec"
_LOGIN = "/iam/api/user/login/code/sec"
_LOGIN_BY_EMAIL = 2     # "type" of a code login; 1 is by mobile number


def is_email(account: str | None) -> bool:
    """Whether the user typed an email address rather than a mobile number."""
    return "@" in (account or "")


def valid_email(account: str) -> bool:
    return re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s.]+", account.strip()) is not None


async def request_email(client: GacClient, email: str, x: int) -> None:
    """Verify the puzzle at offset ``x`` and send a login code to ``email``."""
    captcha = await client._verify_captcha(x)
    resp = await client._main_call(_SEND_CODE, {
        "msgBizCode": "userLogin", "email": email.strip(), "mobile": "",
        "captchaType": "blockPuzzle", "captchaTicket": captcha.ticket(x),
        "captchaRandomStr": captcha.point_json(x), "type": 1, "sendType": 1,
    })
    ticket = _data(resp).get("verifyCodeTicket")
    if not isinstance(ticket, str) or not ticket:
        raise LoginError(f"could not send email code: {_reason(resp)}")
    client._verify_ticket = ticket


async def login_email(client: GacClient, email: str, code: str) -> None:
    """Complete sign-in with the emailed code, then open a vehicle session."""
    ticket = getattr(client, "_verify_ticket", None)
    if not ticket:
        raise LoginError("request_email must succeed first")
    resp = await client._main_call(_LOGIN, {
        "verifyCodeTicket": ticket, "verifyCode": code.strip(), "type": _LOGIN_BY_EMAIL,
        "countryTelCode": "", "mobile": "", "email": email.strip(),
        "protocolList": ["COMMON_PRIVACY_POLICY", "COMMON_USER_AGREEMENT"],
    })
    data = _data(resp)
    token = data.get("token")
    if not isinstance(token, str) or not token:
        raise LoginError(f"code login failed: {_reason(resp)}")
    client.session.main_token = token
    client.session.main_refresh_token = data.get("refreshToken")
    await _open_vehicle_session(client)


async def _open_vehicle_session(client: GacClient) -> None:
    try:
        # gac-connect 0.5 marks a new sign-in, so that it replaces any saved session
        establish = client._establish_iov(sign_in=True)
    except TypeError:
        establish = client._establish_iov()
    await establish


def _data(resp: Any) -> dict[str, Any]:
    """The payload of a successful reply; empty for anything else."""
    if not isinstance(resp, dict) or not resp.get("success"):
        return {}
    data = resp.get("data")
    return data if isinstance(data, dict) else {}


def _reason(resp: Any) -> str:
    if isinstance(resp, dict):
        return str(resp.get("msg") or resp.get("code") or "no reason given")[:200]
    return "unexpected reply"


class EmailSender:
    """Lets the library's PuzzleSession send the code by email instead of SMS."""

    def __init__(self, client: GacClient) -> None:
        self._client = client

    async def request_sms(self, account: str, x: int) -> None:
        await request_email(self._client, account, x)

    async def start_captcha(self) -> Any:
        return await self._client.start_captcha()
