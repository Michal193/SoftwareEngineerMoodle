"""#265 security and failure behavior; provider/DB calls are isolated substitutes."""
from contextlib import contextmanager
from copy import deepcopy
from unittest.mock import Mock
import httpx
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.api import core_admin_routes
from app.api.account_guard import admin_identity
from app.api.admin_routes import get_admin_store
from app.api.profile_routes import Identity
from app.data.admin_invitations import SupabaseInvitations
from app.data.identity_repository import InvalidSession, IdentityUnavailable
from app.services.admin_service import AdminForbidden, AdminUnavailable, create_user, validate_user, InvalidImport

ACTOR = '22222222-2222-4222-8222-222222222222'
TARGET = '44444444-4444-4444-8444-444444444444'
ROW = dict(first_name='Synthetic', last_name='Lecturer', national_id='000000042',
           email='lecturer@example.invalid', role='lecturer')
AUTH = {'Authorization': 'Bearer synthetic-only-token'}
client = TestClient(app)


class Repository:
    def __init__(self):
        self.admin = Mock()
        self.admin.conflict.return_value = None
        self.admin.verify_profile.return_value = True
        self.admin.existing_ids.return_value = ['000000042']
        self.admin.audit.return_value = []
        self.actors = []
        self.forbidden = False

    @contextmanager
    def authorized(self, actor):
        self.actors.append(actor)
        if self.forbidden:
            raise AdminForbidden()
        yield self.admin


@pytest.fixture
def dependencies():
    repository = Repository()
    invitations = Mock()
    invitations.DuplicateEmail = SupabaseInvitations.DuplicateEmail
    invitations.create.return_value = TARGET
    invitations.send.return_value = True
    identity = Mock()
    identity.current_user.return_value = {'id': ACTOR, 'user_metadata': {'role': 'student'}}
    app.dependency_overrides.update({core_admin_routes.get_identity: lambda: identity,
        core_admin_routes.get_repository: lambda: repository,
        core_admin_routes.get_invitations: lambda: invitations})
    yield repository, invitations, identity
    for dependency in (core_admin_routes.get_identity, core_admin_routes.get_repository, core_admin_routes.get_invitations):
        app.dependency_overrides.pop(dependency, None)


def test_create_uses_verified_identity_and_reports_delivery(dependencies):
    repo, provider, identity = dependencies
    response = client.post('/api/core/admin/imports/users', headers=AUTH, json=ROW)
    assert response.json() == {'status':'created', 'user_id':TARGET, 'invitation_status':'sent'}
    assert response.headers['cache-control'] == 'no-store'
    provider.create.assert_called_once_with(ROW, ACTOR)
    assert set(repo.actors) == {ACTOR}
    identity.current_user.assert_called_with('synthetic-only-token')


@pytest.mark.parametrize('extra', ['actor_id','user_id','password','status'])
def test_caller_cannot_override_authority_or_password(dependencies, extra):
    repo, provider, _ = dependencies
    response = client.post('/api/core/admin/imports/users', headers=AUTH, json={**ROW,extra:'spoof'})
    assert response.json() == {'status':'invalid'}
    provider.create.assert_not_called()


@pytest.mark.parametrize('role', ['admin','hacker',''])
def test_admin_role_cannot_be_imported(dependencies, role):
    response = client.post('/api/core/admin/imports/users', headers=AUTH, json={**ROW,'role':role})
    assert response.json() == {'status':'invalid'}
    dependencies[1].create.assert_not_called()


@pytest.mark.parametrize('endpoint,body', [('/imports/users',ROW),('/imports/existing-ids',{'national_ids':['000000042']})])
def test_absent_token_never_reaches_database(dependencies, endpoint, body):
    assert client.post('/api/core/admin'+endpoint,json=body).status_code == 401
    assert not dependencies[0].actors


@pytest.mark.parametrize('error,status', [(InvalidSession(),401),(IdentityUnavailable(),503)])
def test_invalid_or_expired_identity_stops_before_database(dependencies,error,status):
    dependencies[2].current_user.side_effect=error
    assert client.post('/api/core/admin/imports/users',headers=AUTH,json=ROW).status_code == status
    assert not dependencies[0].actors


def test_student_or_blocked_administrator_is_forbidden_even_with_claim_header(dependencies):
    dependencies[0].forbidden=True
    r=client.post('/api/core/admin/imports/users',headers={**AUTH,'X-Role':'admin'},json=ROW)
    assert r.status_code==403
    dependencies[1].create.assert_not_called()


@pytest.mark.parametrize('conflict',['national_id_exists','email_exists'])
def test_duplicate_is_not_created_or_invited(dependencies,conflict):
    dependencies[0].admin.conflict.return_value=conflict
    r=client.post('/api/core/admin/imports/users',headers=AUTH,json=ROW)
    assert r.json()=={'status':conflict}
    dependencies[1].create.assert_not_called()
    dependencies[1].send.assert_not_called()


def test_missing_migration_fails_before_any_provider_write(dependencies):
    dependencies[0].admin.check_import_ready.side_effect=AdminUnavailable()
    assert client.post('/api/core/admin/imports/users',headers=AUTH,json=ROW).status_code==503
    dependencies[1].create.assert_not_called()


def test_provider_timeout_is_unknown_never_blindly_retried(dependencies):
    dependencies[1].create.side_effect=AdminUnavailable()
    r=client.post('/api/core/admin/imports/users',headers=AUTH,json=ROW)
    assert r.json()=={'status':'unknown','retry_safe':False}
    assert dependencies[1].create.call_count==1
    dependencies[1].send.assert_not_called()


def test_profile_mismatch_does_not_send_invite(dependencies):
    dependencies[0].admin.verify_profile.return_value=False
    assert client.post('/api/core/admin/imports/users',headers=AUTH,json=ROW).json()['status']=='unknown'
    dependencies[1].send.assert_not_called()


def test_database_failure_after_auth_write_marks_import_unknown(dependencies):
    repository, provider, _ = dependencies
    repository.admin.verify_profile.side_effect = AdminUnavailable()

    response = client.post('/api/core/admin/imports/users', headers=AUTH, json=ROW)

    assert response.json() == {'status': 'unknown', 'retry_safe': False}
    provider.create.assert_called_once()
    provider.send.assert_not_called()


def test_failed_email_is_not_false_creation_failure(dependencies):
    dependencies[1].send.return_value=False
    assert client.post('/api/core/admin/imports/users',headers=AUTH,json=ROW).json()=={
        'status':'created','user_id':TARGET,'invitation_status':'pending'}


@pytest.fixture
def trusted_csv(monkeypatch, dependencies):
    monkeypatch.setenv("CORE_TRUSTED_IMPORT_ENABLED", "true")
    app.dependency_overrides[admin_identity] = lambda: Identity(user_id=ACTOR, token="synthetic")
    legacy_store = Mock(side_effect=AssertionError("Trusted CSV called the legacy store"))
    app.dependency_overrides[get_admin_store] = lambda: legacy_store
    yield dependencies
    app.dependency_overrides.pop(admin_identity, None)
    app.dependency_overrides.pop(get_admin_store, None)


def test_csv_preview_and_mixed_import_use_trusted_interface(trusted_csv):
    repository, invitations, _ = trusted_csv
    invitations.send.return_value = False
    data = (
        b"national_id,first_name,last_name,email,role\n"
        b"000000018,New,Lecturer,new@example.test,lecturer\n"
        b"000000042,Existing,Student,existing@example.test,student\n"
        b"000000026,Bad,Role,bad@example.test,admin\n"
    )
    files = {"file": ("users.csv", data, "text/csv")}
    preview = client.post("/api/core/admin/users/import/preview", files=files)
    assert preview.status_code == 200
    assert preview.json()["summary"] == {"total": 3, "valid": 1, "duplicate": 1, "error": 1}
    invitations.create.assert_not_called()

    response = client.post("/api/core/admin/users/import", files=files)
    assert response.status_code == 200
    report = response.json()
    assert report["summary"] == {"imported": 1, "skipped": 1, "rejected": 1, "total": 3}
    assert [row["outcome"] for row in report["rows"]] == ["imported", "skipped", "rejected"]
    assert "שליחת ההזמנה לא אושרה" in report["rows"][0]["reason"]
    assert "שליחת ההזמנה לא אושרה" in report["csv"]
    invitations.create.assert_called_once_with({
        "national_id": "000000018", "first_name": "New", "last_name": "Lecturer",
        "email": "new@example.test", "role": "lecturer",
    }, ACTOR)
    repository.admin.existing_ids.assert_called_with(["000000018", "000000026", "000000042"])


def test_csv_stops_after_uncertain_provider_write(trusted_csv):
    repository, invitations, _ = trusted_csv
    repository.admin.existing_ids.return_value = []
    invitations.create.side_effect = AdminUnavailable()
    data = (
        b"national_id,first_name,last_name,email,role\n"
        b"000000018,First,Student,first@example.test,student\n"
        b"000000026,Second,Student,second@example.test,student\n"
    )
    response = client.post(
        "/api/core/admin/users/import", files={"file": ("users.csv", data, "text/csv")},
    )
    assert response.status_code == 200
    assert response.json()["complete"] is False
    assert [row["outcome"] for row in response.json()["results"]] == ["unknown", "not_attempted"]
    invitations.create.assert_called_once()
    invitations.send.assert_not_called()


def test_csv_requires_trusted_admin_even_when_legacy_guard_passes(trusted_csv):
    repository, invitations, _ = trusted_csv
    repository.forbidden = True
    data = b"national_id,first_name,last_name,email,role\n000000018,A,B,a@example.test,student\n"
    for endpoint in ("/api/core/admin/users/import/preview", "/api/core/admin/users/import"):
        response = client.post(endpoint, files={"file": ("users.csv", data, "text/csv")})
        assert response.status_code == 403
    invitations.create.assert_not_called()


def test_existing_ids_only_for_requested_rows(dependencies):
    r=client.post('/api/core/admin/imports/existing-ids',headers=AUTH,json={'national_ids':['000000042']})
    assert r.json()=={'national_ids':['000000042']}
    dependencies[0].admin.existing_ids.assert_called_once_with(['000000042'])
    assert r.headers['cache-control']=='no-store'


def test_existing_ids_rejects_large_or_malformed_input(dependencies):
    for ids in (['000000042']*1001,['1) or true']):
        assert client.post('/api/core/admin/imports/existing-ids',headers=AUTH,json={'national_ids':ids}).status_code==422
    dependencies[0].admin.existing_ids.assert_not_called()


def test_audit_pagination_and_no_unbounded_queries(dependencies):
    assert client.get('/api/core/admin/audit-log?before=20&limit=10',headers=AUTH).json()=={'events':[]}
    dependencies[0].admin.audit.assert_called_once_with(20,10)
    assert client.get('/api/core/admin/audit-log?limit=201',headers=AUTH).status_code==422


@pytest.fixture
def provider_config(monkeypatch):
    monkeypatch.setenv('SUPABASE_URL','https://project.example.invalid')
    monkeypatch.setenv('CORE_AUTH_ADMIN_KEY','synthetic-server-key')
    monkeypatch.setenv('CORE_INVITE_REDIRECT_URL','https://app.example.invalid/reset-password')


def test_provider_uses_only_server_metadata_for_role(monkeypatch,provider_config):
    seen=[]
    def post(url,**kwargs):
        seen.append((url,kwargs))
        return httpx.Response(200,json={'id':TARGET,'email':ROW['email']})
    monkeypatch.setattr(httpx,'post',post)
    provider=SupabaseInvitations()
    assert provider.create(ROW,ACTOR)==TARGET
    assert provider.send(ROW['email'],TARGET)
    body=seen[0][1]['json']
    assert 'password' not in body
    assert 'role' not in body['user_metadata']
    assert body['app_metadata']=={'moodle_import_role':'lecturer','moodle_import_actor':ACTOR}
    assert seen[1][1]['params']=={'redirect_to':'https://app.example.invalid/reset-password'}


def test_provider_sanitizes_upstream_secret_and_timeout(monkeypatch,provider_config):
    def fail(*args,**kwargs): raise httpx.ConnectError('private credential data')
    monkeypatch.setattr(httpx,'post',fail)
    with pytest.raises(AdminUnavailable) as exc:
        SupabaseInvitations().create(ROW,ACTOR)
    assert 'private credential data' not in str(exc.value)
    assert SupabaseInvitations().send(ROW['email'],TARGET) is False


def test_provider_rejects_missing_key_before_call(monkeypatch,provider_config):
    monkeypatch.delenv('CORE_AUTH_ADMIN_KEY')
    with pytest.raises(AdminUnavailable): SupabaseInvitations().check_ready()
