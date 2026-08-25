"""Minimal copyable integration example."""

from modules.whatsapp import WhatsAppClient

with WhatsAppClient.from_env() as client:
    sent = client.send("VisualAI Edge WhatsApp module is ready.")
    print(f"Accepted: {sent.sid} ({sent.status})")

