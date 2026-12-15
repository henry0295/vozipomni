from rest_framework import serializers
from .models import (
    Call, SIPTrunk, IVR, Extension, InboundRoute, 
    OutboundRoute, Voicemail, MusicOnHold, TimeCondition, CustomDestination
)
from .asterisk_ami import AsteriskAMI


class CallSerializer(serializers.ModelSerializer):
    class Meta:
        model = Call
        fields = '__all__'


class SIPTrunkSerializer(serializers.ModelSerializer):
    registration_status = serializers.SerializerMethodField()
    registration_detail = serializers.SerializerMethodField()
    
    # Campos de solo lectura calculados
    username = serializers.CharField(source='outbound_auth_username', read_only=True)
    password = serializers.CharField(source='outbound_auth_password', read_only=True, allow_blank=True)
    
    class Meta:
        model = SIPTrunk
        fields = '__all__'
        read_only_fields = [
            'is_registered', 
            'last_registration_time',
            'calls_total', 
            'calls_active', 
            'calls_successful',
            'calls_failed',
            'created_at', 
            'updated_at'
        ]
        extra_kwargs = {
            'outbound_auth_password': {'write_only': True, 'allow_blank': True},
            'inbound_auth_password': {'write_only': True, 'allow_blank': True}
        }
    
    def get_registration_status(self, obj):
        """Obtener estado de registro en tiempo real desde Asterisk
        Solo se calcula si include_status=true en contexto"""
        # No calcular en listados para evitar lentitud
        request = self.context.get('request')
        if request and request.parser_context.get('view').__class__.__name__ == 'SIPTrunkViewSet':
            # Solo calcular en retrieve(), no en list()
            if request.parser_context.get('view').action != 'retrieve':
                return None
        
        try:
            # Si NO envía registros, verificar disponibilidad del endpoint
            if not obj.sends_registration:
                ami = AsteriskAMI()
                if ami.connect():
                    # Verificar si el endpoint está disponible
                    endpoints = ami.pjsip_show_endpoints()
                    ami.disconnect()
                    
                    if obj.name in endpoints:
                        endpoint = endpoints[obj.name]
                        # Si tiene contactos disponibles, está operativo
                        if endpoint.get('contacts'):
                            return 'Available'
                        # Si no tiene contactos pero el endpoint existe, está configurado pero sin contacto
                        return 'No Contact'
                    return 'Not Found'
                return 'Disconnected'
            
            # Si SÍ envía registros, verificar estado de registro
            ami = AsteriskAMI()
            if ami.connect():
                status = ami.get_trunk_registration_status(obj.name)
                ami.disconnect()
                return status
            return 'Disconnected'
        except Exception as e:
            return 'Error'
    
    def get_registration_detail(self, obj):
        """Obtener detalle legible del estado de registro"""
        status = self.get_registration_status(obj)
        
        # Si no se calculó el estado (listado), retornar estado por defecto basado en configuración
        if status is None:
            if not obj.sends_registration:
                return {'text': '✓ Sin Configurar', 'class': 'info', 'icon': 'ℹ'}
            else:
                return {'text': 'ℹ Sin Configurar', 'class': 'info', 'icon': 'ℹ'}
        
        # Si la troncal NO requiere registro
        if not obj.sends_registration:
            status_map = {
                'Available': {'text': '✓ Disponible', 'class': 'success', 'icon': '✓'},
                'No Contact': {'text': 'Sin Contacto', 'class': 'warning', 'icon': '⚠'},
                'Not Found': {'text': 'No Encontrado', 'class': 'error', 'icon': '✗'},
                'Disconnected': {'text': 'Asterisk Desconectado', 'class': 'error', 'icon': '✗'},
                'Error': {'text': 'Error', 'class': 'error', 'icon': '✗'}
            }
            return status_map.get(status, {'text': 'N/A (sin registro)', 'class': 'info', 'icon': 'ℹ'})
        
        # Si la troncal SÍ requiere registro
        status_map = {
            'Registered': {'text': '✓ Registrado', 'class': 'success', 'icon': '✓'},
            'Unregistered': {'text': 'No Registrado', 'class': 'warning', 'icon': '⚠'},
            'Failed': {'text': 'Fallo', 'class': 'error', 'icon': '✗'},
            'Not Configured': {'text': 'Sin Configurar', 'class': 'info', 'icon': 'ℹ'},
            'Disconnected': {'text': 'Asterisk Desconectado', 'class': 'error', 'icon': '✗'},
            'Error': {'text': 'Error', 'class': 'error', 'icon': '✗'},
            'Unknown': {'text': 'Desconocido', 'class': 'warning', 'icon': '?'}
        }
        
        return status_map.get(status, {'text': status, 'class': 'info', 'icon': '?'})
    
    def to_representation(self, instance):
        """Personalizar representación de salida"""
        data = super().to_representation(instance)
        
        # Ocultar contraseñas en respuesta
        if 'outbound_auth_password' in data and data['outbound_auth_password']:
            data['outbound_auth_password'] = '********'
        if 'inbound_auth_password' in data and data['inbound_auth_password']:
            data['inbound_auth_password'] = '********'
        
        # Agregar campos de compatibilidad
        data['username'] = instance.outbound_auth_username
        data['password'] = '********' if instance.outbound_auth_password else ''
        
        return data
    
    def validate(self, attrs):
        """Validar datos antes de guardar"""
        # Si es tipo custom, debe tener configuración personalizada
        if attrs.get('trunk_type') == 'custom' and not attrs.get('pjsip_config_custom'):
            raise serializers.ValidationError({
                'pjsip_config_custom': 'Debes proporcionar configuración PJSIP personalizada para tipo "Personalizado"'
            })
        
        # Si sends_registration está habilitado, validar URIs de registro
        if attrs.get('sends_registration'):
            if not attrs.get('registration_server_uri'):
                raise serializers.ValidationError({
                    'registration_server_uri': 'Debes proporcionar Server URI para habilitar registro'
                })
        
        # Si sends_auth está habilitado, debe haber credenciales
        if attrs.get('sends_auth'):
            if not attrs.get('outbound_auth_username'):
                raise serializers.ValidationError({
                    'outbound_auth_username': 'Debes proporcionar usuario para autenticación saliente'
                })
        
        # Si accepts_auth está habilitado, debe haber credenciales entrantes
        if attrs.get('accepts_auth'):
            if not attrs.get('inbound_auth_username'):
                raise serializers.ValidationError({
                    'inbound_auth_username': 'Debes proporcionar usuario para autenticación entrante'
                })
        
        return attrs


class IVRSerializer(serializers.ModelSerializer):
    # Vacío = se asigna automáticamente el siguiente número libre del rango de IVR (8000-8999)
    extension = serializers.CharField(max_length=20, required=False, allow_blank=True)

    class Meta:
        model = IVR
        fields = '__all__'
        read_only_fields = ['created_at', 'updated_at']

    @staticmethod
    def _audio_name(value):
        from .asterisk_config import is_valid_audio_name
        value = (value or '').strip()
        if value and not is_valid_audio_name(value):
            raise serializers.ValidationError(
                'Debe ser un audio cargado (p. ej. custom/bienvenida), no un texto. '
                'Use solo letras, números, guiones y "/" (sin espacios ni tildes).'
            )
        return value

    def validate_welcome_message(self, value):
        return self._audio_name(value)

    def validate_spoken(self, value):
        return self._audio_name(value)

    def validate_menu_message(self, value):
        return self._audio_name(value)

    def validate_invalid_message(self, value):
        return self._audio_name(value)

    def validate_timeout_message(self, value):
        return self._audio_name(value)

    def validate_extension(self, value):
        from .numbering import conflict
        value = (value or '').strip()
        if value and not value.isdigit():
            raise serializers.ValidationError('Use solo números')
        msg = conflict(value, 'ivr', getattr(self.instance, 'pk', None))
        if msg:
            raise serializers.ValidationError(msg)
        return value

    def _assign_extension(self, attrs):
        if not attrs.get('extension') and not (self.instance and self.instance.extension):
            from .numbering import next_free
            try:
                attrs['extension'] = next_free('ivr')
            except ValueError as e:
                raise serializers.ValidationError({'extension': str(e)})
        elif 'extension' in attrs and not attrs['extension'] and self.instance:
            attrs['extension'] = self.instance.extension
        return attrs

    def validate_menu_options(self, value):
        """Normaliza opciones legacy de IVR y valida estructura nueva."""
        if not isinstance(value, dict):
            raise serializers.ValidationError('menu_options debe ser un objeto JSON con teclas como 0-9, *, #.')

        normalized = {}
        valid_types = {'queue', 'extension', 'ivr', 'voicemail', 'announcement', 'custom_destination'}

        for digit, option in value.items():
            digit_str = str(digit)
            if len(digit_str) != 1 or digit_str not in '0123456789*#':
                raise serializers.ValidationError(f'Tecla inválida en menu_options: {digit_str}')

            # Compatibilidad con formato antiguo: {"1": "100"}
            if isinstance(option, str):
                normalized[digit_str] = {
                    'type': 'extension',
                    'destination': option,
                    'spoken': '',
                }
                continue

            if not isinstance(option, dict):
                raise serializers.ValidationError(f'La opción {digit_str} debe ser string o objeto.')

            opt_type = option.get('type', 'extension')
            destination = str(option.get('destination', '')).strip()
            spoken = str(option.get('spoken', '')).strip()

            if opt_type not in valid_types:
                raise serializers.ValidationError(f'Tipo inválido en tecla {digit_str}: {opt_type}')
            if not destination:
                raise serializers.ValidationError(f'La tecla {digit_str} debe tener destination.')

            normalized[digit_str] = {
                'type': opt_type,
                'destination': destination,
                'spoken': spoken,
            }

        return normalized

    def _validate_destination(self, dest_type, destination, source_label, ivr_extension):
        if dest_type == 'queue':
            from apps.queues.models import Queue
            if not Queue.objects.filter(name=destination, is_active=True).exists():
                raise serializers.ValidationError({source_label: f'La cola "{destination}" no existe o está inactiva.'})
            return

        if dest_type == 'extension':
            if not Extension.objects.filter(extension=destination, is_active=True).exists():
                raise serializers.ValidationError({source_label: f'La extensión "{destination}" no existe o está inactiva.'})
            return

        if dest_type == 'ivr':
            if destination == ivr_extension:
                raise serializers.ValidationError({source_label: 'Un IVR no puede apuntar a sí mismo.'})
            if not IVR.objects.filter(extension=destination, is_active=True).exists():
                raise serializers.ValidationError({source_label: f'El IVR "{destination}" no existe o está inactivo.'})
            return

        if dest_type == 'voicemail':
            if not Voicemail.objects.filter(mailbox=destination, is_active=True).exists():
                raise serializers.ValidationError({source_label: f'El buzón "{destination}" no existe o está inactivo.'})
            return

        if dest_type == 'announcement':
            if not str(destination).strip():
                raise serializers.ValidationError({source_label: 'Debes indicar el audio para announcement.'})
            return

        if dest_type == 'custom_destination':
            if not CustomDestination.objects.filter(name=destination, is_active=True).exists():
                raise serializers.ValidationError({source_label: f'El destino personalizado "{destination}" no existe o está inactivo.'})
            return

        raise serializers.ValidationError({source_label: f'Tipo de destino no soportado: {dest_type}'})

    def validate(self, attrs):
        attrs = self._assign_extension(attrs)
        ivr_extension = str(attrs.get('extension', getattr(self.instance, 'extension', ''))).strip()
        welcome_message = str(attrs.get('welcome_message', getattr(self.instance, 'welcome_message', ''))).strip()

        if not welcome_message:
            raise serializers.ValidationError({'welcome_message': 'Debes configurar un audio principal para el IVR.'})

        timeout = attrs.get('timeout', getattr(self.instance, 'timeout', 5))
        if timeout < 1 or timeout > 60:
            raise serializers.ValidationError({'timeout': 'El timeout debe estar entre 1 y 60 segundos.'})

        legacy_attempts = attrs.get('max_attempts', getattr(self.instance, 'max_attempts', 3))
        timeout_retries = attrs.get('timeout_retries', legacy_attempts)
        invalid_retries = attrs.get('invalid_retries', legacy_attempts)

        if timeout_retries < 1 or timeout_retries > 10:
            raise serializers.ValidationError({'timeout_retries': 'Los reintentos de timeout deben estar entre 1 y 10.'})
        if invalid_retries < 1 or invalid_retries > 10:
            raise serializers.ValidationError({'invalid_retries': 'Los reintentos de opción inválida deben estar entre 1 y 10.'})

        attrs['timeout_retries'] = timeout_retries
        attrs['invalid_retries'] = invalid_retries
        attrs['max_attempts'] = max(timeout_retries, invalid_retries)

        timeout_destination_type = attrs.get('timeout_destination_type', getattr(self.instance, 'timeout_destination_type', ''))
        timeout_destination = str(attrs.get('timeout_destination', getattr(self.instance, 'timeout_destination', ''))).strip()
        invalid_destination_type = attrs.get('invalid_destination_type', getattr(self.instance, 'invalid_destination_type', ''))
        invalid_destination = str(attrs.get('invalid_destination', getattr(self.instance, 'invalid_destination', ''))).strip()

        if not timeout_destination_type or not timeout_destination:
            raise serializers.ValidationError({
                'timeout_destination': 'Debes configurar tipo de destino y destino para timeout.'
            })
        if not invalid_destination_type or not invalid_destination:
            raise serializers.ValidationError({
                'invalid_destination': 'Debes configurar tipo de destino y destino para opción inválida.'
            })

        self._validate_destination(timeout_destination_type, timeout_destination, 'timeout_destination', ivr_extension)
        self._validate_destination(invalid_destination_type, invalid_destination, 'invalid_destination', ivr_extension)

        menu_options = attrs.get('menu_options', getattr(self.instance, 'menu_options', {}))
        if not isinstance(menu_options, dict) or not menu_options:
            raise serializers.ValidationError({'menu_options': 'Debes configurar al menos una opción DTMF.'})

        for digit, option in menu_options.items():
            opt_type = option.get('type', 'extension') if isinstance(option, dict) else 'extension'
            opt_destination = (option.get('destination', '') if isinstance(option, dict) else str(option)).strip()
            self._validate_destination(opt_type, opt_destination, f'menu_options.{digit}', ivr_extension)

        return attrs


class ExtensionSerializer(serializers.ModelSerializer):
    status = serializers.SerializerMethodField()
    
    class Meta:
        model = Extension
        fields = '__all__'
        read_only_fields = ['created_at', 'updated_at']
        extra_kwargs = {
            'secret': {'write_only': True, 'required': False, 'allow_blank': True}
        }
    
    def get_status(self, obj):
        return 'Activo' if obj.is_active else 'Inactivo'
    
    def validate(self, attrs):
        """Validar y generar valores por defecto"""
        import secrets
        import string
        from .numbering import conflict

        number = attrs.get('extension')
        if number:
            msg = conflict(number, 'extension', getattr(self.instance, 'pk', None))
            if msg:
                raise serializers.ValidationError({'extension': msg})
        
        # Si no se proporciona contraseña, generar una automáticamente
        if not attrs.get('secret'):
            # Generar contraseña segura de 12 caracteres
            alphabet = string.ascii_letters + string.digits
            attrs['secret'] = ''.join(secrets.choice(alphabet) for i in range(12))
        
        # Valores por defecto si no se proporcionan
        if not attrs.get('context'):
            attrs['context'] = 'from-internal'
        
        if not attrs.get('transport'):
            # Si es WebRTC, usar transport-wss, sino transport-udp
            attrs['transport'] = 'transport-wss' if attrs.get('extension_type') == 'WEBRTC' else 'transport-udp'
        
        if not attrs.get('callerid'):
            # Generar callerid si no se proporciona
            name = attrs.get('name', f"Ext {attrs.get('extension', '')}")
            extension = attrs.get('extension', '')
            attrs['callerid'] = f'"{name}" <{extension}>'
        
        if not attrs.get('codecs'):
            # Códecs por defecto según tipo
            if attrs.get('extension_type') == 'WEBRTC':
                attrs['codecs'] = 'opus,ulaw,alaw'
            else:
                attrs['codecs'] = 'ulaw,alaw,g729'
        
        if attrs.get('max_contacts') is None:
            attrs['max_contacts'] = 1
        
        return attrs
    
    def to_representation(self, instance):
        data = super().to_representation(instance)
        # Ocultar contraseña en respuestas
        if 'secret' in data:
            data['secret'] = '********'
        return data
    
    def create(self, validated_data):
        """Crear extensión y log"""
        import logging
        logger = logging.getLogger(__name__)
        
        extension = super().create(validated_data)
        logger.info(f"✨ Extensión {extension.extension} creada vía API por {self.context.get('request').user if self.context.get('request') else 'sistema'}")
        return extension
    
    def update(self, instance, validated_data):
        """Actualizar extensión y log"""
        import logging
        logger = logging.getLogger(__name__)
        
        # Si se proporciona secret='********', no actualizar la contraseña
        if validated_data.get('secret') == '********':
            validated_data.pop('secret')
        
        extension = super().update(instance, validated_data)
        logger.info(f"🔄 Extensión {extension.extension} actualizada vía API por {self.context.get('request').user if self.context.get('request') else 'sistema'}")
        return extension


class InboundRouteSerializer(serializers.ModelSerializer):
    status = serializers.SerializerMethodField()
    
    class Meta:
        model = InboundRoute
        fields = '__all__'
        read_only_fields = ['created_at', 'updated_at']
    
    def get_status(self, obj):
        return 'Activo' if obj.is_active else 'Inactivo'

    def validate_did(self, value):
        """Normaliza el DID a formato nacional: '+57 300 123-4567' -> '3001234567'.
        El dialplan quita +57/57 del número que envía el operador, así coincide en
        cualquiera de los formatos. Se admiten 's' (sin DID) y patrones '_...'."""
        import re
        raw = (value or '').strip()
        if raw in ('s', '*') or raw.startswith('_'):
            return raw
        did = re.sub(r'[\s\-().]', '', raw).lstrip('+')
        if not did.isdigit():
            raise serializers.ValidationError('El DID solo puede contener dígitos (o "s" para llamadas sin número)')
        if did.startswith('57') and len(did) >= 10:
            did = did[2:]
        return did

    def validate(self, attrs):
        destination_type = attrs.get('destination_type', getattr(self.instance, 'destination_type', None))
        destination = attrs.get('destination', getattr(self.instance, 'destination', ''))

        if not destination_type or not destination:
            return attrs

        destination = str(destination).strip()

        if destination_type == 'ivr' and not IVR.objects.filter(extension=destination, is_active=True).exists():
            raise serializers.ValidationError({'destination': 'El IVR seleccionado no existe o está inactivo.'})

        if destination_type == 'queue':
            from apps.queues.models import Queue
            if not Queue.objects.filter(name=destination, is_active=True).exists():
                raise serializers.ValidationError({'destination': 'La cola seleccionada no existe o está inactiva.'})

        if destination_type == 'extension' and not Extension.objects.filter(extension=destination, is_active=True).exists():
            raise serializers.ValidationError({'destination': 'La extensión seleccionada no existe o está inactiva.'})

        if destination_type == 'voicemail' and not Voicemail.objects.filter(mailbox=destination, is_active=True).exists():
            raise serializers.ValidationError({'destination': 'El buzón seleccionado no existe o está inactivo.'})

        if destination_type == 'custom_destination' and not CustomDestination.objects.filter(name=destination, is_active=True).exists():
            raise serializers.ValidationError({'destination': 'El destino personalizado no existe o está inactivo.'})

        return attrs


class OutboundRouteSerializer(serializers.ModelSerializer):
    trunk_name = serializers.CharField(source='trunk.name', read_only=True)
    status = serializers.SerializerMethodField()
    
    class Meta:
        model = OutboundRoute
        fields = '__all__'
        read_only_fields = ['created_at', 'updated_at']
    
    def get_status(self, obj):
        return 'Activo' if obj.is_active else 'Inactivo'


class VoicemailSerializer(serializers.ModelSerializer):
    status = serializers.SerializerMethodField()
    messages = serializers.SerializerMethodField()
    
    class Meta:
        model = Voicemail
        fields = '__all__'
        read_only_fields = ['created_at', 'updated_at']
        extra_kwargs = {
            'password': {'write_only': True}
        }
    
    def get_status(self, obj):
        return 'Activo' if obj.is_active else 'Inactivo'
    
    def get_messages(self, obj):
        """Obtener cantidad de mensajes en el buzón"""
        try:
            import os
            from django.conf import settings
            voicemail_dir = f'/var/spool/asterisk/voicemail/default/{obj.mailbox}/INBOX'
            if os.path.exists(voicemail_dir):
                return len([f for f in os.listdir(voicemail_dir) if f.endswith('.wav') or f.endswith('.gsm')])
        except Exception as e:
            import logging
            logger = logging.getLogger(__name__)
            logger.warning(f"Error al contar mensajes de voicemail {obj.mailbox}: {e}")
        return 0
    
    def to_representation(self, instance):
        data = super().to_representation(instance)
        # Ocultar contraseña en respuestas
        if 'password' in data:
            data['password'] = '****'
        return data


class MusicOnHoldSerializer(serializers.ModelSerializer):
    status = serializers.SerializerMethodField()
    files = serializers.SerializerMethodField()
    
    class Meta:
        model = MusicOnHold
        fields = '__all__'
        read_only_fields = ['created_at', 'updated_at']
    
    def get_status(self, obj):
        return 'Activo' if obj.is_active else 'Inactivo'
    
    def get_files(self, obj):
        """Contar archivos de música en espera"""
        try:
            import os
            from django.conf import settings
            moh_dir = f'/var/lib/asterisk/moh/{obj.name}'
            if os.path.exists(moh_dir):
                return len([f for f in os.listdir(moh_dir) if f.endswith(('.wav', '.mp3', '.gsm', '.ulaw'))])
        except Exception as e:
            import logging
            logger = logging.getLogger(__name__)
            logger.warning(f"Error al contar archivos MOH {obj.name}: {e}")
        return 0


class TimeConditionSerializer(serializers.ModelSerializer):
    status = serializers.SerializerMethodField()
    times = serializers.SerializerMethodField()
    
    class Meta:
        model = TimeCondition
        fields = '__all__'
        read_only_fields = ['created_at', 'updated_at']
    
    def get_status(self, obj):
        return 'Activo' if obj.is_active else 'Inactivo'
    
    def get_times(self, obj):
        # Formatear los time_groups para mostrar
        if not obj.time_groups:
            return 'Sin horarios'
        
        # Ejemplo simple, se puede mejorar
        try:
            first_group = obj.time_groups[0]
            days = ', '.join(first_group.get('days', []))
            start = first_group.get('startTime', '')
            end = first_group.get('endTime', '')
            return f"{days} {start}-{end}"
        except (IndexError, KeyError):
            return 'Sin horarios'


class CustomDestinationSerializer(serializers.ModelSerializer):
    class Meta:
        model = CustomDestination
        fields = '__all__'
        read_only_fields = ['created_at', 'updated_at']
