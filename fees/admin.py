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
        'payment_method',
        'payment_reference',
        'receipt_number',
    )
    list_filter = ('status', 'payment_method', 'year', 'month')
    search_fields = (
        'resident__username',
        'resident__first_name',
        'resident__phone',
        'room__room_number',
        'payment_reference',
        'receipt_number',
    )
