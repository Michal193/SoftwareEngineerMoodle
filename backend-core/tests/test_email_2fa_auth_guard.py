from unittest.mock import Mock
import pytest
from app.data import identity_repository as module

@pytest.mark.parametrize('allowed', [True, False, 'true'])
def test_core_checks_same_bearer_with_assurance_rpc(monkeypatch, allowed):
    monkeypatch.setattr(module, '_config', lambda: ('https://example.invalid', 'public-key'))
    monkeypatch.setattr(module.httpx, 'get', Mock(return_value=Mock(status_code=200, is_success=True, json=lambda: {'id': 'test-id'})))
    post = Mock(return_value=Mock(status_code=200, is_success=True, json=lambda: allowed))
    monkeypatch.setattr(module.httpx, 'post', post)
    repo = module.SupabaseIdentityRepository(require_assurance=True)
    if allowed is True:
        assert repo.current_user('test-token') == {'id':'test-id'}
    else:
        with pytest.raises(module.InvalidSession):
            repo.current_user('test-token')
    assert post.call_args.args[0].endswith('/rpc/core_session_allowed')
    assert post.call_args.kwargs['headers']['Authorization'] == 'Bearer test-token'
