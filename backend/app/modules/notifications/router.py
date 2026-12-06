"""Notification settings API (Phase 15, ADR-039).

* ``/me/notification-preferences``, ``/me/push-subscriptions``: any signed-in gym user.
* ``/gym/message-templates``, ``/gym/notification-deliveries``: ``notifications.manage``.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.core.resources import Resources, get_resources
from app.modules.members.me_router import AnyUser
from app.modules.notifications.manage import NotificationSettingsService
from app.modules.notifications.permissions import NOTIFICATIONS_MANAGE
from app.modules.notifications.schemas import (
    ChannelLiteral,
    DeliveryOut,
    DeliveryStatsOut,
    DeliveryStatus,
    ExternalChannel,
    MessageTemplatesOut,
    MessageTemplateUpdate,
    PreferencesOut,
    PreferencesUpdate,
    PushSubscribeBody,
    PushUnsubscribeBody,
)
from app.schemas import Page
from app.security.context import RequestContext, require_permission

Res = Annotated[Resources, Depends(get_resources)]
Admin = Annotated[RequestContext, Depends(require_permission(NOTIFICATIONS_MANAGE))]

me_router = APIRouter(tags=["notifications"])
gym_router = APIRouter(tags=["notifications"])


@me_router.get("/notification-preferences", response_model=PreferencesOut)
async def my_preferences(ctx: AnyUser, res: Res) -> PreferencesOut:
    return await NotificationSettingsService(res).preferences(ctx)


@me_router.put("/notification-preferences", response_model=PreferencesOut)
async def update_my_preferences(body: PreferencesUpdate, ctx: AnyUser, res: Res) -> PreferencesOut:
    svc = NotificationSettingsService(res)
    await svc.update_preferences(ctx, body)
    return await svc.preferences(ctx)


@me_router.post("/push-subscriptions", status_code=status.HTTP_204_NO_CONTENT)
async def subscribe_push(body: PushSubscribeBody, ctx: AnyUser, res: Res) -> None:
    await NotificationSettingsService(res).subscribe_push(ctx, body)


@me_router.post("/push-subscriptions/unsubscribe", status_code=status.HTTP_204_NO_CONTENT)
async def unsubscribe_push(body: PushUnsubscribeBody, ctx: AnyUser, res: Res) -> None:
    await NotificationSettingsService(res).unsubscribe_push(ctx, body.endpoint)


@gym_router.get("/message-templates", response_model=MessageTemplatesOut)
async def message_templates(ctx: Admin, res: Res) -> MessageTemplatesOut:
    return await NotificationSettingsService(res).templates(ctx)


@gym_router.put("/message-templates/{type}/{channel}", status_code=status.HTTP_204_NO_CONTENT)
async def save_message_template(
    type: str, channel: ChannelLiteral, body: MessageTemplateUpdate, ctx: Admin, res: Res
) -> None:
    await NotificationSettingsService(res).save_template(ctx, type, channel, body)


@gym_router.delete("/message-templates/{type}/{channel}", status_code=status.HTTP_204_NO_CONTENT)
async def reset_message_template(type: str, channel: ChannelLiteral, ctx: Admin, res: Res) -> None:
    await NotificationSettingsService(res).reset_template(ctx, type, channel)


@gym_router.get("/notification-deliveries", response_model=Page[DeliveryOut])
async def notification_deliveries(
    ctx: Admin,
    res: Res,
    status: DeliveryStatus | None = None,
    channel: ExternalChannel | None = None,
    type: Annotated[str | None, Query(max_length=48)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> Page[DeliveryOut]:
    items, total = await NotificationSettingsService(res).deliveries(
        ctx, status=status, channel=channel, type_=type, page=page, page_size=page_size
    )
    return Page(items=items, page=page, page_size=page_size, total=total)


@gym_router.get("/notification-deliveries/stats", response_model=DeliveryStatsOut)
async def notification_delivery_stats(ctx: Admin, res: Res) -> DeliveryStatsOut:
    return await NotificationSettingsService(res).delivery_stats(ctx)


@gym_router.post(
    "/notification-deliveries/{delivery_id}/retry", status_code=status.HTTP_204_NO_CONTENT
)
async def retry_delivery(delivery_id: uuid.UUID, ctx: Admin, res: Res) -> None:
    await NotificationSettingsService(res).retry(ctx, delivery_id)
