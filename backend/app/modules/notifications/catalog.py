"""Notification types (Phase 15, ADR-039). Producers call ``notify()`` with a type from here and
the variables its templates use; the gym can override the wording per channel
(``message_templates``) and each person chooses channels per type (``notification_preferences``).

In-app is always on (it is the inbox). WhatsApp is always opt-in (it's business-initiated, so
the recipient's explicit choice is the consent) and needs a gym-mapped approved template.
"""

from dataclasses import dataclass
from typing import Literal

Channel = Literal["in_app", "email", "whatsapp", "push"]
EXTERNAL: tuple[Channel, ...] = ("email", "whatsapp", "push")
ALL_CHANNELS: tuple[Channel, ...] = ("in_app", *EXTERNAL)
Audience = Literal["member", "staff"]


@dataclass(frozen=True, slots=True)
class NotificationType:
    key: str
    audience: Audience
    label: str
    description: str
    title: str  # default template, ``{var}`` placeholders
    body: str
    variables: tuple[str, ...]
    email: bool = False  # default preference per external channel
    push: bool = True


_TYPES = (
    NotificationType(
        "membership.renewal_reminder",
        "member",
        "Membership renewal reminders",
        "Before and after your membership ends",
        "Your membership {status}",
        "Your {plan} membership {status} ({end_date}). Renew at the front desk to keep training "
        "without a break.",
        ("first_name", "gym_name", "plan", "status", "end_date"),
        email=True,
    ),
    NotificationType(
        "payment.received",
        "member",
        "Payment receipts",
        "When the gym records a payment from you",
        "Payment received",
        "{gym_name} received {amount} by {method}. Receipt {receipt_no}.",
        ("first_name", "gym_name", "amount", "method", "receipt_no"),
        email=True,
    ),
    NotificationType(
        "workout.plan_assigned",
        "member",
        "New workout plans",
        "When a trainer gives you a workout plan",
        "New workout plan: {plan_name}",
        "Your trainer assigned {plan_name}. Open Train in the app to start.",
        ("first_name", "gym_name", "plan_name"),
    ),
    NotificationType(
        "nutrition.plan_assigned",
        "member",
        "New meal plans",
        "When a trainer gives you a meal plan",
        "New meal plan: {plan_name}",
        "Your trainer assigned {plan_name}. Open Nutrition in the app to see it.",
        ("first_name", "gym_name", "plan_name"),
    ),
    NotificationType(
        "event.waitlist_promoted",
        "member",
        "Event waitlist",
        "When a spot opens up for an event you're waiting for",
        "You're in: {event_title}",
        "A spot opened up, so you're now registered for {event_title} on {starts_at}.",
        ("first_name", "gym_name", "event_title", "starts_at"),
        email=True,
    ),
    NotificationType(
        "achievement.consent_requested",
        "member",
        "Wall of Fame requests",
        "When the gym wants to feature one of your achievements",
        "Share your achievement?",
        "{gym_name} would like to show “{achievement}” on the Wall of Fame. Open "
        "Profile in the app to agree or say no.",
        ("first_name", "gym_name", "achievement"),
    ),
    NotificationType(
        "notice.important",
        "member",
        "Important notices",
        "Notices the gym marks as important (closures, timetable changes)",
        "{notice_title}",
        "{excerpt}",
        ("first_name", "gym_name", "notice_title", "excerpt"),
        email=True,
    ),
    NotificationType(
        "lead.followup_due",
        "staff",
        "Enquiry follow-ups",
        "When a follow-up assigned to you is due",
        "Follow-up due: {lead_name}",
        "{channel} at {due_time}.{note}",
        ("first_name", "gym_name", "lead_name", "channel", "due_time", "note"),
    ),
    NotificationType(
        "whatsapp.message_received",
        "staff",
        "WhatsApp messages",
        "When an enquiry you own messages the gym",
        "WhatsApp from {contact}",
        "{preview}",
        ("first_name", "gym_name", "contact", "preview"),
    ),
    NotificationType(
        "ai.draft_ready",
        "staff",
        "AI drafts",
        "When an AI plan draft you requested is ready (or failed)",
        "AI {kind} draft for {member_name}",
        "The {kind} draft for {member_name} {outcome}",
        ("first_name", "gym_name", "kind", "member_name", "outcome"),
    ),
    NotificationType(
        "ai.member_plan_ready",
        "member",
        "Your personal plans",
        "When the workout or meal plan made for you is ready",
        "Your {kind} plan is ready",
        "{plan_name} was built from your goals. Open Train in the app to start.",
        ("first_name", "gym_name", "kind", "plan_name"),
    ),
)

TYPES: dict[str, NotificationType] = {t.key: t for t in _TYPES}


def default_enabled(t: NotificationType, channel: Channel) -> bool:
    if channel == "in_app":
        return True
    if channel == "email":
        return t.email
    if channel == "push":
        return t.push
    return False  # WhatsApp: explicit opt-in only
