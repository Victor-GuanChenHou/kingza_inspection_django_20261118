import logging

from django.db.models.signals import post_delete
from django.dispatch import receiver

from .models import ReportFile

logger = logging.getLogger(__name__)


@receiver(post_delete, sender=ReportFile)
def delete_stored_file(sender, instance, **kwargs):
    """Remove the attachment from disk when its row is deleted (also on cascade)."""
    if not instance.file:
        return
    try:
        instance.file.delete(save=False)
    except OSError:
        # e.g. file locked by a virus scanner; the record is gone, leave the file
        logger.warning("could not delete attachment file %s", instance.file.name, exc_info=True)
