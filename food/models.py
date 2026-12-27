from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import models
from django.utils import timezone


# Always calculate meal dates and the 9 PM cutoff in India Standard Time.
IST = ZoneInfo('Asia/Kolkata')


def now_ist():
    """Return the current date and time converted to Asia/Kolkata (IST)."""
    return timezone.now().astimezone(IST)


def today_ist():
    """Return today's date in Asia/Kolkata."""
    return now_ist().date()


def tomorrow_ist():
    """Return tomorrow's date in Asia/Kolkata."""
    return today_ist() + timedelta(days=1)


def cutoff_for(meal_date):
    """Return the 9:00 PM IST cutoff datetime on the day before `meal_date`."""
    previous_day = meal_date - timedelta(days=1)
    return datetime(
        previous_day.year,
        previous_day.month,
        previous_day.day,
        21,
        0,
        0,
        tzinfo=IST,
    )


def is_meal_locked(meal_date, current_time=None):
    """Return True when current IST time is at or after 9:00 PM the previous day."""
    current = (current_time or timezone.now()).astimezone(IST)
    return current >= cutoff_for(meal_date)


class MealPreference(models.Model):
    """
    Stores a Student's Yes/No choice for Breakfast, Lunch, and Dinner on a date.
    - No row for a student/date counts as Yes for all three meals.
    - UniqueConstraint ensures one row per student per date.
    """

    resident = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='meal_preferences',
        limit_choices_to={'role': 'RESIDENT'},
    )
    meal_date = models.DateField()
    breakfast = models.BooleanField(default=True)
    lunch = models.BooleanField(default=True)
    dinner = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-meal_date', 'resident__first_name', 'resident__username']
        constraints = [
            models.UniqueConstraint(
                fields=['resident', 'meal_date'],
                name='unique_meal_preference_per_student_date',
            ),
        ]

    def __str__(self):
        b = 'Y' if self.breakfast else 'N'
        l = 'Y' if self.lunch else 'N'
        d = 'Y' if self.dinner else 'N'
        return f'{self.resident.display_name} - {self.meal_date} (B:{b} L:{l} D:{d})'
