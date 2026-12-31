from unittest.mock import Mock
from uuid import uuid4
import pytest
from app.data import supabase_client as module

@pytest.mark.parametrize('allowed', [True, False, 'true'])
def test_courses_checks_same_bearer_with_assurance_rpc(monkeypatch, allowed):
    user_id = str(uuid4())
    monkeypatch.setenv('CORE_EMAIL_2FA_ENABLED', 'true')
    monkeypatch.setattr(module, '_config', lambda: ('https://example.invalid', 'public-key'))
    monkeypatch.setattr(module.httpx, 'get', Mock(return_value=Mock(status_code=200, json=lambda: {'id': user_id})))
    post = Mock(return_value=Mock(status_code=200, json=lambda: allowed))
    monkeypatch.setattr(module.httpx, 'post', post)
    assert module.get_authenticated_user('test-token') == (user_id if allowed is True else None)
    assert post.call_args.args[0].endswith('/rpc/core_session_allowed')
    assert post.call_args.kwargs['headers']['Authorization'] == 'Bearer test-token'
