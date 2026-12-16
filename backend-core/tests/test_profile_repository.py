import httpx
import pytest
from app.data.profile_repository import SupabaseProfileRepository
from app.services.profile_service import ProfileUnavailable


@pytest.mark.parametrize('method', ['GET', 'PATCH'])
def test_profile_uses_caller_token_and_only_updates_mobile(monkeypatch, method):
    monkeypatch.setenv('SUPABASE_URL', 'https://test.supabase.co')
    monkeypatch.setenv('SUPABASE_KEY', 'test-anon')
    def request(actual_method, url, **kwargs):
        assert actual_method == method
        assert url.endswith('/rest/v1/profiles')
        assert kwargs['headers']['Authorization'] == 'Bearer test-token'
        assert kwargs['params']['id'] == 'eq.test-id'
        assert 'role' not in kwargs['params']['select']
        if method == 'PATCH':
            assert kwargs['json'] == {'mobile_phone': '0501234567'}
        else:
            assert 'json' not in kwargs
        return httpx.Response(200, json=[{'first_name': 'Test', 'last_name': 'User',
            'national_id': '012345678', 'email': 'test@example.invalid', 'mobile_phone': None}])
    monkeypatch.setattr(httpx, 'request', request)
    repository = SupabaseProfileRepository()
    result = (repository.get_profile('test-token', 'test-id') if method == 'GET'
              else repository.update_mobile('test-token', 'test-id', '0501234567'))
    assert result == {'full_name': 'Test User', 'national_id': '012345678',
                      'academic_email': 'test@example.invalid', 'mobile': ''}


@pytest.mark.parametrize('status, data', [(503, {}), (200, {}), (200, [{}])])
def test_invalid_database_response_never_reports_success(monkeypatch, status, data):
    monkeypatch.setenv('SUPABASE_URL', 'https://test.supabase.co')
    monkeypatch.setenv('SUPABASE_KEY', 'test-anon')
    monkeypatch.setattr(httpx, 'request', lambda *a, **kw: httpx.Response(status, json=data))
    with pytest.raises(ProfileUnavailable):
        SupabaseProfileRepository().get_profile('test-token', 'test-id')
