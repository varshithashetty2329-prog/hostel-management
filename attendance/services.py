import csv
import io
import json
from datetime import date, time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from rooms.models import Allotment

from .models import AttendanceRecord


def eligible_student_allotments():
    """Return active allotments for approved, active students."""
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


def _parse_date(raw_value):
    text = (raw_value or '').strip()
    return date.fromisoformat(text)


def _parse_time(raw_value):
    text = (raw_value or '').strip()
    if not text:
        return None
    parts = text.split(':')
    if len(parts) == 2:
        return time(int(parts[0]), int(parts[1]))
    if len(parts) == 3:
        return time(int(parts[0]), int(parts[1]), int(parts[2]))
    raise ValueError('Invalid time format')


def _build_student_lookup(allotments):
    """Map mobile number and username to eligible User objects."""
    lookup = {}
    for allotment in allotments:
        user = allotment.resident
        if user.phone:
            lookup[user.phone.strip()] = user
        lookup[user.username.strip()] = user
    return lookup


def _save_attendance_batch(punches_by_date, source):
    """
    Upsert Present records for punched students and Absent for remaining
    eligible students on each date. Never creates duplicates and never
    overwrites an existing Present record with Absent.
    """
    allotments = list(eligible_student_allotments())
    student_lookup = _build_student_lookup(allotments)
    eligible_users = [a.resident for a in allotments]

    present_count = 0
    absent_count = 0
    unknown_mobiles = set()

    with transaction.atomic():
        for target_date, punch_list in punches_by_date.items():
            punched_user_ids = set()

            for mobile, punch_time in punch_list:
                student = student_lookup.get(mobile)
                if student is None:
                    unknown_mobiles.add(mobile)
                    continue

                punched_user_ids.add(student.pk)
                existing = AttendanceRecord.objects.filter(
                    resident=student,
                    date=target_date,
                ).first()
                if existing is None:
                    AttendanceRecord.objects.create(
                        resident=student,
                        date=target_date,
                        status=AttendanceRecord.Status.PRESENT,
                        punch_time=punch_time,
                        source=source,
                    )
                else:
                    existing.status = AttendanceRecord.Status.PRESENT
                    existing.punch_time = punch_time or existing.punch_time
                    existing.source = source
                    existing.save(update_fields=['status', 'punch_time', 'source', 'updated_at'])
                present_count += 1

            # Mark remaining eligible students Absent for this date (without overwriting Present).
            for student in eligible_users:
                if student.pk in punched_user_ids:
                    continue
                existing = AttendanceRecord.objects.filter(
                    resident=student,
                    date=target_date,
                ).first()
                if existing is None:
                    AttendanceRecord.objects.create(
                        resident=student,
                        date=target_date,
                        status=AttendanceRecord.Status.ABSENT,
                        punch_time=None,
                        source=source,
                    )
                    absent_count += 1
                elif existing.status != AttendanceRecord.Status.PRESENT:
                    existing.status = AttendanceRecord.Status.ABSENT
                    existing.punch_time = None
                    existing.source = source
                    existing.save(update_fields=['status', 'punch_time', 'source', 'updated_at'])
                    absent_count += 1

    return {
        'dates': sorted(punches_by_date.keys()),
        'present_count': present_count,
        'absent_count': absent_count,
        'unknown_count': len(unknown_mobiles),
    }


def import_csv_attendance(uploaded_file):
    """Parse an uploaded CSV (mobile_number, date, punch_time) and save attendance."""
    raw_bytes = uploaded_file.read()
    try:
        text = raw_bytes.decode('utf-8-sig')
    except UnicodeDecodeError as exc:
        raise ValueError('CSV file must be UTF-8 encoded text.') from exc

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValueError('CSV file is empty.')

    normalized_headers = [h.strip().lower() for h in reader.fieldnames if h]
    required = {'mobile_number', 'date', 'punch_time'}
    if not required.issubset(set(normalized_headers)):
        raise ValueError(
            'CSV header must include: mobile_number, date, punch_time.'
        )

    punches_by_date = {}
    bad_rows = 0
    for row in reader:
        clean_row = {(k or '').strip().lower(): (v or '').strip() for k, v in row.items()}
        mobile = clean_row.get('mobile_number', '')
        raw_date = clean_row.get('date', '')
        raw_time = clean_row.get('punch_time', '')
        if not mobile and not raw_date and not raw_time:
            continue
        try:
            if not mobile:
                raise ValueError('Missing mobile number')
            parsed_date = _parse_date(raw_date)
            parsed_time = _parse_time(raw_time)
        except ValueError:
            bad_rows += 1
            continue

        punches_by_date.setdefault(parsed_date, []).append((mobile, parsed_time))

    if not punches_by_date:
        raise ValueError('No valid attendance rows found in the CSV file.')

    result = _save_attendance_batch(punches_by_date, AttendanceRecord.Source.CSV)
    result['bad_rows'] = bad_rows
    return result


def fetch_api_attendance(target_date):
    """
    Fetch biometric attendance for `target_date`.
    - If BIOMETRIC_API_URL is blank -> clearly labelled DEMO mode.
    - If API fails -> raise RuntimeError and DO NOT mark anyone absent.
    """
    api_url = (getattr(settings, 'BIOMETRIC_API_URL', '') or '').strip()
    api_key = (getattr(settings, 'BIOMETRIC_API_KEY', '') or '').strip()

    if not api_url:
        # Clearly labelled DEMO mode (emails are strictly blocked for DEMO records).
        allotments = list(eligible_student_allotments())
        demo_punches = []
        for idx, allotment in enumerate(allotments):
            # Mark alternating eligible students Present so both Present and Absent appear.
            if idx % 2 == 0:
                mobile = allotment.resident.phone or allotment.resident.username
                demo_punches.append((mobile, time(8, 30 + (idx % 25))))
        result = _save_attendance_batch(
            {target_date: demo_punches},
            AttendanceRecord.Source.DEMO,
        )
        result['mode'] = 'DEMO'
        return result

    # Build request to real biometric API using Python's standard library.
    sep = '&' if '?' in api_url else '?'
    url = f'{api_url}{sep}{urlencode({"date": target_date.isoformat()})}'
    headers = {'Accept': 'application/json'}
    if api_key:
        headers['Authorization'] = f'Bearer {api_key}'
        headers['X-API-Key'] = api_key

    req = Request(url, headers=headers, method='GET')
    try:
        with urlopen(req, timeout=10) as response:
            status_code = getattr(response, 'status', 200)
            if status_code >= 400:
                raise RuntimeError(f'API returned HTTP {status_code}.')
            body = response.read().decode('utf-8')
            payload = json.loads(body)
    except (HTTPError, URLError, TimeoutError, OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f'Biometric API request failed: {exc}') from exc

    if isinstance(payload, dict):
        items = payload.get('records', payload.get('data'))
    elif isinstance(payload, list):
        items = payload
    else:
        items = None

    if not isinstance(items, list):
        raise RuntimeError('Biometric API returned an unexpected JSON format.')

    punches = []
    for item in items:
        if not isinstance(item, dict):
            continue
        mobile = str(item.get('mobile_number', '')).strip()
        raw_time = str(item.get('punch_time', '')).strip()
        if not mobile:
            continue
        try:
            parsed_time = _parse_time(raw_time) if raw_time else None
        except ValueError:
            parsed_time = None
        punches.append((mobile, parsed_time))

    result = _save_attendance_batch(
        {target_date: punches},
        AttendanceRecord.Source.API,
    )
    result['mode'] = 'API'
    return result


def send_absent_emails_for_date(target_date):
    """
    Send absent emails once per student per date.
    NEVER sends emails for DEMO attendance records.
    """
    has_demo = AttendanceRecord.objects.filter(
        date=target_date,
        source=AttendanceRecord.Source.DEMO,
    ).exists()
    if has_demo:
        raise ValueError(
            'Absent emails are blocked for DEMO attendance data.'
        )

    absent_records = list(
        AttendanceRecord.objects.filter(
            date=target_date,
            status=AttendanceRecord.Status.ABSENT,
            absent_email_sent_at__isnull=True,
        )
        .exclude(source=AttendanceRecord.Source.DEMO)
        .select_related('resident')
    )

    sent_count = 0
    skipped_no_email = 0
    failed_count = 0

    for record in absent_records:
        student = record.resident
        if not student.email:
            skipped_no_email += 1
            continue

        subject = f'Hostel Attendance Alert - Absent on {target_date.strftime("%d %b %Y")}'
        message = (
            f'Hello {student.display_name},\n\n'
            f'Our biometric attendance log shows you were marked Absent on '
            f'{target_date.strftime("%d %b %Y")}.\n\n'
            f'If this is a mistake, please contact the Warden.\n\n'
            f'- Hostel/PG Management'
        )
        try:
            send_mail(
                subject=subject,
                message=message,
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[student.email],
                fail_silently=False,
            )
        except Exception:
            failed_count += 1
            continue

        record.absent_email_sent_at = timezone.now()
        record.save(update_fields=['absent_email_sent_at', 'updated_at'])
        sent_count += 1

    return {
        'sent_count': sent_count,
        'skipped_no_email': skipped_no_email,
        'failed_count': failed_count,
    }
