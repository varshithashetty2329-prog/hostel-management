from datetime import timedelta

from django.contrib import messages
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from accounts.decorators import role_required
from accounts.models import User
from rooms.models import Allotment

from .models import MealPreference, cutoff_for, is_meal_locked, now_ist


def _eligible_allotments():
    """Return active allotments for approved, active students (the only ones counted)."""
    return (
        Allotment.objects.filter(
            is_active=True,
            resident__role=User.Role.RESIDENT,
            resident__is_active=True,
            resident__approval_status=User.ApprovalStatus.APPROVED,
        )
        .select_related('resident', 'room')
        .order_by('resident__first_name', 'resident__username')
    )


def _build_day_summary(target_date, eligible_list):
    """Build eating/skipping counts and skipping lists for one date (no answer = Yes)."""
    pref_map = {
        pref.resident_id: pref
        for pref in MealPreference.objects.filter(
            meal_date=target_date,
            resident_id__in=[a.resident_id for a in eligible_list],
        )
    }

    meals = {
        'breakfast': {'label': 'Breakfast', 'eating': 0, 'skipping': []},
        'lunch': {'label': 'Lunch', 'eating': 0, 'skipping': []},
        'dinner': {'label': 'Dinner', 'eating': 0, 'skipping': []},
    }

    for allotment in eligible_list:
        pref = pref_map.get(allotment.resident_id)
        entry = {
            'student': allotment.resident,
            'room_number': allotment.room.room_number,
        }
        # No saved answer counts as Yes.
        for key in ('breakfast', 'lunch', 'dinner'):
            will_eat = getattr(pref, key) if pref is not None else True
            if will_eat:
                meals[key]['eating'] += 1
            else:
                meals[key]['skipping'].append(entry)

    return {
        'date': target_date,
        'total_students': len(eligible_list),
        'meals': [meals['breakfast'], meals['lunch'], meals['dinner']],
    }


def _parse_yes_no(value):
    """Parse radio input ('yes' / 'no') strictly."""
    cleaned = (value or '').strip().lower()
    if cleaned == 'yes':
        return True
    if cleaned == 'no':
        return False
    return None


@role_required(User.Role.ADMIN)
def food_summary(request):
    """Warden view showing Today's and Tomorrow's meal counts and who is skipping."""
    current_ist = now_ist()
    today = current_ist.date()
    tomorrow = today + timedelta(days=1)

    eligible_list = list(_eligible_allotments())
    today_summary = _build_day_summary(today, eligible_list)
    tomorrow_summary = _build_day_summary(tomorrow, eligible_list)

    context = {
        'current_ist': current_ist,
        'today_summary': today_summary,
        'tomorrow_summary': tomorrow_summary,
        'tomorrow_locked': is_meal_locked(tomorrow, current_ist),
        'tomorrow_cutoff': cutoff_for(tomorrow),
    }
    return render(request, 'food/food_summary.html', context)


@role_required(User.Role.RESIDENT)
@require_POST
def save_tomorrow_meals(request):
    """
    Save the logged-in Student's Breakfast/Lunch/Dinner choices for TOMORROW.
    - Strictly enforces the 9:00 PM IST cutoff on the server.
    - Only approved, active students with an active room can submit.
    - Always saves for `request.user` and tomorrow (ignores any tampered fields).
    """
    current_ist = now_ist()
    tomorrow = current_ist.date() + timedelta(days=1)

    if is_meal_locked(tomorrow, current_ist):
        messages.error(
            request,
            "Tomorrow's meal choices are locked after 9:00 PM IST.",
        )
        return redirect('accounts:resident_dashboard')

    has_active_room = (
        request.user.approval_status == User.ApprovalStatus.APPROVED
        and request.user.is_active
        and Allotment.objects.filter(resident=request.user, is_active=True).exists()
    )
    if not has_active_room:
        messages.error(
            request,
            'Food Count is available only after you are assigned a room.',
        )
        return redirect('accounts:resident_dashboard')

    breakfast = _parse_yes_no(request.POST.get('breakfast'))
    lunch = _parse_yes_no(request.POST.get('lunch'))
    dinner = _parse_yes_no(request.POST.get('dinner'))
    if None in (breakfast, lunch, dinner):
        messages.error(
            request,
            'Please choose Yes or No for Breakfast, Lunch, and Dinner.',
        )
        return redirect('accounts:resident_dashboard')

    MealPreference.objects.update_or_create(
        resident=request.user,
        meal_date=tomorrow,
        defaults={
            'breakfast': breakfast,
            'lunch': lunch,
            'dinner': dinner,
        },
    )
    messages.success(
        request,
        f"Saved your meal choices for tomorrow ({tomorrow.strftime('%d %b %Y')}).",
    )
    return redirect('accounts:resident_dashboard')
