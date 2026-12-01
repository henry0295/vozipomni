import { computed, markRaw } from 'vue'
import JsSIP from 'jssip'

// ICE servers: STUN público + TURN propio con credenciales TEMPORALES.
// El backend las firma con TURN_SECRET (coturn use-auth-secret) y entrega además el
// ticket para abrir el WebSocket SIP; así no hay claves fijas en el JavaScript.
const DEFAULT_ICE: RTCIceServer[] = [
  { urls: ['stun:stun.l.google.com:19302', 'stun:stun1.l.google.com:19302'] }
]
let _iceServers: RTCIceServer[] = DEFAULT_ICE
let _credentialsTimer: any = null

export const NO_SIP_EXTENSION_ERROR = 'Su usuario no tiene extensión SIP'

// El navegador solo permite usar el micrófono en páginas HTTPS (o localhost).
// Por http:// JsSIP falla al contestar con el genérico "WebRTC Error".
export const MIC_INSECURE_MSG =
  'El micrófono no está disponible: abra la consola por https:// (el navegador bloquea el micrófono en páginas http://).'

function micAvailable(): boolean {
  if (typeof window === 'undefined') return true
  return window.isSecureContext !== false && !!navigator.mediaDevices?.getUserMedia
}

interface WebRTCCredentials {
  ice_servers: RTCIceServer[]
  ws_ticket: string
  // Credenciales SIP del agente del usuario actual (null si no tiene perfil de agente)
  sip: { extension: string, password: string } | null
}

async function fetchWebRTCCredentials(): Promise<WebRTCCredentials | null> {
  try {
    const base = String(useRuntimeConfig().public.apiBase || '/api').replace(/\/$/, '')
    const data: any = await $fetch(`${base}/telephony/webrtc-credentials/`)
    if (Array.isArray(data?.ice_servers) && data.ice_servers.length) _iceServers = data.ice_servers
    return data
  } catch (err) {
    console.warn('WebRTC: no se pudieron obtener credenciales TURN/WS', err)
    return null
  }
}

function buildIceServers(): RTCIceServer[] {
  return _iceServers
}

function withTicket(url: string, ticket?: string) {
  if (!ticket) return url
  const clean = url.replace(/([?&])ticket=[^&]*&?/, '$1').replace(/[?&]$/, '')
  return `${clean}${clean.includes('?') ? '&' : '?'}ticket=${encodeURIComponent(ticket)}`
}

export interface WebRTCConfig {
  sipServer: string
  sipPort: number
  sipUser: string
  // La clave SIP no viaja en /api/agents/: se toma de webrtc-credentials en register()
  sipExtension: string
  displayName?: string
  wsUrl?: string
}

export interface CallSession {
  session: any
  remoteIdentity: string
  direction: 'incoming' | 'outgoing'
  isEstablished: boolean
  isMuted: boolean
  isOnHold: boolean
}

// ─── Singleton state via Nuxt useState ─────────────────────────────────────
// Usar useState garantiza que TODOS los componentes que llamen useWebRTC()
// compartan la misma instancia de UA y currentSession.
// Sin esto, AgentSoftphone y console.vue crean UAs independientes →
// el evento 'ended' solo llega a la instancia que originó la llamada,
// y el otro componente queda con currentSession != null (llamada "fantasma").
// ────────────────────────────────────────────────────────────────────────────

let _ua: any = null             // JsSIP UA — no puede ser useState (no serializable)
let _callTimer: any = null
let _remoteAudio: HTMLAudioElement | null = null
let _heartbeatInterval: any = null
let _reconnectAttempts = 0
let _reconnectTimer: any = null
const MAX_RECONNECT_ATTEMPTS = 5
const HEARTBEAT_INTERVAL_MS = 30000 // 30 segundos

export const useWebRTC = () => {
  // useState comparte estado entre todos los componentes en el mismo proceso SSR/client
  const currentSession = useState<CallSession | null>('webrtc_session', () => null)
  const isRegistered = useState<boolean>('webrtc_registered', () => false)
  const isConnecting = useState<boolean>('webrtc_connecting', () => false)
  const registrationStatus = useState<string>('webrtc_status', () => 'disconnected')
  const lastError = useState<string | null>('webrtc_last_error', () => null)
  const lastCallError = useState<string | null>('webrtc_last_call_error', () => null)
  const callDuration = useState<number>('webrtc_call_duration', () => 0)
  const callQualityMetrics = useState<any>('webrtc_quality_metrics', () => null)
  const lastConfig = useState<WebRTCConfig | null>('webrtc_last_config', () => null)

  const agentStore = useAgentStore()

  // Computed
  const hasActiveCall = computed(() => currentSession.value !== null)
  const canMakeCall = computed(() => isRegistered.value && !hasActiveCall.value)
  

  // UA accessor (singleton module-level variable)
  const ua = { get value() { return _ua } }


  // Configurar y registrar UA
  const register = async (config: WebRTCConfig) => {
    if (_ua) {
      console.warn('UA already exists, unregistering first')
      unregister()
    }

    try {
      // Guardar configuración para reconexión automática
      lastConfig.value = config

      // Ticket del WebSocket SIP (nginx lo exige) + TURN temporal; se piden en cada
      // registro/reconexión para no usar tickets vencidos.
      const creds = await fetchWebRTCCredentials()
      if (!_credentialsTimer) {
        // Renovar credenciales TURN cada 30 min (duran 12 h) para llamadas en sesiones largas
        _credentialsTimer = setInterval(() => { fetchWebRTCCredentials() }, 30 * 60 * 1000)
      }
      // Otro register() pudo crear el UA mientras esperábamos: detenerlo sin perder la configuración
      if (_ua) { try { _ua.stop() } catch { /* ignore */ } _ua = null }
      lastConfig.value = config

      if (!creds) {
        throw new Error('No se pudieron obtener las credenciales SIP')
      }
      if (!creds.sip || !creds.sip.password) {
        throw new Error(NO_SIP_EXTENSION_ERROR)
      }
      const sipExtension = creds.sip.extension || config.sipExtension

      const wsEndpoint = withTicket(config.wsUrl || `wss://${config.sipServer}:${config.sipPort}/ws`, creds?.ws_ticket)
      const socket = new JsSIP.WebSocketInterface(wsEndpoint)
      
      const configuration = {
        sockets: [socket],
        uri: `sip:${sipExtension}@${config.sipServer}`,
        password: creds.sip.password,
        display_name: config.displayName || config.sipUser,
        register: true,
        session_timers: false,
        use_preloaded_route: false
      }

      _ua = markRaw(new JsSIP.UA(configuration))

      setupUAEventListeners()

      _ua.start()
      isConnecting.value = true
      registrationStatus.value = 'connecting'

      return { success: true }
    } catch (err: any) {
      lastError.value = err.message
      return { success: false, error: err.message }
    }
  }

  // Configurar listeners del UA
  const setupUAEventListeners = () => {
    if (!_ua) return

    _ua.on('connecting', () => {
      console.log('WebRTC: Connecting...')
      registrationStatus.value = 'connecting'
    })

    _ua.on('connected', () => {
      console.log('WebRTC: Connected')
      registrationStatus.value = 'connected'
    })

    _ua.on('disconnected', () => {
      console.log('WebRTC: Disconnected')
      isRegistered.value = false
      registrationStatus.value = 'disconnected'
      
      // Intentar reconexión automática si hay configuración guardada
      if (lastConfig.value && _reconnectAttempts < MAX_RECONNECT_ATTEMPTS) {
        _reconnectAttempts++
        const delay = Math.min(1000 * Math.pow(2, _reconnectAttempts), 30000)
        console.log(`WebRTC: Reconnecting in ${delay/1000}s (attempt ${_reconnectAttempts}/${MAX_RECONNECT_ATTEMPTS})`)
        
        _reconnectTimer = setTimeout(() => {
      _reconnectAttempts = 0  // Reset contador de reconexión al registrarse exitosamente
      if (_reconnectTimer) {
        clearTimeout(_reconnectTimer)
        _reconnectTimer = null
      }
          console.log('WebRTC: Attempting to reconnect...')
          register(lastConfig.value!)
        }, delay)
      }
    })

    _ua.on('registered', () => {
      console.log('WebRTC: Registered')
      isRegistered.value = true
      isConnecting.value = false
      registrationStatus.value = 'registered'
      lastError.value = null
    })

    _ua.on('unregistered', () => {
      console.log('WebRTC: Unregistered')
      isRegistered.value = false
      registrationStatus.value = 'unregistered'
    })

    _ua.on('registrationFailed', (data: any) => {
      console.error('WebRTC: Registration failed', data)
      isRegistered.value = false
      isConnecting.value = false
      lastError.value = data.cause || 'Registration failed'
      registrationStatus.value = 'failed'
    })

    _ua.on('newRTCSession', (data: any) => {
      console.log('WebRTC: New RTC Session', data)
      
      const session = data.session
      
      if (currentSession.value) {
        session.terminate()
        return
      }

      handleNewSession(session, data.originator === 'local' ? 'outgoing' : 'incoming')
    })
  }

  // Manejar nueva sesión
  const handleNewSession = (session: any, direction: 'incoming' | 'outgoing') => {
    const remoteIdentity = session.remote_identity.uri.user || 'Unknown'
    // Limpiar el error anterior: si la próxima llamada falla con el mismo motivo, vuelve a notificarse
    lastCallError.value = null

    currentSession.value = {
      session: markRaw(session),  // markRaw evita que Vue proxie la sesión JsSIP
      remoteIdentity,
      direction,
      isEstablished: false,
      isMuted: false,
      isOnHold: false
    }

    // Event listeners de la sesión
    session.on('progress', () => {
      console.log('WebRTC: Call progress')
    })

    session.on('accepted', () => {
      console.log('WebRTC: Call accepted')
    })

    session.on('confirmed', () => {
      console.log('WebRTC: Call confirmed')
      if (currentSession.value) {
        // Reemplazar el objeto completo para garantizar que Vue detecte el cambio
        currentSession.value = { ...currentSession.value, isEstablished: true }
      }
      
      // Iniciar timer
      startCallTimer()
      
      // Iniciar heartbeat
      startHeartbeat()
      
      // Actualizar estado del agente
      agentStore.startCall({
        callId: session.id,
        direction,
        remoteNumber: remoteIdentity
      })
    })

    session.on('ended', () => {
      console.log('WebRTC: Call ended')
      handleCallEnded()
    })

    session.on('failed', (data: any) => {
      const statusCode = data.message?.status_code
      const reasonPhrase = data.message?.reason_phrase || ''
      const cause = data.cause || 'Unknown'
      console.error(`WebRTC: Call failed — SIP ${statusCode} ${reasonPhrase} | cause: ${cause}`, data)
      // originator 'local' = la cortó el propio agente (colgar antes de contestar, cerrar sesión,
      // desregistrar el softphone): no es un error que haya que notificar.
      if (data.originator !== 'local') {
        lastCallError.value = statusCode
          ? `Llamada rechazada (${statusCode} ${reasonPhrase})`
          : (!micAvailable() ? MIC_INSECURE_MSG : `Llamada fallida: ${cause}`)
      }
      handleCallEnded()
    })

    // En llamadas SALIENTES JsSIP crea el RTCPeerConnection antes de emitir newRTCSession,
    // así que el evento 'peerconnection' ya pasó: hay que usar session.connection directamente.
    // Sin esto el agente no escuchaba al destino (el RTP llegaba al navegador pero no se reproducía).
    if (session.connection) {
      attachRemoteAudio(session.connection as RTCPeerConnection)
    } else {
      session.on('peerconnection', (data: any) => {
        console.log('WebRTC: Peer connection')
        attachRemoteAudio(data.peerconnection as RTCPeerConnection)
      })
    }
  }

  // Reproduce el audio remoto de la llamada (también el early media: timbre/mensajes del operador)
  const attachRemoteAudio = (pc: RTCPeerConnection) => {
    if (_remoteAudio) {
      _remoteAudio.pause()
      _remoteAudio.srcObject = null
      _remoteAudio.remove()
      _remoteAudio = null
    }

    _remoteAudio = document.createElement('audio')
    _remoteAudio.autoplay = true
    _remoteAudio.setAttribute('playsinline', '')
    _remoteAudio.style.display = 'none'
    document.body.appendChild(_remoteAudio)

    const play = (stream: MediaStream) => {
      if (!_remoteAudio) return
      _remoteAudio.srcObject = stream
      _remoteAudio.play().catch((err: any) => {
        console.warn('WebRTC: Audio autoplay bloqueado:', err)
      })
    }

    pc.addEventListener('track', (event: RTCTrackEvent) => {
      if (event.track.kind !== 'audio') return
      console.log('WebRTC: Remote audio track received')
      play(event.streams[0] ?? new MediaStream([event.track]))
    })

    // Por si el track remoto ya existía al enganchar el listener
    const tracks = pc.getReceivers()
      .map(r => r.track)
      .filter((t): t is MediaStreamTrack => !!t && t.kind === 'audio')
    if (tracks.length) play(new MediaStream(tracks))
  }

  // Hacer llamada
  const call = (number: string) => {
    if (!_ua || !isRegistered.value) {
      return { success: false, error: 'Not registered' }
    }

    if (currentSession.value) {
      return { success: false, error: 'Call already in progress' }
    }
    if (!micAvailable()) {
      return { success: false, error: MIC_INSECURE_MSG }
    }

    try {
      const options = {
        mediaConstraints: { audio: true, video: false },
        pcConfig: {
          iceServers: buildIceServers(),
          iceTransportPolicy: 'all' as RTCIceTransportPolicy
        }
      }

      _ua.call(`sip:${number}@${_ua.configuration.uri.host}`, options)
      return { success: true }
    } catch (err: any) {
      lastError.value = err.message
      return { success: false, error: err.message }
    }
  }

  // Contestar llamada
  const answer = () => {
    if (!currentSession.value) {
      return { success: false, error: 'No incoming call' }
    }
    if (!micAvailable()) {
      return { success: false, error: MIC_INSECURE_MSG }
    }

    try {
      const options = {
        mediaConstraints: {
          audio: true,
          video: false
        },
        pcConfig: {
          iceServers: buildIceServers(),
          iceTransportPolicy: 'all' as RTCIceTransportPolicy
        }
      }

      currentSession.value.session.answer(options)
      return { success: true }
    } catch (err: any) {
      lastError.value = err.message
      return { success: false, error: err.message }
    }
  }

  // Colgar llamada
  const hangup = () => {
    if (!currentSession.value) {
      return { success: false, error: 'No active call' }
    }

    try {
      currentSession.value.session.terminate()
      return { success: true }
    } catch (err: any) {
      lastError.value = err.message
      return { success: false, error: err.message }
    }
  }

  // Rechazar llamada
  const reject = () => {
    if (!currentSession.value || currentSession.value.direction !== 'incoming') {
      return { success: false, error: 'No incoming call to reject' }
    }

    try {
      currentSession.value.session.terminate()
      return { success: true }
    } catch (err: any) {
      lastError.value = err.message
      return { success: false, error: err.message }
    }
  }

  // Mutear/Desmutear
  const toggleMute = () => {
    if (!currentSession.value || !currentSession.value.isEstablished) {
      return { success: false, error: 'No established call' }
    }

    try {
      if (currentSession.value.isMuted) {
        currentSession.value.session.unmute()
        currentSession.value.isMuted = false
      } else {
        currentSession.value.session.mute()
        currentSession.value.isMuted = true
      }
      return { success: true, isMuted: currentSession.value.isMuted }
    } catch (err: any) {
      lastError.value = err.message
      return { success: false, error: err.message }
    }
  }

  // Hold/Unhold
  const toggleHold = () => {
    if (!currentSession.value || !currentSession.value.isEstablished) {
      return { success: false, error: 'No established call' }
    }

    try {
      if (currentSession.value.isOnHold) {
        currentSession.value.session.unhold()
        currentSession.value.isOnHold = false
      } else {
        currentSession.value.session.hold()
        currentSession.value.isOnHold = true
      }
      return { success: true, isOnHold: currentSession.value.isOnHold }
    } catch (err: any) {
      lastError.value = err.message
      return { success: false, error: err.message }
    }
  }

  // Transferir llamada
  const transfer = (targetNumber: string) => {
    if (!currentSession.value || !currentSession.value.isEstablished) {
      return { success: false, error: 'No established call' }
    }

    try {
      const host = _ua?.configuration?.uri?.host || ''
      currentSession.value.session.refer(`sip:${targetNumber}@${host}`)
      return { success: true }
    } catch (err: any) {
      lastError.value = err.message
      return { success: false, error: err.message }
    }
  }

  // Enviar DTMF
  const sendDTMF = (digit: string) => {
    if (!currentSession.value || !currentSession.value.isEstablished) {
      return { success: false, error: 'No established call' }
    }

    try {
      currentSession.value.session.sendDTMF(digit)
      return { success: true }
    } catch (err: any) {
      lastError.value = err.message
      return { success: false, error: err.message }
    }
  }

  // Desregistrar
  const unregister = () => {
    if (_ua) {
      lastConfig.value = null

      try {
        const session = currentSession.value?.session
        if (session) {
          session.terminate()
        }
      } catch (err) {
        console.warn('WebRTC: error terminating active session during unregister', err)
      }

      _ua.stop()
      _ua = null
    }
    isRegistered.value = false
    _reconnectAttempts = 0
    
    if (_reconnectTimer) {
      clearTimeout(_reconnectTimer)
      _reconnectTimer = null
    }
    if (_credentialsTimer) {
      clearInterval(_credentialsTimer)
      _credentialsTimer = null
    }
    
    stopCallTimer()
    stopHeartbeat()
    registrationStatus.value = 'disconnected'
    currentSession.value = null
    lastCallError.value = null
    lastError.value = null
  }

  // Timer de llamada
  const startCallTimer = () => {
    callDuration.value = 0
    _callTimer = setInterval(() => {
      callDuration.value++
    }, 1000)
  }

  const stopCallTimer = () => {
    if (_callTimer) {
      clearInterval(_callTimer)
      _callTimer = null
    }
    callDuration.value = 0
  }
  
  // ========================================================================
  // HEARTBEAT Y MÉTRICAS DE CALIDAD
  // ========================================================================
  
  /**
   * Obtener métricas de calidad WebRTC usando getStats()
   * Extrae: jitter, pérdida de paquetes, latencia (RTT)
   */
  const getQualityMetrics = async () => {
    if (!currentSession.value?.session?.connection) {
      return null
    }
    
    try {
      const pc = currentSession.value.session.connection as RTCPeerConnection
      const stats = await pc.getStats()
      
      let jitter = 0
      let packetsLost = 0
      let packetsReceived = 0
      let roundTripTime = 0
      
      stats.forEach((report: any) => {
        if (report.type === 'inbound-rtp' && report.kind === 'audio') {
          jitter = report.jitter || 0
          packetsLost = report.packetsLost || 0
          packetsReceived = report.packetsReceived || 0
        }
        
        if (report.type === 'candidate-pair' && report.state === 'succeeded') {
          roundTripTime = report.currentRoundTripTime || 0
        }
      })
      
      const packetLossRate = packetsReceived > 0 
        ? packetsLost / (packetsLost + packetsReceived) 
        : 0
      
      return {
        jitter,
        packetsLost,
        packetsReceived,
        packetLossRate: parseFloat(packetLossRate.toFixed(4)),
        roundTripTime: parseFloat((roundTripTime * 1000).toFixed(2)), // ms
        timestamp: new Date().toISOString()
      }
    } catch (error) {
      console.error('Error obteniendo métricas de calidad:', error)
      return null
    }
  }
  
  /**
   * Enviar heartbeat al backend para detectar llamadas huérfanas
   * Se ejecuta cada 30 segundos durante una llamada activa
   */
  const sendHeartbeat = async () => {
    if (!currentSession.value) return
    
    const metrics = await getQualityMetrics()
    
    try {
      const { $api } = useNuxtApp()
      const callId = currentSession.value.session.id
      
      // Buscar el call_id en el backend usando el session.id
      // En producción, deberías guardar el call_id del backend al crear la llamada
      // Por ahora, enviamos el session.id como referencia
      const response = await $api(`/api/calls/heartbeat/`, {
        method: 'POST',
        body: {
          session_id: callId,
          duration: callDuration.value,
          quality_metrics: metrics,
          status: 'alive'
        }
      })
      
      // Guardar métricas en el estado para mostrar en UI
      if (metrics) {
        callQualityMetrics.value = metrics
      }
      
      console.log(`Heartbeat enviado: duración ${callDuration.value}s, RTT ${metrics?.roundTripTime}ms`)
    } catch (error) {
      console.error('Error enviando heartbeat:', error)
    }
  }
  
  /**
   * Iniciar envío de heartbeat cada 30 segundos
   */
  const startHeartbeat = () => {
    if (_heartbeatInterval) {
      clearInterval(_heartbeatInterval)
    }
    
    // Enviar primer heartbeat inmediatamente
    sendHeartbeat()
    
    // Luego cada 30 segundos
    _heartbeatInterval = setInterval(() => {
      sendHeartbeat()
    }, HEARTBEAT_INTERVAL_MS)
    
    console.log('Heartbeat iniciado (cada 30s)')
  }
  
  /**
   * Detener envío de heartbeat
   */
  const stopHeartbeat = () => {
    if (_heartbeatInterval) {
      clearInterval(_heartbeatInterval)
      _heartbeatInterval = null
    }
    callQualityMetrics.value = null
    console.log('Heartbeat detenido')
  }

  // Manejar fin de llamada
  const handleCallEnded = () => {
    // Detener heartbeat
    stopHeartbeat()
    
    // Limpiar audio remoto y remover del DOM
    if (_remoteAudio) {
      _remoteAudio.pause()
      _remoteAudio.srcObject = null
      _remoteAudio.remove()
      _remoteAudio = null
    }
    
    stopCallTimer()
    currentSession.value = null
    
    // Actualizar estado del agente
    agentStore.endCall()
  }

  // Formato de duración
  const formatDuration = (seconds: number) => {
    const hrs = Math.floor(seconds / 3600)
    const mins = Math.floor((seconds % 3600) / 60)
    const secs = seconds % 60
    
    if (hrs > 0) {
      return `${hrs.toString().padStart(2, '0')}:${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`
    }
    return `${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`
  }

  return {
    // State
    ua,
    currentSession,
    isRegistered,
    isConnecting,
    registrationStatus,
    lastError,
    lastCallError,
    callDuration,
    callQualityMetrics,
    hasActiveCall,
    canMakeCall,

    // Methods
    register,
    unregister,
    call,
    answer,
    hangup,
    reject,
    toggleMute,
    toggleHold,
    transfer,
    sendDTMF,
    formatDuration,
    getQualityMetrics,
    sendHeartbeat
  }
}
