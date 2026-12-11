"""Tier *internal*: X-API-Key, and the startup guard this service adds on top."""

from __future__ import annotations

import httpx
import pytest
from fastapi import FastAPI

from integrations.keycloak.client import KeycloakAdminClient
from src.config import Settings
from src.main import create_app
from tests.conftest import INTERNAL_KEY
from tests.fakes import token_endpoint


@pytest.fixture
def fake_keycloak(app: FastAPI, settings: Settings) -> list[str]:
    """The app's real KeycloakAdminClient, with only its transport swapped.

    Returns the paths it called."""
    paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        users = [{"id": "kc-1", "username": "an", "enabled": True}]
        return token_endpoint(request) or httpx.Response(200, json=users)

    app.state.keycloak = KeycloakAdminClient(
        settings.keycloak, transport=httpx.MockTransport(handler)
    )
    return paths


@pytest.mark.parametrize("headers", [{}, {"X-API-Key": "wrong"}])
async def test_without_the_right_key_it_is_401(
    client: httpx.AsyncClient, headers: dict[str, str]
) -> None:
    resp = await client.post("/internal/users/sync", headers=headers)
    assert resp.status_code == 401
    # An API key in a custom header is not an HTTP auth scheme; py-common does not
    # send a Bearer challenge here, deliberately.
    assert "www-authenticate" not in resp.headers


@pytest.mark.usefixtures("fake_keycloak")
async def test_with_the_key_it_syncs(client: httpx.AsyncClient) -> None:
    resp = await client.post("/internal/users/sync", headers={"X-API-Key": INTERNAL_KEY})
    assert resp.status_code == 200
    assert resp.json()["data"] == {"created": 1, "updated": 0, "unchanged": 0}


async def test_requests_share_one_keycloak_client(
    client: httpx.AsyncClient, fake_keycloak: list[str]
) -> None:
    for _ in range(2):
        resp = await client.post("/internal/users/sync", headers={"X-API-Key": INTERNAL_KEY})
        assert resp.status_code == 200
    # A client per request would fetch a token each time, and its breaker never open.
    assert sum(path.endswith("/token") for path in fake_keycloak) == 1
    assert len(fake_keycloak) == 3  # one token, two lists


def test_the_app_refuses_to_start_outside_dev_without_a_key(settings: Settings) -> None:
    # py-common's internal_router installs no guard at all without a key. This
    # service turns that into a startup failure rather than an open endpoint.
    staging = settings.model_copy(update={"environment": "staging"})
    staging.http = staging.http.model_copy(update={"internal_api_key": None})

    with pytest.raises(RuntimeError, match="HTTP__INTERNAL_API_KEY"):
        create_app(staging)
