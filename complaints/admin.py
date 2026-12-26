from django.contrib import admin

from .models import Complaint


@admin.register(Complaint)
class ComplaintAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'resident',
        'room',
        'category',
        'status',
        'assigned_to',
        'created_at',
    )
    list_filter = ('status', 'category')
    search_fields = (
        'description',
        'assigned_to',
        'resident__username',
        'resident__first_name',
        'room__room_number',
    )
