from django import forms

from accounts.forms import _apply_bootstrap_classes
from accounts.models import User
from rooms.models import Allotment

from .models import VisitorLog


class StudentRoomChoiceField(forms.ModelChoiceField):
    """Shows student name, username, and room number without exposing private data."""

    def __init__(self, *args, room_map=None, **kwargs):
        self.room_map = room_map or {}
        super().__init__(*args, **kwargs)

    def label_from_instance(self, obj):
        room_no = self.room_map.get(obj.pk)
        if room_no:
            return f'{obj.label_with_username} - Room {room_no}'
        return f'{obj.label_with_username} (No room)'


class VisitorCheckInForm(forms.ModelForm):
    """
    Simple form used by Security to log a visitor arriving.
    The check-in time is saved automatically on submit.
    """

    resident = StudentRoomChoiceField(
        queryset=User.objects.none(),
        label='Student being visited',
        empty_label='Choose a student',
        help_text='Select the student this visitor came to meet.',
    )

    class Meta:
        model = VisitorLog
        fields = ['visitor_name', 'visitor_phone', 'purpose', 'resident']
        labels = {
            'visitor_name': 'Visitor name',
            'visitor_phone': 'Visitor mobile number',
            'purpose': 'Purpose of visit',
        }
        widgets = {
            'visitor_name': forms.TextInput(
                attrs={'placeholder': "Enter visitor's full name", 'autofocus': True}
            ),
            'visitor_phone': forms.TextInput(
                attrs={'placeholder': 'e.g. 9876543210', 'inputmode': 'tel'}
            ),
            'purpose': forms.TextInput(
                attrs={'placeholder': 'e.g. Parent visit, Delivery, Study'}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Build {student_id: room_number} in one query to avoid N+1 lookups.
        room_map = dict(
            Allotment.objects.filter(is_active=True).values_list(
                'resident_id', 'room__room_number'
            )
        )
        self.fields['resident'].room_map = room_map
        self.fields['resident'].queryset = User.objects.filter(
            role=User.Role.RESIDENT,
            is_active=True,
            approval_status=User.ApprovalStatus.APPROVED,
        ).order_by('first_name', 'username')
        _apply_bootstrap_classes(self)
