"""AB#280: the availability monitor."""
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


def test_results_are_saved_through_the_database_function(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "anon-key")
    sent = []

    def post(url, **kwargs):
        sent.append((url, kwargs["json"]))
        return httpx.Response(204, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", post)
    availability_repository.save_checks({"backend-ai": False})

    assert sent == [
        ("https://example.supabase.co/rest/v1/rpc/record_service_checks", {"p_results": {"backend-ai": False}})
    ]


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
