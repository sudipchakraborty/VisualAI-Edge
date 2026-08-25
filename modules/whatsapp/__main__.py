"""Standalone command: python -m modules.whatsapp \"Test message\"."""

from __future__ import annotations

import argparse

from dotenv import load_dotenv

from . import WhatsAppClient, WhatsAppError


def main() -> int:
    parser = argparse.ArgumentParser(description="Send one Twilio WhatsApp message.")
    parser.add_argument("message", help="Message body")
    parser.add_argument("--to", help="Optional E.164 recipient override")
    parser.add_argument("--media-url", action="append", default=[])
    args = parser.parse_args()
    load_dotenv()
    try:
        with WhatsAppClient.from_env() as client:
            result = client.send(
                args.message,
                to=args.to,
                media_urls=args.media_url or None,
            )
    except WhatsAppError as error:
        print(f"WhatsApp ERROR: {error}")
        return 1
    print(f"WhatsApp OK: sid={result.sid} status={result.status} to={result.to}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

