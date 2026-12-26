from django.contrib import admin

from .models import VisitorLog


@admin.register(VisitorLog)
class VisitorLogAdmin(admin.ModelAdmin):
    list_display = (
        'visitor_name',
        'visitor_phone',
        'resident',
        'purpose',
        'check_in_time',
        'check_out_time',
        'logged_by',
    )
    list_filter = ('check_in_time', 'check_out_time')
    search_fields = (
        'visitor_name',
        'visitor_phone',
        'purpose',
        'resident__first_name',
        'resident__username',
    )
