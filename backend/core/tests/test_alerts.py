"""Pruebas de alertas operativas y Ajustes del sistema."""
from unittest import mock

from django.core.cache import cache
from django.test import TestCase, override_settings

from apps.users.system_settings import SystemSettings
from core import alerts


@override_settings(EMAIL_HOST='')
class AlertTests(TestCase):
    def setUp(self):
        cache.clear()
        SystemSettings.save_data({'alerts': {'webhook_url': 'https://hooks.example.com/x', 'emails': []}})

    @mock.patch('core.alerts.urllib.request.urlopen')
    def test_alert_is_sent_once_within_cooldown(self, urlopen):
        self.assertTrue(alerts.alert('k1', 'Titulo', 'msg'))
        self.assertFalse(alerts.alert('k1', 'Titulo', 'msg'))
        self.assertEqual(urlopen.call_count, 1)

    @mock.patch('core.alerts.urllib.request.urlopen')
    def test_resolve_only_after_active_alert(self, urlopen):
        self.assertFalse(alerts.resolve('k2'))
        alerts.alert('k2', 'Caído', 'msg')
        self.assertTrue(alerts.resolve('k2'))
        self.assertEqual(urlopen.call_count, 2)

    @mock.patch('core.alerts.urllib.request.urlopen')
    def test_disabled_alerts_not_sent(self, urlopen):
        SystemSettings.save_data({'alerts': {'enabled': False}})
        self.assertFalse(alerts.alert('k3', 't', 'm'))
        urlopen.assert_not_called()

    def test_settings_merge_keeps_defaults(self):
        data = SystemSettings.save_data({'company_name': 'ACME'})
        self.assertEqual(data['company_name'], 'ACME')
        self.assertIn('disk_min_free_percent', data['alerts'])
