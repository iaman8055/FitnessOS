from app.security.permissions import define

WHATSAPP_SEND = define(
    "whatsapp.send", "whatsapp", "Read WhatsApp conversations and reply to enquiries"
)
WHATSAPP_MANAGE = define(
    "whatsapp.manage", "whatsapp", "Connect the WhatsApp Business number and sync templates"
)
