import concurrent.futures
import tempfile
import threading
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from leadrelay.app import create_app
from leadrelay.config import Settings
from leadrelay.db import DB
from leadrelay.engine import Engine
from leadrelay.providers import Reply, DeliveryRejected


PHONE = "+12025550101"


class Stub:
    def __init__(self):
        self.ai_calls = 0
        self.sms = []
        self.crm = []
        self.fail_ai = 0
        self.ambiguous = False
        self.reject = False

    def generate(self, body, history):
        self.ai_calls += 1

        if self.fail_ai:
            self.fail_ai -= 1
            raise TimeoutError()

        qualified = "78701" in body
        return Reply(reply="Thanks!", qualified=qualified)

    def send(self, sid, phone, reply):
        if self.reject:
            raise DeliveryRejected("invalid number")

        self.sms.append(sid)

        if self.ambiguous:
            raise TimeoutError()

        return "SM-provider"

    def sync_crm(self, row, history):
        self.crm.append(row["sid"])

    def close(self):
        pass


class ReliabilityTests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

        self.db = DB(
            "sqlite:///" +
            str(Path(self.tmp.name) / "test.sqlite3")
        )

        self.db.init()
        self.provider = Stub()
        self.engine = Engine(self.db, self.provider)

    def tearDown(self):
        self.tmp.cleanup()

    def read(self, sid="msg1"):
        return next(
            m for m in self.db.snapshot()["messages"]
            if m["sid"] == sid
        )

    def test_sequential_replay(self):
        self.assertEqual(
            self.db.receive("msg1", PHONE, "auto"),
            "queued"
        )

        self.assertEqual(
            self.db.receive("msg1", PHONE, "auto"),
            "duplicate"
        )

        self.engine.tick()

        self.assertEqual(self.provider.sms, ["msg1"])
        self.assertEqual(
            self.db.snapshot()["metrics"]["duplicates"], 1
        )

    def test_concurrent_duplicate(self):
        barrier = threading.Barrier(12)

        def receive(i):
            barrier.wait()
            return self.db.receive("msg1", PHONE, "auto")

        with concurrent.futures.ThreadPoolExecutor(
            max_workers=12
        ) as pool:
            outcomes = list(pool.map(receive, range(12)))

        self.assertEqual(outcomes.count("queued"), 1)
        self.assertEqual(outcomes.count("duplicate"), 11)

        self.engine.tick()

        self.assertEqual(self.provider.sms, ["msg1"])
        self.assertEqual(self.provider.ai_calls, 1)

    def test_ai_retry_then_success(self):
        self.provider.fail_ai = 1
        self.db.receive("msg1", PHONE, "auto")

        self.engine.tick()

        self.assertEqual(self.read()["status"], "queued")
        self.assertEqual(self.provider.sms, [])

        self.engine.tick()

        self.assertEqual(self.read()["attempts"], 2)
        self.assertEqual(self.provider.sms, ["msg1"])

    def test_ai_exhausted(self):
        self.provider.fail_ai = 3
        self.db.receive("msg1", PHONE, "auto")

        for _ in range(4):
            self.engine.tick()

        self.assertEqual(self.read()["status"], "failed")
        self.assertEqual(self.provider.sms, [])

    def test_ambiguous_acceptance_not_retried(self):
        self.provider.ambiguous = True

        self.db.receive("msg1", PHONE, "auto")
        self.engine.tick()

        self.assertEqual(self.read()["status"], "uncertain")

        self.db.receive("msg1", PHONE, "auto")
        self.engine.tick()

        self.assertEqual(self.provider.sms, ["msg1"])

    def test_explicit_rejection(self):
        self.provider.reject = True

        self.db.receive("msg1", PHONE, "auto")
        self.engine.tick()

        self.assertEqual(self.read()["status"], "failed")
        self.assertEqual(self.provider.sms, [])

    def test_opt_out_suppresses_queued_and_future(self):
        self.db.receive("msg1", PHONE, "auto")
        self.db.receive("stop", PHONE, "STOP")
        self.db.receive("later", PHONE, "hello")

        self.engine.tick()

        self.assertEqual(self.read()["status"], "suppressed")
        self.assertEqual(
            self.read("later")["status"], "suppressed"
        )
        self.assertEqual(self.provider.sms, [])

    def test_crm_handoff(self):
        self.db.receive("msg1", PHONE, "auto 78701")

        self.engine.tick()
        self.engine.tick()

        self.assertEqual(self.provider.crm, ["msg1"])
        self.assertEqual(
            self.read()["crm_status"], "synced"
        )

    def test_crm_duplicate_prevention(self):
        # First qualified message triggers a CRM handoff.
        self.db.receive("msg1", PHONE, "auto 78701")

        self.engine.tick()
        self.engine.tick()

        # A second qualified message from the same contact
        # should receive a reply without another CRM handoff.
        self.db.receive("msg2", PHONE, "auto 78701")

        self.engine.tick()
        self.engine.tick()

        self.assertEqual(self.provider.crm, ["msg1"])
        self.assertEqual(len(self.provider.sms), 2)

    def test_crash_during_send(self):
        self.db.receive("msg1", PHONE, "auto")
        self.db.claim()

        self.db.transition(
            "msg1",
            "ready",
            "ai_ready",
            "Persisted",
            reply="Hi"
        )

        self.db.claim_send("msg1")

        self.db.recover()
        self.engine.tick()

        self.assertEqual(self.read()["status"], "uncertain")
        self.assertEqual(self.provider.sms, [])

    def test_api_validation_and_ack(self):
        app = create_app(
            Settings(),
            db=self.db,
            providers=self.provider,
            run_worker=False
        )

        with TestClient(app) as client:
            payload = {
                "sid": "msg1",
                "phone": PHONE,
                "body": "auto"
            }

            self.assertEqual(
                client.post(
                    "/api/inbound", json=payload
                ).json()["result"],
                "queued"
            )

            self.assertEqual(
                client.post(
                    "/api/inbound", json=payload
                ).json()["result"],
                "duplicate"
            )

            self.assertEqual(
                client.post(
                    "/api/inbound",
                    json={
                        **payload,
                        "phone": "+14155551234"
                    }
                ).status_code,
                422
            )

            self.assertEqual(client.get("/").status_code, 200)


if __name__ == "__main__":
    unittest.main()