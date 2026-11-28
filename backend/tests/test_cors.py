import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from starlette.requests import Request

from app.auth.routes import check_origin
from app.core.config import get_settings
from app.main import create_asgi_app


LOCAL_ORIGINS = [
    "http://localhost:3001", "http://127.0.0.1:3000", "https://localhost:8443",
    "http://[::1]:5179", "http://localhost:65535", "http://localhost",
]


@pytest.mark.parametrize("origin", LOCAL_ORIGINS)
def test_development_ports_support_preflight_credentials_and_auth(monkeypatch, origin):
    monkeypatch.setattr(get_settings(), "environment", "development")
    with TestClient(create_asgi_app()) as client:
        preflight = client.options('/api/v1/auth/login', headers={
            'Origin': origin, 'Access-Control-Request-Method': 'POST',
            'Access-Control-Request-Headers': 'content-type,x-erp-csrf',
        })
        assert preflight.status_code == 200
        assert preflight.headers['access-control-allow-origin'] == origin
        assert preflight.headers['access-control-allow-credentials'] == 'true'
        assert 'Origin' in preflight.headers['vary']
        response = client.get('/api/v1/health/live', headers={'Origin': origin})
        assert response.headers['access-control-allow-origin'] == origin

    request = Request({'type': 'http', 'headers': [
        (b'origin', origin.encode()), (b'x-erp-csrf', b'1'),
    ]})
    check_origin(request)


@pytest.mark.parametrize("environment,origin", [
    ('production', 'http://localhost:3001'),
    ('development', 'https://untrusted.example:3001'),
    ('development', 'http://localhost.evil.example:3001'),
    ('development', 'http://localhost:3001.evil.example'),
    ('development', 'http://localhost:3001@evil.example'),
    ('development', 'null'),
])
def test_unlisted_origins_are_rejected_by_cors_and_auth(monkeypatch, environment, origin):
    monkeypatch.setattr(get_settings(), 'environment', environment)
    with TestClient(create_asgi_app()) as client:
        response = client.options('/api/v1/auth/login', headers={
            'Origin': origin, 'Access-Control-Request-Method': 'POST',
        })
        assert response.status_code == 400
        assert 'access-control-allow-origin' not in response.headers
    with pytest.raises(HTTPException) as exc:
        check_origin(Request({'type': 'http', 'headers': [
            (b'origin', origin.encode()), (b'x-erp-csrf', b'1'),
        ]}))
    assert exc.value.status_code == 403


def test_explicit_production_origin_is_still_allowed(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, 'environment', 'production')
    monkeypatch.setattr(settings, 'cors_origins', ['https://erp.example:8443'])
    with TestClient(create_asgi_app()) as client:
        response = client.get('/api/v1/health/live', headers={'Origin': 'https://erp.example:8443'})
    assert response.headers['access-control-allow-origin'] == 'https://erp.example:8443'
    assert settings.allows_origin('https://erp.example:8443')
