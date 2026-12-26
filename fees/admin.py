from django.contrib import admin

from .models import Fee


@admin.register(Fee)
class FeeAdmin(admin.ModelAdmin):
    list_display = (
        'resident',
        'room',
        'month',
        'year',
        'base_amount',
        'late_fine',
        'due_date',
        'status',
        'receipt_number',
    )
    list_filter = ('status', 'year', 'month')
    search_fields = (
        'resident__username',
        'resident__first_name',
        'resident__phone',
        'room__room_number',
        'receipt_number',
    )
