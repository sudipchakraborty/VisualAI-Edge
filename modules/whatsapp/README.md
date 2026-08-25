# WhatsApp module

Drop-in synchronous Twilio WhatsApp package for VisualAI Edge. It uses `requests`
and does not require the Twilio Python SDK.

## Environment

Set `TWILIO_ACCOUNT_SID`, `TWILIO_WHATSAPP_FROM`, `TWILIO_WHATSAPP_TO`, and
either `TWILIO_AUTH_TOKEN` or both `TWILIO_API_KEY_SID` and
`TWILIO_API_KEY_SECRET`. Numbers may be E.164 or 10-digit Indian numbers.
`load_twilio_env(path)` can load only these known keys from a shared env file.

## Integrate

```python
from modules.whatsapp import WhatsAppClient

with WhatsAppClient.from_env() as whatsapp:
    result = whatsapp.send("VisualAI Edge is online")
    print(result.sid, result.status)
```

Override the recipient with `to="+919876543210"`. Add one or more public media
URLs with `media_urls="https://example.com/evidence.jpg"` or a list of URLs.

## Run standalone

From the VisualAI-Edge root:

```powershell
.\.venv\Scripts\python.exe -m modules.whatsapp "VisualAI Edge test"
```

The Twilio sender and recipient must already be approved for the configured
WhatsApp account or sandbox.
