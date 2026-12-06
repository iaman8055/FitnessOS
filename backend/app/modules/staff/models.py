"""Gym roles and permission assignments (RBAC with DB-configurable roles, ADR-006).

System roles (``is_system``) are seeded per gym from code templates and resolve their permission
set from those templates, so they can never drift from the keys the code declares. Custom roles
(Phase 5) store their permissions in ``role_permissions``.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    PrimaryKeyConstraint,
    String,
    UniqueConstraint,
    false,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TenantMixin, TimestampMixin, UUIDPrimaryKeyMixin


class PermissionCatalogEntry(Base):
    """Global mirror of permission keys declared in code (synced by app.scripts.sync_catalog)."""

    __tablename__ = "permission_catalog"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    module: Mapped[str] = mapped_column(String(32), nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class Role(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "roles"
    __table_args__ = (
        UniqueConstraint("gym_id", "id"),
        Index(
            "uq_roles_gym_id_template_key",
            "gym_id",
            "template_key",
            unique=True,
            postgresql_where=text("template_key IS NOT NULL"),
        ),
        Index("uq_roles_gym_id_lower_name", "gym_id", func.lower(text("name")), unique=True),
    )

    name: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str | None] = mapped_column(String(255))
    is_system: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    template_key: Mapped[str | None] = mapped_column(String(32))


class RolePermission(TenantMixin, Base):
    __tablename__ = "role_permissions"
    __table_args__ = (
        PrimaryKeyConstraint("role_id", "permission_key"),
        ForeignKeyConstraint(
            ["gym_id", "role_id"], ["roles.gym_id", "roles.id"], ondelete="CASCADE"
        ),
    )

    role_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    permission_key: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("permission_catalog.key", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )


class GymUserRole(TenantMixin, Base):
    __tablename__ = "gym_user_roles"
    __table_args__ = (
        PrimaryKeyConstraint("gym_user_id", "role_id"),
        ForeignKeyConstraint(
            ["gym_id", "gym_user_id"], ["gym_users.gym_id", "gym_users.id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["gym_id", "role_id"], ["roles.gym_id", "roles.id"], ondelete="CASCADE"
        ),
    )

    gym_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    role_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
