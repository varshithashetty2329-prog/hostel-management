from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class Room(models.Model):
    """
    Represents a hostel/PG room.
    Occupancy is NOT stored as a separate counter column; it is calculated live
    from active Allotment records so the count can never go out of sync.
    """

    class RoomType(models.TextChoices):
        SINGLE = 'SINGLE', 'Single'
        DOUBLE = 'DOUBLE', 'Double'
        TRIPLE = 'TRIPLE', 'Triple'
        QUAD = 'QUAD', 'Quad'

    room_number = models.CharField(max_length=10, unique=True)
    floor = models.CharField(max_length=20, blank=True)
    room_type = models.CharField(
        max_length=10,
        choices=RoomType.choices,
        default=RoomType.DOUBLE,
    )
    capacity = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1)],
        help_text='Maximum number of residents allowed in this room.',
    )
    monthly_rent = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
        help_text='Monthly rent per bed (in INR).',
    )
    is_active = models.BooleanField(
        default=True,
        help_text='Uncheck if the room is temporarily closed for maintenance.',
    )

    class Meta:
        ordering = ['room_number']
        constraints = [
            models.CheckConstraint(
                condition=Q(capacity__gte=1),
                name='room_capacity_gte_1',
            ),
        ]

    @property
    def occupied_count(self):
        """Use annotated count if the view provided it, otherwise query live."""
        if hasattr(self, 'active_occupants'):
            return self.active_occupants
        return self.allotments.filter(is_active=True).count()

    @property
    def vacant_count(self):
        return max(self.capacity - self.occupied_count, 0)

    @property
    def is_full(self):
        return self.occupied_count >= self.capacity

    def clean(self):
        super().clean()
        # Prevent lowering capacity below the number of residents currently living here.
        if self.pk:
            current_occupants = self.allotments.filter(is_active=True).count()
            if self.capacity is not None and self.capacity < current_occupants:
                raise ValidationError(
                    {
                        'capacity': (
                            f'Cannot set capacity to {self.capacity}. '
                            f'Room {self.room_number} currently has '
                            f'{current_occupants} active resident(s).'
                        )
                    }
                )

    def __str__(self):
        return f'Room {self.room_number} ({self.get_room_type_display()})'


class Allotment(models.Model):
    """
    Links one resident to one room.
    - Database constraint ensures a resident can have at most ONE active allotment.
    - Model validation blocks allotment when a room is full or inactive.
    """

    room = models.ForeignKey(
        Room,
        on_delete=models.PROTECT,
        related_name='allotments',
    )
    resident = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='allotments',
        limit_choices_to={'role': 'RESIDENT'},
    )
    allotted_date = models.DateField(default=timezone.localdate)
    vacated_date = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['-is_active', '-allotted_date', '-id']
        constraints = [
            # One resident can hold only one active room at a time.
            models.UniqueConstraint(
                fields=['resident'],
                condition=Q(is_active=True),
                name='unique_active_allotment_per_resident',
            ),
            # Vacated date (when set) cannot be earlier than allotted date.
            models.CheckConstraint(
                condition=(
                    Q(vacated_date__isnull=True)
                    | Q(vacated_date__gte=F('allotted_date'))
                ),
                name='allotment_vacated_gte_allotted',
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}

        if self.resident_id:
            if not self.resident.is_resident:
                errors['resident'] = 'Only users with the Resident role can be allotted a room.'
            elif self.is_active and not self.resident.is_active:
                errors['resident'] = 'Cannot allot a room to an inactive resident account.'

        if self.vacated_date and self.allotted_date:
            if self.vacated_date < self.allotted_date:
                errors['vacated_date'] = 'Vacated date cannot be before the allotted date.'

        if self.is_active and self.room_id:
            # Rule 1: Room must be active (not under maintenance).
            if not self.room.is_active:
                errors['room'] = (
                    f'Room {self.room.room_number} is currently inactive/under maintenance.'
                )
            else:
                # Rule 2: Block allotment if the room is already at full capacity.
                active_in_room = Allotment.objects.filter(
                    room=self.room,
                    is_active=True,
                )
                if self.pk:
                    active_in_room = active_in_room.exclude(pk=self.pk)

                occupied = active_in_room.count()
                if occupied >= self.room.capacity:
                    errors['room'] = (
                        f'Room {self.room.room_number} is already full '
                        f'({occupied}/{self.room.capacity} beds occupied). '
                        'Cannot allot.'
                    )

        # Rule 3: Block duplicate active allotment for the same resident.
        if self.is_active and self.resident_id:
            existing = Allotment.objects.filter(
                resident=self.resident,
                is_active=True,
            )
            if self.pk:
                existing = existing.exclude(pk=self.pk)
            if existing.exists():
                current_room = existing.select_related('room').first().room
                errors['resident'] = (
                    f'{self.resident.display_name} is already allotted to '
                    f'Room {current_room.room_number}. Vacate it first.'
                )

        if errors:
            raise ValidationError(errors)

    def vacate(self):
        """Mark this allotment as vacated using today's date (or allotted_date if future)."""
        self.is_active = False
        self.vacated_date = max(timezone.localdate(), self.allotted_date)
        self.save(update_fields=['is_active', 'vacated_date'])

    def __str__(self):
        state = 'Active' if self.is_active else 'Vacated'
        return f'{self.resident.display_name} -> Room {self.room.room_number} ({state})'
