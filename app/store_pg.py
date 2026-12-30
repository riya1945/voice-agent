import json

import psycopg
from psycopg.rows import dict_row

from app.config import DATABASE_URL, ROOT, tomorrow

VISIT_QUERY = """
SELECT v.*, c.name AS customer, c.language, c.do_not_call,
       sc.slot_id, sc.technician_id, t.name AS technician
FROM visits v
JOIN customers c ON c.id = v.customer_id
LEFT JOIN schedule sc ON sc.visit_id = v.id
LEFT JOIN technicians t ON t.id = sc.technician_id
"""


class PgStore:
    def __init__(self, url: str = DATABASE_URL):
        # autocommit: single statements save at once; conn.transaction() groups several.
        self.conn = psycopg.connect(url, autocommit=True, row_factory=dict_row, connect_timeout=5)

    def close(self):
        self.conn.close()

    def reset(self):
        seed = json.loads((ROOT / "data/seed.json").read_text(encoding="utf-8"))
        day = tomorrow()
        with self.conn.transaction():
            run = self.conn.execute
            run((ROOT / "data/schema.sql").read_text(encoding="utf-8"))
            for slot in seed["slots"]:
                run("INSERT INTO slots VALUES (%s, %s)", slot)
            for tech in seed["technicians"]:
                run("INSERT INTO technicians VALUES (%s, %s)", tech)
            for v in seed["visits"]:
                self._add_customer(v["id"], v["name"], v["language"])
                run("INSERT INTO visits (id, customer_id, visit_date, appliance) VALUES (%s, %s, %s, %s)",
                    (v["id"], v["id"], day, v["appliance"]))
                run("INSERT INTO schedule VALUES (%s, %s, %s, %s)", (v["id"], v["technician"], day, v["slot"]))
            for w in seed["waiting_list"]:
                self._add_customer(w["customer_id"], w["name"], w["language"])
                run("""INSERT INTO waiting_list (id, customer_id, appliance, problem, landmark, acceptable_slots, joined_at)
                       VALUES (%s, %s, %s, %s, %s, %s, now() + %s * interval '1 minute')""",
                    (w["id"], w["customer_id"], w["appliance"], w["problem"], w["landmark"], w["slots"], w["id"]))

    def _add_customer(self, id_, name, language):
        self.conn.execute("INSERT INTO customers (id, name, phone, language) VALUES (%s, %s, %s, %s)",
                          (id_, name, f"MOCK-{id_:04d}", language))

    def visit(self, visit_id: int) -> dict:
        row = self.conn.execute(VISIT_QUERY + "WHERE v.id = %s", (visit_id,)).fetchone()
        if row is None:
            raise ValueError(f"No visit with id {visit_id}")
        row["visit_date"] = row["visit_date"].isoformat()
        return row

    def visit_ids(self) -> list[int]:
        rows = self.conn.execute(
            """SELECT v.id FROM visits v JOIN customers c ON c.id = v.customer_id
               WHERE v.visit_date = %s AND v.status = 'booked' AND NOT c.do_not_call ORDER BY v.id""",
            (tomorrow(),))
        return [r["id"] for r in rows]

    def open_slots(self) -> list[str]:
        rows = self.conn.execute(
            """SELECT DISTINCT s.id FROM slots s CROSS JOIN technicians t
               WHERE NOT EXISTS (SELECT 1 FROM schedule sc WHERE sc.slot_id = s.id
                                 AND sc.technician_id = t.id AND sc.visit_date = %s)
               ORDER BY s.id""", (tomorrow(),))
        return [r["id"] for r in rows]

    def waiting(self) -> list[dict]:
        return self.conn.execute(
            """SELECT w.*, c.name AS customer, c.language FROM waiting_list w
               JOIN customers c ON c.id = w.customer_id
               WHERE w.status = 'waiting' AND NOT c.do_not_call ORDER BY w.joined_at""").fetchall()

    def schedule(self) -> list[dict]:
        return self.conn.execute((ROOT / "queries/schedule_by_technician.sql").read_text(encoding="utf-8")).fetchall()

    def save_response(self, call_id, customer_id, visit_id, attempt, event, raw_input):
        self.conn.execute(
            """INSERT INTO call_responses (call_id, customer_id, visit_id, attempt, event, raw_input)
               VALUES (%s, %s, %s, %s, %s, %s)""", (call_id, customer_id, visit_id, attempt, event, raw_input))

    def set_do_not_call(self, customer_id: int):
        self.conn.execute("UPDATE customers SET do_not_call = TRUE WHERE id = %s", (customer_id,))

    def update_visit(self, visit_id, status, reason, problem=None, landmark=None):
        self.conn.execute(
            """UPDATE visits SET status = %s, reason = %s, problem = COALESCE(%s, problem),
               landmark = COALESCE(%s, landmark) WHERE id = %s""", (status, reason, problem, landmark, visit_id))

    def free_slot(self, visit_id: int):
        self.conn.execute("DELETE FROM schedule WHERE visit_id = %s", (visit_id,))

    def book(self, visit_id: int, slot_id: str) -> str | None:
        # no check-then-write here: the UNIQUE constraint rejects a slot that is already taken
        for tech in self.conn.execute("SELECT * FROM technicians ORDER BY id").fetchall():
            try:
                with self.conn.transaction():
                    self.conn.execute(
                        """INSERT INTO schedule (visit_id, technician_id, visit_date, slot_id) VALUES (%s, %s, %s, %s)
                           ON CONFLICT (visit_id) DO UPDATE
                           SET technician_id = EXCLUDED.technician_id, slot_id = EXCLUDED.slot_id""",
                        (visit_id, tech["id"], tomorrow(), slot_id))
                return tech["name"]
            except psycopg.errors.UniqueViolation:
                continue
        return None

    def assign_waiting(self, waiting: dict, slot_id: str, reason: str) -> dict | None:
        with self.conn.transaction() as tx:
            visit_id = self.conn.execute(
                """INSERT INTO visits (customer_id, visit_date, appliance, problem, landmark, status, reason, source)
                   VALUES (%s, %s, %s, %s, %s, 'confirmed', %s, 'waiting_list') RETURNING id""",
                (waiting["customer_id"], tomorrow(), waiting["appliance"], waiting["problem"],
                 waiting["landmark"], reason)).fetchone()["id"]
            technician = self.book(visit_id, slot_id)
            if technician is None:
                raise psycopg.Rollback(tx)
            self.conn.execute("UPDATE waiting_list SET status = 'assigned' WHERE id = %s", (waiting["id"],))
            return {"visit_id": visit_id, "technician": technician}
        return None
