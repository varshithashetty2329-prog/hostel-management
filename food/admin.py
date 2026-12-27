from django.contrib import admin

from .models import MealPreference


@admin.register(MealPreference)
class MealPreferenceAdmin(admin.ModelAdmin):
    list_display = (
        'resident',
        'meal_date',
        'breakfast',
        'lunch',
        'dinner',
        'updated_at',
    )
    list_filter = ('meal_date', 'breakfast', 'lunch', 'dinner')
    search_fields = ('resident__first_name', 'resident__username', 'resident__phone')
