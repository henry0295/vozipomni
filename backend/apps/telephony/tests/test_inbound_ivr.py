"""
Pruebas de numeración, rutas entrantes, IVR y buzón de voz.
"""
import os
import tempfile
from unittest import mock

from django.test import TestCase, SimpleTestCase

from apps.queues.models import Queue
from apps.telephony import numbering
from apps.telephony.asterisk_config import AsteriskConfigGenerator, DEFAULT_DID, is_valid_audio_name, safe_audio
from apps.telephony.models import IVR, InboundRoute, TimeCondition
from apps.telephony.serializers import InboundRouteSerializer, IVRSerializer

# Los post_save de telefonía regeneran y recargan Asterisk en un hilo: no en pruebas
no_sync = mock.patch('apps.telephony.signals.sync_asterisk_now', lambda *a, **k: None)


class AudioNameTests(SimpleTestCase):
    def test_valid_names(self):
        for name in ('custom/bienvenida', 'vm-goodbye', 'es/menu_1', 'custom/a&custom/b'):
            self.assertTrue(is_valid_audio_name(name), name)

    def test_free_text_rejected(self):
        for name in ('Se agotó el tiempo', 'Opción no válida, intente nuevamente', '../etc/passwd', 'a b'):
            self.assertFalse(is_valid_audio_name(name), name)
            self.assertEqual(safe_audio(name), '')


class DidNormalizationTests(SimpleTestCase):
    def normalize(self, value):
        return InboundRouteSerializer().validate_did(value)

    def test_strips_country_code_and_symbols(self):
        self.assertEqual(self.normalize('+57 350 608-6936'), '3506086936')
        self.assertEqual(self.normalize('573506086936'), '3506086936')
        self.assertEqual(self.normalize('3506086936'), '3506086936')

    def test_special_values_kept(self):
        for raw in ('s', DEFAULT_DID, '_350XXXXXXX'):
            self.assertEqual(self.normalize(raw), raw)


@no_sync
class NumberingTests(TestCase):
    def test_ivr_gets_first_free_number_in_range(self):
        IVR.objects.create(name='A', extension='8000')
        self.assertEqual(numbering.next_free('ivr'), '8001')

    def test_conflict_between_kinds(self):
        Queue.objects.create(name='ventas', extension='6000')
        self.assertIn('cola', numbering.conflict('6000', 'ivr'))
        self.assertIsNone(numbering.conflict('6000', 'queue', Queue.objects.get().pk))
        self.assertIn('reservado', numbering.conflict('9000', 'ivr'))

    def test_ivr_serializer_assigns_extension(self):
        ser = IVRSerializer(data={'name': 'Nuevo', 'menu_options': {}})
        self.assertTrue(ser.is_valid(), ser.errors)
        self.assertTrue(ser.validated_data['extension'].startswith('8'))

    def test_ivr_serializer_rejects_text_as_audio(self):
        ser = IVRSerializer(data={'name': 'X', 'menu_options': {}, 'timeout_message': 'Se agotó el tiempo'})
        self.assertFalse(ser.is_valid())
        self.assertIn('timeout_message', ser.errors)


@no_sync
class RenameReferencesTests(TestCase):
    def test_ivr_extension_change_updates_routes(self):
        ivr = IVR.objects.create(name='Principal', extension='500')
        other = IVR.objects.create(
            name='Otro', extension='8001',
            menu_options={'1': {'type': 'ivr', 'destination': '500'}},
            timeout_destination_type='ivr', timeout_destination='500',
        )
        route = InboundRoute.objects.create(did='3506086936', description='x', destination_type='ivr', destination='500')
        tc = TimeCondition.objects.create(name='h', true_destination_type='ivr', true_destination='500',
                                          false_destination_type='queue', false_destination='q')
        ivr.extension = '8000'
        ivr.save()
        route.refresh_from_db()
        other.refresh_from_db()
        tc.refresh_from_db()
        self.assertEqual(route.destination, '8000')
        self.assertEqual(other.menu_options['1']['destination'], '8000')
        self.assertEqual(other.timeout_destination, '8000')
        self.assertEqual(tc.true_destination, '8000')

    def test_queue_rename_updates_routes(self):
        q = Queue.objects.create(name='prueba', extension='6000')
        route = InboundRoute.objects.create(did='1', description='x', destination_type='queue', destination='prueba')
        q.name = 'soporte'
        q.save()
        route.refresh_from_db()
        self.assertEqual(route.destination, 'soporte')


@no_sync
class DialplanGenerationTests(TestCase):
    def test_ivr_without_menu_audio_has_no_main_menu(self):
        IVR.objects.create(name='P', extension='8000', welcome_message='custom/hola',
                           timeout_message='Se agotó el tiempo', menu_options={})
        conf = AsteriskConfigGenerator(config_dir=tempfile.mkdtemp()).generate_extensions_conf()
        self.assertNotIn('main-menu', conf)
        self.assertNotIn('Se agotó el tiempo', conf)
        self.assertIn('Playback(custom/hola)', conf)

    def test_default_destination_context(self):
        IVR.objects.create(name='P', extension='8000', menu_options={})
        InboundRoute.objects.create(did=DEFAULT_DID, description='Por defecto', destination_type='ivr', destination='8000')
        conf = AsteriskConfigGenerator(config_dir=tempfile.mkdtemp()).generate_extensions_conf()
        self.assertIn('[from-pstn-default]', conf)
        self.assertNotIn('exten => *,', conf)
        self.assertIn('Goto(ivr-8000,s,1)', conf)


class VoicemailParsingTests(SimpleTestCase):
    def test_reads_messages_and_audio(self):
        from apps.telephony import views
        root = tempfile.mkdtemp()
        inbox = os.path.join(root, 'default', '100', 'INBOX')
        os.makedirs(inbox)
        with open(os.path.join(inbox, 'msg0000.txt'), 'w', encoding='utf-8') as fh:
            fh.write('[message]\ncallerid="Cliente" <3005462640>\norigtime=1700000000\nduration=12\n')
        open(os.path.join(inbox, 'msg0000.wav'), 'wb').close()
        with mock.patch.object(views, 'VOICEMAIL_SPOOL', root):
            msgs = views._voicemail_messages('100', 'INBOX')
        self.assertEqual(len(msgs), 1)
        msg_id, meta, audio = msgs[0]
        self.assertEqual(msg_id, 'msg0000')
        self.assertEqual(meta['duration'], '12')
        self.assertTrue(audio.endswith('msg0000.wav'))
