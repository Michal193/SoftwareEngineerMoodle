"""Business layer of the availability monitor (AB#280).

Once a minute: ask every service whether it is up, and save the answers.
The monthly result (goal: 99%) is the database view service_availability_monthly.
"""
import logging
import time
from concurrent.futures import ThreadPoolExecutor

from app.data import availability_repository
from app.data.supabase_client import SupabaseNotConfigured

logger = logging.getLogger(__name__)

SERVICES = {
    "frontend": "http://frontend:3000/",
    "backend-core": "http://backend-core:8000/health",
    "backend-courses": "http://backend-courses:8001/health",
    "backend-ai": "http://backend-ai:8002/health",
    "backend-analytics": "http://backend-analytics:8003/health",
}
CHECK_INTERVAL_SECONDS = 60
ANSWER_TIMEOUT_SECONDS = 5


def check_services() -> dict[str, bool]:
    """Ask all the services at the same time, so one slow service does not delay the others."""
    with ThreadPoolExecutor(max_workers=len(SERVICES)) as pool:
        answers = pool.map(
            lambda url: availability_repository.answers(url, ANSWER_TIMEOUT_SECONDS),
            SERVICES.values(),
        )
        return dict(zip(SERVICES, answers))


def run_check() -> dict[str, bool]:
    """One round: check, log what is down, save. A failed save must not stop the monitor."""
    results = check_services()
    down = [name for name, is_up in results.items() if not is_up]
    if down:
        logger.warning("Not answering: %s", ", ".join(down))
    try:
        availability_repository.save_checks(results)
    except SupabaseNotConfigured as error:
        logger.error("The check was not saved: %s", error)
    except Exception as error:
        logger.error("The check was not saved (%s)", type(error).__name__)
    return results


def seconds_until_next_check(now: float) -> float:
    """Checks run at the start of every minute, so no minute is skipped or checked twice."""
    return CHECK_INTERVAL_SECONDS - now % CHECK_INTERVAL_SECONDS


def run_forever() -> None:
    logger.info("Availability monitor started: %s", ", ".join(SERVICES))
    while True:
        time.sleep(seconds_until_next_check(time.time()))
        run_check()
