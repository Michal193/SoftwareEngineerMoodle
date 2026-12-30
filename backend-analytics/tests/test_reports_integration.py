from urllib.parse import parse_qs, quote, urlsplit

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from app.api.routes import router


app = FastAPI()
app.include_router(router, prefix="/api/analytics")
client = TestClient(app)

TOKEN = "reports-integration-token"
COURSE_ID = "CS 101&203"
SUPABASE_URL = "http://supabase.test"
CORE_URL = "http://core.test"
COURSES_URL = "http://courses.test"


@pytest.fixture
def upstream_http(monkeypatch):
    state = {
        "auth_status": 200,
        "core_status": 200,
        "core_role": "lecturer",
        "courses_status": 200,
        "courses": [{"id": COURSE_ID, "title": "CS 101", "role": "lecturer"}],
        "grades": [],
        "assignments": [],
        "activity_rows": [],
    }
    calls = []

    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setenv("SUPABASE_KEY", "reports-integration-anon-key")
    monkeypatch.setenv("CORE_SERVICE_URL", CORE_URL)
    monkeypatch.setenv("COURSES_SERVICE_URL", COURSES_URL)

    def respond(status_code, url, payload):
        return httpx.Response(
            status_code,
            json=payload,
            request=httpx.Request("GET", url),
        )

    def fake_get(url, headers, timeout):
        calls.append({"url": url, "headers": dict(headers), "timeout": timeout})
        parsed_url = urlsplit(url)

        if parsed_url.path == "/auth/v1/user":
            assert headers == {
                "apikey": "reports-integration-anon-key",
                "Authorization": f"Bearer {TOKEN}",
            }
            if state["auth_status"] != 200:
                return respond(state["auth_status"], url, {"message": "Invalid token"})
            return respond(200, url, {"id": "lecturer-1"})

        if url == f"{CORE_URL}/api/core/me/role":
            assert headers == {"Authorization": f"Bearer {TOKEN}"}
            if state["core_status"] != 200:
                return respond(state["core_status"], url, {"detail": "Core unavailable"})
            return respond(200, url, {"role": state["core_role"]})

        if url == f"{COURSES_URL}/api/courses/mine":
            assert headers == {"Authorization": f"Bearer {TOKEN}"}
            if state["courses_status"] != 200:
                return respond(state["courses_status"], url, {"detail": "Courses unavailable"})
            return respond(200, url, state["courses"])

        if parsed_url.path.startswith("/rest/v1/"):
            assert headers["apikey"] == "reports-integration-anon-key"
            assert headers["Authorization"] == f"Bearer {TOKEN}"
            table = parsed_url.path.rsplit("/", 1)[-1]
            if table == "grades":
                return respond(200, url, state["grades"])
            if table == "assignments":
                return respond(200, url, state["assignments"])
            if table == "student_activity_logs":
                query = parse_qs(parsed_url.query)
                assert query["course_id"] == [f"eq.{COURSE_ID}"]
                limit = int(query["limit"][0])
                offset = int(query["offset"][0])
                return respond(200, url, state["activity_rows"][offset : offset + limit])

        pytest.fail(f"Unexpected upstream request: {url}")

    monkeypatch.setattr(httpx, "get", fake_get)
    return state, calls


def test_reports_routes_integrate_repositories_and_aggregate_all_activity_pages(
    upstream_http,
):
    state, calls = upstream_http
    title = 'Week 1: "Functions" & 100% complete'
    state["activity_rows"] = [
        {
            "id": index,
            "student_id": (
                "student-repeat"
                if index in {1, 1001}
                else f"student-{index}"
            ),
            "material_id": "material-1",
            "activity_type": "material_view",
            "metadata": (
                {"material_title": title, "dwell_seconds": "not-a-number"}
                if index == 2
                else {"dwell_seconds": 10}
                if index == 3
                else {
                    "material_title": title,
                    "dwell_seconds": 20 if index == 1001 else 10,
                }
            ),
        }
        for index in range(1, 1002)
    ]
    state["activity_rows"].append(
        {
            "id": 1002,
            "student_id": "student-2",
            "material_id": "material-2",
            "activity_type": "material_view",
            "metadata": None,
        }
    )

    response = client.get(
        f"/api/analytics/courses/{quote(COURSE_ID, safe='')}/engagement",
        headers={"Authorization": f"Bearer {TOKEN}"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "course_id": COURSE_ID,
        "materials": [
            {
                "material_id": "material-1",
                "material_title": title,
                "unique_viewers": 1000,
                "total_views": 1001,
                "average_dwell_seconds": pytest.approx(10010 / 1001),
            },
            {
                "material_id": "material-2",
                "material_title": None,
                "unique_viewers": 1,
                "total_views": 1,
                "average_dwell_seconds": 0.0,
            },
        ],
    }

    activity_requests = [
        call
        for call in calls
        if urlsplit(call["url"]).path.endswith("/student_activity_logs")
    ]
    assert len(activity_requests) == 2
    assert [
        parse_qs(urlsplit(call["url"]).query)["offset"][0]
        for call in activity_requests
    ] == ["0", "1000"]
    for call in activity_requests:
        query = parse_qs(urlsplit(call["url"]).query)
        assert query["order"] == ["id.asc"]
        assert query["limit"] == ["1000"]
        assert query["course_id"] == [f"eq.{COURSE_ID}"]
        assert call["headers"]["Authorization"] == f"Bearer {TOKEN}"


def test_empty_course_reports_return_zeroed_or_empty_metrics(upstream_http):
    state, calls = upstream_http

    analytics_response = client.get(
        f"/api/analytics/courses/{quote(COURSE_ID, safe='')}/analytics",
        headers={"Authorization": f"Bearer {TOKEN}"},
    )
    engagement_response = client.get(
        f"/api/analytics/courses/{quote(COURSE_ID, safe='')}/engagement",
        headers={"Authorization": f"Bearer {TOKEN}"},
    )

    assert analytics_response.status_code == 200
    assert analytics_response.json() == {
        "course_id": COURSE_ID,
        "average_grade": None,
        "median_grade": None,
        "submission_rate": 0.0,
        "graded_count": 0,
        "assignments_count": 0,
        "submitted_count": None,
        "enrolled_count": None,
    }
    assert engagement_response.status_code == 200
    assert engagement_response.json() == {"course_id": COURSE_ID, "materials": []}
    assert state["grades"] == []
    assert state["assignments"] == []
    assert any("/rest/v1/grades?" in call["url"] for call in calls)
    assert any("/rest/v1/assignments?" in call["url"] for call in calls)


@pytest.mark.parametrize(
    ("failure", "expected_status", "expected_paths"),
    [
        ("missing_token", 401, []),
        ("invalid_token", 401, ["/auth/v1/user"]),
        (
            "student_role",
            403,
            ["/auth/v1/user", "/api/core/me/role"],
        ),
        (
            "wrong_course",
            403,
            [
                "/auth/v1/user",
                "/api/core/me/role",
                "/api/courses/mine",
            ],
        ),
        (
            "core_unavailable",
            503,
            ["/auth/v1/user", "/api/core/me/role"],
        ),
        (
            "courses_unavailable",
            503,
            [
                "/auth/v1/user",
                "/api/core/me/role",
                "/api/courses/mine",
            ],
        ),
    ],
)
def test_report_route_fails_closed_before_reading_report_data(
    upstream_http,
    failure,
    expected_status,
    expected_paths,
):
    state, calls = upstream_http
    headers = {"Authorization": f"Bearer {TOKEN}"}

    if failure == "missing_token":
        headers = {}
    elif failure == "invalid_token":
        state["auth_status"] = 401
    elif failure == "student_role":
        state["core_role"] = "student"
    elif failure == "wrong_course":
        state["courses"] = [
            {"id": "another-course", "title": "Other course", "role": "lecturer"}
        ]
    elif failure == "core_unavailable":
        state["core_status"] = 503
    elif failure == "courses_unavailable":
        state["courses_status"] = 503

    response = client.get(
        f"/api/analytics/courses/{quote(COURSE_ID, safe='')}/engagement",
        headers=headers,
    )

    assert response.status_code == expected_status
    assert all(
        not urlsplit(call["url"]).path.startswith("/rest/v1/")
        for call in calls
    )
    assert [urlsplit(call["url"]).path for call in calls] == expected_paths
