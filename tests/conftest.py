import os

# Tests always use a separate database, the in-memory MongoDB stand-in and no paid model.
os.environ["DATABASE_URL"] = os.getenv("TEST_DATABASE_URL", "postgresql://repair:repair@localhost:5433/repair_test")
os.environ["MONGODB_URI"] = "mock://"
os.environ["LLM_MODEL"] = ""
os.environ["LANGSMITH_TRACING"] = "false"

import psycopg
import pytest


@pytest.fixture(scope="session", autouse=True)
def test_database():
    url = os.environ["DATABASE_URL"]
    server, name = url.rsplit("/", 1)
    with psycopg.connect(f"{server}/repair", autocommit=True) as conn:
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone():
            conn.execute(f'CREATE DATABASE "{name}"')


@pytest.fixture
def services():
    from app.main import open_services, reset
    s = open_services()
    reset(s)
    yield s
    s.pg.close()
