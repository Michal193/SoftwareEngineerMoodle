from datetime import datetime, timezone
from urllib.parse import parse_qs

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from app.api import routes
from app.data import activity_repo, supabase_client
from app.data.supabase_client import UnauthorizedUser
from app.services import activity_service

app = FastAPI()
app.include_router(routes.router, prefix="/api/analytics")
client = TestClient(app)

LECTURER_ID = "33333333-3333-3333-3333-333333333333"
LECTURER_HEADERS = {"Authorization": "Bearer lecturer-token"}


@pytest.fixture
def auth_as_lecturer(monkeypatch):
    def fake_get_user(token: str):
        if token == "lecturer-token":
            return {"id": LECTURER_ID}
        raise UnauthorizedUser("Invalid token")

    monkeypatch.setattr(supabase_client, "get_user_from_token", fake_get_user)


def test_engagement_metrics_deduplicate_viewers_and_average_dwell_time(monkeypatch):
    rows = [
        {
            "material_id": "material-1",
            "student_id": "student-1",
            "activity_type": "material_view",
            "metadata": {
                "duration_seconds": 60,
                "material_title": "Lecture slides",
            },
        },
        {
            "material_id": "material-1",
            "student_id": "student-1",
            "activity_type": "material_view",
            "metadata": {
                "dwell_seconds": 30,
                "material_title": "Lecture slides",
            },
        },
        {
            "material_id": "material-1",
            "student_id": "student-2",
            "activity_type": "material_view",
            "metadata": {},
        },
        {
            "material_id": "material-1",
            "student_id": "student-3",
            "activity_type": "material_click",
            "metadata": {"duration_seconds": 300},
        },
        {
            "material_id": "material-2",
            "student_id": "student-1",
            "activity_type": "material_download",
            "metadata": None,
        },
    ]
    captured = {}

    def fake_list_course_activity(course_id, user_token=None, **filters):
        captured["course_id"] = course_id
        captured["user_token"] = user_token
        captured["filters"] = filters
        return rows

    monkeypatch.setattr(activity_repo, "list_course_activity", fake_list_course_activity)

    summary = activity_service.get_material_engagement_metrics(
        "course-1",
        user_token="lecturer-token",
    )

    assert captured == {
        "course_id": "course-1",
        "user_token": "lecturer-token",
        "filters": {
            "date_from": None,
            "date_to": None,
            "material_type": None,
            "student_id": None,
        },
    }
    assert summary.course_id == "course-1"
    assert summary.materials[0].model_dump() == {
        "material_id": "material-1",
        "material_title": "Lecture slides",
        "material_type": None,
        "last_activity_at": None,
        "unique_viewers": 2,
        "total_views": 3,
        "average_dwell_seconds": 30.0,
    }
    assert summary.materials[1].model_dump() == {
        "material_id": "material-2",
        "material_title": None,
        "material_type": None,
        "last_activity_at": None,
        "unique_viewers": 0,
        "total_views": 0,
        "average_dwell_seconds": 0.0,
    }


def test_missing_dwell_metadata_defaults_to_zero(monkeypatch):
    monkeypatch.setattr(
        activity_repo,
        "list_course_activity",
        lambda *_args, **_kwargs: [
            {
                "material_id": "material-1",
                "student_id": "student-1",
                "activity_type": "material_view",
                "metadata": {"duration_seconds": 20},
            },
            {
                "material_id": "material-1",
                "student_id": "student-2",
                "activity_type": "material_view",
                "metadata": None,
            },
        ],
    )

    summary = activity_service.get_material_engagement_metrics("course-1")

    assert summary.materials[0].average_dwell_seconds == 10.0


def test_empty_activity_returns_empty_material_metrics(monkeypatch):
    monkeypatch.setattr(activity_repo, "list_course_activity", lambda *_args, **_kwargs: [])

    summary = activity_service.get_material_engagement_metrics("course-1")

    assert summary.model_dump() == {"course_id": "course-1", "materials": []}


def test_engagement_endpoint_fails_closed_when_authorization_is_unavailable(
    auth_as_lecturer,
    monkeypatch,
):
    monkeypatch.setattr(
        activity_repo,
        "list_course_activity",
        lambda *_args, **_kwargs: pytest.fail("must not read activity without verified course access"),
    )

    response = client.get(
        "/api/analytics/courses/course-1/engagement",
        headers=LECTURER_HEADERS,
    )

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Course authorization verification unavailable"
    }


def test_engagement_endpoint_rejects_lecturer_without_course_access(
    auth_as_lecturer,
    monkeypatch,
):
    monkeypatch.setattr(routes, "verify_lecturer_course_access", lambda *_: False)
    monkeypatch.setattr(
        activity_repo,
        "list_course_activity",
        lambda *_args, **_kwargs: pytest.fail("must not read activity for an unauthorized course"),
    )

    response = client.get(
        "/api/analytics/courses/course-1/engagement",
        headers=LECTURER_HEADERS,
    )

    assert response.status_code == 403


def test_engagement_endpoint_returns_summary_after_access_is_verified(
    auth_as_lecturer,
    monkeypatch,
):
    access_checks = []
    activity_calls = []
    monkeypatch.setattr(
        routes,
        "verify_lecturer_course_access",
        lambda user_id, course_id, token: access_checks.append(
            (user_id, course_id, token)
        )
        or True,
    )
    monkeypatch.setattr(
        activity_repo,
        "list_course_activity",
        lambda course_id, user_token=None, **filters: activity_calls.append(
            (course_id, user_token)
        )
        or [
            {
                "material_id": "material-1",
                "student_id": "student-1",
                "activity_type": "material_view",
                "metadata": {"dwell_seconds": 45},
            }
        ],
    )

    response = client.get(
        "/api/analytics/courses/course-1/engagement",
        headers=LECTURER_HEADERS,
    )

    assert response.status_code == 200
    assert response.json() == {
        "course_id": "course-1",
        "materials": [
            {
                "material_id": "material-1",
                "material_title": None,
                "material_type": None,
                "last_activity_at": None,
                "unique_viewers": 1,
                "total_views": 1,
                "average_dwell_seconds": 45.0,
            }
        ],
    }
    assert access_checks == [(LECTURER_ID, "course-1", "lecturer-token")]
    assert activity_calls == [("course-1", "lecturer-token")]


def test_activity_repository_queries_only_the_requested_course(monkeypatch):
    calls = []

    def fake_select(table, query, user_token=None):
        calls.append((table, query, user_token))
        return []

    monkeypatch.setattr(supabase_client, "select", fake_select)

    assert activity_repo.list_course_activity(
        "CS 101&status=eq.completed",
        user_token="lecturer-token",
    ) == []
    assert calls == [
        (
            "student_activity_logs",
            "select=id,student_id,material_id,activity_type,metadata,created_at"
            "&course_id=eq.CS%20101%26status%3Deq.completed"
            "&order=id.asc&limit=1000&offset=0",
            "lecturer-token",
        )
    ]


def test_engagement_metrics_aggregate_across_activity_pages(monkeypatch):
    rows = [
        {
            "id": index,
            "material_id": "material-1",
            "student_id": "student-1" if index in {1, 1001} else f"student-{index}",
            "activity_type": "material_view",
            "metadata": {"dwell_seconds": 20 if index == 1001 else 10},
        }
        for index in range(1, 1002)
    ]
    calls = []

    def fake_select(table, query, user_token=None):
        parameters = dict(part.split("=", 1) for part in query.split("&"))
        limit = int(parameters["limit"])
        offset = int(parameters["offset"])
        calls.append((table, parameters, user_token))
        return rows[offset : offset + limit]

    monkeypatch.setattr(supabase_client, "select", fake_select)

    summary = activity_service.get_material_engagement_metrics(
        "course-1",
        user_token="lecturer-token",
    )

    metric = summary.materials[0]
    assert metric.total_views == 1001
    assert metric.unique_viewers == 1000
    assert metric.average_dwell_seconds == pytest.approx(10020 / 1001)
    assert [call[1]["offset"] for call in calls] == ["0", "1000"]
    assert all(call[1]["limit"] == "1000" for call in calls)
    assert all(call[1]["order"] == "id.asc" for call in calls)
    assert all(call[1]["course_id"] == "eq.course-1" for call in calls)
    assert all(call[2] == "lecturer-token" for call in calls)


def test_activity_repository_stops_after_empty_page_on_exact_multiple(monkeypatch):
    rows = [{"id": row_id} for row_id in range(1, 5)]
    calls = []

    def fake_select(table, query, user_token=None):
        parameters = parse_qs(query)
        limit = int(parameters["limit"][0])
        offset = int(parameters["offset"][0])
        calls.append((table, parameters, user_token))
        return rows[offset : offset + limit]

    monkeypatch.setattr(supabase_client, "select", fake_select)

    result = activity_repo.list_course_activity(
        "course-1",
        user_token="lecturer-token",
        page_size=2,
    )

    assert result == rows
    assert [call[1]["offset"] for call in calls] == [["0"], ["2"], ["4"]]
    assert all(call[1]["order"] == ["id.asc"] for call in calls)


def test_activity_repository_applies_encoded_filters_to_every_request(monkeypatch):
    calls = []

    def fake_select(table, query, user_token=None):
        calls.append((table, parse_qs(query), user_token))
        return []

    monkeypatch.setattr(supabase_client, "select", fake_select)

    assert activity_repo.list_course_activity(
        "course-1",
        user_token="lecturer-token",
        date_from=datetime(2026, 12, 1, tzinfo=timezone.utc),
        date_to=datetime(2026, 12, 7, 23, 59, tzinfo=timezone.utc),
        material_type="application/pdf",
        student_id="student-1",
    ) == []

    assert len(calls) == 1
    table, query, token = calls[0]
    assert table == "student_activity_logs"
    assert query["course_id"] == ["eq.course-1"]
    assert query["created_at"] == [
        "gte.2026-12-01T00:00:00+00:00",
        "lte.2026-12-07T23:59:00+00:00",
    ]
    assert query["metadata->>material_type"] == ["eq.application/pdf"]
    assert query["student_id"] == ["eq.student-1"]
    assert query["order"] == ["id.asc"]
    assert query["limit"] == ["1000"]
    assert token == "lecturer-token"


@pytest.mark.parametrize(
    ("filter_kwargs", "expected_key", "expected_value"),
    [
        (
            {"date_from": datetime(2026, 12, 1, tzinfo=timezone.utc)},
            "created_at",
            ["gte.2026-12-01T00:00:00+00:00"],
        ),
        (
            {"date_to": datetime(2026, 12, 7, tzinfo=timezone.utc)},
            "created_at",
            ["lte.2026-12-07T00:00:00+00:00"],
        ),
        (
            {"material_type": "application/pdf"},
            "metadata->>material_type",
            ["eq.application/pdf"],
        ),
        ({"student_id": "student-1"}, "student_id", ["eq.student-1"]),
    ],
)
def test_activity_repository_supports_individual_filters(
    monkeypatch,
    filter_kwargs,
    expected_key,
    expected_value,
):
    captured = {}

    def fake_select(_table, query, user_token=None):
        captured["query"] = parse_qs(query)
        captured["user_token"] = user_token
        return []

    monkeypatch.setattr(supabase_client, "select", fake_select)

    assert activity_repo.list_course_activity(
        "course-1",
        user_token="lecturer-token",
        **filter_kwargs,
    ) == []

    assert captured["query"][expected_key] == expected_value
    assert captured["query"]["order"] == ["id.asc"]
    assert captured["user_token"] == "lecturer-token"


@pytest.mark.parametrize(
    ("sort_by", "sort_order", "expected_order"),
    [
        ("material", "asc", ["Alpha", "Beta"]),
        ("material", "desc", ["Beta", "Alpha"]),
        ("unique_viewers", "asc", ["Alpha", "Beta"]),
        ("unique_viewers", "desc", ["Beta", "Alpha"]),
        ("total_views", "asc", ["Alpha", "Beta"]),
        ("total_views", "desc", ["Beta", "Alpha"]),
        ("average_dwell_seconds", "asc", ["Alpha", "Beta"]),
        ("average_dwell_seconds", "desc", ["Beta", "Alpha"]),
        ("date", "asc", ["Alpha", "Beta"]),
        ("date", "desc", ["Beta", "Alpha"]),
    ],
)
def test_engagement_metrics_sort_materials_deterministically(
    monkeypatch,
    sort_by,
    sort_order,
    expected_order,
):
    rows = [
        {
            "id": 1,
            "student_id": "student-1",
            "material_id": "material-a",
            "activity_type": "material_view",
            "metadata": {"material_title": "Alpha", "dwell_seconds": 10},
            "created_at": "2026-12-01T10:00:00Z",
        },
        {
            "id": 2,
            "student_id": "student-1",
            "material_id": "material-b",
            "activity_type": "material_view",
            "metadata": {"material_title": "Beta", "dwell_seconds": 20},
            "created_at": "2026-12-02T10:00:00Z",
        },
        {
            "id": 3,
            "student_id": "student-2",
            "material_id": "material-b",
            "activity_type": "material_view",
            "metadata": {"material_title": "Beta", "dwell_seconds": 30},
            "created_at": "2026-12-03T10:00:00Z",
        },
    ]
    monkeypatch.setattr(
        activity_repo,
        "list_course_activity",
        lambda *_args, **_kwargs: rows,
    )

    summary = activity_service.get_material_engagement_metrics(
        "course-1",
        sort_by=sort_by,
        sort_order=sort_order,
    )

    assert [material.material_title for material in summary.materials] == expected_order
    if sort_by == "date" and sort_order == "desc":
        assert summary.materials[0].last_activity_at == datetime(
            2026, 12, 3, 10, tzinfo=timezone.utc
        )


def test_engagement_endpoint_filters_and_sorts_with_real_query_parameters(
    auth_as_lecturer,
    monkeypatch,
):
    monkeypatch.setattr(routes, "verify_lecturer_course_access", lambda *_args: True)
    calls = []
    rows = [
        {
            "id": 1,
            "student_id": "student-1",
            "material_id": "material-a",
            "activity_type": "material_view",
            "metadata": {
                "material_title": "Alpha",
                "material_type": "application/pdf",
                "dwell_seconds": 30,
            },
            "created_at": "2026-12-02T10:00:00Z",
        },
        {
            "id": 2,
            "student_id": "student-1",
            "material_id": "material-b",
            "activity_type": "material_view",
            "metadata": {
                "material_title": "Beta",
                "material_type": "application/pdf",
                "dwell_seconds": 60,
            },
            "created_at": "2026-12-03T10:00:00Z",
        },
        {
            "id": 3,
            "student_id": "student-1",
            "material_id": "material-b",
            "activity_type": "material_view",
            "metadata": {
                "material_title": "Beta",
                "material_type": "application/pdf",
                "dwell_seconds": 90,
            },
            "created_at": "2026-12-04T10:00:00Z",
        },
    ]

    def fake_select(table, query, user_token=None):
        calls.append((table, parse_qs(query), user_token))
        return rows

    monkeypatch.setattr(supabase_client, "select", fake_select)
    response = client.get(
        "/api/analytics/courses/course-1/engagement"
        "?date_from=2026-12-01T00%3A00%3A00Z"
        "&date_to=2026-12-07T23%3A59%3A59Z"
        "&material_type=application%2Fpdf"
        "&student_id=student-1"
        "&sort_by=total_views&sort_order=desc",
        headers=LECTURER_HEADERS,
    )

    assert response.status_code == 200
    assert [row["material_title"] for row in response.json()["materials"]] == [
        "Beta",
        "Alpha",
    ]
    assert response.json()["materials"][0]["total_views"] == 2
    assert response.json()["materials"][0]["material_type"] == "application/pdf"
    assert response.json()["materials"][0]["last_activity_at"] == "2026-12-04T10:00:00Z"
    assert len(calls) == 1
    table, query, token = calls[0]
    assert table == "student_activity_logs"
    assert query["created_at"] == [
        "gte.2026-12-01T00:00:00+00:00",
        "lte.2026-12-07T23:59:59+00:00",
    ]
    assert query["metadata->>material_type"] == ["eq.application/pdf"]
    assert query["student_id"] == ["eq.student-1"]
    assert query["order"] == ["id.asc"]
    assert token == "lecturer-token"


def test_engagement_pagination_is_preserved_when_filters_are_applied(monkeypatch):
    rows = [
        {
            "id": index,
            "student_id": "student-1",
            "material_id": "material-1",
            "activity_type": "material_view",
            "metadata": {
                "material_title": "Filtered material",
                "material_type": "application/pdf",
                "dwell_seconds": 15,
            },
            "created_at": "2026-12-03T10:00:00Z",
        }
        for index in range(1, 1002)
    ]
    calls = []

    def fake_select(table, query, user_token=None):
        parameters = parse_qs(query)
        calls.append((table, parameters, user_token))
        offset = int(parameters["offset"][0])
        limit = int(parameters["limit"][0])
        return rows[offset : offset + limit]

    monkeypatch.setattr(supabase_client, "select", fake_select)

    summary = activity_service.get_material_engagement_metrics(
        "course-1",
        user_token="lecturer-token",
        date_from=datetime(2026, 12, 1, tzinfo=timezone.utc),
        date_to=datetime(2026, 12, 7, tzinfo=timezone.utc),
        material_type="application/pdf",
        student_id="student-1",
    )

    assert summary.materials[0].total_views == 1001
    assert [call[1]["offset"] for call in calls] == [["0"], ["1000"]]
    assert all(call[1]["order"] == ["id.asc"] for call in calls)
    assert all(
        call[1]["created_at"]
        == [
            "gte.2026-12-01T00:00:00+00:00",
            "lte.2026-12-07T00:00:00+00:00",
        ]
        for call in calls
    )
    assert all(call[1]["metadata->>material_type"] == ["eq.application/pdf"] for call in calls)
    assert all(call[1]["student_id"] == ["eq.student-1"] for call in calls)
    assert all(call[2] == "lecturer-token" for call in calls)


@pytest.mark.parametrize(
    "query",
    [
        "sort_by=arbitrary_column",
        "sort_order=sideways",
        "date_from=not-a-date",
        "material_type=%20",
        "student_id=%20",
    ],
)
def test_engagement_endpoint_rejects_invalid_filter_parameters(
    auth_as_lecturer,
    monkeypatch,
    query,
):
    monkeypatch.setattr(routes, "verify_lecturer_course_access", lambda *_args: True)
    monkeypatch.setattr(
        supabase_client,
        "select",
        lambda *_args, **_kwargs: pytest.fail("invalid filters must not query activity"),
    )

    response = client.get(
        f"/api/analytics/courses/course-1/engagement?{query}",
        headers=LECTURER_HEADERS,
    )

    assert response.status_code == 422


def test_engagement_endpoint_rejects_reversed_date_range(
    auth_as_lecturer,
    monkeypatch,
):
    monkeypatch.setattr(routes, "verify_lecturer_course_access", lambda *_args: True)
    monkeypatch.setattr(
        supabase_client,
        "select",
        lambda *_args, **_kwargs: pytest.fail("invalid date range must not query activity"),
    )

    response = client.get(
        "/api/analytics/courses/course-1/engagement"
        "?date_from=2026-12-08T00%3A00%3A00Z"
        "&date_to=2026-12-07T00%3A00%3A00Z",
        headers=LECTURER_HEADERS,
    )

    assert response.status_code == 422


@pytest.mark.parametrize("page_size", [0, -1, True, 1.5])
def test_activity_repository_rejects_invalid_page_size(page_size):
    with pytest.raises(ValueError, match="page_size must be greater than zero"):
        activity_repo.list_course_activity("course-1", page_size=page_size)
