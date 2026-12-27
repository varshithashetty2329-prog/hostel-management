from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.shortcuts import render
from django.utils import timezone

from accounts.decorators import role_required
from accounts.models import User
from complaints.models import Complaint
from fees.models import MONTH_CHOICES, Fee
from rooms.models import Allotment, Room
from visitors.models import VisitorLog


@role_required(User.Role.ADMIN)
def report_summary(request):
    """
    Single-page printable summary report for the Warden only.
    Covers Occupancy, Fees (with unpaid student list), Complaints, and Visitors.
    """
    today = timezone.localdate()
    generated_at = timezone.now()

    # Optional month/year filter for the Fees section.
    month_filter = request.GET.get('month', '').strip()
    year_filter = request.GET.get('year', '').strip()

    # --- 1. Occupancy ---
    active_rooms_qs = (
        Room.objects.filter(is_active=True)
        .annotate(
            active_occupants=Count(
                'allotments', filter=Q(allotments__is_active=True)
            )
        )
        .order_by('room_number')
    )
    total_rooms = active_rooms_qs.count()
    total_beds = active_rooms_qs.aggregate(total=Sum('capacity'))['total'] or 0
    filled_beds = Allotment.objects.filter(
        is_active=True, room__is_active=True
    ).count()
    vacant_beds = max(total_beds - filled_beds, 0)
    occupancy_percent = round((filled_beds / total_beds) * 100) if total_beds else 0

    # --- 2. Fees ---
    fees_qs = Fee.objects.select_related('resident', 'room')
    if month_filter.isdigit() and 1 <= int(month_filter) <= 12:
        fees_qs = fees_qs.filter(month=int(month_filter))
    else:
        month_filter = ''

    if year_filter.isdigit():
        fees_qs = fees_qs.filter(year=int(year_filter))
    else:
        year_filter = ''

    paid_fees = fees_qs.filter(status=Fee.Status.PAID)
    unpaid_fees = list(
        fees_qs.filter(
            status__in=[Fee.Status.PENDING, Fee.Status.WAITING]
        ).order_by('due_date', 'resident__first_name')
    )

    fees_collected = sum((f.total_paid for f in paid_fees), Decimal('0.00'))
    fees_pending = sum(
        (f.base_amount for f in unpaid_fees if f.due_date >= today),
        Decimal('0.00'),
    )
    fees_overdue = sum(
        (f.base_amount + f.late_fine for f in unpaid_fees if f.due_date < today),
        Decimal('0.00'),
    )

    available_years = sorted(
        set(Fee.objects.values_list('year', flat=True)) | {today.year},
        reverse=True,
    )

    # --- 3. Complaints ---
    open_complaints_count = Complaint.objects.filter(
        status=Complaint.Status.OPEN
    ).count()
    in_progress_complaints_count = Complaint.objects.filter(
        status=Complaint.Status.IN_PROGRESS
    ).count()
    resolved_complaints_count = Complaint.objects.filter(
        status=Complaint.Status.RESOLVED
    ).count()
    unresolved_complaints = Complaint.objects.filter(
        status__in=[Complaint.Status.OPEN, Complaint.Status.IN_PROGRESS]
    ).select_related('resident', 'room')

    # --- 4. Visitors ---
    visitors_today_count = VisitorLog.objects.filter(
        check_in_time__date=today
    ).count()
    visitors_inside_logs = list(
        VisitorLog.objects.filter(check_out_time__isnull=True)
        .select_related('resident')
        .order_by('-check_in_time')
    )
    room_map = dict(
        Allotment.objects.filter(is_active=True).values_list(
            'resident_id', 'room__room_number'
        )
    )
    for log in visitors_inside_logs:
        log.student_room_number = room_map.get(log.resident_id)

    context = {
        'generated_at': generated_at,
        # Occupancy
        'rooms': active_rooms_qs,
        'total_rooms': total_rooms,
        'total_beds': total_beds,
        'filled_beds': filled_beds,
        'vacant_beds': vacant_beds,
        'occupancy_percent': occupancy_percent,
        # Fees
        'month_filter': month_filter,
        'year_filter': year_filter,
        'month_choices': MONTH_CHOICES,
        'available_years': available_years,
        'fees_collected': fees_collected,
        'fees_pending': fees_pending,
        'fees_overdue': fees_overdue,
        'unpaid_fees': unpaid_fees,
        # Complaints
        'open_complaints_count': open_complaints_count,
        'in_progress_complaints_count': in_progress_complaints_count,
        'resolved_complaints_count': resolved_complaints_count,
        'unresolved_complaints': unresolved_complaints,
        # Visitors
        'visitors_today_count': visitors_today_count,
        'visitors_inside_count': len(visitors_inside_logs),
        'visitors_inside_logs': visitors_inside_logs,
    }
    return render(request, 'reports/report_summary.html', context)
