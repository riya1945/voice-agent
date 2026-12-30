from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import psycopg
import pytest

from app.config import tomorrow
from app.store_pg import PgStore


def test_database_refuses_a_second_booking(services):
    with pytest.raises(psycopg.errors.UniqueViolation):
        services.pg.conn.execute(
            "UPDATE schedule SET technician_id = 1, slot_id = '09-11' WHERE visit_id = 5")  # visit 1 has it


def test_two_calls_race_for_the_last_slot(services):
    # Technicians 1 and 2 already work 16-18, so only technician 3 is left. Visits 1 and 4 both want it.
    barrier = Barrier(2)

    def grab(visit_id):
        store = PgStore()
        barrier.wait()
        try:
            return store.book(visit_id, "16-18")
        finally:
            store.close()

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(grab, [1, 4]))
    assert sorted(results, key=str) == [None, "Sunita"]
    count = services.pg.conn.execute(
        "SELECT count(*) AS n FROM schedule WHERE slot_id = '16-18' AND visit_date = %s", (tomorrow(),)).fetchone()["n"]
    assert count == 3


def test_failed_waiting_list_booking_leaves_nothing_behind(services):
    entry = services.pg.waiting()[0]
    assert services.pg.assign_waiting(entry, "14-16", "test") is None  # 14-16 is full
    assert services.pg.conn.execute("SELECT count(*) AS n FROM visits").fetchone()["n"] == 10
