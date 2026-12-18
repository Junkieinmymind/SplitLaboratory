import sqlite3
import subprocess
import sys
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_schedule.py"


class ScheduleTest(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "copy #1.db"

    def verify(self, error=None):
        before = self.path.read_bytes() if self.path.exists() else None
        result = subprocess.run([sys.executable, SCRIPT, self.path], capture_output=True, text=True)
        self.assertEqual(result.returncode, int(bool(error)))
        self.assertEqual(result.stderr, "")
        self.assertNotIn("private", result.stdout)
        self.assertIn(error or "orders=1 errors=0", result.stdout)
        self.assertEqual(self.path.read_bytes() if self.path.exists() else None, before)

    def test_missing(self):
        self.verify("database=1")

    def test_month_boundary_and_damage(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript("""
                CREATE TABLE orders(order_id, user_id, total_minor, status);
                CREATE TABLE payment_plans(plan_id, order_id, user_id, payments_count,
                                           interval_days, first_due_date, status);
                CREATE TABLE installments(plan_id, sequence_no, due_date, amount_minor);
                INSERT INTO orders VALUES (1,'private',1001,'active'), (2,'private',3000,'completed');
                INSERT INTO payment_plans VALUES (3,1,'private',4,7,'2028-02-22','active');
                INSERT INTO installments VALUES (3,1,'2028-02-22',250), (3,2,'2028-02-29',250),
                                                (3,3,'2028-03-07',250), (3,4,'2028-03-14',251);
            """)
            self.verify()
        original = self.path.read_bytes()
        for sql, reason in [
            ("DELETE FROM payment_plans", "plan"),
            ("UPDATE payment_plans SET user_id='other'", "owner"),
            ("UPDATE payment_plans SET interval_days=8", "terms"),
            ("UPDATE payment_plans SET first_due_date='2028-02-21'", "dates"),
            ("DELETE FROM installments WHERE sequence_no=2", "sequence"),
            ("UPDATE installments SET sequence_no=5 WHERE sequence_no=4", "sequence"),
            ("UPDATE installments SET due_date='2028-03-08' WHERE sequence_no=3", "dates"),
            ("UPDATE orders SET total_minor=1002", "amount"),
        ]:
            with self.subTest(sql=sql):
                self.path.write_bytes(original)
                with closing(sqlite3.connect(self.path)) as db:
                    db.executescript(sql)
                self.verify(reason + "=1")
        self.path.write_bytes(original)
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript("""
                CREATE TABLE audit_log(entity_id, actor_id, entity_type, action, details);
                UPDATE installments SET due_date='2028-03-17' WHERE sequence_no=4;
                INSERT INTO audit_log VALUES (3,'private','payment_plan','payment_plan.interval',
                    '{"version":2,"interval_days":10,"updated_installments":1,
                      "due_dates":["2028-02-22","2028-02-29","2028-03-07","2028-03-17"]}');
            """)
            self.verify()
            db.executescript("UPDATE installments SET due_date='2028-03-18' WHERE sequence_no=4;")
            self.verify("dates=1")
