from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import Batch, User


@admin.register(Batch)
class BatchAdmin(admin.ModelAdmin):
    list_display = ('name', 'created_at')
    search_fields = ('name',)


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    """Expose custom role and phone fields inside Django's built-in admin."""

    list_display = (
        'username',
        'first_name',
        'last_name',
        'role',
        'approval_status',
        'phone',
        'is_active',
    )
    list_filter = ('role', 'approval_status', 'is_active', 'is_staff')
    search_fields = ('username', 'first_name', 'last_name', 'phone', 'email')

    fieldsets = UserAdmin.fieldsets + (
        (
            'Hostel Profile',
            {'fields': ('role', 'approval_status', 'batch', 'phone', 'parent_name', 'guardian_phone')},
        ),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        (
            'Hostel Profile',
            {'fields': ('role', 'approval_status', 'batch', 'phone', 'parent_name', 'guardian_phone')},
        ),
    )
