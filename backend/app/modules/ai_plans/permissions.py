from app.security.permissions import define

AI_GENERATE = define(
    "ai.generate",
    "ai",
    "Request AI-assisted workout and nutrition drafts (always reviewed before publishing)",
)
