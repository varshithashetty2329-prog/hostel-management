from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from complaints.models import Complaint
from fees.models import Fee
from food.models import MealPreference, is_meal_locked, now_ist
from rooms.models import Allotment, Room
from visitors.models import VisitorLog

from .decorators import role_required
from .forms import (
    BatchForm,
    CreateUserForm,
    EditUserForm,
    SignUpForm,
    StudentEditForm,
    UnifiedLoginForm,
    generate_temp_password,
)
from .models import Batch, User


def get_dashboard_url_name(user):
    """Map a user's role to their dedicated dashboard URL name."""
    role_map = {
        User.Role.ADMIN: 'accounts:admin_dashboard',
        User.Role.RESIDENT: 'accounts:resident_dashboard',
        User.Role.SECURITY: 'accounts:security_dashboard',
    }
    return role_map.get(user.role, 'accounts:login')


def auth_view(request, default_tab='login'):
    """
    Unified Login and Sign Up page.
    - Login tab: Login as dropdown, mobile number or username, password.
    - Sign Up tab: Sign up as dropdown, full name, 10-digit mobile, parent's name
      (for Student only), password, confirm password. New sign-ups stay Pending
      until a Warden approves them and NEVER receive staff or superuser access.
    """
    if request.user.is_authenticated:
        return redirect(get_dashboard_url_name(request.user))

    active_tab = request.GET.get('tab', default_tab).strip().lower()
    if active_tab not in ('login', 'signup'):
        active_tab = 'login'

    login_form = UnifiedLoginForm(request)
    signup_form = SignUpForm()

    if request.method == 'POST':
        action = request.POST.get('action', 'login')
        if action == 'signup':
            active_tab = 'signup'
            signup_form = SignUpForm(request.POST)
            if signup_form.is_valid():
                new_user = signup_form.save()
                messages.success(
                    request,
                    f'Sign-up request submitted for {new_user.display_name} '
                    f'({new_user.get_role_display()}). '
                    'You can log in after a Warden approves your account.',
                )
                return redirect('accounts:login')
        else:
            active_tab = 'login'
            login_form = UnifiedLoginForm(request, data=request.POST)
            if login_form.is_valid():
                user = login_form.get_user()
                login(request, user)
                messages.success(request, f'Welcome back, {user.display_name}!')
                return redirect(get_dashboard_url_name(user))

    return render(
        request,
        'accounts/auth.html',
        {
            'login_form': login_form,
            'signup_form': signup_form,
            'active_tab': active_tab,
        },
    )


def signup_view(request):
    """Convenience route opening the unified page with Sign Up active."""
    return auth_view(request, default_tab='signup')


@require_POST
def logout_view(request):
    """Log out using POST only (prevents accidental/CSRF logout via GET links)."""
    logout(request)
    messages.info(request, 'You have been logged out.')
    return redirect('accounts:home')


@login_required
def dashboard_redirect(request):
    """Redirect authenticated user to the dashboard matching their role."""
    return redirect(get_dashboard_url_name(request.user))


@role_required(User.Role.ADMIN)
def admin_dashboard(request):
    """Dashboard for Warden."""
    active_rooms = Room.objects.filter(is_active=True)
    total_beds = active_rooms.aggregate(total=Sum('capacity'))['total'] or 0
    occupied_beds = Allotment.objects.filter(
        is_active=True, room__is_active=True
    ).count()

    active_residents = User.objects.filter(
        role=User.Role.RESIDENT,
        is_active=True,
        approval_status=User.ApprovalStatus.APPROVED,
    )
    allotted_resident_ids = Allotment.objects.filter(
        is_active=True
    ).values_list('resident_id', flat=True)
    residents_without_room = active_residents.exclude(
        pk__in=allotted_resident_ids
    ).count()

    context = {
        'total_residents': active_residents.count(),
        'residents_without_room': residents_without_room,
        'total_rooms': active_rooms.count(),
        'total_beds': total_beds,
        'occupied_beds': occupied_beds,
        'vacant_beds': max(total_beds - occupied_beds, 0),
        'overdue_fees_count': Fee.objects.filter(
            status__in=[Fee.Status.PENDING, Fee.Status.WAITING],
            due_date__lt=timezone.localdate(),
        ).count(),
        'pending_fees_count': Fee.objects.filter(
            status__in=[Fee.Status.PENDING, Fee.Status.WAITING],
            due_date__gte=timezone.localdate(),
        ).count(),
        'open_complaints_count': Complaint.objects.filter(
            status=Complaint.Status.OPEN,
        ).count(),
        'in_progress_complaints_count': Complaint.objects.filter(
            status=Complaint.Status.IN_PROGRESS,
        ).count(),
        'inside_visitors_count': VisitorLog.objects.filter(
            check_out_time__isnull=True,
        ).count(),
        'recent_users': User.objects.exclude(
            approval_status=User.ApprovalStatus.PENDING
        ).order_by('-date_joined')[:5],
    }
    return render(request, 'accounts/admin_dashboard.html', context)


@role_required(User.Role.RESIDENT)
@require_GET
def resident_dashboard(request):
    """Read-only dashboard for Student — shows only the logged-in student's own data."""
    active_allotment = (
        Allotment.objects.select_related('room')
        .filter(resident=request.user, is_active=True)
        .first()
    )
    my_unpaid_fees = Fee.objects.filter(
        resident=request.user,
        status__in=[Fee.Status.PENDING, Fee.Status.WAITING],
    )
    my_pending_count = my_unpaid_fees.count()
    my_overdue_count = my_unpaid_fees.filter(
        due_date__lt=timezone.localdate()
    ).count()
    my_pending_total = sum(f.total_due for f in my_unpaid_fees)
    my_open_complaints_count = Complaint.objects.filter(
        resident=request.user,
        status__in=[Complaint.Status.OPEN, Complaint.Status.IN_PROGRESS],
    ).count()
    my_visitors_count = VisitorLog.objects.filter(resident=request.user).count()

    current_ist = now_ist()
    tomorrow_date = current_ist.date() + timedelta(days=1)
    tomorrow_locked = is_meal_locked(tomorrow_date, current_ist)
    saved_pref = MealPreference.objects.filter(
        resident=request.user,
        meal_date=tomorrow_date,
    ).first()
    # No answer defaults to Yes for all three meals.
    tomorrow_breakfast = saved_pref.breakfast if saved_pref is not None else True
    tomorrow_lunch = saved_pref.lunch if saved_pref is not None else True
    tomorrow_dinner = saved_pref.dinner if saved_pref is not None else True

    return render(
        request,
        'accounts/resident_dashboard.html',
        {
            'profile': request.user,
            'active_allotment': active_allotment,
            'my_pending_count': my_pending_count,
            'my_overdue_count': my_overdue_count,
            'my_pending_total': my_pending_total,
            'my_open_complaints_count': my_open_complaints_count,
            'my_visitors_count': my_visitors_count,
            'tomorrow_date': tomorrow_date,
            'tomorrow_locked': tomorrow_locked,
            'tomorrow_saved': saved_pref is not None,
            'tomorrow_breakfast': tomorrow_breakfast,
            'tomorrow_lunch': tomorrow_lunch,
            'tomorrow_dinner': tomorrow_dinner,
            'current_ist': current_ist,
        },
    )


@role_required(User.Role.SECURITY)
def security_dashboard(request):
    """Dashboard for Security staff showing live visitors currently inside."""
    today = timezone.localdate()
    inside_logs = list(
        VisitorLog.objects.filter(check_out_time__isnull=True)
        .select_related('resident')
        .order_by('-check_in_time')[:10]
    )
    room_map = dict(
        Allotment.objects.filter(is_active=True).values_list(
            'resident_id', 'room__room_number'
        )
    )
    for log in inside_logs:
        log.student_room_number = room_map.get(log.resident_id)

    return render(
        request,
        'accounts/security_dashboard.html',
        {
            'profile': request.user,
            'inside_count': VisitorLog.objects.filter(check_out_time__isnull=True).count(),
            'today_count': VisitorLog.objects.filter(check_in_time__date=today).count(),
            'inside_logs': inside_logs,
        },
    )


@role_required(User.Role.ADMIN)
def batch_list(request):
    """Warden view to create and list student batches."""
    form = BatchForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        batch = form.save()
        messages.success(request, f'Batch "{batch.name}" created.')
        return redirect('accounts:batch_list')

    batches = Batch.objects.annotate(
        student_count=Count(
            'students',
            filter=Q(
                students__role=User.Role.RESIDENT,
                students__approval_status=User.ApprovalStatus.APPROVED,
            ),
        )
    )
    return render(
        request,
        'accounts/batch_list.html',
        {'form': form, 'batches': batches},
    )


@role_required(User.Role.ADMIN)
def pending_requests(request):
    """Warden view showing self sign-ups waiting for approval."""
    pending_users = User.objects.filter(
        approval_status=User.ApprovalStatus.PENDING
    ).order_by('date_joined')
    batches = Batch.objects.all()
    return render(
        request,
        'accounts/pending_requests.html',
        {'pending_users': pending_users, 'batches': batches},
    )


@role_required(User.Role.ADMIN)
@require_POST
def approve_request(request, pk):
    """Approve a pending sign-up (and optionally assign a batch for Students)."""
    target_user = get_object_or_404(
        User,
        pk=pk,
        approval_status=User.ApprovalStatus.PENDING,
    )
    target_user.approval_status = User.ApprovalStatus.APPROVED
    target_user.is_active = True
    target_user.is_staff = False
    target_user.is_superuser = False
    update_fields = ['approval_status', 'is_active', 'is_staff', 'is_superuser']

    batch_id = request.POST.get('batch', '').strip()
    if target_user.is_resident and batch_id.isdigit():
        selected_batch = Batch.objects.filter(pk=int(batch_id)).first()
        if selected_batch:
            target_user.batch = selected_batch
            update_fields.append('batch')

    target_user.save(update_fields=update_fields)
    batch_note = f' (Batch: {target_user.batch.name})' if target_user.batch else ''
    messages.success(
        request,
        f'Approved {target_user.display_name} ({target_user.get_role_display()}){batch_note}. '
        'They can now log in.',
    )
    return redirect('accounts:pending_requests')


@role_required(User.Role.ADMIN)
@require_POST
def reject_request(request, pk):
    """Reject a pending sign-up request so the account cannot log in."""
    target_user = get_object_or_404(
        User,
        pk=pk,
        approval_status=User.ApprovalStatus.PENDING,
    )
    target_user.approval_status = User.ApprovalStatus.REJECTED
    target_user.is_active = False
    target_user.is_staff = False
    target_user.is_superuser = False
    target_user.save(
        update_fields=['approval_status', 'is_active', 'is_staff', 'is_superuser']
    )
    messages.info(
        request,
        f'Rejected sign-up request for {target_user.display_name}.',
    )
    return redirect('accounts:pending_requests')


@role_required(User.Role.ADMIN)
def user_list(request):
    """Warden view to list, filter, and search approved/existing accounts."""
    role_filter = request.GET.get('role', '').strip().upper()
    batch_filter = request.GET.get('batch', '').strip()
    query = request.GET.get('q', '').strip()

    users = User.objects.exclude(
        approval_status=User.ApprovalStatus.PENDING
    ).select_related('batch').order_by('role', 'username')

    if role_filter in User.Role.values:
        users = users.filter(role=role_filter)
    else:
        role_filter = ''

    if batch_filter.isdigit():
        users = users.filter(batch_id=int(batch_filter))
    else:
        batch_filter = ''

    if query:
        users = users.filter(
            Q(username__icontains=query)
            | Q(first_name__icontains=query)
            | Q(last_name__icontains=query)
            | Q(phone__icontains=query)
        )

    context = {
        'users': users,
        'role_filter': role_filter,
        'batch_filter': batch_filter,
        'batches': Batch.objects.all(),
        'query': query,
        'role_choices': User.Role.choices,
    }
    return render(request, 'accounts/user_list.html', context)


@role_required(User.Role.ADMIN)
def student_credentials(request):
    """Show a student's reset temporary password strictly ONCE."""
    credentials = request.session.pop('one_time_credentials', None)
    return render(
        request,
        'accounts/student_credentials.html',
        {'credentials': credentials},
    )


@role_required(User.Role.ADMIN)
@require_POST
def student_reset_password(request, pk):
    """Generate a new random 8-character temporary password for a Student."""
    student = get_object_or_404(User, pk=pk, role=User.Role.RESIDENT)
    temp_password = generate_temp_password(8)
    student.set_password(temp_password)
    student.save(update_fields=['password'])

    request.session['one_time_credentials'] = {
        'student_id': student.pk,
        'full_name': student.display_name,
        'phone': student.phone,
        'username': student.username,
        'parent_name': student.parent_name,
        'temp_password': temp_password,
        'action': 'reset',
    }
    return redirect('accounts:student_credentials')


@role_required(User.Role.ADMIN)
def user_create(request):
    """Warden view to add Security or Warden staff only (Students register via Sign Up)."""
    preset_role = request.GET.get('role', '').strip().upper()
    initial = {}
    if preset_role in (User.Role.SECURITY, User.Role.ADMIN):
        initial['role'] = preset_role

    form = CreateUserForm(request.POST or None, initial=initial)
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        messages.success(
            request,
            f'Staff account "{user.label_with_username}" created as {user.get_role_display()}.',
        )
        return redirect('accounts:user_list')

    return render(
        request,
        'accounts/user_form.html',
        {
            'form': form,
            'page_title': 'Add Staff',
            'is_edit': False,
        },
    )


@role_required(User.Role.ADMIN)
def user_edit(request, pk):
    """Warden view to edit an existing person's details."""
    target_user = get_object_or_404(User, pk=pk)

    if target_user.role == User.Role.RESIDENT:
        old_phone = target_user.phone
        form = StudentEditForm(request.POST or None, instance=target_user)
        if request.method == 'POST' and form.is_valid():
            updated = form.save()
            if updated.username == old_phone and updated.username != updated.phone:
                updated.username = updated.phone
                updated.save(update_fields=['username'])
            messages.success(
                request, f'Student "{updated.label_with_username}" updated.'
            )
            return redirect('accounts:user_list')

        return render(
            request,
            'accounts/student_edit.html',
            {
                'form': form,
                'target_user': target_user,
            },
        )

    form = EditUserForm(request.POST or None, instance=target_user)

    if request.method == 'POST' and form.is_valid():
        if target_user == request.user and not form.cleaned_data['is_active']:
            form.add_error('is_active', 'You cannot turn off your own account.')
        elif (
            target_user == request.user
            and form.cleaned_data['role'] != User.Role.ADMIN
        ):
            form.add_error('role', 'You cannot remove your own Warden role.')
        else:
            form.save()
            messages.success(
                request, f'Account "{target_user.label_with_username}" updated.'
            )
            return redirect('accounts:user_list')

    return render(
        request,
        'accounts/user_form.html',
        {
            'form': form,
            'page_title': f'Edit: {target_user.label_with_username}',
            'is_edit': True,
            'target_user': target_user,
        },
    )


@role_required(User.Role.ADMIN)
@require_POST
def user_toggle_active(request, pk):
    """Quickly activate or deactivate an approved account."""
    target_user = get_object_or_404(User, pk=pk)
    if target_user == request.user:
        messages.error(request, 'You cannot deactivate your own account.')
        return redirect('accounts:user_list')

    if target_user.approval_status != User.ApprovalStatus.APPROVED:
        messages.error(
            request,
            'Pending or rejected sign-ups must be handled on Pending Requests.',
        )
        return redirect('accounts:pending_requests')

    target_user.is_active = not target_user.is_active
    target_user.save(update_fields=['is_active'])
    state = 'turned on' if target_user.is_active else 'turned off'
    messages.success(request, f'Account "{target_user.username}" {state}.')
    return redirect('accounts:user_list')
