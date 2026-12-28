"""Starts the availability monitor (AB#280): docker compose --profile monitor up -d

It runs in its own container, so it keeps recording also while backend-courses is down.
"""
import logging

from app.services import availability_service

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # no log line for every request
    availability_service.run_forever()
