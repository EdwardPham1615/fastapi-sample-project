"""A body over HTTP__MAX_BODY_BYTES is refused with Problem Details, declared or streamed.

The limit is py-common's default: this service sets none of its own.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx
import pytest

from src.config import get_settings
from tests.fakes import make_user

LIMIT = get_settings().http.max_body_bytes or 0
TOO_BIG = b'{"first_name": "' + b"a" * LIMIT + b'"}'


@pytest.fixture
async def logged_in(save: Any, login_as: Callable[[str], None]) -> None:
    # Logged in, so nothing but the size can refuse the request.
    await save(make_user(oidc_provider_id="kc-an"))
    login_as("kc-an")


async def _chunks() -> AsyncIterator[bytes]:
    for start in range(0, len(TOO_BIG), 64 * 1024):
        yield TOO_BIG[start : start + 64 * 1024]


@pytest.mark.usefixtures("logged_in")
@pytest.mark.parametrize("chunked", [False, True], ids=["content-length", "chunked"])
async def test_a_body_over_the_limit_is_refused_as_a_problem(
    client: httpx.AsyncClient, chunked: bool
) -> None:
    assert LIMIT > 0
    body = _chunks() if chunked else TOO_BIG
    resp = await client.patch(
        "/v1/users/me", content=body, headers={"content-type": "application/json"}
    )
    assert resp.status_code == 413
    assert resp.headers["content-type"].startswith("application/problem+json")


@pytest.mark.usefixtures("logged_in")
async def test_a_body_under_the_limit_goes_through(client: httpx.AsyncClient) -> None:
    resp = await client.patch("/v1/users/me", json={"first_name": "An"})
    assert resp.status_code == 200
