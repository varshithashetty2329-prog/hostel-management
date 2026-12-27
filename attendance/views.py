import csv
from datetime import date

from django.conf import settings
from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.decorators import role_required
from accounts.models import User
from food.models import today_ist
from rooms.models import Allotment

from .forms import CsvUploadForm, FetchApiForm
from .models import AttendanceRecord
from .services import (
    eligible_student_allotments,
    fetch_api_attendance,
    import_csv_attendance,
    send_absent_emails_for_date,
)


def _parse_selected_date(raw_date):
    text = (raw_date or '').strip()
    if text:
        try:
            return date.fromisoformat(text)
        except ValueError:
            pass
    return today_ist()


@role_required(User.Role.ADMIN)
def attendance_list(request):
    """Warden view showing Present/Absent by date, CSV upload, API/Demo fetch, and email button."""
    selected_date = _parse_selected_date(request.GET.get('date'))
    records = list(
        AttendanceRecord.objects.filter(date=selected_date).select_related('resident')
    )
    room_map = dict(
        Allotment.objects.filter(is_active=True).values_list(
            'resident_id', 'room__room_number'
        )
    )
    for rec in records:
        rec.student_room_number = room_map.get(rec.resident_id)

    present_count = sum(1 for r in records if r.is_present)
    absent_count = sum(1 for r in records if r.is_absent)
    emails_sent_count = sum(1 for r in records if r.email_sent)
    has_demo_data = any(r.is_demo for r in records)
    unsent_absent_with_email = sum(
        1
        for r in records
        if r.is_absent and not r.email_sent and not r.is_demo and r.resident.email
    )

    csv_form = CsvUploadForm()
    api_form = FetchApiForm(initial={'date': selected_date})

    api_configured = bool((getattr(settings, 'BIOMETRIC_API_URL', '') or '').strip())
    smtp_configured = bool((getattr(settings, 'EMAIL_HOST', '') or '').strip())

    context = {
        'selected_date': selected_date,
        'records': records,
        'present_count': present_count,
        'absent_count': absent_count,
        'emails_sent_count': emails_sent_count,
        'has_demo_data': has_demo_data,
        'unsent_absent_with_email': unsent_absent_with_email,
        'csv_form': csv_form,
        'api_form': api_form,
        'api_configured': api_configured,
        'smtp_configured': smtp_configured,
    }
    return render(request, 'attendance/attendance_list.html', context)


@role_required(User.Role.ADMIN)
@require_POST
def upload_csv(request):
    """Upload a CSV file (mobile_number, date, punch_time) to record attendance."""
    form = CsvUploadForm(request.POST, request.FILES)
    if not form.is_valid():
        messages.error(request, 'Please choose a valid CSV file.')
        return redirect('attendance:list')

    uploaded = form.cleaned_data['csv_file']
    try:
        result = import_csv_attendance(uploaded)
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect('attendance:list')

    msg = (
        f"CSV imported: {result['present_count']} present, "
        f"{result['absent_count']} absent."
    )
    if result['unknown_count']:
        msg += f" {result['unknown_count']} unknown mobile number(s) skipped."
    if result['bad_rows']:
        msg += f" {result['bad_rows']} invalid row(s) skipped."
    messages.success(request, msg)

    target_date = result['dates'][-1].isoformat()
    return redirect(f"{reverse('attendance:list')}?date={target_date}")


@role_required(User.Role.ADMIN)
@require_POST
def fetch_api(request):
    """Fetch attendance from BIOMETRIC_API_URL, or run DEMO mode if blank."""
    form = FetchApiForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Please pick a valid date.')
        return redirect('attendance:list')

    target_date = form.cleaned_data['date']
    try:
        result = fetch_api_attendance(target_date)
    except RuntimeError as exc:
        messages.error(
            request,
            f'{exc} No one was marked absent.',
        )
        return redirect(f"{reverse('attendance:list')}?date={target_date.isoformat()}")

    if result['mode'] == 'DEMO':
        messages.warning(
            request,
            f"DEMO MODE: No BIOMETRIC_API_URL is set. Saved demo attendance for "
            f"{target_date.strftime('%d %b %Y')} "
            f"({result['present_count']} present, {result['absent_count']} absent). "
            f"Absent emails are disabled for demo data.",
        )
    else:
        messages.success(
            request,
            f"Fetched from Biometric API for {target_date.strftime('%d %b %Y')}: "
            f"{result['present_count']} present, {result['absent_count']} absent.",
        )
    return redirect(f"{reverse('attendance:list')}?date={target_date.isoformat()}")


@role_required(User.Role.ADMIN)
@require_POST
def send_absent_emails(request):
    """Send absent alert emails once per student per date (never for DEMO data)."""
    target_date = _parse_selected_date(request.POST.get('date'))
    try:
        result = send_absent_emails_for_date(target_date)
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect(f"{reverse('attendance:list')}?date={target_date.isoformat()}")

    if result['sent_count'] == 0 and result['failed_count'] == 0:
        if result['skipped_no_email']:
            messages.warning(
                request,
                f"No emails sent. {result['skipped_no_email']} absent student(s) "
                "have no email address on file.",
            )
        else:
            messages.info(
                request,
                'No new absent emails to send (already sent or no absent students).',
            )
    else:
        msg = f"Sent {result['sent_count']} absent email(s)."
        if result['skipped_no_email']:
            msg += f" Skipped {result['skipped_no_email']} without email."
        if result['failed_count']:
            msg += f" Failed to send {result['failed_count']}."
        messages.success(request, msg)

    return redirect(f"{reverse('attendance:list')}?date={target_date.isoformat()}")


@role_required(User.Role.ADMIN)
def download_sample_csv(request):
    """Download a ready-to-use sample CSV pre-filled with an eligible student when available."""
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="sample_attendance.csv"'
    writer = csv.writer(response)
    writer.writerow(['mobile_number', 'date', 'punch_time'])

    today_str = today_ist().isoformat()
    first = eligible_student_allotments().first()
    if first:
        mobile = first.resident.phone or first.resident.username
        writer.writerow([mobile, today_str, '08:45'])
    else:
        writer.writerow(['9876543210', today_str, '08:45'])
        writer.writerow(['9123456789', today_str, '09:05:30'])
    return response


@role_required(User.Role.RESIDENT)
def my_attendance(request):
    """Student-only view showing strictly their own attendance records."""
    records = AttendanceRecord.objects.filter(resident=request.user)
    present_count = records.filter(status=AttendanceRecord.Status.PRESENT).count()
    absent_count = records.filter(status=AttendanceRecord.Status.ABSENT).count()

    context = {
        'records': records,
        'present_count': present_count,
        'absent_count': absent_count,
    }
    return render(request, 'attendance/my_attendance.html', context)
