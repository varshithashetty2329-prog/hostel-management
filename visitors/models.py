from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class VisitorLog(models.Model):
    """
    Records a visitor coming to meet a Student.
    - check_in_time is saved automatically when Security logs the entry.
    - check_out_time stays NULL while the visitor is inside, and is stamped
      when Security clicks "Check Out".
    """

    resident = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='visitors',
        limit_choices_to={'role': 'RESIDENT'},
    )
    logged_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='logged_visitors',
    )
    visitor_name = models.CharField(max_length=100)
    visitor_phone = models.CharField(max_length=15)
    purpose = models.CharField(max_length=200)
    check_in_time = models.DateTimeField(default=timezone.now)
    check_out_time = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-check_in_time']
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(check_out_time__isnull=True)
                    | Q(check_out_time__gte=F('check_in_time'))
                ),
                name='visitor_checkout_gte_checkin',
            ),
        ]

    @property
    def is_inside(self):
        return self.check_out_time is None

    def check_out(self):
        """Stamp check-out time (never earlier than check-in time)."""
        self.check_out_time = max(timezone.now(), self.check_in_time)
        self.save(update_fields=['check_out_time'])

    def __str__(self):
        status = 'Inside' if self.is_inside else 'Checked Out'
        return f'{self.visitor_name} -> {self.resident.display_name} ({status})'
