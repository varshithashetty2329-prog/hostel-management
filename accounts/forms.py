from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from .models import User


def _apply_bootstrap_classes(form):
    """Add Bootstrap 5 classes to every visible widget in a form."""
    for field in form.fields.values():
        widget = field.widget
        if isinstance(widget, forms.CheckboxInput):
            widget.attrs['class'] = 'form-check-input'
        elif isinstance(widget, forms.Select):
            widget.attrs['class'] = 'form-select'
        else:
            existing = widget.attrs.get('class', '')
            widget.attrs['class'] = f'{existing} form-control'.strip()


def _split_full_name(full_name):
    """Split a full name into (first_name, last_name) for Django's User table."""
    parts = full_name.strip().split(None, 1)
    if not parts:
        return '', ''
    if len(parts) == 1:
        return parts[0], ''
    return parts[0], parts[1]


class LoginForm(AuthenticationForm):
    """Login form styled with Bootstrap 5."""

    username = forms.CharField(
        widget=forms.TextInput(
            attrs={'placeholder': 'Enter your username', 'autofocus': True}
        )
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={'placeholder': 'Enter your password'})
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_bootstrap_classes(self)


class CreateUserForm(UserCreationForm):
    """
    Simple Add Person form for Admin/Warden.
    Keeps only the essential fields: Full name, Username, Phone number,
    Role, Password, and Confirm password.
    Other database columns (email, guardian_phone) remain untouched in SQLite.
    """

    full_name = forms.CharField(
        max_length=250,
        required=True,
        label='Full name',
        help_text='Example: Ravi Kumar',
        widget=forms.TextInput(attrs={'placeholder': 'Enter full name'}),
    )

    class Meta:
        model = User
        fields = [
            'full_name',
            'username',
            'phone',
            'role',
            'password1',
            'password2',
        ]
        labels = {
            'username': 'Username',
            'phone': 'Phone number',
            'role': 'Role',
        }
        help_texts = {
            'username': 'Used to log in. No spaces.',
            'phone': '10-digit mobile number (optional).',
            'role': 'Choose Student, Security, or Warden.',
        }
        widgets = {
            'username': forms.TextInput(attrs={'placeholder': 'e.g. ravi2026'}),
            'phone': forms.TextInput(attrs={'placeholder': 'e.g. 9876543210'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Keep password help text short and easy to read.
        self.fields['password1'].label = 'Password'
        self.fields['password1'].help_text = (
            'At least 8 characters. Avoid common words or only numbers.'
        )
        self.fields['password1'].widget.attrs['placeholder'] = 'Create a password'

        self.fields['password2'].label = 'Confirm password'
        self.fields['password2'].help_text = 'Type the same password again.'
        self.fields['password2'].widget.attrs['placeholder'] = 'Re-enter password'

        self.fields['role'].initial = User.Role.RESIDENT
        _apply_bootstrap_classes(self)

    def save(self, commit=True):
        user = super().save(commit=False)
        first_name, last_name = _split_full_name(self.cleaned_data['full_name'])
        user.first_name = first_name
        user.last_name = last_name
        if commit:
            user.save()
        return user


class EditUserForm(forms.ModelForm):
    """Simple form used by Admin/Warden to edit an existing person."""

    full_name = forms.CharField(
        max_length=250,
        required=True,
        label='Full name',
        help_text='Example: Ravi Kumar',
        widget=forms.TextInput(attrs={'placeholder': 'Enter full name'}),
    )

    class Meta:
        model = User
        fields = [
            'full_name',
            'phone',
            'role',
            'is_active',
        ]
        labels = {
            'phone': 'Phone number',
            'is_active': 'Account is active (user can log in)',
        }
        help_texts = {
            'phone': '10-digit mobile number (optional).',
            'role': 'Choose Student, Security, or Warden.',
        }
        widgets = {
            'phone': forms.TextInput(attrs={'placeholder': 'e.g. 9876543210'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            self.fields['full_name'].initial = self.instance.get_full_name().strip()
        _apply_bootstrap_classes(self)

    def save(self, commit=True):
        user = super().save(commit=False)
        first_name, last_name = _split_full_name(self.cleaned_data['full_name'])
        user.first_name = first_name
        user.last_name = last_name
        if commit:
            user.save()
        return user
