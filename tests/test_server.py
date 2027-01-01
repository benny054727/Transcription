import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import server
from fastapi.testclient import TestClient

PASSWORD = "סיסמה-ארוכה"
LINES = {"speakers": ["דובר 1"], "lines": [{"speaker": 0}]}


class Server(unittest.TestCase):
    def setUp(self):
        self.store, self.started, self.dead = {}, [], False
        start = lambda job: self.started.append(job) or "call-1"
        app = server.create_app(self.store, start, lambda call: self.dead, PASSWORD)
        self.web = TestClient(app, headers={"Authorization": "Bearer " + PASSWORD.encode().hex()})
        self.stranger = TestClient(app)

    def upload(self, parts=(b"ab", b"cd")):
        job = self.web.post(f"/api/jobs?speakers=2&chunks={len(parts)}").json()["job"]
        for i, part in enumerate(parts):
            self.assertEqual(self.web.put(f"/api/jobs/{job}/{i}", content=part).status_code, 200)
        return job

    def test_everything_needs_the_password(self):
        job = self.upload()
        for method, path in [("GET", "me"), ("POST", "jobs?speakers=2&chunks=1"), ("PUT", f"jobs/{job}/0"),
                             ("POST", f"jobs/{job}/start"), ("GET", f"jobs/{job}"), ("DELETE", f"jobs/{job}")]:
            self.assertEqual(self.stranger.request(method, "/api/" + path).status_code, 401, path)

    def test_full_job_leaves_nothing_behind(self):
        job = self.upload()
        self.assertEqual(self.web.post(f"/api/jobs/{job}/start").status_code, 200)
        self.web.post(f"/api/jobs/{job}/start")
        self.assertEqual(self.started, [job])

        def work(path, speakers, report):
            self.assertEqual((Path(path).read_bytes(), speakers), (b"abcd", 2))
            report("words", 0.5)
            self.assertEqual(self.web.get(f"/api/jobs/{job}").json(), {"stage": "words", "progress": 0.5})
            return LINES

        server.run_job(self.store, job, work)
        self.assertNotIn(f"{job}/0", self.store)
        self.assertEqual(self.web.get(f"/api/jobs/{job}").json(), {"stage": "done", "transcript": LINES})
        self.web.delete(f"/api/jobs/{job}")
        self.assertEqual(self.store, {})

    def test_cannot_start_with_a_missing_piece(self):
        job = self.upload()
        del self.store[f"{job}/1"]
        self.assertEqual(self.web.post(f"/api/jobs/{job}/start").status_code, 409)

    def test_failures_are_reported_and_recording_removed(self):
        for error, message in [(ValueError("קובץ פגום"), "קובץ פגום"), (RuntimeError("private"), server.FAILED)]:
            job = self.upload()

            def work(*_):
                raise error

            server.run_job(self.store, job, work)
            self.assertEqual(self.web.get(f"/api/jobs/{job}").json(), {"stage": "error", "message": message})
            self.assertNotIn(f"{job}/0", self.store)

    def test_dead_machine_is_an_error(self):
        job = self.upload()
        self.web.post(f"/api/jobs/{job}/start")
        self.dead = True
        self.assertEqual(self.web.get(f"/api/jobs/{job}").json()["stage"], "error")

    def test_cancelled_while_running(self):
        job = self.upload()
        server.run_job(self.store, job, lambda *_: server.forget(self.store, job) or LINES)
        self.assertEqual(self.store, {})

    def test_limits(self):
        self.assertEqual(self.web.post("/api/jobs?speakers=2&chunks=9999").status_code, 422)
        job = self.upload()
        self.assertEqual(self.web.put(f"/api/jobs/{job}/0", content=b"x" * (server.CHUNK + 1)).status_code, 413)
        self.assertRaises(ValueError, server.create_app, {}, None, None, "short")

    def test_old_jobs_are_removed(self):
        old, new = self.upload(), self.upload()
        self.store[f"{old}/info"]["created"] = time.time() - server.KEEP_SECONDS - 1
        server.forget_old(self.store)
        self.assertEqual({k.split("/")[0] for k in self.store}, {new})

    def test_site_is_served(self):
        self.assertIn("תמלול", self.stranger.get("/").text)


if __name__ == "__main__":
    unittest.main()
