from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.decorators import role_required
from accounts.models import User
from rooms.models import Allotment

from .forms import VisitorCheckInForm
from .models import VisitorLog


def _attach_room_numbers(logs):
    """Attach each student's current room number to visitor rows in one query."""
    room_map = dict(
        Allotment.objects.filter(is_active=True).values_list(
            'resident_id', 'room__room_number'
        )
    )
    for log in logs:
        log.student_room_number = room_map.get(log.resident_id)
    return logs


@role_required(User.Role.SECURITY, User.Role.ADMIN)
def visitor_list(request):
    """
    Visitor log for Security and Warden.
    - Security sees "+ Add Visitor" and "Check Out" buttons.
    - Warden has read & search access across all visitors.
    """
    today = timezone.localdate()
    status_filter = request.GET.get('status', '').strip().lower()
    query = request.GET.get('q', '').strip()

    logs = VisitorLog.objects.select_related('resident', 'logged_by')

    inside_count = VisitorLog.objects.filter(check_out_time__isnull=True).count()
    today_count = VisitorLog.objects.filter(check_in_time__date=today).count()
    total_count = VisitorLog.objects.count()

    if status_filter == 'inside':
        logs = logs.filter(check_out_time__isnull=True)
    elif status_filter == 'out':
        logs = logs.filter(check_out_time__isnull=False)
    elif status_filter == 'today':
        logs = logs.filter(check_in_time__date=today)
    else:
        status_filter = ''

    if query:
        matching_room_student_ids = Allotment.objects.filter(
            is_active=True,
            room__room_number__icontains=query,
        ).values_list('resident_id', flat=True)
        logs = logs.filter(
            Q(visitor_name__icontains=query)
            | Q(visitor_phone__icontains=query)
            | Q(purpose__icontains=query)
            | Q(resident__first_name__icontains=query)
            | Q(resident__last_name__icontains=query)
            | Q(resident__username__icontains=query)
            | Q(resident__phone__icontains=query)
            | Q(resident_id__in=matching_room_student_ids)
        )

    logs = _attach_room_numbers(list(logs))

    context = {
        'logs': logs,
        'status_filter': status_filter,
        'query': query,
        'inside_count': inside_count,
        'today_count': today_count,
        'total_count': total_count,
    }
    return render(request, 'visitors/visitor_list.html', context)


@role_required(User.Role.SECURITY)
def visitor_create(request):
    """Security-only view to add a visitor; check-in time is saved automatically."""
    form = VisitorCheckInForm(request.POST or None)
    has_students = form.fields['resident'].queryset.exists()

    if request.method == 'POST' and form.is_valid():
        log = form.save(commit=False)
        log.logged_by = request.user
        log.check_in_time = timezone.now()
        log.save()
        messages.success(
            request,
            f'Visitor "{log.visitor_name}" checked in for {log.resident.display_name}.',
        )
        return redirect('visitors:visitor_list')

    return render(
        request,
        'visitors/visitor_form.html',
        {'form': form, 'has_students': has_students},
    )


@role_required(User.Role.SECURITY)
@require_POST
def visitor_checkout(request, pk):
    """Security-only action to record a visitor's check-out time."""
    log = get_object_or_404(VisitorLog, pk=pk)
    if not log.is_inside:
        messages.info(request, f'Visitor "{log.visitor_name}" is already checked out.')
    else:
        log.check_out()
        messages.success(request, f'Visitor "{log.visitor_name}" checked out.')

    next_url = request.POST.get('next', '')
    if next_url == 'security_dashboard':
        return redirect('accounts:security_dashboard')
    return redirect('visitors:visitor_list')


@role_required(User.Role.RESIDENT)
def my_visitors(request):
    """
    Read-only view for Students showing strictly their own visitors.
    Other students' visitors are never queried or displayed.
    """
    logs = VisitorLog.objects.filter(
        resident=request.user
    ).select_related('logged_by')
    return render(request, 'visitors/my_visitors.html', {'logs': logs})
