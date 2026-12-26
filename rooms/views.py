from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models import Count, F, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from accounts.decorators import role_required
from accounts.models import User

from .forms import AllotmentForm, RoomForm
from .models import Allotment, Room


def _rooms_with_occupancy():
    """Return rooms annotated with live count of active occupants."""
    return Room.objects.annotate(
        active_occupants=Count('allotments', filter=Q(allotments__is_active=True))
    ).order_by('room_number')


@role_required(User.Role.ADMIN)
def room_list(request):
    """Admin/Warden view listing all rooms with live occupancy and filters."""
    status_filter = request.GET.get('status', '').strip().lower()
    query = request.GET.get('q', '').strip()

    rooms = _rooms_with_occupancy()

    # Summary totals across all active rooms.
    active_rooms = Room.objects.filter(is_active=True)
    total_rooms = active_rooms.count()
    total_beds = active_rooms.aggregate(total=Sum('capacity'))['total'] or 0
    occupied_beds = Allotment.objects.filter(
        is_active=True, room__is_active=True
    ).count()
    vacant_beds = max(total_beds - occupied_beds, 0)

    if status_filter == 'available':
        rooms = rooms.filter(is_active=True, active_occupants__lt=F('capacity'))
    elif status_filter == 'full':
        rooms = rooms.filter(is_active=True, active_occupants__gte=F('capacity'))
    elif status_filter == 'inactive':
        rooms = rooms.filter(is_active=False)
    else:
        status_filter = ''

    if query:
        rooms = rooms.filter(
            Q(room_number__icontains=query) | Q(floor__icontains=query)
        )

    context = {
        'rooms': rooms,
        'status_filter': status_filter,
        'query': query,
        'total_rooms': total_rooms,
        'total_beds': total_beds,
        'occupied_beds': occupied_beds,
        'vacant_beds': vacant_beds,
    }
    return render(request, 'rooms/room_list.html', context)


@role_required(User.Role.ADMIN)
def room_create(request):
    """Admin/Warden view to add a new room."""
    form = RoomForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        room = form.save()
        messages.success(request, f'Room {room.room_number} created successfully.')
        return redirect('rooms:room_list')

    return render(
        request,
        'rooms/room_form.html',
        {'form': form, 'page_title': 'Add Room', 'is_edit': False},
    )


@role_required(User.Role.ADMIN)
def room_edit(request, pk):
    """Admin/Warden view to edit a room's details."""
    room = get_object_or_404(Room, pk=pk)
    form = RoomForm(request.POST or None, instance=room)
    if request.method == 'POST' and form.is_valid():
        room = form.save()
        messages.success(request, f'Room {room.room_number} updated.')
        return redirect('rooms:room_detail', pk=room.pk)

    return render(
        request,
        'rooms/room_form.html',
        {
            'form': form,
            'room': room,
            'page_title': f'Edit Room {room.room_number}',
            'is_edit': True,
        },
    )


@role_required(User.Role.ADMIN)
def room_detail(request, pk):
    """Admin/Warden view showing one room's occupants and allotment history."""
    room = get_object_or_404(_rooms_with_occupancy(), pk=pk)
    active_allotments = room.allotments.filter(is_active=True).select_related('resident')
    past_allotments = room.allotments.filter(is_active=False).select_related('resident')[:10]

    context = {
        'room': room,
        'active_allotments': active_allotments,
        'past_allotments': past_allotments,
    }
    return render(request, 'rooms/room_detail.html', context)


@role_required(User.Role.ADMIN)
def allotment_list(request):
    """Admin/Warden view showing active and past room allotments."""
    status_filter = request.GET.get('status', 'active').strip().lower()
    query = request.GET.get('q', '').strip()

    allotments = Allotment.objects.select_related('room', 'resident')

    if status_filter == 'active':
        allotments = allotments.filter(is_active=True)
    elif status_filter == 'vacated':
        allotments = allotments.filter(is_active=False)
    else:
        status_filter = 'all'

    if query:
        allotments = allotments.filter(
            Q(room__room_number__icontains=query)
            | Q(resident__username__icontains=query)
            | Q(resident__first_name__icontains=query)
            | Q(resident__last_name__icontains=query)
        )

    context = {
        'allotments': allotments,
        'status_filter': status_filter,
        'query': query,
    }
    return render(request, 'rooms/allotment_list.html', context)


@role_required(User.Role.ADMIN)
def allotment_create(request):
    """
    Admin/Warden view to allot a resident to a room.
    Uses transaction.atomic() + model validation (full_clean via ModelForm)
    so a full room can never be over-allotted.
    """
    initial = {}
    room_id = request.GET.get('room')
    if room_id and room_id.isdigit():
        initial['room'] = int(room_id)

    form = AllotmentForm(request.POST or None, initial=initial)

    if request.method == 'POST':
        try:
            with transaction.atomic():
                if form.is_valid():
                    allotment = form.save()
                    messages.success(
                        request,
                        f'Room {allotment.room.room_number} given to '
                        f'{allotment.resident.display_name}.',
                    )
                    return redirect('rooms:room_detail', pk=allotment.room.pk)
        except IntegrityError:
            form.add_error(
                None,
                'This student already has an active room booking. Please refresh and try again.',
            )

    room_qs = form.fields['room'].queryset
    resident_qs = form.fields['resident'].queryset
    has_any_rooms = room_qs.exists()
    has_available_rooms = any(r.occupied_count < r.capacity for r in room_qs)
    has_any_residents = User.objects.filter(
        role=User.Role.RESIDENT,
        is_active=True,
        approval_status=User.ApprovalStatus.APPROVED,
    ).exists()
    has_unallotted_residents = resident_qs.exists()

    return render(
        request,
        'rooms/allotment_form.html',
        {
            'form': form,
            'has_any_rooms': has_any_rooms,
            'has_available_rooms': has_available_rooms,
            'has_any_residents': has_any_residents,
            'has_unallotted_residents': has_unallotted_residents,
        },
    )


@role_required(User.Role.ADMIN)
@require_POST
def allotment_vacate(request, pk):
    """Mark an active allotment as vacated so the bed becomes available again."""
    allotment = get_object_or_404(Allotment, pk=pk)
    if not allotment.is_active:
        messages.info(request, 'This room booking is already vacated.')
    else:
        allotment.vacate()
        messages.success(
            request,
            f'{allotment.resident.display_name} vacated Room {allotment.room.room_number}.',
        )

    next_url = request.POST.get('next', '')
    if next_url == 'room_detail':
        return redirect('rooms:room_detail', pk=allotment.room.pk)
    return redirect('rooms:allotment_list')


@role_required(User.Role.RESIDENT)
@require_GET
def my_room(request):
    """
    Read-only Student view showing strictly the logged-in student's own allotment.
    No roommate details or other students' records are ever queried or displayed.
    """
    active_allotment = (
        Allotment.objects.select_related('room')
        .filter(resident=request.user, is_active=True)
        .first()
    )
    past_allotments = Allotment.objects.select_related('room').filter(
        resident=request.user,
        is_active=False,
    )

    context = {
        'active_allotment': active_allotment,
        'past_allotments': past_allotments,
    }
    return render(request, 'rooms/my_room.html', context)
