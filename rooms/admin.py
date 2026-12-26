from django.contrib import admin

from .models import Allotment, Room


@admin.register(Room)
class RoomAdmin(admin.ModelAdmin):
    list_display = (
        'room_number',
        'floor',
        'room_type',
        'capacity',
        'occupied_count',
        'monthly_rent',
        'is_active',
    )
    list_filter = ('room_type', 'is_active', 'floor')
    search_fields = ('room_number', 'floor')


@admin.register(Allotment)
class AllotmentAdmin(admin.ModelAdmin):
    list_display = (
        'resident',
        'room',
        'allotted_date',
        'vacated_date',
        'is_active',
    )
    list_filter = ('is_active', 'room')
    search_fields = ('resident__username', 'resident__first_name', 'room__room_number')
