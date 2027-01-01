import asyncio
from unittest.mock import AsyncMock, Mock
from uuid import uuid4
import pytest
from app.data import supabase_client as module

@pytest.mark.parametrize('allowed', [True, False, 'true'])
def test_ai_checks_same_bearer_with_assurance_rpc(monkeypatch, allowed):
    user_id = uuid4()
    monkeypatch.setenv('CORE_EMAIL_2FA_ENABLED', 'true')
    monkeypatch.setattr(module, '_config', lambda: ('https://example.invalid', 'public-key'))
    client = Mock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock()
    client.get = AsyncMock(return_value=Mock(status_code=200, json=lambda: {'id': str(user_id)}))
    client.post = AsyncMock(return_value=Mock(status_code=200, json=lambda: allowed))
    monkeypatch.setattr(module.httpx, 'AsyncClient', Mock(return_value=client))
    assert asyncio.run(module.verified_user_id('test-token')) == (user_id if allowed is True else None)
    assert client.post.call_args.args[0].endswith('/rpc/core_session_allowed')
    assert client.post.call_args.kwargs['headers']['Authorization'] == 'Bearer test-token'
