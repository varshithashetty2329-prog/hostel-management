from django.contrib.auth.models import AbstractUser
from django.db import models


class Batch(models.Model):
    """Represents a student batch (for example, '2025 Batch', '2026 Batch')."""

    name = models.CharField(max_length=60, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']
        verbose_name_plural = 'batches'

    def __str__(self):
        return self.name


class User(AbstractUser):
    """
    Custom User model for the Hostel/PG Management System.
    Extends Django's AbstractUser so we keep built-in password hashing,
    login sessions, and permissions while adding a single `role` field.
    """

    class Role(models.TextChoices):
        ADMIN = 'ADMIN', 'Warden'
        RESIDENT = 'RESIDENT', 'Student'
        SECURITY = 'SECURITY', 'Security'

    class ApprovalStatus(models.TextChoices):
        APPROVED = 'APPROVED', 'Approved'
        PENDING = 'PENDING', 'Pending'
        REJECTED = 'REJECTED', 'Rejected'

    role = models.CharField(
        max_length=15,
        choices=Role.choices,
        default=Role.RESIDENT,
        help_text='Determines which dashboard and modules this user can access.',
    )
    approval_status = models.CharField(
        max_length=15,
        choices=ApprovalStatus.choices,
        default=ApprovalStatus.APPROVED,
        help_text='Self sign-ups stay Pending until a Warden approves them.',
    )
    phone = models.CharField(max_length=15, blank=True)
    parent_name = models.CharField(
        max_length=150,
        blank=True,
        help_text='Parent or guardian name (used for students).',
    )
    guardian_phone = models.CharField(
        max_length=15,
        blank=True,
        help_text='Emergency contact number (used for residents).',
    )
    batch = models.ForeignKey(
        Batch,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='students',
        help_text='Student batch (assigned by Warden).',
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

    @property
    def label_with_username(self):
        """Return 'Full Name (@username)' for dropdowns and tables."""
        full = self.get_full_name().strip()
        if full:
            return f'{full} (@{self.username})'
        return f'@{self.username}'

    def __str__(self):
        return f'{self.display_name} ({self.get_role_display()})'
