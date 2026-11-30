"""
Plan de numeración interno: un mismo número no puede ser a la vez extensión de
agente, extensión PBX, IVR o cola (en Asterisk todos viven en el mismo dialplan).

Rangos por defecto (configurables por variables de entorno):
  Agentes          100 – 4999   (los asigna AgentViewSet.next_extension)
  IVR              8000 – 8999   NUMBER_RANGE_IVR=8000-8999
  Colas            6000 – 6999   NUMBER_RANGE_QUEUE=6000-6999
  Reservados       9000 (IVR principal del dialplan estático)
"""
import os

RESERVED = {'9000', '0', 's', 'i', 't', 'h'}


def _range(kind, default):
    raw = os.getenv(f'NUMBER_RANGE_{kind.upper()}', default)
    try:
        a, b = (int(x) for x in raw.split('-'))
        return a, b
    except ValueError:
        a, b = (int(x) for x in default.split('-'))
        return a, b


RANGES = {
    'ivr': lambda: _range('ivr', '8000-8999'),
    'queue': lambda: _range('queue', '6000-6999'),
}


def used_numbers(exclude=None):
    """Números en uso. exclude=('ivr', pk) ignora el registro que se está editando."""
    from apps.agents.models import Agent
    from apps.queues.models import Queue
    from .models import IVR, Extension

    sources = {
        'agent': Agent.objects.values_list('pk', 'sip_extension'),
        'extension': Extension.objects.values_list('pk', 'extension'),
        'ivr': IVR.objects.values_list('pk', 'extension'),
        'queue': Queue.objects.values_list('pk', 'extension'),
    }
    used = {}
    for kind, qs in sources.items():
        for pk, number in qs:
            if not number:
                continue
            if exclude and exclude[0] == kind and exclude[1] == pk:
                continue
            used[str(number)] = kind
    return used


KIND_LABEL = {'agent': 'un agente', 'extension': 'una extensión', 'ivr': 'un IVR', 'queue': 'una cola'}


def conflict(number, kind, pk=None):
    """Mensaje de error si el número ya lo usa otro elemento, o None."""
    number = str(number or '').strip()
    if not number:
        return None
    if number in RESERVED:
        return f'El número {number} está reservado por el sistema'
    owner = used_numbers(exclude=(kind, pk)).get(number)
    if owner:
        return f'El número {number} ya lo usa {KIND_LABEL.get(owner, owner)}'
    return None


def next_free(kind):
    """Primer número libre del rango del tipo (ivr, queue)."""
    start, end = RANGES[kind]()
    used = used_numbers()
    for n in range(start, end + 1):
        if str(n) not in used and str(n) not in RESERVED:
            return str(n)
    raise ValueError(f'No quedan números libres en el rango {start}-{end}')
