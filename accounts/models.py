from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """
    Custom User model for the Hostel/PG Management System.
    Extends Django's AbstractUser so we keep built-in password hashing,
    login sessions, and permissions while adding a single `role` field.
    """

    class Role(models.TextChoices):
        ADMIN = 'ADMIN', 'Admin / Warden'
        RESIDENT = 'RESIDENT', 'Resident'
        SECURITY = 'SECURITY', 'Security'

    role = models.CharField(
        max_length=15,
        choices=Role.choices,
        default=Role.RESIDENT,
        help_text='Determines which dashboard and modules this user can access.',
    )
    phone = models.CharField(max_length=15, blank=True)
    guardian_phone = models.CharField(
        max_length=15,
        blank=True,
        help_text='Emergency contact number (used for residents).',
    )

    def save(self, *args, **kwargs):
        # Ensure accounts created via `createsuperuser` always get Admin/Warden role.
        if self.is_superuser:
            self.role = self.Role.ADMIN
        super().save(*args, **kwargs)

    @property
    def is_admin_role(self):
        return self.role == self.Role.ADMIN

    @property
    def is_resident(self):
        return self.role == self.Role.RESIDENT

    @property
    def is_security(self):
        return self.role == self.Role.SECURITY

    @property
    def display_name(self):
        """Return full name if set, otherwise fall back to username."""
        full = self.get_full_name().strip()
        return full if full else self.username

    def __str__(self):
        return f'{self.display_name} ({self.get_role_display()})'
