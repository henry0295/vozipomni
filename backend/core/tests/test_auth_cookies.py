"""Sesión con JWT en cookies httpOnly (escritas, sin ejecutar)."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from core.auth_cookies import ACCESS_COOKIE, REFRESH_COOKIE


class CookieAuthTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='ana', password='Clave-segura-123', role='admin')
        self.client = APIClient()

    def login(self, **headers):
        return self.client.post('/api/auth/login/', {'username': 'ana', 'password': 'Clave-segura-123'},
                                format='json', **headers)

    def test_login_sets_httponly_cookies_without_tokens_in_body(self):
        res = self.login()
        self.assertEqual(res.status_code, 200)
        self.assertNotIn('access', res.data)
        self.assertNotIn('refresh', res.data)
        self.assertTrue(res.cookies[ACCESS_COOKIE]['httponly'])
        self.assertEqual(res.cookies[REFRESH_COOKIE]['path'], '/api/auth/')

    def test_bearer_mode_returns_tokens(self):
        res = self.login(HTTP_X_AUTH_MODE='bearer')
        self.assertIn('access', res.data)

    def test_cookie_authenticates_get(self):
        self.login()
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 200)

    def test_cookie_post_requires_x_requested_with(self):
        self.login()
        res = self.client.post('/api/auth/change-password/', {}, format='json')
        self.assertEqual(res.status_code, 403)
        res = self.client.post('/api/auth/change-password/', {}, format='json', HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertNotEqual(res.status_code, 403)

    def test_bogus_bearer_header_falls_back_to_cookie(self):
        self.login()
        res = self.client.get('/api/auth/me/', HTTP_AUTHORIZATION='Bearer null')
        self.assertEqual(res.status_code, 200)

    def test_refresh_from_cookie_and_logout_clears(self):
        self.login()
        res = self.client.post('/api/auth/refresh/', HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(res.status_code, 200)
        self.assertIn(ACCESS_COOKIE, res.cookies)
        res = self.client.post('/api/auth/logout/', HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(res.cookies[ACCESS_COOKIE].value, '')
