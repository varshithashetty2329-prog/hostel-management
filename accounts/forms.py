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


class LoginForm(AuthenticationForm):
    """Login form styled with Bootstrap 5."""

    username = forms.CharField(
        widget=forms.TextInput(
            attrs={'placeholder': 'Enter username', 'autofocus': True}
        )
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={'placeholder': 'Enter password'})
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_bootstrap_classes(self)


class CreateUserForm(UserCreationForm):
    """
    Form used by Admin/Warden to create Resident, Security, or Admin accounts.
    Residents cannot self-register.
    """

    first_name = forms.CharField(max_length=150, required=True)
    last_name = forms.CharField(max_length=150, required=True)
    email = forms.EmailField(required=False)

    class Meta:
        model = User
        fields = [
            'username',
            'first_name',
            'last_name',
            'email',
            'role',
            'phone',
            'guardian_phone',
            'password1',
            'password2',
        ]
        help_texts = {
            'guardian_phone': 'Optional for staff; recommended for residents.',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Default new accounts to Resident since that is the most common action.
        self.fields['role'].initial = User.Role.RESIDENT
        _apply_bootstrap_classes(self)


class EditUserForm(forms.ModelForm):
    """Form used by Admin/Warden to update user profile details and role."""

    first_name = forms.CharField(max_length=150, required=True)
    last_name = forms.CharField(max_length=150, required=True)

    class Meta:
        model = User
        fields = [
            'first_name',
            'last_name',
            'email',
            'role',
            'phone',
            'guardian_phone',
            'is_active',
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_bootstrap_classes(self)
