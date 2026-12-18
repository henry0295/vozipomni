from rest_framework import serializers
from apps.users.models import User
from apps.campaigns.models import Campaign, CampaignDisposition, CampaignForm
from apps.agents.models import Agent
from apps.contacts.models import Contact, ContactList
from apps.queues.models import Queue, QueueMember
from apps.telephony.models import Call, SIPTrunk
from apps.recordings.models import Recording
from apps.reports.models import Report


class UserSerializer(serializers.ModelSerializer):
    name = serializers.SerializerMethodField()
    
    class Meta:
        model = User
        fields = ['id', 'username', 'email', 'first_name', 'last_name', 'name', 'role', 
                  'phone', 'department', 'is_active_agent', 'last_activity']
        read_only_fields = ['last_activity']
    
    def get_name(self, obj):
        """Retorna el nombre completo del usuario"""
        return obj.get_full_name() or obj.username


class CampaignFormSerializer(serializers.ModelSerializer):
    class Meta:
        model = CampaignForm
        fields = ['id', 'name', 'description', 'fields_schema', 'is_active', 'created_at', 'updated_at']
        read_only_fields = ['created_at', 'updated_at']

    def validate_fields_schema(self, value):
        """Validar que el esquema de campos sea una lista de objetos válidos."""
        if not isinstance(value, list):
            raise serializers.ValidationError('El esquema debe ser una lista de campos.')
        for i, field in enumerate(value):
            if not isinstance(field, dict):
                raise serializers.ValidationError(f'Campo {i}: debe ser un objeto.')
            if 'name' not in field or 'label' not in field or 'type' not in field:
                raise serializers.ValidationError(
                    f'Campo {i}: se requieren "name", "label" y "type".'
                )
        return value


class CampaignDispositionSerializer(serializers.ModelSerializer):
    form = CampaignFormSerializer(read_only=True)
    form_id = serializers.PrimaryKeyRelatedField(
        queryset=CampaignForm.objects.all(), source='form',
        write_only=True, required=False, allow_null=True
    )

    class Meta:
        model = CampaignDisposition
        fields = ['id', 'code', 'name', 'description', 'is_success', 'requires_callback', 'order',
                  'form', 'form_id']


def _add_queue_members(queue, agents):
    """Crea los QueueMember que falten para los agentes dados. Devuelve cuántos creó."""
    existing = set(queue.members.values_list('agent_id', flat=True))
    new = [QueueMember(queue=queue, agent=a) for a in agents if a.pk not in existing]
    if new:
        QueueMember.objects.bulk_create(new)
    return len(new)


class CampaignSerializer(serializers.ModelSerializer):
    dispositions = CampaignDispositionSerializer(many=True, read_only=True)
    success_rate = serializers.ReadOnlyField()
    form = CampaignFormSerializer(read_only=True)
    form_id = serializers.PrimaryKeyRelatedField(
        queryset=CampaignForm.objects.all(), source='form',
        write_only=True, required=False, allow_null=True
    )
    # Agentes asignados a la campaña (Agent.campaigns); se devuelve en to_representation
    agent_ids = serializers.PrimaryKeyRelatedField(
        queryset=Agent.objects.all(), many=True, required=False, write_only=True
    )
    
    class Meta:
        model = Campaign
        fields = '__all__'
        read_only_fields = ['created_at', 'updated_at', 'total_contacts', 'contacted', 'successful']

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data['agent_ids'] = [a.id for a in instance.agents.all()]
        return data

    def create(self, validated_data):
        agents = validated_data.pop('agent_ids', None)
        campaign = super().create(validated_data)
        if agents is not None:
            campaign.agents.set(agents)
        if agents or campaign.queue_id:
            self._propagate_to_queue(campaign)
        return campaign

    def update(self, instance, validated_data):
        old_queue_id = instance.queue_id
        agents = validated_data.pop('agent_ids', None)
        instance = super().update(instance, validated_data)
        if agents is not None:
            instance.agents.set(agents)
        if agents is not None or instance.queue_id != old_queue_id:
            self._propagate_to_queue(instance)
        return instance

    def _propagate_to_queue(self, campaign):
        """Agrega los agentes de la campaña a su cola. Nunca quita miembros:
        la cola puede servir a otras campañas o tener miembros puestos a mano."""
        if not campaign.queue_id:
            return
        if _add_queue_members(campaign.queue, list(campaign.agents.all())) > 0:
            from django.db import transaction
            from apps.telephony.signals import sync_asterisk_now
            transaction.on_commit(sync_asterisk_now)
    
    def validate(self, attrs):
        """Validar datos de campaña"""
        campaign_type = attrs.get('campaign_type', getattr(self.instance, 'campaign_type', None))
        dialer_type = attrs.get('dialer_type', getattr(self.instance, 'dialer_type', None))

        compatibility = {
            'inbound': set(),
            'outbound': {'progressive', 'predictive'},
            'manual': {'manual'},
            'preview': {'preview'},
        }

        allowed = compatibility.get(campaign_type, {'progressive', 'predictive', 'manual', 'preview'})

        # Para campañas entrantes, el marcador no aplica
        if campaign_type == 'inbound' and dialer_type:
            raise serializers.ValidationError({
                'dialer_type': 'Las campañas entrantes no usan tipo de marcación.'
            })

        # Para campañas salientes/manual/preview, validar combinación permitida
        if campaign_type != 'inbound':
            if not dialer_type:
                raise serializers.ValidationError({
                    'dialer_type': 'Debes seleccionar un tipo de marcación para este tipo de campaña.'
                })
            if dialer_type not in allowed:
                raise serializers.ValidationError({
                    'dialer_type': f'Combinación inválida: campaign_type={campaign_type} no permite dialer_type={dialer_type}.'
                })

        # Validar fechas
        if attrs.get('end_date') and attrs.get('start_date'):
            if attrs['end_date'] <= attrs['start_date']:
                raise serializers.ValidationError({
                    'end_date': 'La fecha de fin debe ser posterior a la fecha de inicio'
                })
        
        # Validar horarios
        if attrs.get('schedule_end_time') and attrs.get('schedule_start_time'):
            if attrs['schedule_end_time'] <= attrs['schedule_start_time']:
                raise serializers.ValidationError({
                    'schedule_end_time': 'La hora de fin debe ser posterior a la hora de inicio'
                })
        
        # Validar reintentos
        max_retries = attrs.get('max_retries', 0)
        if max_retries < 0:
            raise serializers.ValidationError({
                'max_retries': 'Los reintentos no pueden ser negativos'
            })
        if max_retries > 10:
            raise serializers.ValidationError({
                'max_retries': 'Máximo 10 reintentos permitidos'
            })
        
        # Validar timeout
        call_timeout = attrs.get('call_timeout', 30)
        if call_timeout < 10 or call_timeout > 300:
            raise serializers.ValidationError({
                'call_timeout': 'El timeout debe estar entre 10 y 300 segundos'
            })
        
        # Validar max_calls_per_agent
        max_calls = attrs.get('max_calls_per_agent', 1)
        if max_calls < 1 or max_calls > 5:
            raise serializers.ValidationError({
                'max_calls_per_agent': 'Debe estar entre 1 y 5 llamadas por agente'
            })
        
        # Validar que campaña saliente tenga lista de contactos
        if attrs.get('campaign_type') in ['outbound', 'preview']:
            if not attrs.get('contact_list') and not self.instance:
                raise serializers.ValidationError({
                    'contact_list': 'Las campañas salientes requieren una lista de contactos'
                })
        
        return attrs


class AgentSerializer(serializers.ModelSerializer):
    user_details = UserSerializer(source='user', read_only=True)
    is_available = serializers.ReadOnlyField()
    
    # Campos para crear/actualizar usuario
    username = serializers.CharField(write_only=True, required=False)
    password = serializers.CharField(write_only=True, required=False, style={'input_type': 'password'})
    first_name = serializers.CharField(write_only=True, required=False)
    last_name = serializers.CharField(write_only=True, required=False)
    email = serializers.EmailField(write_only=True, required=False)
    # Solo escritura: la clave SIP nunca sale en /api/agents/ (el propio agente la
    # recibe en /api/telephony/webrtc-credentials/)
    sip_password = serializers.CharField(required=False, write_only=True, style={'input_type': 'password'})
    
    class Meta:
        model = Agent
        fields = '__all__'
        read_only_fields = ['created_at', 'updated_at', 'current_calls', 'last_call_time', 
                            'logged_in_at', 'calls_today', 'talk_time_today', 'status',
                            'available_time_today', 'break_time_today', 'oncall_time_today', 'wrapup_time_today', 'user']
        extra_kwargs = {
            'user': {'required': False}
        }
    
    def validate(self, attrs):
        """Validación de campos al crear o actualizar"""
        # En creación, se requiere username para crear el usuario
        if not self.instance and 'username' not in self.initial_data:
            raise serializers.ValidationError({
                'username': 'Se requiere un nombre de usuario para crear un nuevo agente'
            })
        ext = attrs.get('sip_extension')
        if ext:
            from apps.telephony.numbering import conflict
            msg = conflict(ext, 'agent', getattr(self.instance, 'pk', None))
            if msg:
                raise serializers.ValidationError({'sip_extension': msg})
        return attrs
    
    def create(self, validated_data):
        """Crear un nuevo agente con su usuario asociado"""
        from django.db import IntegrityError
        import logging
        logger = logging.getLogger(__name__)
        
        # Extraer datos de usuario
        username = validated_data.pop('username', None)
        password = validated_data.pop('password', None)
        first_name = validated_data.pop('first_name', '')
        last_name = validated_data.pop('last_name', '')
        email = validated_data.pop('email', '')
        sip_password = validated_data.pop('sip_password', None)
        
        try:
            # Validar y crear usuario
            if not username:
                raise serializers.ValidationError({
                    'username': 'El nombre de usuario es requerido para crear un agente'
                })
            
            # Verificar si el usuario ya existe
            if User.objects.filter(username=username).exists():
                raise serializers.ValidationError({
                    'username': f'El nombre de usuario "{username}" ya está en uso'
                })
            
            if email and User.objects.filter(email=email).exists():
                raise serializers.ValidationError({
                    'email': f'El correo electrónico "{email}" ya está en uso'
                })
            
            # Crear usuario
            try:
                # Sin contraseña: la cuenta queda sin clave utilizable hasta que un admin
                # la defina en Usuarios y roles (antes quedaba con 'changeme123').
                user = User.objects.create_user(
                    username=username,
                    email=email,
                    first_name=first_name,
                    last_name=last_name,
                    password=password or None,
                    role='agent',
                    is_active_agent=True
                )
            except IntegrityError as e:
                error_msg = str(e).lower()
                if 'username' in error_msg:
                    raise serializers.ValidationError({
                        'username': 'El nombre de usuario ya está en uso'
                    })
                elif 'email' in error_msg:
                    raise serializers.ValidationError({
                        'email': 'El correo electrónico ya está en uso'
                    })
                else:
                    raise serializers.ValidationError({
                        'user': f'Error creando usuario: {str(e)}'
                    })
            
            validated_data['user'] = user
            
            # Verificar duplicados de agent_id y sip_extension
            agent_id = validated_data.get('agent_id')
            sip_extension = validated_data.get('sip_extension')
            
            if Agent.objects.filter(agent_id=agent_id).exists():
                raise serializers.ValidationError({
                    'agent_id': f'El ID de agente "{agent_id}" ya está en uso'
                })
            
            if Agent.objects.filter(sip_extension=sip_extension).exists():
                raise serializers.ValidationError({
                    'sip_extension': f'La extensión SIP "{sip_extension}" ya está en uso'
                })
            
            # Crear agente
            try:
                agent = Agent.objects.create(**validated_data)
                logger.info(f"Agente creado exitosamente: {agent.agent_id} (usuario: {username})")
            except IntegrityError as e:
                error_msg = str(e).lower()
                if 'agent_id' in error_msg:
                    raise serializers.ValidationError({
                        'agent_id': 'El ID de agente ya está en uso'
                    })
                elif 'sip_extension' in error_msg:
                    raise serializers.ValidationError({
                        'sip_extension': 'La extensión SIP ya está en uso'
                    })
                else:
                    raise serializers.ValidationError({
                        'detail': f'Error de integridad: {error_msg}'
                    })
            
            # Generar password SIP si no se proporcionó
            if not sip_password:
                import uuid
                sip_password = str(uuid.uuid4())[:16]

            # Guardar password SIP en el modelo
            agent.sip_password = sip_password
            agent.save(update_fields=['sip_password'])

            # Crear endpoint PJSIP en Asterisk si se habilitó WebRTC
            if agent.webrtc_enabled:
                try:
                    from apps.telephony.asterisk_config import AsteriskConfigGenerator
                    generator = AsteriskConfigGenerator()
                    generator.create_pjsip_endpoint(
                        extension=agent.sip_extension,
                        password=sip_password,
                        agent_name=agent.user.get_full_name() or agent.agent_id
                    )
                    logger.info(f"Endpoint PJSIP creado para {agent.sip_extension}")
                except Exception as e:
                    logger.warning(f"Advertencia: No se pudo crear endpoint PJSIP para {agent.sip_extension}: {e}")
            
            return agent
            
        except serializers.ValidationError:
            # Re-lanzar errores de validación
            raise
        except Exception as e:
            logger.error(f"Error inesperado al crear agente: {str(e)}", exc_info=True)
            raise serializers.ValidationError({
                'detail': f'Error al crear el agente: {str(e)}'
            })
    
    def update(self, instance, validated_data):
        # Extraer datos de usuario
        username = validated_data.pop('username', None)
        password = validated_data.pop('password', None)
        first_name = validated_data.pop('first_name', None)
        last_name = validated_data.pop('last_name', None)
        email = validated_data.pop('email', None)
        sip_password = validated_data.pop('sip_password', None)
        
        # Actualizar usuario si se proporcionaron datos
        if instance.user and any([username, password, first_name, last_name, email]):
            user = instance.user
            if username:
                user.username = username
            if password:
                user.set_password(password)
            if first_name is not None:
                user.first_name = first_name
            if last_name is not None:
                user.last_name = last_name
            if email:
                user.email = email
            user.save()
        
        # Actualizar extensión PJSIP si cambió
        old_extension = instance.sip_extension
        if 'sip_extension' in validated_data and validated_data['sip_extension'] != old_extension:
            from apps.telephony.asterisk_config import AsteriskConfigGenerator
            generator = AsteriskConfigGenerator()
            try:
                # Eliminar vieja extensión
                generator.delete_pjsip_endpoint(old_extension)
                # Crear nueva
                if sip_password:
                    generator.create_pjsip_endpoint(
                        extension=validated_data['sip_extension'],
                        password=sip_password,
                        agent_name=instance.user.get_full_name() or instance.agent_id
                    )
            except Exception as e:
                import logging
                logger = logging.getLogger(__name__)
                logger.error(f"Error actualizando endpoint PJSIP: {e}")
        
        # Actualizar agente
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        
        return instance


class ContactSerializer(serializers.ModelSerializer):
    full_name = serializers.ReadOnlyField()
    
    class Meta:
        model = Contact
        fields = '__all__'
        read_only_fields = ['created_at', 'updated_at', 'attempts', 'last_attempt']
    
    def validate_phone(self, value):
        """Validar formato de número telefónico"""
        import re
        import phonenumbers
        
        if not value:
            raise serializers.ValidationError('El número de teléfono es requerido')
        
        # Limpiar el número
        cleaned = re.sub(r'[^\d+]', '', value)
        
        # Validar longitud mínima
        if len(cleaned) < 7:
            raise serializers.ValidationError('Número de teléfono demasiado corto')
        
        # Intentar validar con phonenumbers
        try:
            # Obtener país del contacto o usar default
            country = self.initial_data.get('country', 'CO')
            parsed = phonenumbers.parse(cleaned, country)
            
            if not phonenumbers.is_valid_number(parsed):
                raise serializers.ValidationError('Número de teléfono inválido')
            
            # Retornar en formato E164
            return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
        except phonenumbers.NumberParseException:
            # Si falla, validar formato básico
            if not re.match(r'^\+?[1-9]\d{6,14}$', cleaned):
                raise serializers.ValidationError(
                    'Formato de número inválido. Use formato internacional (+57...) o local'
                )
            return cleaned
    
    def validate_email(self, value):
        """Validar formato de email"""
        if value:
            import re
            email_regex = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
            if not re.match(email_regex, value):
                raise serializers.ValidationError('Formato de email inválido')
        return value
    
    def validate(self, attrs):
        """Validaciones adicionales"""
        # Validar que al menos un teléfono esté presente (en PATCH, considerar los valores actuales)
        def _val(field):
            if field in attrs:
                return attrs.get(field)
            return getattr(self.instance, field, None) if self.instance else None
        if not any([_val('phone'), _val('phone2'), _val('phone3')]):
            raise serializers.ValidationError({
                'phone': 'Debe proporcionar al menos un número de teléfono'
            })
        
        # Validar prioridad
        priority = attrs.get('priority', 0)
        if priority < 0 or priority > 10:
            raise serializers.ValidationError({
                'priority': 'La prioridad debe estar entre 0 y 10'
            })

        # Registrar cuándo cambia el consentimiento de WhatsApp
        if 'whatsapp_opt_in' in attrs and (
                not self.instance or attrs['whatsapp_opt_in'] != self.instance.whatsapp_opt_in):
            from django.utils import timezone as dj_tz
            attrs['whatsapp_opt_in_at'] = dj_tz.now()
            attrs.setdefault('whatsapp_opt_in_source', 'agente')

        return attrs


class ContactListSerializer(serializers.ModelSerializer):
    class Meta:
        model = ContactList
        fields = '__all__'
        read_only_fields = ['created_at', 'updated_at', 'total_contacts']


class QueueSkillSerializer(serializers.Serializer):
    group = serializers.IntegerField()
    penalty = serializers.IntegerField(min_value=0, max_value=9, default=0)


class QueueSerializer(serializers.ModelSerializer):
    # Enrutamiento por habilidades: [{"group": <id AgentGroup>, "penalty": 0-9}]
    skills = QueueSkillSerializer(many=True, required=False)
    # Opcional: si llega vacío se asigna el siguiente libre del rango de colas
    extension = serializers.CharField(max_length=20, required=False, allow_blank=True)
    # Agentes miembros de la cola (QueueMember); se devuelve en to_representation
    agent_ids = serializers.PrimaryKeyRelatedField(
        queryset=Agent.objects.all(), many=True, required=False, write_only=True
    )

    class Meta:
        model = Queue
        fields = '__all__'
        read_only_fields = ['created_at', 'updated_at']

    def validate(self, attrs):
        from apps.telephony.numbering import conflict, next_free
        from apps.telephony.asterisk_config import is_valid_audio_name
        for field in ('csat_prompt', 'csat_thanks'):
            value = (attrs.get(field) or '').strip()
            if value and not is_valid_audio_name(value):
                raise serializers.ValidationError({field: 'Debe ser un audio cargado (p. ej. custom/encuesta), no un texto.'})
        enabled = attrs.get('csat_enabled', getattr(self.instance, 'csat_enabled', False))
        prompt = attrs.get('csat_prompt', getattr(self.instance, 'csat_prompt', ''))
        if enabled and not (prompt or '').strip():
            raise serializers.ValidationError({'csat_prompt': 'Seleccione el audio de la encuesta ("califique de 1 a 5").'})
        ext = str(attrs.get('extension') or '').strip()
        if not ext:
            if self.instance and 'extension' not in attrs:
                return attrs
            try:
                ext = next_free('queue')
            except ValueError as exc:
                raise serializers.ValidationError({'extension': str(exc)})
        elif not ext.isdigit():
            raise serializers.ValidationError({'extension': 'La extensión solo puede contener dígitos'})
        else:
            msg = conflict(ext, 'queue', getattr(self.instance, 'pk', None))
            if msg:
                raise serializers.ValidationError({'extension': msg})
        attrs['extension'] = ext
        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data['agent_ids'] = [m.agent_id for m in instance.members.all()]
        data['skills'] = [{'group': s.group_id, 'group_name': s.group.name, 'penalty': s.penalty}
                          for s in instance.skills.select_related('group').all()]
        return data

    def validate_skills(self, value):
        from apps.agents.models import AgentGroup
        ids = [s['group'] for s in value]
        if len(ids) != len(set(ids)):
            raise serializers.ValidationError('Hay grupos repetidos')
        missing = set(ids) - set(AgentGroup.objects.filter(pk__in=ids).values_list('pk', flat=True))
        if missing:
            raise serializers.ValidationError(f'Grupos inexistentes: {sorted(missing)}')
        return value

    def create(self, validated_data):
        agents = validated_data.pop('agent_ids', None)
        skills = validated_data.pop('skills', None)
        queue = super().create(validated_data)
        self._set_members(queue, agents)
        self._set_skills(queue, skills)
        return queue

    def update(self, instance, validated_data):
        agents = validated_data.pop('agent_ids', None)
        skills = validated_data.pop('skills', None)
        queue = super().update(instance, validated_data)
        self._set_members(queue, agents)
        self._set_skills(queue, skills)
        return queue

    def _set_members(self, queue, agents):
        """Deja como miembros de la cola exactamente los agentes indicados.
        Si no llega el campo (PATCH parcial) no toca los miembros."""
        if agents is None:
            return
        from django.db import transaction
        from apps.telephony.signals import sync_asterisk_now
        keep = {a.pk for a in agents}
        # Los que siguen conservan penalización y estadísticas
        queue.members.exclude(agent_id__in=keep).delete()
        _add_queue_members(queue, agents)
        transaction.on_commit(sync_asterisk_now)

    def _set_skills(self, queue, skills):
        if skills is None:
            return
        from django.db import transaction
        from apps.queues.models import QueueSkill
        from apps.telephony.signals import sync_asterisk_now
        queue.skills.all().delete()
        QueueSkill.objects.bulk_create([QueueSkill(queue=queue, group_id=s['group'], penalty=s.get('penalty', 0))
                                        for s in skills])
        transaction.on_commit(sync_asterisk_now)


class CallSerializer(serializers.ModelSerializer):
    duration = serializers.ReadOnlyField()
    agent_name = serializers.CharField(source='agent.user.get_full_name', read_only=True)
    campaign_name = serializers.CharField(source='campaign.name', read_only=True)
    duration_formatted = serializers.SerializerMethodField(read_only=True)
    
    class Meta:
        model = Call
        fields = '__all__'
        read_only_fields = ['start_time', 'answer_time', 'end_time', 'wait_time', 'talk_time', 'hold_time', 'unique_id', 'is_recorded']
    
    def get_duration_formatted(self, obj):
        """Duración formateada HH:MM:SS"""
        duration = obj.duration
        if duration:
            hours = duration // 3600
            minutes = (duration % 3600) // 60
            seconds = duration % 60
            return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
        return "00:00:00"
    
    def validate_caller_id(self, value):
        """Validar formato de caller_id"""
        if not value:
            raise serializers.ValidationError('El caller_id es requerido')
        # Remover caracteres no numéricos excepto +
        cleaned = value.strip().replace(' ', '').replace('-', '')
        if not cleaned or (not cleaned[0] == '+' and not cleaned.isdigit()):
            raise serializers.ValidationError('Formato de número inválido')
        return cleaned
    
    def validate_called_number(self, value):
        """Validar formato de called_number"""
        if not value:
            raise serializers.ValidationError('El número destino es requerido')
        cleaned = value.strip().replace(' ', '').replace('-', '')
        if not cleaned or (not cleaned[0] == '+' and not cleaned.isdigit()):
            raise serializers.ValidationError('Formato de número inválido')
        return cleaned
    
    def validate(self, attrs):
        """Validaciones a nivel de objeto"""
        # Si hay agent, debe existir y estar activo
        agent = attrs.get('agent')
        if agent and not agent.is_active:
            raise serializers.ValidationError({'agent': 'El agente no está activo'})
        
        # Si hay campaign, debe estar activa
        campaign = attrs.get('campaign')
        if campaign and campaign.status not in ['active', 'paused']:
            raise serializers.ValidationError({'campaign': 'La campaña no está activa'})
        
        # Validar tiempos
        if attrs.get('end_time') and attrs.get('start_time'):
            if attrs['end_time'] < attrs['start_time']:
                raise serializers.ValidationError(
                    {'end_time': 'La hora de fin no puede ser anterior a la hora de inicio'}
                )
        
        return attrs


class RecordingSerializer(serializers.ModelSerializer):
    file_size_mb = serializers.ReadOnlyField()
    call_details = CallSerializer(source='call', read_only=True)
    
    class Meta:
        model = Recording
        fields = '__all__'
        read_only_fields = ['created_at', 'updated_at', 'file_size', 'duration', 'access_count']


class ReportSerializer(serializers.ModelSerializer):
    created_by_name = serializers.CharField(source='created_by.get_full_name', read_only=True)
    
    class Meta:
        model = Report
        fields = '__all__'
        read_only_fields = ['created_at', 'completed_at', 'file_size', 'file_path',
                            'error_message', 'status', 'created_by']


class SIPTrunkSerializer(serializers.ModelSerializer):
    concurrent_calls = serializers.SerializerMethodField()
    status = serializers.SerializerMethodField()
    
    class Meta:
        model = SIPTrunk
        fields = '__all__'
        read_only_fields = ['created_at', 'updated_at']
    
    def get_concurrent_calls(self, obj):
        """Obtener llamadas concurrentes actuales"""
        # Aquí conectaríamos con Asterisk para obtener datos reales
        return Call.objects.filter(
            status__in=['ringing', 'answered', 'initiated'],
            # Filtrar por troncal cuando tengamos esa relación
        ).count()
    
    def get_status(self, obj):
        """Determinar el estado del troncal"""
        if obj.is_active:
            # Aquí podríamos verificar con Asterisk AMI/ARI
            return 'Activo'
        return 'Inactivo'
