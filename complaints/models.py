from django.conf import settings
from django.db import models
from django.utils import timezone

from rooms.models import Room


class Complaint(models.Model):
    """
    Represents a complaint raised by a Student and tracked by the Warden.
    Status moves through: Open -> In Progress -> Resolved.
    """

    class Category(models.TextChoices):
        ROOM = 'ROOM', 'Room'
        WATER = 'WATER', 'Water'
        ELECTRICITY = 'ELECTRICITY', 'Electricity'
        FOOD = 'FOOD', 'Food'
        CLEANING = 'CLEANING', 'Cleaning'
        OTHER = 'OTHER', 'Other'

    class Status(models.TextChoices):
        OPEN = 'OPEN', 'Open'
        IN_PROGRESS = 'IN_PROGRESS', 'In Progress'
        RESOLVED = 'RESOLVED', 'Resolved'

    resident = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='complaints',
        limit_choices_to={'role': 'RESIDENT'},
    )
    room = models.ForeignKey(
        Room,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='complaints',
        help_text="Auto-filled from the student's current room when submitted.",
    )
    category = models.CharField(
        max_length=20,
        choices=Category.choices,
        default=Category.ROOM,
    )
    description = models.TextField(
        help_text='Explain the problem clearly so the warden can resolve it quickly.',
    )
    status = models.CharField(
        max_length=15,
        choices=Status.choices,
        default=Status.OPEN,
    )
    assigned_to = models.CharField(
        max_length=100,
        blank=True,
        help_text='Name of staff member assigned (e.g. Ramesh - Plumber).',
    )
    admin_remarks = models.TextField(
        blank=True,
        help_text='Note or update visible to the student.',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    @property
    def age_days(self):
        """Number of days since this complaint was raised."""
        return (timezone.localdate() - self.created_at.date()).days

    def save(self, *args, **kwargs):
        # Automatically stamp or clear resolved_at when status changes.
        if self.status == self.Status.RESOLVED and self.resolved_at is None:
            self.resolved_at = timezone.now()
        elif self.status != self.Status.RESOLVED:
            self.resolved_at = None
        super().save(*args, **kwargs)

    def __str__(self):
        return (
            f'#{self.pk} {self.get_category_display()} - '
            f'{self.resident.display_name} ({self.get_status_display()})'
        )
