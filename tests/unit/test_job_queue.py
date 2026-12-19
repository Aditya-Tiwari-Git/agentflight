from datetime import UTC, datetime

from app.models import ReplayJob
from app.services import job_queue
from app.services.replay import ReplayError
from sqlalchemy.dialects import postgresql


class FakeSession:
    def __init__(self, job):
        self.job = job
        self.statement = None
        self.commits = 0

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def scalar(self, statement):
        self.statement = statement
        return self.job

    def commit(self):
        self.commits += 1

    def expunge(self, _job):
        pass


def test_claim_uses_postgres_skip_locked_and_sets_a_lease(monkeypatch):
    queued = ReplayJob(
        id="job_test", job_type="invoice_branch", status="queued", payload={},
        attempt_count=0, max_attempts=3,
    )
    fake = FakeSession(queued)
    monkeypatch.setattr(job_queue, "SessionLocal", lambda: fake)
    claimed = job_queue.claim_next_job()
    sql = str(fake.statement.compile(dialect=postgresql.dialect()))
    assert "FOR UPDATE SKIP LOCKED" in sql
    assert "lease_expires_at" in sql
    assert claimed.status == "running"
    assert claimed.attempt_count == 1
    assert claimed.lease_expires_at > datetime.now(UTC)


def test_claim_exhausts_expired_job_after_retry_limit(monkeypatch):
    expired = ReplayJob(
        id="job_expired", job_type="invoice_branch", status="running", payload={},
        attempt_count=3, max_attempts=3, lease_expires_at=datetime(2020, 1, 1, tzinfo=UTC),
    )
    fake = FakeSession(expired)
    monkeypatch.setattr(job_queue, "SessionLocal", lambda: fake)
    assert job_queue.claim_next_job() is None
    assert expired.status == "failed"
    assert expired.lease_expires_at is None
    assert fake.commits == 1


def test_deterministic_replay_errors_are_not_retried(monkeypatch):
    job = ReplayJob(
        id="job_bad", job_type="invoice_branch", status="running", payload={},
        attempt_count=1, max_attempts=3,
    )
    fake = FakeSession(job)
    monkeypatch.setattr(job_queue, "SessionLocal", lambda: fake)
    job_queue._record_failure(
        "job_bad", ReplayError("fingerprint mismatch"), expected_attempt=1,
    )
    assert job.status == "failed"
    assert job.error == "ReplayError: fingerprint mismatch"


def test_stale_worker_cannot_overwrite_a_newer_attempt(monkeypatch):
    job = ReplayJob(
        id="job_newer", job_type="invoice_branch", status="running", payload={},
        attempt_count=2, max_attempts=3,
    )
    fake = FakeSession(job)
    monkeypatch.setattr(job_queue, "SessionLocal", lambda: fake)
    job_queue._record_failure(
        "job_newer", RuntimeError("old worker"), expected_attempt=1,
    )
    assert job.status == "running"
    assert fake.commits == 0
