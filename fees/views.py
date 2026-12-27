import calendar
from decimal import Decimal

from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.decorators import role_required
from accounts.models import User
from rooms.models import Allotment

from .forms import (
    BatchFeesForm,
    FeePaymentSubmitForm,
    GenerateMonthlyFeesForm,
    SingleFeeForm,
)
from .models import MONTH_CHOICES, Fee


@role_required(User.Role.ADMIN)
def fee_list(request):
    """
    Warden Fees page with Paid and Pending tabs.
    Shows student name, room, month, amount, due date, payment date, and totals.
    Overdue fees appear inside Pending clearly marked with an Overdue badge.
    """
    today = timezone.localdate()
    tab = request.GET.get('tab', '').strip().lower()
    status_filter = request.GET.get('status', '').strip().lower()
    month_filter = request.GET.get('month', '').strip()
    year_filter = request.GET.get('year', '').strip()
    query = request.GET.get('q', '').strip()

    base_qs = Fee.objects.select_related('resident', 'room')

    if month_filter.isdigit() and 1 <= int(month_filter) <= 12:
        base_qs = base_qs.filter(month=int(month_filter))
    else:
        month_filter = ''

    if year_filter.isdigit():
        base_qs = base_qs.filter(year=int(year_filter))
    else:
        year_filter = ''

    if query:
        base_qs = base_qs.filter(
            Q(resident__first_name__icontains=query)
            | Q(resident__last_name__icontains=query)
            | Q(resident__username__icontains=query)
            | Q(resident__phone__icontains=query)
            | Q(room__room_number__icontains=query)
            | Q(receipt_number__icontains=query)
        )

    paid_fees = list(base_qs.filter(status=Fee.Status.PAID).order_by('-paid_at', '-id'))
    all_unpaid = list(
        base_qs.filter(
            status__in=[Fee.Status.WAITING, Fee.Status.PENDING]
        ).order_by('-status', 'due_date', 'resident__first_name')
    )
    waiting_fees = [f for f in all_unpaid if f.is_waiting]
    overdue_fees = [f for f in all_unpaid if f.due_date < today]
    not_overdue_fees = [f for f in all_unpaid if f.due_date >= today]

    paid_count = len(paid_fees)
    paid_total = sum((f.total_paid for f in paid_fees), Decimal('0.00'))

    waiting_count = len(waiting_fees)
    unpaid_count = len(all_unpaid)
    unpaid_total = sum((f.total_due for f in all_unpaid), Decimal('0.00'))

    pending_count = len(not_overdue_fees)
    pending_total = sum((f.base_amount for f in not_overdue_fees), Decimal('0.00'))

    overdue_count = len(overdue_fees)
    overdue_total = sum((f.base_amount + f.late_fine for f in overdue_fees), Decimal('0.00'))

    # Determine active tab and table list (supports both ?tab= and ?status= query params).
    if status_filter == 'paid':
        active_tab = 'paid'
        fees = paid_fees
        pending_tab_fees = all_unpaid
    elif status_filter == 'overdue':
        active_tab = 'pending'
        fees = overdue_fees
        pending_tab_fees = overdue_fees
    elif status_filter == 'pending':
        active_tab = 'pending'
        fees = not_overdue_fees
        pending_tab_fees = all_unpaid
    else:
        status_filter = ''
        active_tab = 'paid' if tab == 'paid' else 'pending'
        fees = paid_fees if active_tab == 'paid' else all_unpaid
        pending_tab_fees = all_unpaid

    pending_tab_total = sum((f.total_due for f in pending_tab_fees), Decimal('0.00'))

    available_years = sorted(
        set(Fee.objects.values_list('year', flat=True)) | {today.year},
        reverse=True,
    )

    context = {
        'fees': fees,
        'paid_fees': paid_fees,
        'pending_fees': pending_tab_fees,
        'pending_tab_total': pending_tab_total,
        'active_tab': active_tab,
        'status_filter': status_filter,
        'month_filter': month_filter,
        'year_filter': year_filter,
        'query': query,
        'month_choices': MONTH_CHOICES,
        'available_years': available_years,
        'paid_count': paid_count,
        'paid_total': paid_total,
        'waiting_count': waiting_count,
        'unpaid_count': unpaid_count,
        'unpaid_total': unpaid_total,
        'pending_count': pending_count,
        'pending_total': pending_total,
        'overdue_count': overdue_count,
        'overdue_total': overdue_total,
    }
    return render(request, 'fees/fee_list.html', context)


@role_required(User.Role.ADMIN)
def create_batch_fees(request):
    """
    Create monthly fees for all approved, active students in the chosen batch who have a room.
    Skips ineligible or already-billed students and reports the exact reason for each skip.
    Never modifies existing fee records.
    """
    form = BatchFeesForm(request.POST or None)
    has_batches = form.fields['batch'].queryset.exists()
    result = None

    if request.method == 'POST' and form.is_valid():
        batch = form.cleaned_data['batch']
        month = form.cleaned_data['month']
        year = form.cleaned_data['year']
        due_date = form.cleaned_data['due_date']
        late_fine = form.cleaned_data['late_fine']
        month_label = f'{calendar.month_name[month]} {year}'

        students = list(
            User.objects.filter(
                role=User.Role.RESIDENT,
                batch=batch,
            ).order_by('first_name', 'username')
        )
        student_ids = [s.pk for s in students]

        allotment_map = {
            a.resident_id: a
            for a in Allotment.objects.filter(
                is_active=True,
                resident_id__in=student_ids,
            ).select_related('room')
        }
        existing_fee_ids = set(
            Fee.objects.filter(
                month=month,
                year=year,
                resident_id__in=student_ids,
            ).values_list('resident_id', flat=True)
        )

        created_items = []
        skipped_items = []

        with transaction.atomic():
            for student in students:
                if student.approval_status != User.ApprovalStatus.APPROVED:
                    skipped_items.append(
                        {'student': student, 'reason': 'not approved'}
                    )
                    continue

                if not student.is_active:
                    skipped_items.append(
                        {'student': student, 'reason': 'account turned off'}
                    )
                    continue

                allotment = allotment_map.get(student.pk)
                if allotment is None:
                    skipped_items.append(
                        {'student': student, 'reason': 'no room'}
                    )
                    continue

                if student.pk in existing_fee_ids:
                    skipped_items.append(
                        {'student': student, 'reason': 'already has a fee for this month'}
                    )
                    continue

                fee = Fee.objects.create(
                    resident=student,
                    room=allotment.room,
                    month=month,
                    year=year,
                    base_amount=allotment.room.monthly_rent,
                    due_date=due_date,
                    late_fine=late_fine,
                    status=Fee.Status.PENDING,
                )
                created_items.append(fee)

        result = {
            'batch': batch,
            'month_label': month_label,
            'due_date': due_date,
            'late_fine': late_fine,
            'created_items': created_items,
            'skipped_items': skipped_items,
        }
        messages.success(
            request,
            f'Created {len(created_items)} fee(s) for {batch.name} ({month_label}). '
            f'Skipped {len(skipped_items)}.',
        )

    return render(
        request,
        'fees/batch_fees.html',
        {'form': form, 'has_batches': has_batches, 'result': result},
    )


@role_required(User.Role.ADMIN)
def generate_monthly_fees(request):
    """
    Warden view to create monthly fee bills for every active student who has a room.
    Automatically uses each student's room rent and skips anyone already billed
    for the selected month/year.
    """
    active_allotments = Allotment.objects.filter(
        is_active=True,
        resident__is_active=True,
        resident__role=User.Role.RESIDENT,
        resident__approval_status=User.ApprovalStatus.APPROVED,
    ).select_related('resident', 'room')
    allotted_count = active_allotments.count()

    form = GenerateMonthlyFeesForm(request.POST or None)

    if request.method == 'POST' and form.is_valid():
        month = form.cleaned_data['month']
        year = form.cleaned_data['year']
        due_date = form.cleaned_data['due_date']
        late_fine = form.cleaned_data['late_fine']
        month_name = calendar.month_name[month]

        created_count = 0
        skipped_count = 0

        with transaction.atomic():
            existing_student_ids = set(
                Fee.objects.filter(month=month, year=year).values_list(
                    'resident_id', flat=True
                )
            )
            for allotment in active_allotments:
                if allotment.resident_id in existing_student_ids:
                    skipped_count += 1
                    continue

                Fee.objects.create(
                    resident=allotment.resident,
                    room=allotment.room,
                    month=month,
                    year=year,
                    base_amount=allotment.room.monthly_rent,
                    due_date=due_date,
                    late_fine=late_fine,
                    status=Fee.Status.PENDING,
                )
                created_count += 1

        if created_count == 0 and skipped_count == 0:
            messages.warning(
                request,
                'No students currently have a room. Give a room first.',
            )
        elif created_count == 0:
            messages.info(
                request,
                f'All {skipped_count} student(s) with a room were already billed '
                f'for {month_name} {year}.',
            )
        else:
            msg = (
                f'Created {created_count} fee bill(s) for {month_name} {year}.'
            )
            if skipped_count:
                msg += f' Skipped {skipped_count} already billed.'
            messages.success(request, msg)
        return redirect('fees:fee_list')

    return render(
        request,
        'fees/generate_fees.html',
        {'form': form, 'allotted_count': allotted_count},
    )


@role_required(User.Role.ADMIN)
def single_fee_create(request):
    """Warden view to create one monthly fee for a single student with a room."""
    form = SingleFeeForm(request.POST or None)
    has_allotted_students = form.fields['allotment'].queryset.exists()

    if request.method == 'POST' and form.is_valid():
        allotment = form.cleaned_data['allotment']
        month = form.cleaned_data['month']
        year = form.cleaned_data['year']
        due_date = form.cleaned_data['due_date']
        late_fine = form.cleaned_data['late_fine']

        try:
            with transaction.atomic():
                fee = Fee.objects.create(
                    resident=allotment.resident,
                    room=allotment.room,
                    month=month,
                    year=year,
                    base_amount=allotment.room.monthly_rent,
                    due_date=due_date,
                    late_fine=late_fine,
                    status=Fee.Status.PENDING,
                )
            messages.success(
                request,
                f'Fee created for {fee.resident.display_name} ({fee.month_label}).',
            )
            return redirect('fees:fee_list')
        except IntegrityError:
            form.add_error(
                None,
                'A fee already exists for this student and month.',
            )

    return render(
        request,
        'fees/single_fee_form.html',
        {'form': form, 'has_allotted_students': has_allotted_students},
    )


@role_required(User.Role.RESIDENT)
def my_fees(request):
    """
    Student-only view showing strictly the logged-in student's own fees.
    Other students' fees and receipts are never queried or shown.
    """
    today = timezone.localdate()
    fees = Fee.objects.filter(resident=request.user).select_related('room')

    paid_total = sum(
        (f.total_paid for f in fees if f.is_paid),
        Decimal('0.00'),
    )
    unpaid = [f for f in fees if not f.is_paid]
    pending_total = sum((f.total_due for f in unpaid), Decimal('0.00'))
    overdue_count = sum(1 for f in unpaid if f.due_date < today)

    context = {
        'fees': fees,
        'paid_total': paid_total,
        'pending_total': pending_total,
        'overdue_count': overdue_count,
    }
    return render(request, 'fees/my_fees.html', context)


@role_required(User.Role.RESIDENT)
def pay_fee(request, pk):
    """
    Hostel Fee Payment page (GET shows details & form; POST submits reference).
    - Uses made-up Demo Hostel account details.
    - Only asks for UPI / Bank Transfer + reference number (no card/PIN/OTP).
    - Saves status as "Waiting for verification" until Warden approves or rejects.
    """
    fee = get_object_or_404(
        Fee.objects.select_related('resident', 'room'),
        pk=pk,
        resident=request.user,
    )
    if fee.is_paid:
        messages.info(request, f'{fee.month_label} is already paid.')
        return redirect('fees:receipt', pk=fee.pk)
    if fee.is_waiting:
        messages.info(
            request,
            f'{fee.month_label} is already waiting for Warden verification.',
        )
        return redirect('fees:my_fees')

    form = FeePaymentSubmitForm(request.POST or None, fee_id=fee.pk)
    if request.method == 'POST' and form.is_valid():
        now = timezone.now()
        today = timezone.localdate()
        fine_charged = fee.late_fine if today > fee.due_date else Decimal('0.00')
        total_paid = fee.base_amount + fine_charged
        payment_method = form.cleaned_data['payment_method']
        payment_reference = form.cleaned_data['payment_reference']

        try:
            with transaction.atomic():
                updated_rows = Fee.objects.filter(
                    pk=fee.pk,
                    resident=request.user,
                    status=Fee.Status.PENDING,
                ).update(
                    status=Fee.Status.WAITING,
                    payment_method=payment_method,
                    payment_reference=payment_reference,
                    submitted_at=now,
                    fine_charged=fine_charged,
                    total_paid=total_paid,
                )
        except IntegrityError:
            form.add_error(
                'payment_reference',
                'This reference number has already been used. '
                'Please enter a different reference number.',
            )
        else:
            if updated_rows == 0:
                messages.info(request, f'{fee.month_label} has already been submitted.')
            else:
                messages.success(
                    request,
                    f'Payment details submitted for {fee.month_label}. '
                    'Status is now Waiting for verification.',
                )
            return redirect('fees:my_fees')

    return render(
        request,
        'fees/pay_fee.html',
        {'fee': fee, 'form': form},
    )


@role_required(User.Role.ADMIN)
@require_POST
def approve_fee(request, pk):
    """Warden approves a waiting payment -> marks Paid and generates the receipt."""
    fee = get_object_or_404(Fee.objects.select_related('resident'), pk=pk)
    if not fee.is_waiting:
        messages.info(request, 'Only payments waiting for verification can be approved.')
        return redirect('fees:fee_list')

    now = timezone.now()
    receipt_number = f'RCP-{now.year}-{fee.pk:04d}'
    transaction_ref = f'SIM-{now.strftime("%Y%m%d")}-{fee.pk:04d}'

    with transaction.atomic():
        updated_rows = Fee.objects.filter(
            pk=fee.pk,
            status=Fee.Status.WAITING,
        ).update(
            status=Fee.Status.PAID,
            paid_at=now,
            receipt_number=receipt_number,
            transaction_ref=transaction_ref,
        )

    if updated_rows == 0:
        messages.info(request, 'This payment was already processed.')
    else:
        messages.success(
            request,
            f'Approved payment for {fee.resident.display_name} ({fee.month_label}). '
            f'Receipt {receipt_number} created.',
        )
    return redirect('fees:receipt', pk=fee.pk)


@role_required(User.Role.ADMIN)
@require_POST
def reject_fee(request, pk):
    """Warden rejects a waiting payment -> resets fee back to Pending."""
    fee = get_object_or_404(Fee.objects.select_related('resident'), pk=pk)
    if not fee.is_waiting:
        messages.info(request, 'Only payments waiting for verification can be rejected.')
        return redirect('fees:fee_list')

    with transaction.atomic():
        Fee.objects.filter(
            pk=fee.pk,
            status=Fee.Status.WAITING,
        ).update(
            status=Fee.Status.PENDING,
            payment_method='',
            payment_reference=None,
            submitted_at=None,
            fine_charged=Decimal('0.00'),
            total_paid=Decimal('0.00'),
        )

    messages.info(
        request,
        f'Rejected payment for {fee.resident.display_name} ({fee.month_label}). '
        'Fee is back to Pending.',
    )
    return redirect('fees:fee_list')


@role_required(User.Role.ADMIN, User.Role.RESIDENT)
def fee_receipt(request, pk):
    """
    Printable receipt page.
    - Warden can open any paid receipt.
    - Student can open ONLY their own receipt (404 otherwise).
    - Security receives 403 via @role_required.
    """
    if request.user.is_resident:
        fee = get_object_or_404(
            Fee.objects.select_related('resident', 'room'),
            pk=pk,
            resident=request.user,
        )
    else:
        fee = get_object_or_404(
            Fee.objects.select_related('resident', 'room'),
            pk=pk,
        )

    if not fee.is_paid:
        messages.warning(request, 'This fee has not been paid yet, so no receipt exists.')
        if request.user.is_resident:
            return redirect('fees:my_fees')
        return redirect('fees:fee_list')

    return render(request, 'fees/receipt.html', {'fee': fee})
