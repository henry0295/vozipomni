"""
Generador de archivos de configuración de Asterisk
Compatible con la arquitectura OmniLeads:
- Extensiones PJSIP en pjsip_extensions.conf (incluido desde pjsip.conf)
- Troncales en pjsip_wizard.conf (manejado por PJSIPConfigGenerator)
- Dialplan con contextos from-pstn, from-pbx, from-internal
- Redis como backend para datos en tiempo real
"""
import os
import logging
from pathlib import Path
from django.conf import settings
from .models import Extension, InboundRoute, OutboundRoute, Voicemail, MusicOnHold, TimeCondition, IVR, CustomDestination

logger = logging.getLogger(__name__)



import re as _re

# Nombre de reproducción Asterisk: custom/bienvenida, es/vm-goodbye, a&b (concatenados)
# DID especial de la ruta entrante "destino por defecto" (cualquier número sin ruta)
DEFAULT_DID = '*'

_AUDIO_NAME_RE = _re.compile(r'^[A-Za-z0-9_\-/]+(&[A-Za-z0-9_\-/]+)*$')


def is_valid_audio_name(value):
    """True si value es un nombre de audio válido para Playback/Background (no un texto libre)."""
    return bool(value) and bool(_AUDIO_NAME_RE.match(value)) and '..' not in value


def safe_audio(value, where=''):
    """Devuelve el nombre de audio limpio, o '' si es texto libre (p. ej. 'Se agotó el tiempo'),
    para no generar un Playback de un archivo inexistente que deja al cliente en silencio."""
    value = (value or '').strip()
    if not value:
        return ''
    if is_valid_audio_name(value):
        return value
    logger.warning('Audio inválido ignorado en %s: %r (debe ser un nombre de archivo, no un texto)', where, value)
    return ''


class AsteriskConfigGenerator:
    """
    Genera archivos de configuración de Asterisk a partir de los modelos Django.
    
    IMPORTANTE: NO genera pjsip.conf principal (contiene transports, templates WebRTC).
    Las extensiones van en pjsip_extensions.conf que se incluye desde pjsip.conf.
    Las troncales van en pjsip_wizard.conf (manejado por PJSIPConfigGenerator).
    """
    
    def __init__(self, config_dir=None):
        from django.conf import settings
        # Directorio dinámico en volumen compartido con Asterisk
        # Para archivos parciales incluidos via #include desde pjsip.conf/extensions.conf
        self.config_dir = Path(config_dir or getattr(settings, 'ASTERISK_CONFIG_DIR', '/var/lib/asterisk/dynamic'))
        # Directorio estático de Asterisk para archivos de configuración completos
        # (voicemail.conf, musiconhold.conf) que Asterisk carga directamente
        self.static_config_dir = Path('/etc/asterisk')
    
    def generate_pjsip_extensions_conf(self):
        """
        Genera pjsip_extensions.conf con extensiones PJSIP de agentes.
        Este archivo se incluye desde pjsip.conf via #include.
        NO incluye transports ni templates (esos están en pjsip.conf estático).
        
        Soporta dos tipos:
        - PJSIP: Softphones SIP tradicionales (MicroSIP, Zoiper, etc.)
        - WEBRTC: Clientes WebRTC desde navegador
        """
        # Incluir tanto PJSIP como WEBRTC (ambos usan el driver chan_pjsip)
        extensions = Extension.objects.filter(
            extension_type__in=['PJSIP', 'WEBRTC', 'SIP'],
            is_active=True
        )
        
        config = [
            "; ==========================================================================",
            "; VOZIPOMNI - PJSIP Extensions Configuration",
            "; Generado automáticamente desde Django",
            "; NO EDITAR MANUALMENTE - Los cambios se perderán",
            "; ==========================================================================",
            "",
        ]
        
        # Extensiones de agentes WebRTC: detectar por Agent model además de extension_type
        # Esto corrige extensiones creadas con tipo PJSIP que en realidad son WebRTC
        try:
            from apps.agents.models import Agent
            webrtc_agent_exts = set(
                Agent.objects.filter(webrtc_enabled=True).values_list('sip_extension', flat=True)
            )
        except Exception:
            webrtc_agent_exts = set()

        for ext in extensions:
            is_webrtc = ext.extension_type == 'WEBRTC' or str(ext.extension) in webrtc_agent_exts

            # Si la extensión ya está gestionada por pjsip_agents.conf (agente WebRTC
            # con Agent.webrtc_enabled=True), no la generamos aquí para evitar
            # "duplicate object" que hace fallar la carga completa de pjsip.conf.
            if str(ext.extension) in webrtc_agent_exts:
                continue

            transport = 'transport-wss' if is_webrtc else (getattr(ext, 'transport', None) or 'transport-udp')
            callerid = ext.callerid if ext.callerid else f'"{ext.name}" <{ext.extension}>'
            # Si callerid no tiene formato correcto, formatearlo
            if callerid and '<' not in callerid:
                callerid = f'"{ext.name}" <{callerid}>'
            
            # Códecs según tipo
            # WebRTC: solo G.711 — browsers soportan PCMU/PCMA obligatoriamente (RFC 7874).
            # Evita la ruta de traducción opus→ulaw que requiere codec_opus.so en Asterisk.
            # RTPEngine se encarga de la conversión SRTP/DTLS→RTP sin cambiar el codec.
            if is_webrtc:
                codecs = 'ulaw,alaw'
            else:
                codecs = getattr(ext, 'codecs', None) or 'ulaw,alaw,g722'
            
            max_contacts = getattr(ext, 'max_contacts', 1) or 1
            
            # ---- Endpoint ----
            config.extend([
                f"; Extension: {ext.extension} - {ext.name} ({ext.extension_type})",
                f"[{ext.extension}]",
                "type=endpoint",
                f"transport={transport}",
                f"context={ext.context}",
                "disallow=all",
                f"allow={codecs}",
                f"auth={ext.extension}",
                f"aors={ext.extension}",
                f"callerid={callerid}",
                "direct_media=no",
                "rtp_symmetric=yes",
                "force_rport=yes",
                "rewrite_contact=yes",
                "trust_id_inbound=yes",
                "device_state_busy_at=1",
                # Identificar por username de autenticación (crítico para match de INVITEs)
                "identify_by=username,auth_username",
            ])
            
            # Configuración específica WebRTC
            if is_webrtc:
                config.extend([
                    "webrtc=yes",
                    "dtls_auto_generate_cert=yes",
                    "dtls_verify=fingerprint",
                    "dtls_setup=actpass",
                    "ice_support=yes",
                    "media_encryption=dtls",
                ])
            
            config.append("")
            
            # ---- Auth ----
            config.extend([
                f"[{ext.extension}]",
                "type=auth",
                "auth_type=userpass",
                f"username={ext.extension}",
                f"password={ext.secret}",
                "",
            ])
            
            # ---- AOR ----
            config.extend([
                f"[{ext.extension}]",
                "type=aor",
                f"max_contacts={max_contacts}",
                "remove_existing=yes",
                "qualify_frequency=30",
                "",
            ])
            
            # ---- Identify ----
            # Permite identificar endpoint por auth_username
            config.extend([
                f"[{ext.extension}]",
                "type=identify",
                f"endpoint={ext.extension}",
                f"match_header=Authorization: Digest username=\"{ext.extension}\"",
                "",
            ])
        
        return '\n'.join(config)
    
    @staticmethod
    def _ensure_pattern_prefix(pattern):
        """
        Asegurar que los patrones de Asterisk tengan el prefijo '_'.
        En Asterisk 21, los patrones (X, Z, N, ., !) DEBEN empezar con '_'
        para ser tratados como patrones y no como extensiones literales.
        Ref: https://docs.asterisk.org/Asterisk_21_Documentation/
        """
        if not pattern:
            return pattern
        # Si ya tiene _, dejarlo
        if pattern.startswith('_'):
            return pattern
        # Si contiene caracteres de patrón Asterisk, agregar _
        pattern_chars = set('XZNxzn.![]')
        if any(c in pattern_chars for c in pattern):
            return f'_{pattern}'
        return pattern
    
    def generate_extensions_conf(self):
        """
        Genera extensions_dynamic.conf con el dialplan dinámico.
        
        IMPORTANTE: Usa [from-internal] como nombre de contexto para que
        Asterisk lo fusione (merge) con el [from-internal] del extensions.conf
        estático. Así las extensiones dinámicas y rutas salientes quedan
        accesibles desde el mismo contexto que usan los endpoints PJSIP.
        
        Ref: https://docs.asterisk.org/Asterisk_21_Documentation/
        "Contexts can be defined more than once; entries are merged."
        """
        config = [
            "; ==========================================================================",
            "; VOZIPOMNI - Dynamic Extensions Configuration",
            "; Generado automáticamente desde Django",
            "; NO EDITAR MANUALMENTE - Los cambios se perderán",
            "; ==========================================================================",
            "",
            "; ====== EXTENSIONES INTERNAS + RUTAS SALIENTES (merge con from-internal) ======",
            "[from-internal]",
        ]
        
        # Agregar extensiones internas
        extensions = Extension.objects.filter(is_active=True).order_by('extension')
        for ext in extensions:
            config.extend([
                f"exten => {ext.extension},1,NoOp(Llamada a {ext.name})",
                f" same => n,Set(CALLERID(name)=${{CALLERID(name)}})",
                # ${UNIQUEID} en el nombre: así recordings.link_recording_to_call asocia el archivo al Call
                f" same => n,MixMonitor(${{STRFTIME(${{EPOCH}},,%Y%m%d-%H%M%S)}}_${{UNIQUEID}}_{ext.extension}.wav,ab)",
                f" same => n,Dial(PJSIP/{ext.extension},30,trg)",
            ])
            if ext.voicemail_enabled:
                config.append(f" same => n,VoiceMail({ext.extension}@default,u)")
            config.extend([
                " same => n,Hangup()",
                "",
            ])
        
        # Extensiones de colas (marcar extensión de la cola → Queue())
        try:
            from apps.queues.models import Queue
            queues = Queue.objects.filter(is_active=True)
            if queues.exists():
                config.extend([
                    "",
                    "; ====== EXTENSIONES DE COLAS ======",
                ])
                for queue in queues:
                    max_wait = queue.max_wait_time or 300
                    config.extend([
                        f"exten => {queue.extension},1,NoOp(Cola: {queue.name})",
                        f" same => n,Answer()",
                        f" same => n,MixMonitor(${{STRFTIME(${{EPOCH}},,%Y%m%d-%H%M%S)}}_${{UNIQUEID}}_{queue.extension}_${{CALLERID(num)}}.wav,ab)",
                        f" same => n,{self._queue_app(queue.name, max_wait)}",
                        *self._csat_steps(queue.name),
                        " same => n,Hangup()",
                        "",
                    ])
        except Exception as e:
            logger.warning(f"No se pudieron generar extensiones de colas: {e}")
        
        # Rutas entrantes (DIDs) - merge con [from-pstn] estático
        inbound_routes = InboundRoute.objects.filter(is_active=True).order_by('priority')
        if inbound_routes.exists():
            config.extend([
                "",
                "; ====== RUTAS ENTRANTES (DIDs) DINÁMICAS ======",
                "[from-pstn]",
            ])
            
            for route in inbound_routes:
                if route.did == DEFAULT_DID:
                    continue  # destino por defecto: va en [from-pstn-default] (abajo)
                config.extend([
                    f"exten => {route.did},1,NoOp(DID: {route.description})",
                    f" same => n,Set(CALLERID(name)=${{CALLERID(num)}})",
                    " same => n,Set(__DID_NUMBER=${EXTEN})",
                    " same => n,MixMonitor(${STRFTIME(${EPOCH},,%Y%m%d-%H%M%S)}_${UNIQUEID}_${EXTEN}_${CALLERID(num)}.wav,ab)",
                ])
                
                self._append_inbound_destination(config, route)
                
                config.extend([
                    " same => n,Hangup()",
                    "",
                ])
        
        # Destino por defecto para llamadas a números sin ruta (DID "*").
        # El [from-pstn] estático salta aquí (DIALPLAN_EXISTS) antes del IVR 9000.
        default_route = inbound_routes.filter(did=DEFAULT_DID).first()
        if default_route:
            config.extend([
                "",
                "; ====== DESTINO POR DEFECTO (números sin ruta) ======",
                "[from-pstn-default]",
                f"exten => s,1,NoOp(Destino por defecto: {default_route.description})",
                " same => n,Set(CALLERID(name)=${CALLERID(num)})",
                " same => n,MixMonitor(${STRFTIME(${EPOCH},,%Y%m%d-%H%M%S)}_${UNIQUEID}_${CALLERID(num)}_default.wav,ab)",
            ])
            self._append_inbound_destination(config, default_route)
            config.extend([" same => n,Hangup()", ""])

        # Rutas salientes - RE-ABRIR contexto [from-internal]
        # Es necesario porque si hay rutas entrantes, el contexto activo es [from-pstn]
        outbound_routes = OutboundRoute.objects.filter(is_active=True).select_related('trunk').order_by('priority', 'name')
        from .security import _policy as _load_security_policy, outbound_policy_dialplan, route_policy_gosub
        security_policy = _load_security_policy()
        if outbound_routes.exists():
            config.extend([
                "",
                "; ====== RUTAS SALIENTES DINÁMICAS ======",
                "; Re-abrir [from-internal] para que los endpoints las alcancen",
                "[from-internal]",
            ])
            
            for route in outbound_routes:
                # Asegurar prefijo _ en patrones (requerido por Asterisk)
                pattern = self._ensure_pattern_prefix(route.pattern)
                ring_time = route.ring_time or 60
                dial_options = route.dial_options or 'trg'
                
                config.extend([
                    f"exten => {pattern},1,NoOp(Saliente: {route.name} via {route.trunk.name} [prioridad={route.priority}])",
                    f" same => n,Set(__TRUNK_NAME={route.trunk.name})",
                ])
                
                # Caller ID prefix
                if route.callerid_prefix:
                    config.append(f" same => n,Set(CALLERID(num)={route.callerid_prefix}${{CALLERID(num)}})")
                
                # Prepend digits
                if route.prepend:
                    config.append(f" same => n,Set(dial_number={route.prepend}${{EXTEN}})")
                elif route.prefix:
                    # Strip prefix digits from the beginning
                    prefix_len = len(route.prefix)
                    config.append(f" same => n,Set(dial_number=${{EXTEN:{prefix_len}}})")
                else:
                    config.append(" same => n,Set(dial_number=${EXTEN})")

                # Antifraude: prefijos, internacionales, canales por troncal, límites (ver security.py)
                config.append(route_policy_gosub(route, security_policy))
                
                config.extend([
                    f" same => n,MixMonitor(${{STRFTIME(${{EPOCH}},,%Y%m%d-%H%M%S)}}_${{UNIQUEID}}_${{CALLERID(num)}}_${{dial_number}}.wav,ab)",
                    f" same => n,Dial(PJSIP/${{dial_number}}@{route.trunk.name},{ring_time},{dial_options})",
                    " same => n,Hangup()",
                    "",
                ])
        
        # IVRs dinámicos
        ivrs = IVR.objects.filter(is_active=True)
        for ivr_obj in ivrs:
            def append_ivr_route(dest_type, dest_value, first_step):
                if dest_type == 'queue':
                    config.append(f"{first_step},{AsteriskConfigGenerator._queue_app(dest_value, 300)}")
                    config.extend(AsteriskConfigGenerator._csat_steps(dest_value))
                elif dest_type == 'extension':
                    config.append(f"{first_step},Dial(PJSIP/{dest_value},30,trg)")
                elif dest_type == 'ivr':
                    config.append(f"{first_step},Goto(ivr-{dest_value},s,1)")
                elif dest_type == 'voicemail':
                    config.append(f"{first_step},VoiceMail({dest_value}@default)")
                elif dest_type == 'announcement':
                    config.append(f"{first_step},Playback({dest_value})")
                elif dest_type == 'custom_destination':
                    custom_dest = CustomDestination.objects.filter(name=dest_value, is_active=True).first()
                    if custom_dest:
                        config.append(
                            f"{first_step},Goto({custom_dest.context},{custom_dest.extension},{custom_dest.priority})"
                        )
                    else:
                        config.append(f"{first_step},NoOp(Custom Destination no encontrado: {dest_value})")
                        config.append(" same => n,Playback(invalid)")
                else:
                    config.append(f"{first_step},NoOp(Tipo destino no soportado: {dest_type})")

            config.extend([
                "",
                f"; ====== IVR: {ivr_obj.name} ======",
                f"[ivr-{ivr_obj.extension}]",
                f"exten => s,1,NoOp(IVR: {ivr_obj.name})",
                " same => n,Answer()",
            ])
            
            welcome = safe_audio(ivr_obj.welcome_message, f'IVR {ivr_obj.name} bienvenida')
            spoken = safe_audio(ivr_obj.spoken, f'IVR {ivr_obj.name} spoken')
            menu = safe_audio(getattr(ivr_obj, 'menu_message', ''), f'IVR {ivr_obj.name} menú')
            # Sin audio de menú propio, el audio "spoken" hace de menú (se repite en reintentos)
            if not menu and spoken:
                menu, spoken = spoken, ''

            if welcome:
                config.append(f" same => n,Playback({welcome})")
            if spoken:
                config.append(f" same => n,Playback({spoken})")

            config.extend([
                f" same => n,Set(TIMEOUT(response)={ivr_obj.timeout})",
                " same => n,Set(INVALID_ATTEMPTS=0)",
                " same => n,Set(TIMEOUT_ATTEMPTS=0)",
                f" same => n(start),Background({menu})" if menu else " same => n(start),NoOp(IVR sin audio de menú)",
                f" same => n,WaitExten({ivr_obj.timeout})",
            ])
            
            # Opciones del menú
            if isinstance(ivr_obj.menu_options, dict):
                for digit, option in ivr_obj.menu_options.items():
                    # Compatibilidad:
                    # - Formato nuevo: {"1": {"type": "queue", "destination": "ventas"}}
                    # - Formato legacy: {"1": "100"}
                    if isinstance(option, dict):
                        dest_type = option.get('type', 'extension')
                        dest_value = option.get('destination', '')
                    else:
                        dest_type = 'extension'
                        dest_value = str(option)

                    append_ivr_route(dest_type, dest_value, f"exten => {digit},1")
                    config.append(f" same => n,Hangup()")
            
            # Invalid option
            invalid_audio = safe_audio(ivr_obj.invalid_message, f'IVR {ivr_obj.name} inválido') or 'option-is-invalid'
            config.append(f"exten => i,1,Playback({invalid_audio})")
            invalid_retries = getattr(ivr_obj, 'invalid_retries', ivr_obj.max_attempts)
            config.extend([
                " same => n,Set(INVALID_ATTEMPTS=$[${INVALID_ATTEMPTS}+1])",
                f" same => n,GotoIf($[${{INVALID_ATTEMPTS}}<{invalid_retries}]?s,start)",
            ])
            invalid_destination_type = getattr(ivr_obj, 'invalid_destination_type', '')
            invalid_destination = getattr(ivr_obj, 'invalid_destination', '')
            if invalid_destination_type and invalid_destination:
                append_ivr_route(invalid_destination_type, invalid_destination, " same => n")
            config.extend([
                " same => n,Hangup()",
            ])
            
            # Timeout
            timeout_audio = safe_audio(ivr_obj.timeout_message, f'IVR {ivr_obj.name} timeout')
            if timeout_audio:
                config.append(f"exten => t,1,Playback({timeout_audio})")
            else:
                config.append("exten => t,1,NoOp(Timeout sin audio)")
            timeout_retries = getattr(ivr_obj, 'timeout_retries', ivr_obj.max_attempts)
            config.extend([
                " same => n,Set(TIMEOUT_ATTEMPTS=$[${TIMEOUT_ATTEMPTS}+1])",
                f" same => n,GotoIf($[${{TIMEOUT_ATTEMPTS}}<{timeout_retries}]?s,start)",
            ])
            timeout_destination_type = getattr(ivr_obj, 'timeout_destination_type', '')
            timeout_destination = getattr(ivr_obj, 'timeout_destination', '')
            if timeout_destination_type and timeout_destination:
                append_ivr_route(timeout_destination_type, timeout_destination, " same => n")
            config.append(" same => n,Hangup()")

        config.extend(self._csat_context())

        # Contexto antifraude al final (las rutas salientes lo llaman con GoSub)
        config.extend(outbound_policy_dialplan(security_policy))
        
        return '\n'.join(config)
    
    @staticmethod
    def _csat_queue(name):
        from apps.queues.models import Queue
        q = Queue.objects.filter(name=name, is_active=True, csat_enabled=True).only(
            'name', 'csat_prompt', 'csat_thanks').first()
        return q if q and safe_audio(q.csat_prompt, f'CSAT {name}') else None

    @staticmethod
    def _queue_app(name, max_wait):
        """Queue(); con CSAT se añade la opción c (seguir en el dialplan si cuelga el agente)."""
        opts = 'tTc' if AsteriskConfigGenerator._csat_queue(name) else 'tT'
        return f"Queue({name},{opts},,,{max_wait})"

    @staticmethod
    def _csat_steps(name):
        q = AsteriskConfigGenerator._csat_queue(name)
        if not q:
            return []
        thanks = safe_audio(q.csat_thanks, f'CSAT {name} gracias') or 'auth-thankyou'
        # Solo si la llamada llegó a un agente (MEMBERINTERFACE) y el cliente sigue en línea
        args = f"{name},{safe_audio(q.csat_prompt)},{thanks}"
        return [f" same => n,GoSubIf($[\"${{MEMBERINTERFACE}}\" != \"\"]?vozipcx-csat,s,1({args}))"]

    @staticmethod
    def _csat_context():
        return [
            "",
            "; ====== ENCUESTA CSAT (al colgar el agente; ARG1=cola ARG2=audio ARG3=gracias) ======",
            "[vozipcx-csat]",
            "exten => s,1,NoOp(Encuesta CSAT cola ${ARG1})",
            " same => n,Set(CSAT_TRIES=0)",
            " same => n(ask),Read(CSAT,${ARG2},1,,1,6)",
            " same => n,GotoIf(${REGEX(\"^[1-5]$\" ${CSAT})}?ok)",
            " same => n,Set(CSAT_TRIES=$[${CSAT_TRIES}+1])",
            " same => n,GotoIf($[${CSAT_TRIES} < 2]?ask)",
            " same => n,Return()",
            " same => n(ok),UserEvent(VozipCSAT,Queue: ${ARG1},Score: ${CSAT},Uniqueid: ${UNIQUEID},"
            "Agent: ${MEMBERINTERFACE},Caller: ${CALLERID(num)})",
            " same => n,Playback(${ARG3})",
            " same => n,Return()",
        ]

    @staticmethod
    def _append_inbound_destination(config, route):
        """Pasos del dialplan hacia el destino de una ruta entrante."""
        if route.destination_type == 'extension':
            config.append(f" same => n,Dial(PJSIP/{route.destination},30,trg)")
            config.append(f" same => n,VoiceMail({route.destination}@default,u)")
        elif route.destination_type == 'ivr':
            config.append(f" same => n,Goto(ivr-{route.destination},s,1)")
        elif route.destination_type == 'queue':
            config.append(f" same => n,{AsteriskConfigGenerator._queue_app(route.destination, 300)}")
            config.extend(AsteriskConfigGenerator._csat_steps(route.destination))
        elif route.destination_type == 'voicemail':
            config.append(f" same => n,VoiceMail({route.destination}@default)")
        elif route.destination_type == 'announcement':
            config.append(f" same => n,Playback({route.destination})")
        elif route.destination_type == 'custom_destination':
            custom_dest = CustomDestination.objects.filter(name=route.destination, is_active=True).first()
            if custom_dest:
                config.append(
                    f" same => n,Goto({custom_dest.context},{custom_dest.extension},{custom_dest.priority})"
                )
            else:
                config.append(f" same => n,NoOp(Custom Destination no encontrado: {route.destination})")

    def generate_voicemail_conf(self):
        """
        Genera voicemail.conf con buzones de voz
        """
        voicemails = Voicemail.objects.filter(is_active=True)
        
        config = [
            "; voicemail.conf - Generado automáticamente por VozipCX",
            "; NO EDITAR MANUALMENTE",
            "",
            "[general]",
            "format=wav49|gsm|wav",
            "serveremail=voicemail@vozipomni.com",
            "attach=yes",
            "maxmsg=100",
            "maxsecs=300",
            "minsecs=3",
            "maxsilence=10",
            "silencethreshold=128",
            "maxlogins=3",
            "emailsubject=Nuevo mensaje de voz de ${VM_CALLERID}",
            "emailbody=Hola ${VM_NAME},\\n\\nHas recibido un nuevo mensaje de voz de ${VM_CALLERID} con duración ${VM_DUR}.\\n\\nSaludos,\\nVozipCX",
            "",
            "[default]",
        ]
        
        for vm in voicemails:
            email_part = f",{vm.email}" if vm.email else ""
            attach = "attach=yes" if vm.email_attach else "attach=no"
            delete = "delete=yes" if vm.email_delete else "delete=no"
            config.append(f"{vm.mailbox} => {vm.password},{vm.name}{email_part},,{attach}|{delete}|maxmsg={vm.max_messages}")
        
        return '\n'.join(config)
    
    def generate_musiconhold_conf(self):
        """
        Genera musiconhold.conf
        """
        moh_classes = MusicOnHold.objects.filter(is_active=True)
        
        config = [
            "; musiconhold.conf - Generado automáticamente por VozipCX",
            "; NO EDITAR MANUALMENTE",
            "",
            "[default]",
            "mode=files",
            "directory=/var/lib/asterisk/moh",
            "",
        ]
        
        for moh in moh_classes:
            config.extend([
                f"[{moh.name}]",
                f"mode={moh.mode}",
            ])
            if moh.directory:
                config.append(f"directory={moh.directory}")
            if moh.application:
                config.append(f"application={moh.application}")
            config.append("")
        
        return '\n'.join(config)
    
    def generate_queues_dynamic_conf(self):
        """
        Genera queues_dynamic.conf con colas dinámicas desde la base de datos
        """
        from apps.queues.models import Queue
        
        config = [
            "; queues_dynamic.conf - Generado automáticamente por VozipCX",
            "; NO EDITAR MANUALMENTE",
            "",
        ]
        
        try:
            queues = list(Queue.objects.filter(is_active=True))
        except Exception:
            logger.exception("No se pudieron cargar las colas dinámicas")
            queues = []

        for queue in queues:
            # Un error en una cola no debe dejar fuera a las demás (DR4-2)
            try:
                block = self._queue_block(queue)
            except Exception:
                logger.exception(f"Cola '{queue.name}' omitida en queues_dynamic.conf")
                continue
            config.extend(block)

        return '\n'.join(config)

    def _queue_block(self, queue):
        strategy = queue.strategy or 'ringall'
        timeout = queue.timeout or 30
        retry = queue.retry or 5
        wrapup = queue.wrap_up_time or 0
        maxlen = queue.max_callers or 0
        servicelevel = queue.service_level or 60
        announce_freq = queue.announce_frequency or 30
        announce_hold = 'yes' if queue.announce_holdtime else 'no'
        periodic_freq = queue.periodic_announce_frequency or 60
        moh = queue.music_on_hold or 'default'

        block = [
            f"[{queue.name}]",
            f"strategy = {strategy}",
            f"timeout = {timeout}",
            f"retry = {retry}",
            f"maxlen = {maxlen}",
            f"wrapuptime = {wrapup}",
            f"announce-frequency = {announce_freq}",
            f"announce-holdtime = {announce_hold}",
            f"periodic-announce-frequency = {periodic_freq}",
            "ringinuse = no",
            f"servicelevel = {servicelevel}",
            f"musicclass = {moh}",
            "weight = 0",
            "monitor-type = MixMonitor",
        ]

        # Miembros estáticos: Agent no tiene is_active; se filtra por el usuario
        members = queue.members.select_related('agent', 'agent__user').filter(agent__user__is_active=True)
        penalties = {}
        for member in members:
            ext = getattr(member.agent, 'sip_extension', None)
            if ext:
                penalties[ext] = member.penalty or 0
        # Enrutamiento por habilidades: agentes de los grupos asignados a la cola
        try:
            for skill in queue.skills.select_related('group').filter(group__is_active=True):
                for agent in skill.group.agents.filter(user__is_active=True).only('sip_extension'):
                    ext = agent.sip_extension
                    if ext:
                        penalties[ext] = min(penalties.get(ext, skill.penalty), skill.penalty)
        except Exception as e:  # tabla aún sin migrar
            logger.debug(f"Sin habilidades de cola: {e}")
        for ext, penalty in sorted(penalties.items(), key=lambda kv: (kv[1], kv[0])):
            block.append(f"member => PJSIP/{ext},{penalty}")

        block.append("")
        return block        
        return '\n'.join(config)
    
    def write_all_configs(self):
        """
        Escribe todos los archivos de configuración dinámicos.
        
        IMPORTANTE: NO sobrescribe pjsip.conf (contiene transports y templates WebRTC).
        Las extensiones PJSIP van en pjsip_extensions.conf (incluido desde pjsip.conf).
        Las troncales van en pjsip_wizard.conf (manejado por PJSIPConfigGenerator).
        
        Archivos parciales (#include) → /var/lib/asterisk/dynamic/ (volumen compartido)
        Archivos completos (Asterisk los busca en /etc/asterisk/) → /etc/asterisk/
        """
        # TODOS los archivos van al directorio dinámico (volumen compartido)
        # /etc/asterisk/ es un bind mount de solo lectura desde el host
        # Los archivos estáticos (voicemail.conf, etc.) se incluyen via #include
        dynamic_configs = {
            'pjsip_extensions.conf': self.generate_pjsip_extensions_conf(),
            'extensions_dynamic.conf': self.generate_extensions_conf(),
            'queues_dynamic.conf': self.generate_queues_dynamic_conf(),
            'voicemail_dynamic.conf': self.generate_voicemail_conf(),
            'musiconhold_dynamic.conf': self.generate_musiconhold_conf(),
        }
        
        # Escribir todos los archivos al directorio dinámico
        for filename, content in dynamic_configs.items():
            filepath = self.config_dir / filename
            try:
                filepath.parent.mkdir(parents=True, exist_ok=True)
                with open(filepath, 'w') as f:
                    f.write(content)
                logger.info(f"✓ {filename} generado en {self.config_dir}")
            except Exception as e:
                logger.error(f"✗ Error generando {filename}: {e}")
        
        return dynamic_configs
    
    def create_pjsip_endpoint(self, extension, password, agent_name=None, context='from-internal'):
        """
        Crea un endpoint PJSIP individual para un agente.
        
        Args:
            extension: Número de extensión (ej: 100)
            password: Contraseña para autenticación SIP
            agent_name: Nombre del agente (opcional)
            context: Contexto de dialplan (por defecto 'from-internal')
        """
        from apps.telephony.models import Extension
        
        # Crear o actualizar la extensión en la base de datos
        ext, created = Extension.objects.update_or_create(
            extension=extension,
            defaults={
                'name': agent_name or f'Agent {extension}',
                'extension_type': 'WEBRTC',
                'context': context,
                'secret': password,
                'callerid': f'"{agent_name or extension}" <{extension}>',
                'is_active': True,
                # opus no está disponible en Asterisk sin codec_opus.so;
                # WebRTC usa PCMU/PCMA obligatoriamente (RFC 7874), RTPEngine hace el bridge.
                'codecs': 'ulaw,alaw',
                'transport': 'transport-wss',
                'max_contacts': 3
            }
        )
        
        # Regenerar archivo de configuración
        self.write_all_configs()
        
        # Recargar PJSIP en Asterisk
        try:
            from .asterisk_ami import AsteriskAMI
            ami = AsteriskAMI()
            if ami.connect():
                ami.reload_module('res_pjsip.so')
                ami.disconnect()
                logger.info(f"✓ Endpoint PJSIP {extension} {'creado' if created else 'actualizado'} y recargado en Asterisk")
        except Exception as e:
            logger.warning(f"Endpoint creado pero no se pudo recargar Asterisk: {e}")
        
        return ext
    
    def delete_pjsip_endpoint(self, extension):
        """
        Elimina un endpoint PJSIP.
        
        Args:
            extension: Número de extensión a eliminar
        """
        from apps.telephony.models import Extension
        
        try:
            ext = Extension.objects.get(extension=extension)
            ext.is_active = False
            ext.save()
            
            # Regenerar configuración
            self.write_all_configs()
            
            # Recargar PJSIP
            try:
                from .asterisk_ami import AsteriskAMI
                ami = AsteriskAMI()
                if ami.connect():
                    ami.reload_module('res_pjsip.so')
                    ami.disconnect()
                    logger.info(f"✓ Endpoint PJSIP {extension} desactivado")
            except Exception as e:
                logger.warning(f"Endpoint desactivado pero no se pudo recargar Asterisk: {e}")
            
            return True
        except Extension.DoesNotExist:
            logger.warning(f"Extensión {extension} no existe")
            return False
    
    def update_pjsip_endpoint(self, extension, password=None, agent_name=None):
        """
        Actualiza un endpoint PJSIP existente.
        
        Args:
            extension: Número de extensión
            password: Nueva contraseña (opcional)
            agent_name: Nuevo nombre (opcional)
        """
        from apps.telephony.models import Extension
        
        try:
            ext = Extension.objects.get(extension=extension)
            
            if password:
                ext.secret = password
            if agent_name:
                ext.name = agent_name
                ext.callerid = f'"{agent_name}" <{extension}>'
            
            ext.save()
            
            # Regenerar configuración
            self.write_all_configs()
            
            # Recargar PJSIP
            try:
                from .asterisk_ami import AsteriskAMI
                ami = AsteriskAMI()
                if ami.connect():
                    ami.reload_module('res_pjsip.so')
                    ami.disconnect()
                    logger.info(f"✓ Endpoint PJSIP {extension} actualizado")
            except Exception as e:
                logger.warning(f"Endpoint actualizado pero no se pudo recargar Asterisk: {e}")
            
            return ext
        except Extension.DoesNotExist:
            logger.error(f"Extensión {extension} no existe")
            return None
