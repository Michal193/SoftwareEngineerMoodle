"""Shared pytest configuration for backend-analytics tests."""


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "integration: optional live Supabase DB/RLS integration tests (requires RUN_LIVE_DB_TESTS=1)",
    )
