"""
Mantiene las referencias cuando un IVR cambia de extensión o una cola cambia de nombre.

Las rutas entrantes, condiciones de horario y opciones/destinos de IVR guardan el
número del IVR o el nombre de la cola como texto. Sin esto, al renombrar un IVR
(p. ej. 500 -> 8000) las rutas seguían apuntando a ivr-500 y la llamada se perdía.
"""
import logging

from django.db.models.signals import pre_save
from django.dispatch import receiver

from apps.queues.models import Queue
from .models import IVR, InboundRoute, TimeCondition

logger = logging.getLogger(__name__)


def rename_references(kind, old, new):
    """Reemplaza el destino (kind='ivr'|'queue') old por new en todos los modelos que lo usan.
    Usa QuerySet.update(): la regeneración del dialplan la dispara el post_save del IVR/cola."""
    if not old or not new or old == new:
        return 0
    total = InboundRoute.objects.filter(destination_type=kind, destination=old).update(destination=new)
    total += TimeCondition.objects.filter(true_destination_type=kind, true_destination=old).update(true_destination=new)
    total += TimeCondition.objects.filter(false_destination_type=kind, false_destination=old).update(false_destination=new)
    total += IVR.objects.filter(timeout_destination_type=kind, timeout_destination=old).update(timeout_destination=new)
    total += IVR.objects.filter(invalid_destination_type=kind, invalid_destination=old).update(invalid_destination=new)

    for ivr in IVR.objects.exclude(menu_options={}).only('pk', 'menu_options'):
        options = ivr.menu_options if isinstance(ivr.menu_options, dict) else {}
        changed = False
        for opt in options.values():
            if isinstance(opt, dict) and opt.get('type') == kind and str(opt.get('destination')) == str(old):
                opt['destination'] = new
                changed = True
        if changed:
            IVR.objects.filter(pk=ivr.pk).update(menu_options=options)
            total += 1
    if total:
        logger.info('Referencias actualizadas (%s): %s -> %s en %d registros', kind, old, new, total)
    return total


@receiver(pre_save, sender=IVR)
def ivr_extension_changed(sender, instance, **kwargs):
    if not instance.pk:
        return
    old = IVR.objects.filter(pk=instance.pk).values_list('extension', flat=True).first()
    if old and old != instance.extension:
        rename_references('ivr', old, instance.extension)


@receiver(pre_save, sender=Queue)
def queue_name_changed(sender, instance, **kwargs):
    if not instance.pk:
        return
    old = Queue.objects.filter(pk=instance.pk).values_list('name', flat=True).first()
    if old and old != instance.name:
        rename_references('queue', old, instance.name)
