from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from accounts.decorators import role_required
from accounts.models import User
from rooms.models import Allotment

from .forms import ComplaintCreateForm, ComplaintUpdateForm
from .models import Complaint


@role_required(User.Role.ADMIN)
def complaint_list(request):
    """Warden view listing all complaints with status/category filters and counts."""
    status_filter = request.GET.get('status', '').strip().upper()
    category_filter = request.GET.get('category', '').strip().upper()
    query = request.GET.get('q', '').strip()

    complaints = Complaint.objects.select_related('resident', 'room')

    # Overall status counts across all complaints.
    open_count = Complaint.objects.filter(status=Complaint.Status.OPEN).count()
    in_progress_count = Complaint.objects.filter(
        status=Complaint.Status.IN_PROGRESS
    ).count()
    resolved_count = Complaint.objects.filter(
        status=Complaint.Status.RESOLVED
    ).count()

    if status_filter in Complaint.Status.values:
        complaints = complaints.filter(status=status_filter)
    else:
        status_filter = ''

    if category_filter in Complaint.Category.values:
        complaints = complaints.filter(category=category_filter)
    else:
        category_filter = ''

    if query:
        complaints = complaints.filter(
            Q(description__icontains=query)
            | Q(assigned_to__icontains=query)
            | Q(resident__first_name__icontains=query)
            | Q(resident__last_name__icontains=query)
            | Q(resident__username__icontains=query)
            | Q(room__room_number__icontains=query)
        )

    context = {
        'complaints': complaints,
        'status_filter': status_filter,
        'category_filter': category_filter,
        'query': query,
        'status_choices': Complaint.Status.choices,
        'category_choices': Complaint.Category.choices,
        'open_count': open_count,
        'in_progress_count': in_progress_count,
        'resolved_count': resolved_count,
    }
    return render(request, 'complaints/complaint_list.html', context)


@role_required(User.Role.RESIDENT)
def my_complaints(request):
    """
    Student-only view showing strictly the logged-in student's own complaints.
    Other students' complaints are never queried or shown.
    """
    complaints = Complaint.objects.filter(
        resident=request.user
    ).select_related('room')

    context = {
        'complaints': complaints,
        'open_count': complaints.filter(status=Complaint.Status.OPEN).count(),
        'in_progress_count': complaints.filter(
            status=Complaint.Status.IN_PROGRESS
        ).count(),
        'resolved_count': complaints.filter(status=Complaint.Status.RESOLVED).count(),
    }
    return render(request, 'complaints/my_complaints.html', context)


@role_required(User.Role.RESIDENT)
def complaint_create(request):
    """Student view to raise a new complaint (auto-links their current room if any)."""
    active_allotment = (
        Allotment.objects.select_related('room')
        .filter(resident=request.user, is_active=True)
        .first()
    )
    form = ComplaintCreateForm(request.POST or None)

    if request.method == 'POST' and form.is_valid():
        complaint = form.save(commit=False)
        complaint.resident = request.user
        if active_allotment:
            complaint.room = active_allotment.room
        complaint.status = Complaint.Status.OPEN
        complaint.save()
        messages.success(
            request,
            f'Complaint #{complaint.pk} submitted! The warden will review it soon.',
        )
        return redirect('complaints:detail', pk=complaint.pk)

    return render(
        request,
        'complaints/complaint_form.html',
        {'form': form, 'active_allotment': active_allotment},
    )


@role_required(User.Role.ADMIN, User.Role.RESIDENT)
def complaint_detail(request, pk):
    """
    Complaint detail page:
    - Warden can view any complaint, assign staff, add a remark, and change status.
    - Student can view ONLY their own complaint (404 for anyone else's).
    - Security receives 403 via @role_required.
    """
    if request.user.is_resident:
        complaint = get_object_or_404(
            Complaint.objects.select_related('resident', 'room'),
            pk=pk,
            resident=request.user,
        )
        return render(
            request,
            'complaints/complaint_detail.html',
            {'complaint': complaint, 'form': None},
        )

    complaint = get_object_or_404(
        Complaint.objects.select_related('resident', 'room'),
        pk=pk,
    )
    form = ComplaintUpdateForm(request.POST or None, instance=complaint)
    if request.method == 'POST' and form.is_valid():
        updated = form.save()
        messages.success(
            request,
            f'Complaint #{updated.pk} updated to {updated.get_status_display()}.',
        )
        return redirect('complaints:detail', pk=updated.pk)

    return render(
        request,
        'complaints/complaint_detail.html',
        {'complaint': complaint, 'form': form},
    )
