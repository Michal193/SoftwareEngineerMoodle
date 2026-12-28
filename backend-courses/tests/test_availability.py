"""AB#280: the availability monitor."""
from types import SimpleNamespace

import httpx
import pytest

from app.data import availability_repository
from app.services import availability_service


@pytest.mark.parametrize("status, expected", [(200, True), (404, False), (503, False)])
def test_service_is_up_only_when_it_answers_successfully(monkeypatch, status, expected):
    monkeypatch.setattr(
        httpx, "get", lambda url, **kwargs: httpx.Response(status, request=httpx.Request("GET", url))
    )
    assert availability_repository.answers("http://backend-core:8000/health", 5) is expected


@pytest.mark.parametrize("error", [httpx.ConnectError("refused"), httpx.ReadTimeout("slow")])
def test_service_that_does_not_answer_is_down(monkeypatch, error):
    def fail(url, **kwargs):
        raise error

    monkeypatch.setattr(httpx, "get", fail)
    assert availability_repository.answers("http://backend-core:8000/health", 5) is False


def test_check_reports_every_service_and_which_one_is_down(monkeypatch):
    monkeypatch.setattr(availability_repository, "answers", lambda url, timeout: "backend-ai" not in url)

    assert availability_service.check_services() == {
        "frontend": True,
        "backend-core": True,
        "backend-courses": True,
        "backend-ai": False,
        "backend-analytics": True,
    }


@pytest.fixture
def supabase(monkeypatch):
    """A stand-in for Supabase. Records the requests; `status` is the answer to a save."""
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "anon-key")
    monkeypatch.setenv("AVAILABILITY_MONITOR_EMAIL", "monitor@example.com")
    monkeypatch.setenv("AVAILABILITY_MONITOR_PASSWORD", "test-password")
    monkeypatch.setattr(availability_repository, "_session", {"token": "", "renew_at": 0.0})
    fake = SimpleNamespace(logins=[], saves=[], status=204, expires_in=3600)

    def post(url, json, headers, **kwargs):
        request = httpx.Request("POST", url)
        if "/auth/v1/token" in url:
            fake.logins.append(json)
            body = {"access_token": f"monitor-token-{len(fake.logins)}", "expires_in": fake.expires_in}
            return httpx.Response(200, json=body, request=request)
        fake.saves.append((url, json, headers["Authorization"]))
        return httpx.Response(fake.status, request=request)

    monkeypatch.setattr(httpx, "post", post)
    return fake


def test_results_are_saved_as_the_monitor_user(supabase):
    availability_repository.save_checks({"backend-ai": False})

    assert supabase.logins == [{"email": "monitor@example.com", "password": "test-password"}]
    assert supabase.saves == [(
        "https://example.supabase.co/rest/v1/rpc/record_service_checks",
        {"p_results": {"backend-ai": False}},
        "Bearer monitor-token-1",  # never the anon key
    )]


def test_login_is_reused_until_it_is_about_to_expire(supabase):
    availability_repository.save_checks({})
    availability_repository.save_checks({})
    assert len(supabase.logins) == 1

    availability_repository._session["renew_at"] = 0.0
    availability_repository.save_checks({})
    assert len(supabase.logins) == 2


def test_rejected_login_is_replaced_next_time(supabase):
    supabase.status = 401
    with pytest.raises(httpx.HTTPStatusError):
        availability_repository.save_checks({})

    supabase.status = 204
    availability_repository.save_checks({})
    assert supabase.saves[-1][2] == "Bearer monitor-token-2"


@pytest.mark.parametrize("password", ["", "your_monitor_password_here"])
def test_without_a_monitor_login_nothing_is_sent(supabase, monkeypatch, caplog, password):
    monkeypatch.setenv("AVAILABILITY_MONITOR_PASSWORD", password)
    monkeypatch.setattr(availability_repository, "answers", lambda url, timeout: True)

    availability_service.run_check()

    assert supabase.logins == [] and supabase.saves == []
    assert "login is missing" in caplog.text


def test_failed_save_does_not_stop_the_monitor(monkeypatch, caplog):
    def fail(results):
        raise httpx.ConnectError("secret-host.internal")

    monkeypatch.setattr(availability_repository, "answers", lambda url, timeout: True)
    monkeypatch.setattr(availability_repository, "save_checks", fail)

    assert all(availability_service.run_check().values())
    assert "not saved" in caplog.text and "secret-host" not in caplog.text


@pytest.mark.parametrize("now, expected", [(120.0, 60), (150.0, 30), (179.5, 0.5)])
def test_checks_run_at_the_start_of_every_minute(now, expected):
    assert availability_service.seconds_until_next_check(now) == expected


def test_monitor_keeps_checking(monkeypatch):
    rounds = []

    def run_check():
        rounds.append(1)
        if len(rounds) == 3:
            raise KeyboardInterrupt  # the only way out of the endless loop

    monkeypatch.setattr(availability_service.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(availability_service, "run_check", run_check)

    with pytest.raises(KeyboardInterrupt):
        availability_service.run_forever()
    assert len(rounds) == 3
