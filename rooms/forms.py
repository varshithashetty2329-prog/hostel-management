from django import forms
from django.db.models import Count, Q

from accounts.forms import _apply_bootstrap_classes
from accounts.models import User

from .models import Allotment, Room


class RoomForm(forms.ModelForm):
    """Form used by Admin/Warden to create or update hostel rooms."""

    class Meta:
        model = Room
        fields = [
            'room_number',
            'floor',
            'room_type',
            'capacity',
            'monthly_rent',
            'is_active',
        ]
        labels = {
            'room_number': 'Room number',
            'room_type': 'Room type',
            'capacity': 'Total beds',
            'monthly_rent': 'Monthly rent (per bed)',
            'is_active': 'Room is open for bookings',
        }
        help_texts = {
            'room_number': 'Example: 101 or A-12',
            'floor': 'Example: Ground, 1st Floor (optional)',
            'capacity': 'Maximum students allowed in this room.',
            'monthly_rent': 'Amount in INR charged each month.',
            'is_active': 'Uncheck if the room is under repair or closed.',
        }
        widgets = {
            'room_number': forms.TextInput(attrs={'placeholder': 'e.g. 101'}),
            'floor': forms.TextInput(attrs={'placeholder': 'e.g. 1st Floor'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_bootstrap_classes(self)


class RoomChoiceField(forms.ModelChoiceField):
    """Shows live occupancy and a FULL label next to each room option."""

    def label_from_instance(self, obj):
        occupied = obj.occupied_count
        status = 'FULL' if occupied >= obj.capacity else f'{obj.capacity - occupied} free'
        return (
            f'Room {obj.room_number} - {obj.get_room_type_display()} '
            f'({occupied}/{obj.capacity} occupied, {status})'
        )


class ResidentChoiceField(forms.ModelChoiceField):
    """Shows residents by full name with their username."""

    def label_from_instance(self, obj):
        return obj.label_with_username


class AllotmentForm(forms.ModelForm):
    """
    Form used by Admin/Warden to allot a resident to a room.
    Full rooms stay visible with a FULL label so the server-side blocking rule
    is easy to understand and demonstrate during testing/viva.
    """

    room = RoomChoiceField(
        queryset=Room.objects.none(),
        empty_label='Choose a room',
        help_text='Rooms marked FULL cannot be booked.',
    )
    resident = ResidentChoiceField(
        queryset=User.objects.none(),
        label='Student',
        empty_label='Choose a student',
        help_text='Only active students without a room are listed.',
    )

    class Meta:
        model = Allotment
        fields = ['room', 'resident', 'allotted_date']
        labels = {
            'allotted_date': 'Move-in date',
        }
        widgets = {
            'allotted_date': forms.DateInput(attrs={'type': 'date'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # Include all active rooms with live occupancy counts.
        self.fields['room'].queryset = Room.objects.filter(
            is_active=True
        ).annotate(
            active_occupants=Count('allotments', filter=Q(allotments__is_active=True))
        ).order_by('room_number')

        # Only show active residents who do not currently have an active room.
        busy_resident_ids = Allotment.objects.filter(
            is_active=True
        ).values_list('resident_id', flat=True)
        self.fields['resident'].queryset = User.objects.filter(
            role=User.Role.RESIDENT,
            is_active=True,
            approval_status=User.ApprovalStatus.APPROVED,
        ).exclude(pk__in=busy_resident_ids).order_by('first_name', 'username')

        _apply_bootstrap_classes(self)
