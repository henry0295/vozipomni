from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django.core.cache import cache
from core.permissions import IsAdminUser as IsAdminUserCustom
from .models import (
    Call, SIPTrunk, IVR, Extension, InboundRoute,
    OutboundRoute, Voicemail, MusicOnHold, TimeCondition, CustomDestination
)
from .serializers import (
    CallSerializer, SIPTrunkSerializer, IVRSerializer,
    ExtensionSerializer, InboundRouteSerializer, OutboundRouteSerializer,
    VoicemailSerializer, MusicOnHoldSerializer, TimeConditionSerializer,
    CustomDestinationSerializer
)
from .asterisk_config import AsteriskConfigGenerator
from .asterisk_ami import AsteriskAMI
import logging
import os

logger = logging.getLogger(__name__)

# Buzones de voz de Asterisk (volumen asterisk_spool compartido con el backend)
VOICEMAIL_SPOOL = '/var/spool/asterisk/voicemail'
VOICEMAIL_CONTEXT = 'default'


def _voicemail_messages(mailbox, folder):
    """(msg_id, metadatos, ruta_audio) de cada mensaje en la carpeta del buzón."""
    import configparser
    base = os.path.join(VOICEMAIL_SPOOL, VOICEMAIL_CONTEXT, str(mailbox), folder)
    if not os.path.isdir(base):
        return []
    out = []
    for name in sorted(os.listdir(base)):
        if not (name.startswith('msg') and name.endswith('.txt')):
            continue
        msg_id = name[:-4]
        parser = configparser.ConfigParser(interpolation=None, strict=False)
        try:
            parser.read(os.path.join(base, name), encoding='utf-8')
            meta = dict(parser['message']) if parser.has_section('message') else {}
        except (configparser.Error, OSError, UnicodeDecodeError):
            meta = {}
        audio = ''
        for ext in ('.wav', '.WAV', '.gsm'):
            candidate = os.path.join(base, msg_id + ext)
            if os.path.isfile(candidate):
                audio = candidate
                break
        out.append((msg_id, meta, audio))
    return out


class CallViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API endpoint de solo lectura para llamadas.
    admin, supervisor y analyst ven todas; un agente solo las suyas.
    """
    queryset = Call.objects.all()
    serializer_class = CallSerializer
    permission_classes = [IsAuthenticated]
    filterset_fields = ['direction', 'status', 'agent', 'campaign']
    search_fields = ['caller_id', 'called_number', 'call_id']
    # 'duration' es una propiedad, no un campo: ordenar por ella daba 500
    ordering_fields = ['start_time', 'talk_time']

    def get_queryset(self):
        qs = Call.objects.select_related('agent__user', 'campaign', 'queue')
        user = self.request.user
        if getattr(user, 'is_superuser', False):
            return qs
        role = getattr(user, 'role', None)
        if role in ('admin', 'supervisor', 'analyst'):
            return qs
        if role == 'agent':
            return qs.filter(agent__user=user)
        return qs.none()


class SIPTrunkViewSet(viewsets.ModelViewSet):
    """
    API endpoint para gestión de troncales SIP
    """
    queryset = SIPTrunk.objects.all()
    serializer_class = SIPTrunkSerializer
    permission_classes = [IsAdminUserCustom]
    
    def perform_create(self, serializer):
        """Crear troncal y regenerar configuración PJSIP"""
        trunk = serializer.save()
        self._regenerate_pjsip_config()
        return trunk
    
    def perform_update(self, serializer):
        """Actualizar troncal y regenerar configuración PJSIP"""
        trunk = serializer.save()
        self._regenerate_pjsip_config()
        return trunk
    
    def perform_destroy(self, instance):
        """Eliminar troncal y regenerar configuración PJSIP"""
        instance.delete()
        self._regenerate_pjsip_config()
    
    def _regenerate_pjsip_config(self):
        """Regenerar configuración PJSIP y recargar Asterisk"""
        try:
            from .pjsip_config_generator import PJSIPConfigGenerator
            
            generator = PJSIPConfigGenerator()
            success, message = generator.save_and_reload()
            
            if not success:
                # Log error pero no fallar la operación
                import logging
                logger = logging.getLogger(__name__)
                logger.warning(f"No se pudo recargar PJSIP automáticamente: {message}")
        except Exception as e:
            import logging
            logger = logging.getLogger(__name__)
            logger.error(f"Error regenerando configuración PJSIP: {str(e)}")
    
    @action(detail=False, methods=['get'])
    def statuses(self, request):
        """
        Obtener estado de registro de TODAS las troncales activas en una sola consulta AMI.
        Optimizado para el listado — una sola conexión AMI.
        
        GET /api/telephony/trunks/statuses/
        """
        import logging
        _logger = logging.getLogger(__name__)
        
        lock_key = 'telephony:trunks:statuses:lock'
        if not cache.add(lock_key, '1', timeout=20):
            return Response(
                {'error': 'La consulta de estados AMI ya está en progreso'},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        trunks = SIPTrunk.objects.filter(is_active=True)
        result = {}
        ami = None
        try:
            ami = AsteriskAMI()
            if not ami.connect():
                # Asterisk no disponible
                for t in trunks:
                    result[str(t.id)] = {
                        'status': 'Desconectado',
                        'class': 'error',
                        'detail': 'No se pudo conectar a Asterisk AMI'
                    }
                return Response(result)
            
            # Obtener endpoints y registros en una sola sesión
            endpoints = ami.pjsip_show_endpoints() or {}
            registrations = ami.pjsip_show_registrations() or {}

            _logger.info(f"AMI endpoints encontrados: {list(endpoints.keys())}")
            _logger.info(f"AMI registrations encontradas: {list(registrations.keys())}")
            _logger.info(f"Troncales activas en BD: {[t.name for t in trunks]}")

            # Crear mapas case-insensitive para búsqueda flexible
            ep_lower_map = {k.lower(): v for k, v in endpoints.items()}
            reg_lower_map = {k.lower(): v for k, v in registrations.items()}

            def find_endpoint(name):
                """Buscar endpoint por nombre con variantes"""
                # 1. Búsqueda exacta
                if name in endpoints:
                    return endpoints[name]
                # 2. Case-insensitive
                if name.lower() in ep_lower_map:
                    return ep_lower_map[name.lower()]
                # 3. Reemplazar guiones por underscores y viceversa
                alt_name = name.replace('-', '_')
                if alt_name in endpoints:
                    return endpoints[alt_name]
                if alt_name.lower() in ep_lower_map:
                    return ep_lower_map[alt_name.lower()]
                alt_name2 = name.replace('_', '-')
                if alt_name2 in endpoints:
                    return endpoints[alt_name2]
                if alt_name2.lower() in ep_lower_map:
                    return ep_lower_map[alt_name2.lower()]
                return None

            def find_registration(name):
                """
                Buscar registration por nombre con variantes.
                El PJSIP Wizard de Asterisk 21 genera sufijos como:
                  trunk-reg-0, trunk-reg-1, trunk-reg, trunk
                """
                import re as _re
                variants = [
                    name,
                    f"{name}-reg",
                    f"{name}-reg-0",
                    f"{name}-reg-1",
                    name.replace('-', '_'),
                    f"{name.replace('-', '_')}-reg",
                    f"{name.replace('-', '_')}-reg-0",
                    name.replace('_', '-'),
                    f"{name.replace('_', '-')}-reg",
                    f"{name.replace('_', '-')}-reg-0",
                ]
                for v in variants:
                    if v in registrations:
                        return registrations[v]
                    if v.lower() in reg_lower_map:
                        return reg_lower_map[v.lower()]
                # Búsqueda por base_name si el parser ya normalizó
                for reg_key, reg_data in registrations.items():
                    if reg_data.get('base_name', '').lower() == name.lower():
                        return reg_data
                return None

            for t in trunks:
                ep = find_endpoint(t.name)
                ep_found = ep is not None
                contacts = ep.get('contacts', []) if ep else []
                has_avail_contact = any(c.get('available') for c in contacts) if contacts else False

                _logger.info(f"Troncal '{t.name}': ep_found={ep_found}, sends_reg={t.sends_registration}, contacts={len(contacts)}")

                if t.sends_registration:
                    # Troncales con registro: verificar estado de registro
                    reg = find_registration(t.name)
                    if reg:
                        reg_state = reg.get('status', 'Unknown')
                        _logger.info(f"  Registration '{t.name}': state={reg_state}")
                        if reg_state in ('Registered',):
                            result[str(t.id)] = {'status': 'Registrado', 'class': 'success'}
                        elif reg_state in ('Unregistered',):
                            result[str(t.id)] = {'status': 'No Registrado', 'class': 'warning'}
                        elif reg_state in ('Rejected', 'Failed'):
                            result[str(t.id)] = {'status': 'Rechazado', 'class': 'error'}
                        elif reg_state in ('Attempting',):
                            result[str(t.id)] = {'status': 'Conectando...', 'class': 'warning'}
                        else:
                            result[str(t.id)] = {'status': reg_state, 'class': 'warning'}
                    elif ep_found:
                        # Endpoint existe pero sin registro — posiblemente IP-based
                        if has_avail_contact:
                            result[str(t.id)] = {'status': 'Disponible', 'class': 'success'}
                        else:
                            result[str(t.id)] = {'status': 'Sin Registro', 'class': 'warning'}
                    else:
                        # Fallback: verificación individual
                        _logger.info(f"  Fallback individual para '{t.name}' (registration)")
                        reg_check = ami.pjsip_check_registration(t.name)
                        if reg_check:
                            reg_state = reg_check.get('status', 'Unknown')
                            if reg_state == 'Registered':
                                result[str(t.id)] = {'status': 'Registrado', 'class': 'success'}
                            elif reg_state == 'Attempting':
                                result[str(t.id)] = {'status': 'Conectando...', 'class': 'warning'}
                            elif reg_state in ('Rejected', 'Failed'):
                                result[str(t.id)] = {'status': 'Rechazado', 'class': 'error'}
                            else:
                                result[str(t.id)] = {'status': 'No Registrado', 'class': 'warning'}
                        else:
                            # Verificar si al menos el endpoint existe
                            ep_check = ami.pjsip_check_endpoint(t.name)
                            if ep_check:
                                result[str(t.id)] = {'status': 'EP sin Registro', 'class': 'warning',
                                                     'detail': 'Endpoint existe pero no hay registro activo'}
                            else:
                                result[str(t.id)] = {'status': 'No Configurado', 'class': 'gray',
                                                     'detail': 'Endpoint no encontrado en Asterisk. Regenere la configuración.'}
                else:
                    # Troncales sin registro: verificar endpoint y contactos
                    if ep_found:
                        if has_avail_contact:
                            result[str(t.id)] = {'status': 'Disponible', 'class': 'success'}
                        elif contacts:
                            result[str(t.id)] = {'status': 'Inalcanzable', 'class': 'warning'}
                        else:
                            result[str(t.id)] = {'status': 'Sin Contacto', 'class': 'warning'}
                    else:
                        # Fallback: verificación individual
                        _logger.info(f"  Fallback individual para '{t.name}' (endpoint)")
                        ep_check = ami.pjsip_check_endpoint(t.name)
                        if ep_check:
                            ep_contacts = ep_check.get('contacts', [])
                            if any(c.get('available') for c in ep_contacts):
                                result[str(t.id)] = {'status': 'Disponible', 'class': 'success'}
                            elif ep_contacts:
                                result[str(t.id)] = {'status': 'Inalcanzable', 'class': 'warning'}
                            else:
                                result[str(t.id)] = {'status': 'Sin Contacto', 'class': 'warning'}
                        else:
                            result[str(t.id)] = {'status': 'No Encontrado', 'class': 'gray',
                                                 'detail': 'Endpoint no encontrado en Asterisk. Regenere la configuración.'}
            
            # Auto-regenerar config si hay troncales sin endpoint (con cooldown de 120s via cache)
            not_found_ids = [tid for tid, info in result.items() if info.get('status') in ('No Encontrado', 'No Configurado')]
            if not_found_ids:
                regen_cooldown_key = 'telephony:trunks:auto_regen:cooldown'
                if cache.add(regen_cooldown_key, '1', timeout=120):
                    # cache.add retorna True solo si la clave NO existía — garantiza ejecución única
                    _logger.info(f"Troncales sin endpoint ({len(not_found_ids)}), intentando auto-regenerar config PJSIP...")
                    try:
                        from .pjsip_config_generator import PJSIPConfigGenerator
                        gen = PJSIPConfigGenerator()
                        success, msg = gen.save_and_reload()
                        if success:
                            _logger.info(f"✓ Config PJSIP auto-regenerada: {msg}")
                            for tid in not_found_ids:
                                result[tid]['detail'] = 'Configuración regenerada. Actualice en unos segundos.'
                        else:
                            _logger.warning(f"✗ Error auto-regenerando config: {msg}")
                    except Exception as regen_err:
                        _logger.warning(f"Error en auto-regeneración: {regen_err}")
                else:
                    _logger.debug("Auto-regeneración omitida (cooldown activo, máx 1 vez cada 120s)")
        
        except Exception as e:
            _logger.error(f"Error general consultando estados AMI: {e}", exc_info=True)
            if ami is not None:
                try:
                    ami.disconnect()
                except Exception:
                    pass
            for t in trunks:
                if str(t.id) not in result:
                    result[str(t.id)] = {
                        'status': 'Error',
                        'class': 'error',
                        'detail': str(e)
                    }
        
        finally:
            if ami is not None:
                try:
                    ami.disconnect()
                except Exception:
                    pass
            cache.delete(lock_key)

        return Response(result)
    
    @action(detail=False, methods=['post'])
    def regenerate_config(self, request):
        """
        Regenerar configuración PJSIP y recargar Asterisk.
        POST /api/telephony/trunks/regenerate_config/
        """
        try:
            from .pjsip_config_generator import PJSIPConfigGenerator
            
            generator = PJSIPConfigGenerator()
            success, message = generator.save_and_reload()
            
            return Response({
                'success': success,
                'message': message
            }, status=status.HTTP_200_OK if success else status.HTTP_500_INTERNAL_SERVER_ERROR)
        except Exception as e:
            return Response({
                'success': False,
                'message': f'Error: {str(e)}'
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    @action(detail=False, methods=['post'])
    def force_register_all(self, request):
        """
        Forzar re-registro de TODAS las troncales activas.
        Útil cuando el endpoint existe pero el registro está atascado.
        POST /api/telephony/trunks/force_register_all/
        """
        import time
        try:
            from .pjsip_config_generator import PJSIPConfigGenerator

            generator = PJSIPConfigGenerator()

            # 1. Escribir config actualizada
            write_ok, write_msg = generator.write_config_file()
            if not write_ok:
                return Response({'success': False, 'message': write_msg},
                                status=status.HTTP_500_INTERNAL_SERVER_ERROR)

            # 2. Reload completo
            generator.reload_pjsip()

            # 3. Esperar y reportar estado de cada troncal
            time.sleep(3)
            trunks = SIPTrunk.objects.filter(is_active=True, sends_registration=True)
            results = {}
            ami = AsteriskAMI()
            if ami.connect():
                for trunk in trunks:
                    reg_status = ami.get_trunk_registration_status(trunk.name)
                    results[trunk.name] = reg_status
                ami.disconnect()

            return Response({
                'success': True,
                'message': 'Configuración regenerada y registro forzado',
                'trunk_statuses': results
            })
        except Exception as e:
            return Response({'success': False, 'message': f'Error: {str(e)}'},
                            status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
    @action(detail=True, methods=['get'])
    def preview_config(self, request, pk=None):
        """
        Previsualizar la configuración PJSIP que se generará para esta troncal
        
        GET /api/telephony/trunks/{id}/preview_config/
        """
        trunk = self.get_object()
        try:
            from .pjsip_config_generator import PJSIPConfigGenerator
            
            generator = PJSIPConfigGenerator()
            config_text = generator.generate_trunk_config(trunk)
            
            return Response({
                'success': True,
                'trunk_name': trunk.name,
                'config': config_text
            })
        except Exception as e:
            return Response({
                'success': False,
                'message': f'Error generando configuración: {str(e)}'
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
    @action(detail=True, methods=['post'])
    def test_connection(self, request, pk=None):
        """
        Probar conexión y obtener estado de la troncal
        
        POST /api/telephony/trunks/{id}/test_connection/
        
        - Si requiere registro: verifica estado de registro
        - Si NO requiere registro: verifica disponibilidad del endpoint
        """
        trunk = self.get_object()
        try:
            ami = AsteriskAMI()
            if not ami.connect():
                return Response({
                    'success': False,
                    'message': 'No se pudo conectar a Asterisk AMI',
                    'registered': False,
                    'available': False
                }, status=status.HTTP_503_SERVICE_UNAVAILABLE)
            
            # Si NO requiere registro, verificar disponibilidad del endpoint
            if not trunk.sends_registration:
                endpoints = ami.pjsip_show_endpoints()
                ami.disconnect()
                
                if trunk.name in endpoints:
                    endpoint = endpoints[trunk.name]
                    has_contacts = len(endpoint.get('contacts', [])) > 0
                    
                    return Response({
                        'success': True,
                        'trunk': trunk.name,
                        'registered': False,  # No aplica registro
                        'available': has_contacts,
                        'status': 'Disponible' if has_contacts else 'Sin Contacto',
                        'message': f'Endpoint {trunk.name}: {"✓ Disponible" if has_contacts else "⚠ Sin contacto activo"}',
                        'requires_registration': False
                    })
                else:
                    return Response({
                        'success': False,
                        'trunk': trunk.name,
                        'registered': False,
                        'available': False,
                        'status': 'No Encontrado',
                        'message': f'Endpoint {trunk.name} no encontrado en Asterisk',
                        'requires_registration': False
                    })
            
            # Si SÍ requiere registro, verificar estado de registro
            reg_status = ami.get_trunk_registration_status(trunk.name)
            ami.disconnect()
            
            is_registered = reg_status == 'Registered'
            
            return Response({
                'success': True,
                'trunk': trunk.name,
                'registered': is_registered,
                'available': is_registered,
                'status': reg_status,
                'message': f'Estado de registro: {reg_status}',
                'requires_registration': True
            })
        except Exception as e:
            return Response({
                'success': False,
                'message': f'Error: {str(e)}',
                'registered': False,
                'available': False
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
    @action(detail=True, methods=['post'])
    def force_register(self, request, pk=None):
        """
        Forzar re-registro de la troncal en Asterisk
        
        POST /api/telephony/trunks/{id}/force_register/
        """
        trunk = self.get_object()
        
        if not trunk.needs_registration():
            return Response({
                'success': False,
                'message': 'Esta troncal no está configurada para registrarse'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            # Regenerar configuración y recargar
            from .pjsip_config_generator import PJSIPConfigGenerator
            generator = PJSIPConfigGenerator()
            success, message = generator.save_and_reload()
            
            if not success:
                return Response({
                    'success': False,
                    'message': message
                }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
            
            # Esperar un momento y verificar estado
            import time
            time.sleep(2)
            
            # Verificar estado de registro
            ami = AsteriskAMI()
            if ami.connect():
                reg_status = ami.get_trunk_registration_status(trunk.name)
                ami.disconnect()
                
                return Response({
                    'success': True,
                    'message': 'Configuración recargada',
                    'status': reg_status,
                    'registered': reg_status == 'Registered'
                })
            
            return Response({
                'success': True,
                'message': 'Configuración recargada pero no se pudo verificar estado'
            })
            
        except Exception as e:
            return Response({
                'success': False,
                'message': f'Error: {str(e)}'
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class IVRViewSet(viewsets.ModelViewSet):
    """
    API endpoint para gestión de IVRs
    """
    queryset = IVR.objects.all()
    serializer_class = IVRSerializer
    permission_classes = [IsAdminUserCustom]

    @action(detail=False, methods=['get'])
    def audio_catalog(self, request):
        """
        Catálogo de audios para IVR.
        Retorna nombres de reproducción Asterisk (sin extensión), útiles para Playback().
        """
        import os

        source = (request.query_params.get('source') or 'internal').strip().lower()
        allowed_ext = {'.wav', '.gsm', '.ulaw', '.alaw', '.sln', '.mp3'}
        values = set()

        sound_dirs = [
            '/var/lib/asterisk/sounds',
            '/var/lib/asterisk/sounds/custom',
            '/usr/share/asterisk/sounds',
            '/usr/share/asterisk/sounds/custom',
        ]

        for base_dir in sound_dirs:
            if not os.path.isdir(base_dir):
                continue

            for root, _, files in os.walk(base_dir):
                for filename in files:
                    ext = os.path.splitext(filename)[1].lower()
                    if ext not in allowed_ext:
                        continue

                    abs_path = os.path.join(root, filename)
                    rel = os.path.relpath(abs_path, base_dir)
                    rel_without_ext = os.path.splitext(rel)[0].replace('\\', '/').strip('./')
                    if not rel_without_ext:
                        continue

                    # Normalizar a convención Asterisk Playback, priorizando custom/*
                    if base_dir.endswith('/custom'):
                        rel_without_ext = f"custom/{rel_without_ext}"

                    values.add(rel_without_ext)

        # También incluir audios ya usados en IVR aunque no estén en FS en este momento.
        for ivr in IVR.objects.all().only('welcome_message', 'timeout_message', 'invalid_message', 'spoken'):
            for field_value in [ivr.welcome_message, ivr.timeout_message, ivr.invalid_message, ivr.spoken]:
                value = (field_value or '').strip()
                if value:
                    values.add(value)

        sorted_values = sorted(values)
        return Response({
            'source': source,
            'allow_manual': True,
            'count': len(sorted_values),
            'items': [{'label': item, 'value': item} for item in sorted_values],
        })

    @staticmethod
    def _convert_for_asterisk(file_bytes, ext, dest_path):
        """Convierte a WAV PCM 16 bits, 8 kHz, mono. Devuelve un mensaje de error o None."""
        import os
        import subprocess
        import tempfile

        src = tempfile.NamedTemporaryFile(suffix=ext, delete=False)
        try:
            src.write(file_bytes)
            src.close()
            tmp_out = dest_path + '.tmp.wav'
            proc = subprocess.run(
                ['ffmpeg', '-y', '-loglevel', 'error', '-i', src.name,
                 '-ar', '8000', '-ac', '1', '-acodec', 'pcm_s16le', tmp_out],
                capture_output=True, text=True, timeout=120,
            )
            if proc.returncode != 0:
                if os.path.exists(tmp_out):
                    os.remove(tmp_out)
                logger.warning('upload_audio: ffmpeg falló: %s', proc.stderr[-500:])
                return 'El archivo no es un audio válido o está dañado (no se pudo convertir).'
            os.replace(tmp_out, dest_path)
            os.chmod(dest_path, 0o664)
            return None
        except FileNotFoundError:
            # Sin ffmpeg: guardar tal cual (puede no reproducirse si no es 8 kHz mono)
            with open(dest_path, 'wb') as fh:
                fh.write(file_bytes)
            return None
        except subprocess.TimeoutExpired:
            return 'La conversión del audio tardó demasiado. Use un archivo más corto.'
        finally:
            try:
                os.remove(src.name)
            except OSError:
                pass

    @action(detail=False, methods=['post'])
    def upload_audio(self, request):
        """
        Subir archivo de audio para IVR y dejarlo disponible para Playback() como custom/<nombre>.
        Multipart esperado: file=<archivo>, opcional name=<nombre_sin_extension>
        """
        import os
        import re

        uploaded = request.FILES.get('file')
        if not uploaded:
            return Response({'detail': 'Debes adjuntar un archivo en el campo "file".'}, status=status.HTTP_400_BAD_REQUEST)

        original_name = uploaded.name or ''
        _, ext = os.path.splitext(original_name)
        ext = ext.lower()
        allowed_ext = {'.wav', '.gsm', '.ulaw', '.alaw', '.sln', '.mp3'}
        if ext not in allowed_ext:
            return Response(
                {'detail': f'Formato no soportado: {ext or "(sin extensión)"}. Usa: {", ".join(sorted(allowed_ext))}.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        base_name = (request.data.get('name') or os.path.splitext(original_name)[0] or '').strip()
        base_name = re.sub(r'[^a-zA-Z0-9_\-]+', '-', base_name).strip('-').lower()
        if not base_name:
            return Response({'detail': 'No se pudo determinar el nombre del audio.'}, status=status.HTTP_400_BAD_REQUEST)

        # Rutas objetivo (prioridad): volumen de librería de Asterisk, luego /usr/share
        target_dirs = [
            '/var/lib/asterisk/sounds/custom',
            '/usr/share/asterisk/sounds/custom',
        ]

        target_path = None
        last_error = None
        file_bytes = uploaded.read()

        if not file_bytes:
            return Response({'detail': 'El archivo está vacío.'}, status=status.HTTP_400_BAD_REQUEST)

        # Asterisk solo reproduce WAV PCM 16 bits / 8 kHz / mono; WAV de otra
        # calidad o MP3 se convierten con ffmpeg. gsm/ulaw/alaw/sln se guardan tal cual.
        convert = ext in {'.wav', '.mp3'}
        out_ext = '.wav' if convert else ext

        for target_dir in target_dirs:
            try:
                os.makedirs(target_dir, exist_ok=True)
                candidate = os.path.join(target_dir, f'{base_name}{out_ext}')
                if convert:
                    error = self._convert_for_asterisk(file_bytes, ext, candidate)
                    if error:
                        return Response({'detail': error}, status=status.HTTP_400_BAD_REQUEST)
                else:
                    with open(candidate, 'wb+') as destination:
                        destination.write(file_bytes)
                target_path = candidate
                break
            except Exception as e:
                last_error = str(e)

        if not target_path:
            logger.error('upload_audio: no se pudo escribir en %s: %s', target_dirs, last_error)
            return Response(
                {'detail': 'No se pudo guardar el audio: la carpeta de audios de Asterisk no '
                           'tiene permisos de escritura para el backend. Reinicie el contenedor '
                           f'de Asterisk para que la cree. Detalle: {last_error or "desconocido"}'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        playback_name = f'custom/{base_name}'
        return Response({
            'success': True,
            'filename': os.path.basename(target_path),
            'saved_path': target_path,
            'playback_name': playback_name,
            'message': f'Audio cargado correctamente como {playback_name}',
        }, status=status.HTTP_201_CREATED)


class ExtensionViewSet(viewsets.ModelViewSet):
    """
    API endpoint para gestión de extensiones.
    La sincronización con Asterisk se maneja automáticamente via signals.py
    """
    queryset = Extension.objects.all()
    serializer_class = ExtensionSerializer
    permission_classes = [IsAdminUserCustom]

    def get_permissions(self):
        if self.action in ['list', 'retrieve']:
            return [IsAuthenticated()]
        return [IsAdminUserCustom()]
    search_fields = ['extension', 'name']
    filterset_fields = ['extension_type', 'is_active']
    ordering = ['extension']
    
    def _reload_asterisk_config(self):
        """Forzar regeneración manual de configuración Asterisk"""
        try:
            generator = AsteriskConfigGenerator()
            generator.write_all_configs()
            ami = AsteriskAMI()
            if ami.connect():
                ami.reload_module('res_pjsip.so')
                ami.reload_module('chan_pjsip.so')
                ami.reload_dialplan()
                ami.disconnect()
        except Exception as e:
            print(f"Error recargando configuración de Asterisk: {e}")
    
    @action(detail=True, methods=['post'])
    def reload_config(self, request, pk=None):
        """
        Recargar configuración de la extensión en Asterisk (forzado manual)
        """
        extension = self.get_object()
        try:
            self._reload_asterisk_config()
            return Response({
                'success': True,
                'message': f'Configuración de extensión {extension.extension} recargada'
            })
        except Exception as e:
            return Response({
                'success': False,
                'message': f'Error: {str(e)}'
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class InboundRouteViewSet(viewsets.ModelViewSet):
    """
    API endpoint para gestión de rutas entrantes.
    La sincronización con Asterisk se maneja automáticamente via signals.py
    """
    queryset = InboundRoute.objects.all()
    serializer_class = InboundRouteSerializer
    permission_classes = [IsAdminUserCustom]
    search_fields = ['did', 'description']
    filterset_fields = ['destination_type', 'is_active']
    ordering = ['priority', 'did']

class OutboundRouteViewSet(viewsets.ModelViewSet):
    """
    API endpoint para gestión de rutas salientes.
    La sincronización con Asterisk se maneja automáticamente via signals.py
    """
    queryset = OutboundRoute.objects.all()
    serializer_class = OutboundRouteSerializer
    permission_classes = [IsAdminUserCustom]
    search_fields = ['name', 'pattern']
    filterset_fields = ['trunk', 'is_active']


class VoicemailViewSet(viewsets.ModelViewSet):
    """
    API endpoint para gestión de buzones de voz.
    La sincronización con Asterisk se maneja automáticamente via signals.py
    """
    queryset = Voicemail.objects.all()
    serializer_class = VoicemailSerializer
    permission_classes = [IsAdminUserCustom]
    search_fields = ['mailbox', 'name', 'email']
    filterset_fields = ['is_active']
    ordering = ['mailbox']
    
    @action(detail=True, methods=['get'])
    def messages(self, request, pk=None):
        """
        Obtener mensajes del buzón
        """
        voicemail = self.get_object()
        items = []
        for folder in ('INBOX', 'Old'):
            for msg_id, meta, _audio in _voicemail_messages(voicemail.mailbox, folder):
                items.append({
                    'id': f'{folder}/{msg_id}',
                    'folder': folder,
                    'callerid': meta.get('callerid', ''),
                    'date': meta.get('origdate', ''),
                    'timestamp': int(meta.get('origtime') or 0),
                    'duration': int(meta.get('duration') or 0),
                    'new': folder == 'INBOX',
                })
        items.sort(key=lambda m: m['timestamp'], reverse=True)
        return Response({
            'mailbox': voicemail.mailbox,
            'messages': items,
            'count': len(items),
            'new': sum(1 for m in items if m['new']),
        })

    @action(detail=True, methods=['get'], url_path=r'messages/(?P<folder>INBOX|Old)/(?P<msg>msg\d{4})/audio')
    def message_audio(self, request, pk=None, folder=None, msg=None):
        """Reproducir/descargar el audio de un mensaje (descarga protegida vía nginx)."""
        from core.files import protected_file_response
        voicemail = self.get_object()
        for msg_id, _meta, audio in _voicemail_messages(voicemail.mailbox, folder):
            if msg_id == msg and audio:
                return protected_file_response(audio, as_attachment=False,
                                               filename=f'buzon-{voicemail.mailbox}-{msg}{os.path.splitext(audio)[1]}')
        return Response({'detail': 'Mensaje no encontrado'}, status=status.HTTP_404_NOT_FOUND)

    @action(detail=True, methods=['delete'], url_path=r'messages/(?P<folder>INBOX|Old)/(?P<msg>msg\d{4})')
    def delete_message(self, request, pk=None, folder=None, msg=None):
        """Eliminar un mensaje (todos sus formatos)."""
        voicemail = self.get_object()
        base = os.path.join(VOICEMAIL_SPOOL, VOICEMAIL_CONTEXT, voicemail.mailbox, folder)
        removed = 0
        for name in os.listdir(base) if os.path.isdir(base) else []:
            if name.split('.')[0] == msg:
                try:
                    os.remove(os.path.join(base, name))
                    removed += 1
                except OSError as exc:
                    logger.warning('No se pudo borrar %s: %s', name, exc)
        if not removed:
            return Response({'detail': 'Mensaje no encontrado'}, status=status.HTTP_404_NOT_FOUND)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MusicOnHoldViewSet(viewsets.ModelViewSet):
    """
    API endpoint para gestión de música en espera.
    La sincronización con Asterisk se maneja automáticamente via signals.py
    """
    queryset = MusicOnHold.objects.all()
    serializer_class = MusicOnHoldSerializer
    permission_classes = [IsAdminUserCustom]
    search_fields = ['name', 'description']
    filterset_fields = ['mode', 'is_active']
    
    @action(detail=True, methods=['get'])
    def files(self, request, pk=None):
        """
        Listar archivos de audio de la clase MOH
        """
        import os
        moh = self.get_object()
        files = []
        if moh.directory and os.path.isdir(moh.directory):
            for f in sorted(os.listdir(moh.directory)):
                if f.lower().endswith(('.wav', '.mp3', '.gsm', '.ulaw', '.alaw', '.sln')):
                    filepath = os.path.join(moh.directory, f)
                    files.append({
                        'name': f,
                        'size': os.path.getsize(filepath),
                    })
        return Response({
            'name': moh.name,
            'directory': moh.directory,
            'files': files,
            'count': len(files),
        })


class TimeConditionViewSet(viewsets.ModelViewSet):
    """
    API endpoint para gestión de condiciones de horario.
    La sincronización con Asterisk se maneja automáticamente via signals.py
    """
    queryset = TimeCondition.objects.all()
    serializer_class = TimeConditionSerializer
    permission_classes = [IsAdminUserCustom]
    search_fields = ['name']
    filterset_fields = ['is_active']
    
    @action(detail=True, methods=['get'])
    def evaluate(self, request, pk=None):
        """
        Evaluar si la condición se cumple en el momento actual.
        
        Cada time_group es un dict con:
        - days: string como 'mon-fri', 'mon-sat', 'sun', 'mon,wed,fri' etc.
        - start_time: 'HH:MM'
        - end_time: 'HH:MM'
        """
        from datetime import datetime
        condition = self.get_object()
        now = datetime.now()
        current_day = now.strftime('%a').lower()  # mon, tue, wed, etc.
        current_time = now.strftime('%H:%M')
        
        DAY_RANGES = {
            'mon-fri': ['mon', 'tue', 'wed', 'thu', 'fri'],
            'mon-sat': ['mon', 'tue', 'wed', 'thu', 'fri', 'sat'],
            'sat-sun': ['sat', 'sun'],
        }
        
        matches = False
        matched_group = None
        
        for group in (condition.time_groups or []):
            days_spec = group.get('days', '')
            start = group.get('start_time', '00:00')
            end = group.get('end_time', '23:59')
            
            # Expandir rango de días
            if days_spec in DAY_RANGES:
                allowed_days = DAY_RANGES[days_spec]
            elif ',' in days_spec:
                allowed_days = [d.strip().lower() for d in days_spec.split(',')]
            else:
                allowed_days = [days_spec.lower()]
            
            if current_day in allowed_days and start <= current_time <= end:
                matches = True
                matched_group = group.get('name', days_spec)
                break
        
        if matches:
            dest_type = condition.true_destination_type
            dest = condition.true_destination
        else:
            dest_type = condition.false_destination_type
            dest = condition.false_destination
        
        return Response({
            'name': condition.name,
            'matches': matches,
            'matched_group': matched_group,
            'current_day': current_day,
            'current_time': current_time,
            'current_destination_type': dest_type,
            'current_destination': dest,
        })


class CustomDestinationViewSet(viewsets.ModelViewSet):
    """
    API endpoint para gestión de Destinos Personalizados.
    Un Destino Personalizado es un nodo de dialplan Asterisk (context+extension+priority)
    invocable desde Rutas Entrantes, IVR, Condiciones Horarias, etc.
    """
    queryset = CustomDestination.objects.all()
    serializer_class = CustomDestinationSerializer
    permission_classes = [IsAdminUserCustom]
    search_fields = ['name', 'context', 'extension']
    filterset_fields = ['is_active']
