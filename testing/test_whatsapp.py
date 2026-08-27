"""Offline tests for the reusable WhatsApp package."""

from __future__ import annotations

import unittest

from modules.whatsapp import WhatsAppClient, WhatsAppConfig, normalize_mobile_number


class _Response:
    ok = True
    status_code = 201
    text = ""
    reason = "Created"

    @staticmethod
    def json() -> dict[str, str]:
        return {"sid": "SM123", "status": "queued", "to": "whatsapp:+919876543210"}


class _Session:
    def __init__(self) -> None:
        self.call: dict[str, object] = {}

    def post(self, url: str, **kwargs: object) -> _Response:
        self.call = {"url": url, **kwargs}
        return _Response()

    def close(self) -> None:
        pass


class WhatsAppTests(unittest.TestCase):
    def test_indian_number_normalization(self) -> None:
        self.assertEqual(normalize_mobile_number("98765 43210"), "+919876543210")

    def test_send_uses_twilio_contract(self) -> None:
        config = WhatsAppConfig(
            account_sid="AC123",
            auth_token="secret",
            from_number="+14155238886",
            default_to="+919876543210",
        )
        session = _Session()
        result = WhatsAppClient(config, session=session).send("Edge ready")
        self.assertEqual(result.sid, "SM123")
        self.assertEqual(session.call["auth"], ("AC123", "secret"))
        self.assertIn(("Body", "Edge ready"), session.call["data"])

    def test_auth_token_is_fallback_for_incomplete_optional_api_key(self) -> None:
        config = WhatsAppConfig.from_env(
            {
                "TWILIO_ACCOUNT_SID": "AC123",
                "TWILIO_AUTH_TOKEN": "token",
                "TWILIO_API_KEY_SID": "SK123",
                "TWILIO_API_KEY_SECRET": "",
                "TWILIO_WHATSAPP_FROM": "+14155238886",
                "TWILIO_WHATSAPP_TO": "+919876543210",
            }
        )
        self.assertEqual(config.basic_auth, ("AC123", "token"))


if __name__ == "__main__":
    unittest.main()
