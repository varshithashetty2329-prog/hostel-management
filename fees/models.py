import calendar
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from rooms.models import Room


MONTH_CHOICES = [(i, calendar.month_name[i]) for i in range(1, 13)]


class Fee(models.Model):
    """
    Represents one student's monthly hostel fee bill (and receipt once paid).
    - UniqueConstraint on (resident, year, month) guarantees the same month
      can never be billed or paid twice.
    - Stores room and rent snapshots so future rent edits never alter old receipts.
    """

    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Pending'
        WAITING = 'WAITING', 'Waiting for verification'
        PAID = 'PAID', 'Paid'

    class PaymentMethod(models.TextChoices):
        UPI = 'UPI', 'UPI'
        BANK_TRANSFER = 'BANK_TRANSFER', 'Bank Transfer'

    resident = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='fees',
        limit_choices_to={'role': 'RESIDENT'},
    )
    room = models.ForeignKey(
        Room,
        on_delete=models.PROTECT,
        related_name='fees',
    )
    year = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(2020), MaxValueValidator(2100)],
    )
    month = models.PositiveSmallIntegerField(
        choices=MONTH_CHOICES,
        validators=[MinValueValidator(1), MaxValueValidator(12)],
    )
    base_amount = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
        help_text="Snapshot of the room's monthly rent when billed.",
    )
    due_date = models.DateField()
    late_fine = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
        help_text='Late fine applied if paid after the due date.',
    )

    # Locked values captured when the student pays.
    fine_charged = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        default=Decimal('0.00'),
    )
    total_paid = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        default=Decimal('0.00'),
    )
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.PENDING,
    )
    payment_method = models.CharField(
        max_length=20,
        choices=PaymentMethod.choices,
        blank=True,
    )
    payment_reference = models.CharField(
        max_length=60,
        unique=True,
        null=True,
        blank=True,
        help_text='Made-up payment reference number submitted by the student.',
    )
    submitted_at = models.DateTimeField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    receipt_number = models.CharField(
        max_length=25,
        unique=True,
        null=True,
        blank=True,
    )
    transaction_ref = models.CharField(
        max_length=30,
        unique=True,
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-year', '-month', 'resident__first_name', 'resident__username']
        constraints = [
            # Prevents billing or paying the same student twice for the same month.
            models.UniqueConstraint(
                fields=['resident', 'year', 'month'],
                name='unique_fee_per_student_month',
            ),
            models.CheckConstraint(
                condition=Q(month__gte=1) & Q(month__lte=12),
                name='fee_month_between_1_and_12',
            ),
            models.CheckConstraint(
                condition=Q(base_amount__gt=0),
                name='fee_base_amount_gt_0',
            ),
            models.CheckConstraint(
                condition=Q(late_fine__gte=0),
                name='fee_late_fine_gte_0',
            ),
        ]

    @property
    def month_label(self):
        return f'{calendar.month_name[self.month]} {self.year}'

    @property
    def is_paid(self):
        return self.status == self.Status.PAID

    @property
    def is_waiting(self):
        return self.status == self.Status.WAITING

    @property
    def is_overdue(self):
        return not self.is_paid and timezone.localdate() > self.due_date

    @property
    def display_status(self):
        """Return Paid, Waiting for verification, Overdue, or Pending."""
        if self.is_paid:
            return 'Paid'
        if self.is_waiting:
            return 'Waiting for verification'
        if self.is_overdue:
            return 'Overdue'
        return 'Pending'

    @property
    def current_late_fine(self):
        """Fine shown on screen: locked snapshot if paid/waiting, else live if overdue."""
        if self.is_paid or self.is_waiting:
            return self.fine_charged
        if self.is_overdue:
            return self.late_fine
        return Decimal('0.00')

    @property
    def total_due(self):
        """Total paid (if settled/waiting snapshot) or currently payable."""
        if self.is_paid or self.is_waiting:
            return self.total_paid
        return self.base_amount + self.current_late_fine

    def clean(self):
        super().clean()
        if self.resident_id and not self.resident.is_resident:
            raise ValidationError(
                {'resident': 'Fees can only be created for Student accounts.'}
            )

    def __str__(self):
        return f'{self.resident.display_name} - {self.month_label} ({self.display_status})'
