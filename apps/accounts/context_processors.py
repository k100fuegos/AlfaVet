from django.db.utils import OperationalError, ProgrammingError

from .models import ClinicConfig


def clinic_config(request):
    try:
        config = ClinicConfig.get_solo()
    except (OperationalError, ProgrammingError):
        config = None
    return {"clinic_config": config}

