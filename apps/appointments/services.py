from django.utils import timezone

from apps.accounts.audit import log_audit

from .models import Appointment


def find_schedule_conflicts(start_dt, end_dt, assigned_to=None, exclude_pk=None):
    if not assigned_to or not start_dt or not end_dt:
        return Appointment.objects.none()

    qs = Appointment.objects.filter(
        assigned_to=assigned_to,
        start_datetime__lt=end_dt,
        end_datetime__gt=start_dt,
    ).exclude(
        status__in=[
            Appointment.Status.CANCELLED,
            Appointment.Status.NO_SHOW,
            Appointment.Status.COMPLETED,
        ]
    )
    if exclude_pk is not None:
        qs = qs.exclude(pk=exclude_pk)
    return qs


def transition_appointment_status(
    appointment: Appointment,
    new_status: str,
    user=None,
    request=None,
) -> Appointment:
    if new_status not in Appointment.Status.values:
        raise ValueError(f"Estado de cita inválido: {new_status}")

    old_status = appointment.status
    now = timezone.now()
    update_fields = ["status", "updated_at"]

    appointment.status = new_status
    if new_status == Appointment.Status.WAITING and appointment.checked_in_at is None:
        appointment.checked_in_at = now
        update_fields.append("checked_in_at")
    elif new_status == Appointment.Status.IN_PROGRESS:
        if appointment.checked_in_at is None:
            appointment.checked_in_at = now
            update_fields.append("checked_in_at")
        if appointment.started_at is None:
            appointment.started_at = now
            update_fields.append("started_at")
    elif new_status in {Appointment.Status.TO_BILL, Appointment.Status.COMPLETED}:
        if appointment.completed_at is None and new_status == Appointment.Status.COMPLETED:
            appointment.completed_at = now
            update_fields.append("completed_at")

    appointment.save(update_fields=update_fields)

    actor = request if request is not None else user
    log_audit(
        actor,
        action="APPOINTMENT_STATUS",
        model_name="Appointment",
        object_id=appointment.pk,
        detail=f"Cita #{appointment.pk} ({appointment.pet.name}): {old_status} -> {new_status}",
    )
    return appointment

