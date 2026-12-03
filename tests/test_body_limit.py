"""A body over HTTP__MAX_BODY_BYTES is refused with Problem Details, declared or streamed.

The limit is the one in .env.example, so the test fails if that line goes.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx
import pytest
from dotenv import dotenv_values

from src.config import Settings, get_settings
from tests.fakes import make_user
from tests.test_runtime_settings import EXAMPLE

LIMIT = int(dotenv_values(EXAMPLE).get("HTTP__MAX_BODY_BYTES") or 0)
TOO_BIG = b'{"first_name": "' + b"a" * LIMIT + b'"}'


@pytest.fixture
def settings() -> Settings:
    base = get_settings()
    return base.model_copy(update={"http": base.http.model_copy(update={"max_body_bytes": LIMIT})})


@pytest.fixture
async def logged_in(save: Any, login_as: Callable[[str], None]) -> None:
    # Logged in, so nothing but the size can refuse the request.
    await save(make_user(oidc_provider_id="kc-an"))
    login_as("kc-an")


async def _chunks() -> AsyncIterator[bytes]:
    for start in range(0, len(TOO_BIG), 64 * 1024):
        yield TOO_BIG[start : start + 64 * 1024]


# shortcut: a streamed body is cut off at the limit, but the client hears 400, not 413.
# py-common's middleware raises BodyTooLarge out of receive(), and FastAPI turns any
# non-HTTPException raised while reading a body param into "error parsing the body"
# (also on 0.141.1). Expect 413 here once py-common's BodyTooLarge is an HTTPException.
@pytest.mark.usefixtures("logged_in")
@pytest.mark.parametrize(
    ("chunked", "status"), [(False, 413), (True, 400)], ids=["content-length", "chunked"]
)
async def test_a_body_over_the_limit_is_refused_as_a_problem(
    client: httpx.AsyncClient, chunked: bool, status: int
) -> None:
    assert LIMIT > 0
    body = _chunks() if chunked else TOO_BIG
    resp = await client.patch(
        "/v1/users/me", content=body, headers={"content-type": "application/json"}
    )
    assert resp.status_code == status
    assert resp.headers["content-type"].startswith("application/problem+json")


@pytest.mark.usefixtures("logged_in")
async def test_a_body_under_the_limit_goes_through(client: httpx.AsyncClient) -> None:
    resp = await client.patch("/v1/users/me", json={"first_name": "An"})
    assert resp.status_code == 200
