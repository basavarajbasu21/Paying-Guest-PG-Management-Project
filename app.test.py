import unittest
from app import app

class TestPGRoutes(unittest.TestCase):
    def setUp(self):
        self.app = app.test_client()
        self.app.testing = True

    def test_protected_route_without_login(self):
        response = self.app.get('/pg/1234567890/dashboard')
        self.assertEqual(response.status_code, 302)  # Redirect to login page
        self.assertIn('http://localhost/login', response.headers['Location'])

if __name__ == '__main__':
    unittest.main()