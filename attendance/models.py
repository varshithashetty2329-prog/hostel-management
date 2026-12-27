from django.conf import settings
from django.db import models


class AttendanceRecord(models.Model):
    """
    One student's attendance for one date.
    UniqueConstraint on (resident, date) prevents duplicate records.
    """

    class Status(models.TextChoices):
        PRESENT = 'PRESENT', 'Present'
        ABSENT = 'ABSENT', 'Absent'

    class Source(models.TextChoices):
        CSV = 'CSV', 'CSV Upload'
        API = 'API', 'Biometric API'
        DEMO = 'DEMO', 'Demo Mode'

    resident = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='attendance_records',
        limit_choices_to={'role': 'RESIDENT'},
    )
    date = models.DateField()
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.ABSENT,
    )
    punch_time = models.TimeField(null=True, blank=True)
    source = models.CharField(
        max_length=10,
        choices=Source.choices,
        default=Source.CSV,
    )
    absent_email_sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-date', 'resident__first_name', 'resident__username']
        constraints = [
            models.UniqueConstraint(
                fields=['resident', 'date'],
                name='unique_attendance_per_student_date',
            ),
        ]

    @property
    def is_present(self):
        return self.status == self.Status.PRESENT

    @property
    def is_absent(self):
        return self.status == self.Status.ABSENT

    @property
    def is_demo(self):
        return self.source == self.Source.DEMO

    @property
    def email_sent(self):
        return self.absent_email_sent_at is not None

    def __str__(self):
        return (
            f'{self.resident.display_name} - {self.date} '
            f'({self.get_status_display()}, {self.get_source_display()})'
        )
