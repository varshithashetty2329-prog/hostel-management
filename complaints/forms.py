from django import forms

from accounts.forms import _apply_bootstrap_classes

from .models import Complaint


class ComplaintCreateForm(forms.ModelForm):
    """Simple form used by a Student to raise a new complaint."""

    class Meta:
        model = Complaint
        fields = ['category', 'description']
        labels = {
            'category': 'Category',
            'description': 'Description',
        }
        help_texts = {
            'category': 'Pick the closest topic for your issue.',
            'description': 'Describe what happened and where.',
        }
        widgets = {
            'description': forms.Textarea(
                attrs={
                    'rows': 4,
                    'placeholder': 'Example: The ceiling fan in my room is not working.',
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_bootstrap_classes(self)


class ComplaintUpdateForm(forms.ModelForm):
    """Form used by the Warden to assign staff, add a remark, and change status."""

    class Meta:
        model = Complaint
        fields = ['status', 'assigned_to', 'admin_remarks']
        labels = {
            'status': 'Status',
            'assigned_to': 'Assigned staff name',
            'admin_remarks': 'Remark for student',
        }
        help_texts = {
            'assigned_to': 'Optional. Example: Ramesh (Electrician)',
            'admin_remarks': 'The student will see this message on their complaint page.',
        }
        widgets = {
            'assigned_to': forms.TextInput(attrs={'placeholder': 'e.g. Ramesh - Plumber'}),
            'admin_remarks': forms.Textarea(
                attrs={
                    'rows': 3,
                    'placeholder': 'Write an update or resolution note...',
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_bootstrap_classes(self)
