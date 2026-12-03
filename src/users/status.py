"""A user's status: how it follows the identity provider, how it moves, what it allows.

Plain functions: no I/O, no clock, no session (tests/test_boundaries.py). Named after
the concept it governs, like ``ownership.py``; the users domain keeps no generic
"rules" module.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.users.constants import UserStatus

if TYPE_CHECKING:
    from src.users.models import User

_NOT_EDITABLE = frozenset({UserStatus.SUSPENDED, UserStatus.DELETED})


def status_from_idp(enabled: bool) -> UserStatus:
    return UserStatus.ACTIVE if enabled else UserStatus.INACTIVE


def status_after_sync(user: User | None, *, enabled: bool) -> UserStatus:
    # A user the app marked DELETED stays deleted even if the identity provider
    # still lists them as enabled — deletion here is a decision, not a projection.
    if user is not None and user.status == UserStatus.DELETED:
        return UserStatus.DELETED
    return status_from_idp(enabled)


def can_update_profile(user: User) -> bool:
    return UserStatus(user.status) not in _NOT_EDITABLE


def next_status_on_deactivate(user: User) -> UserStatus:
    if user.status == UserStatus.DELETED:
        return UserStatus.DELETED
    return UserStatus.INACTIVE
