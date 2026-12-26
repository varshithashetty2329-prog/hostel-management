from django import forms
from django.contrib.auth import authenticate
from django.contrib.auth.forms import UserCreationForm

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


class RoleLoginMixin:
    """Shared validation checking that an authenticated user matches the login page."""

    expected_role = None

    def _wrong_role_message(self, user):
        login_label_map = {
            User.Role.RESIDENT: 'Student Login',
            User.Role.ADMIN: 'Warden Login',
            User.Role.SECURITY: 'Security Login',
        }
        correct_page = login_label_map.get(user.role, 'the correct login page')
        return (
            f'This is a {user.get_role_display()} account. '
            f'Please go back and use {correct_page}.'
        )

    def get_user(self):
        return getattr(self, 'user_cache', None)


class StudentLoginForm(RoleLoginMixin, forms.Form):
    """Student login using Mobile number and password via Django authenticate()."""

    expected_role = User.Role.RESIDENT

    phone = forms.CharField(
        max_length=15,
        label='Mobile number',
        widget=forms.TextInput(
            attrs={
                'placeholder': 'Enter your mobile number',
                'autofocus': True,
                'inputmode': 'tel',
            }
        ),
    )
    password = forms.CharField(
        label='Password',
        widget=forms.PasswordInput(attrs={'placeholder': 'Enter your password'}),
    )

    def __init__(self, request=None, *args, **kwargs):
        self.request = request
        self.user_cache = None
        super().__init__(*args, **kwargs)
        _apply_bootstrap_classes(self)

    def clean(self):
        cleaned_data = super().clean()
        phone = (cleaned_data.get('phone') or '').strip()
        password = cleaned_data.get('password')

        if not phone or not password:
            return cleaned_data

        # Look up matching accounts by phone number and verify via Django authenticate().
        # Check Student accounts first so role matching is unambiguous.
        candidates = list(
            User.objects.filter(phone=phone).order_by('id')
        )
        candidates.sort(key=lambda u: 0 if u.role == self.expected_role else 1)

        matched_user = None
        for candidate in candidates:
            authed = authenticate(
                self.request,
                username=candidate.username,
                password=password,
            )
            if authed is not None:
                matched_user = authed
                break

        if matched_user is None:
            raise forms.ValidationError(
                'Invalid mobile number or password. Please try again.'
            )

        if matched_user.role != self.expected_role:
            raise forms.ValidationError(self._wrong_role_message(matched_user))

        self.user_cache = matched_user
        return cleaned_data


class StaffLoginForm(RoleLoginMixin, forms.Form):
    """Warden and Security login using username and password via Django authenticate()."""

    username = forms.CharField(
        max_length=150,
        label='Username',
        widget=forms.TextInput(
            attrs={'placeholder': 'Enter your username', 'autofocus': True}
        ),
    )
    password = forms.CharField(
        label='Password',
        widget=forms.PasswordInput(attrs={'placeholder': 'Enter your password'}),
    )

    def __init__(self, request=None, expected_role=None, *args, **kwargs):
        self.request = request
        self.expected_role = expected_role
        self.user_cache = None
        super().__init__(*args, **kwargs)
        _apply_bootstrap_classes(self)

    def clean(self):
        cleaned_data = super().clean()
        username = (cleaned_data.get('username') or '').strip()
        password = cleaned_data.get('password')

        if not username or not password:
            return cleaned_data

        matched_user = authenticate(
            self.request,
            username=username,
            password=password,
        )
        if matched_user is None:
            raise forms.ValidationError(
                'Invalid username or password. Please try again.'
            )

        if self.expected_role and matched_user.role != self.expected_role:
            raise forms.ValidationError(self._wrong_role_message(matched_user))

        self.user_cache = matched_user
        return cleaned_data


class CreateUserForm(UserCreationForm):
    """
    Simple Add Person form for Warden.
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
            'username': 'Used by Warden/Security to log in. No spaces.',
            'phone': 'Students use this mobile number to log in.',
            'role': 'Choose Student, Security, or Warden.',
        }
        widgets = {
            'username': forms.TextInput(attrs={'placeholder': 'e.g. ravi2026'}),
            'phone': forms.TextInput(attrs={'placeholder': 'e.g. 9876543210'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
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

    def clean(self):
        cleaned_data = super().clean()
        role = cleaned_data.get('role')
        phone = (cleaned_data.get('phone') or '').strip()
        cleaned_data['phone'] = phone

        if role == User.Role.RESIDENT:
            if not phone:
                self.add_error(
                    'phone',
                    'Mobile number is required for Student accounts so they can log in.',
                )
            elif User.objects.filter(role=User.Role.RESIDENT, phone=phone).exists():
                self.add_error(
                    'phone',
                    'Another student already uses this mobile number.',
                )
        return cleaned_data

    def save(self, commit=True):
        user = super().save(commit=False)
        first_name, last_name = _split_full_name(self.cleaned_data['full_name'])
        user.first_name = first_name
        user.last_name = last_name
        user.phone = (self.cleaned_data.get('phone') or '').strip()
        if commit:
            user.save()
        return user


class EditUserForm(forms.ModelForm):
    """Simple form used by Warden to edit an existing person."""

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
            'phone': 'Students use this mobile number to log in.',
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

    def clean(self):
        cleaned_data = super().clean()
        role = cleaned_data.get('role')
        phone = (cleaned_data.get('phone') or '').strip()
        cleaned_data['phone'] = phone

        if role == User.Role.RESIDENT:
            if not phone:
                self.add_error(
                    'phone',
                    'Mobile number is required for Student accounts so they can log in.',
                )
            elif (
                User.objects.filter(role=User.Role.RESIDENT, phone=phone)
                .exclude(pk=self.instance.pk)
                .exists()
            ):
                self.add_error(
                    'phone',
                    'Another student already uses this mobile number.',
                )
        return cleaned_data

    def save(self, commit=True):
        user = super().save(commit=False)
        first_name, last_name = _split_full_name(self.cleaned_data['full_name'])
        user.first_name = first_name
        user.last_name = last_name
        user.phone = (self.cleaned_data.get('phone') or '').strip()
        if commit:
            user.save()
        return user
