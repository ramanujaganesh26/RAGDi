"""Pydantic schemas for authentication, users, organizations, memberships, and invitations."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from ragdi.models.auth import RoleEnum


class RegisterRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=160)
    password: str = Field(min_length=10, max_length=128)
    organization_name: str | None = Field(default=None, min_length=2, max_length=160)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=16, max_length=256)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=16, max_length=256)
    new_password: str = Field(min_length=10, max_length=128)


class UpdateProfileRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=160)
    current_password: str | None = Field(default=None, min_length=1, max_length=128)
    new_password: str | None = Field(default=None, min_length=10, max_length=128)


class UserSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    full_name: str
    is_email_verified: bool
    is_active: bool
    created_at: datetime


class OrganizationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    role: RoleEnum
    retention_days: int
    created_at: datetime


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105
    expires_in_seconds: int
    csrf_token: str
    user: UserSummary
    organizations: list[OrganizationSummary]


class CreateOrganizationRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)


class UpdateOrganizationRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    retention_days: int | None = Field(default=None, ge=7, le=3650)
    settings_json: dict[str, object] | None = None


class InviteMemberRequest(BaseModel):
    email: EmailStr
    role: RoleEnum = RoleEnum.MEMBER


class AcceptInvitationRequest(BaseModel):
    token: str = Field(min_length=16, max_length=256)


class UpdateMembershipRoleRequest(BaseModel):
    role: RoleEnum


class MemberResponse(BaseModel):
    membership_id: uuid.UUID
    user_id: uuid.UUID
    email: EmailStr
    full_name: str
    role: RoleEnum
    is_active: bool
    joined_at: datetime


class InvitationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    role: RoleEnum
    expires_at: datetime
    accepted_at: datetime | None
    created_at: datetime
