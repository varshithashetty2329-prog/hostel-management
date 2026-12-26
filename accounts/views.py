from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from complaints.models import Complaint
from fees.models import Fee
from rooms.models import Allotment, Room
from visitors.models import VisitorLog

from .decorators import role_required
from .forms import (
    CreateUserForm,
    EditUserForm,
    StaffLoginForm,
    StudentCreateForm,
    StudentEditForm,
    StudentLoginForm,
    generate_temp_password,
)
from .models import User


def get_dashboard_url_name(user):
    """Map a user's role to their dedicated dashboard URL name."""
    role_map = {
        User.Role.ADMIN: 'accounts:admin_dashboard',
        User.Role.RESIDENT: 'accounts:resident_dashboard',
        User.Role.SECURITY: 'accounts:security_dashboard',
    }
    return role_map.get(user.role, 'accounts:login')


def home_view(request):
    """Front page showing three large buttons: Student, Warden, and Security Login."""
    if request.user.is_authenticated:
        return redirect(get_dashboard_url_name(request.user))
    return render(request, 'accounts/login_choice.html')


def student_login_view(request):
    """Student Login page using mobile number + password."""
    if request.user.is_authenticated:
        return redirect(get_dashboard_url_name(request.user))

    form = StudentLoginForm(request, data=request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.get_user()
        login(request, user)
        messages.success(request, f'Welcome back, {user.display_name}!')
        return redirect(get_dashboard_url_name(user))

    return render(
        request,
        'accounts/login.html',
        {
            'form': form,
            'login_title': 'Student Login',
            'login_subtitle': 'Sign in using your registered mobile number and password.',
            'button_class': 'btn-primary',
            'badge_class': 'bg-primary',
            'role_label': 'Student',
        },
    )


def _staff_login_view(request, expected_role, title, subtitle, button_class, badge_class, role_label):
    """Shared handler for Warden Login and Security Login pages."""
    if request.user.is_authenticated:
        return redirect(get_dashboard_url_name(request.user))

    form = StaffLoginForm(
        request,
        expected_role=expected_role,
        data=request.POST or None,
    )
    if request.method == 'POST' and form.is_valid():
        user = form.get_user()
        login(request, user)
        messages.success(request, f'Welcome back, {user.display_name}!')
        return redirect(get_dashboard_url_name(user))

    return render(
        request,
        'accounts/login.html',
        {
            'form': form,
            'login_title': title,
            'login_subtitle': subtitle,
            'button_class': button_class,
            'badge_class': badge_class,
            'role_label': role_label,
        },
    )


def warden_login_view(request):
    """Warden Login page using username + password."""
    return _staff_login_view(
        request,
        expected_role=User.Role.ADMIN,
        title='Warden Login',
        subtitle='Sign in with your warden username and password.',
        button_class='btn-dark',
        badge_class='bg-dark',
        role_label='Warden',
    )


def security_login_view(request):
    """Security Login page using username + password."""
    return _staff_login_view(
        request,
        expected_role=User.Role.SECURITY,
        title='Security Login',
        subtitle='Sign in with your security username and password.',
        button_class='btn-success',
        badge_class='bg-success',
        role_label='Security',
    )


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
    """Dashboard for Admin / Warden."""
    active_rooms = Room.objects.filter(is_active=True)
    total_beds = active_rooms.aggregate(total=Sum('capacity'))['total'] or 0
    occupied_beds = Allotment.objects.filter(
        is_active=True, room__is_active=True
    ).count()

    active_residents = User.objects.filter(
        role=User.Role.RESIDENT, is_active=True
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
            status=Fee.Status.PENDING,
            due_date__lt=timezone.localdate(),
        ).count(),
        'pending_fees_count': Fee.objects.filter(
            status=Fee.Status.PENDING,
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
        'recent_users': User.objects.order_by('-date_joined')[:5],
    }
    return render(request, 'accounts/admin_dashboard.html', context)


@role_required(User.Role.RESIDENT)
def resident_dashboard(request):
    """Dashboard for Student — shows only the logged-in student's own data."""
    active_allotment = (
        Allotment.objects.select_related('room')
        .filter(resident=request.user, is_active=True)
        .first()
    )
    my_unpaid_fees = Fee.objects.filter(
        resident=request.user,
        status=Fee.Status.PENDING,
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
def user_list(request):
    """Admin/Warden view to list, filter, and search all user accounts."""
    role_filter = request.GET.get('role', '').strip().upper()
    query = request.GET.get('q', '').strip()

    users = User.objects.all().order_by('role', 'username')

    if role_filter in User.Role.values:
        users = users.filter(role=role_filter)
    else:
        role_filter = ''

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
        'query': query,
        'role_choices': User.Role.choices,
    }
    return render(request, 'accounts/user_list.html', context)


@role_required(User.Role.ADMIN)
def student_create(request):
    """
    Warden view to add a Student with only Full name, Mobile number, and Parent's name.
    Username (= mobile number) and an 8-character temporary password are created automatically
    and shown once on the credentials page.
    """
    form = StudentCreateForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        student, temp_password = form.save()
        request.session['one_time_credentials'] = {
            'student_id': student.pk,
            'full_name': student.display_name,
            'phone': student.phone,
            'username': student.username,
            'parent_name': student.parent_name,
            'temp_password': temp_password,
            'action': 'created',
        }
        return redirect('accounts:student_credentials')

    return render(request, 'accounts/student_form.html', {'form': form})


@role_required(User.Role.ADMIN)
def student_credentials(request):
    """
    Show a student's generated temporary password strictly ONCE.
    `pop()` removes it from the session immediately after reading.
    """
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
    """Warden view to create a new Security or Warden account (Students use student_create)."""
    preset_role = request.GET.get('role', '').strip().upper()
    if request.method == 'GET' and preset_role == User.Role.RESIDENT:
        return redirect('accounts:student_create')

    initial = {}
    if preset_role in User.Role.values:
        initial['role'] = preset_role

    form = CreateUserForm(request.POST or None, initial=initial)
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        messages.success(
            request,
            f'Account "{user.label_with_username}" created as {user.get_role_display()}.',
        )
        return redirect('accounts:user_list')

    return render(
        request,
        'accounts/user_form.html',
        {
            'form': form,
            'page_title': 'Add Person',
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
            # Keep auto-generated username in sync when mobile number changes.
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
        # Prevent the currently logged-in warden from locking themselves out.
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
    """Quickly activate or deactivate a user account."""
    target_user = get_object_or_404(User, pk=pk)
    if target_user == request.user:
        messages.error(request, 'You cannot deactivate your own account.')
        return redirect('accounts:user_list')

    target_user.is_active = not target_user.is_active
    target_user.save(update_fields=['is_active'])
    state = 'activated' if target_user.is_active else 'deactivated'
    messages.success(request, f'Account "{target_user.username}" {state}.')
    return redirect('accounts:user_list')
