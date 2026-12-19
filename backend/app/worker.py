"""Durable replay worker; jobs are leased from PostgreSQL and safely retried."""

import time

from app.services.job_queue import process_one_job


def main() -> None:
    while True:
        if not process_one_job():
            time.sleep(1)


if __name__ == "__main__":
    main()
