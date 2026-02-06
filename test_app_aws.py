import os
import unittest

# Force local mode for tests
os.environ["USE_AWS"] = "0"

from app_aws import app  # noqa: E402


class CloudClassAWSReadyTests(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        self.client = app.test_client()

    def test_register_and_login_student(self):
        # Register
        resp = self.client.post(
            "/register",
            data={
                "email": "student1@example.com",
                "name": "Student One",
                "password": "pass123",
                "role": "student",
            },
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 200)

        # Login
        resp = self.client.post(
            "/login",
            data={"email": "student1@example.com", "password": "pass123"},
            follow_redirects=False,
        )
        # should redirect to student dashboard
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/student/dashboard", resp.headers.get("Location", ""))

    def test_register_and_login_faculty(self):
        # Register
        resp = self.client.post(
            "/register",
            data={
                "email": "faculty1@example.com",
                "name": "Faculty One",
                "password": "pass456",
                "role": "faculty",
            },
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 200)

        # Login
        resp = self.client.post(
            "/login",
            data={"email": "faculty1@example.com", "password": "pass456"},
            follow_redirects=False,
        )
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/faculty/dashboard", resp.headers.get("Location", ""))


if __name__ == "__main__":
    unittest.main()
