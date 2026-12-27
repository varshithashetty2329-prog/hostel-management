from django.contrib import admin

from .models import AttendanceRecord


@admin.register(AttendanceRecord)
class AttendanceRecordAdmin(admin.ModelAdmin):
    list_display = (
        'resident',
        'date',
        'status',
        'punch_time',
        'source',
        'absent_email_sent_at',
    )
    list_filter = ('status', 'source', 'date')
    search_fields = ('resident__first_name', 'resident__phone', 'resident__username')
