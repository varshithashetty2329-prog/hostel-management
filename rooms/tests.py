from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User

from .models import Allotment, Room


class RoomsModuleTests(TestCase):
    """Tests for room management, full-room blocking, vacating, and resident privacy."""

    def setUp(self):
        self.admin = User.objects.create_user(
            username='warden',
            password='StrongPassword@123',
            first_name='Asha',
            last_name='Rao',
            role=User.Role.ADMIN,
        )
        self.security = User.objects.create_user(
            username='guard',
            password='StrongPassword@123',
            role=User.Role.SECURITY,
        )
        self.r1 = User.objects.create_user(
            username='res1',
            password='StrongPassword@123',
            first_name='Ravi',
            last_name='Kumar',
            role=User.Role.RESIDENT,
        )
        self.r2 = User.objects.create_user(
            username='res2',
            password='StrongPassword@123',
            first_name='Meera',
            last_name='Patel',
            role=User.Role.RESIDENT,
        )
        self.r3 = User.objects.create_user(
            username='res3',
            password='StrongPassword@123',
            first_name='Kiran',
            last_name='Desai',
            role=User.Role.RESIDENT,
        )
        self.room = Room.objects.create(
            room_number='101',
            floor='1st Floor',
            room_type=Room.RoomType.DOUBLE,
            capacity=2,
            monthly_rent=Decimal('6500.00'),
        )

    def test_full_room_blocks_third_allotment_in_model_and_view(self):
        Allotment.objects.create(room=self.room, resident=self.r1)
        Allotment.objects.create(room=self.room, resident=self.r2)
        self.assertTrue(self.room.is_full)

        # Model-level check blocks over-allotment.
        third = Allotment(room=self.room, resident=self.r3)
        with self.assertRaises(ValidationError) as ctx:
            third.full_clean()
        self.assertIn('already full', str(ctx.exception).lower())

        # View-level check also blocks over-allotment via POST.
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse('rooms:allotment_create'),
            {
                'room': self.room.pk,
                'resident': self.r3.pk,
                'allotted_date': timezone.localdate().isoformat(),
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'already full')
        self.assertEqual(Allotment.objects.filter(room=self.room, is_active=True).count(), 2)

    def test_vacating_frees_bed_for_new_resident(self):
        a1 = Allotment.objects.create(room=self.room, resident=self.r1)
        Allotment.objects.create(room=self.room, resident=self.r2)

        self.client.force_login(self.admin)
        self.client.post(reverse('rooms:allotment_vacate', args=[a1.pk]))
        a1.refresh_from_db()
        self.assertFalse(a1.is_active)
        self.assertIsNotNone(a1.vacated_date)
        self.assertEqual(self.room.vacant_count, 1)

        # Now r3 can be allotted into room 101.
        response = self.client.post(
            reverse('rooms:allotment_create'),
            {
                'room': self.room.pk,
                'resident': self.r3.pk,
                'allotted_date': timezone.localdate().isoformat(),
            },
        )
        self.assertRedirects(response, reverse('rooms:room_detail', args=[self.room.pk]))
        self.assertEqual(Allotment.objects.filter(room=self.room, is_active=True).count(), 2)

    def test_cannot_give_resident_two_active_rooms(self):
        room2 = Room.objects.create(
            room_number='102',
            room_type=Room.RoomType.SINGLE,
            capacity=1,
            monthly_rent=Decimal('8500.00'),
        )
        Allotment.objects.create(room=self.room, resident=self.r1)
        dup = Allotment(room=room2, resident=self.r1)
        with self.assertRaises(ValidationError):
            dup.full_clean()

    def test_cannot_lower_capacity_below_active_occupants(self):
        Allotment.objects.create(room=self.room, resident=self.r1)
        Allotment.objects.create(room=self.room, resident=self.r2)
        self.room.capacity = 1
        with self.assertRaises(ValidationError):
            self.room.full_clean()

    def test_cannot_allot_inactive_room(self):
        self.room.is_active = False
        self.room.save()
        allotment = Allotment(room=self.room, resident=self.r1)
        with self.assertRaises(ValidationError):
            allotment.full_clean()

    def test_resident_privacy_and_role_blocking(self):
        Allotment.objects.create(room=self.room, resident=self.r1)
        Allotment.objects.create(room=self.room, resident=self.r2)

        # Resident 1 sees ONLY their own room details, NOT Resident 2's name.
        self.client.force_login(self.r1)
        my_room_resp = self.client.get(reverse('rooms:my_room'))
        self.assertEqual(my_room_resp.status_code, 200)
        self.assertContains(my_room_resp, '101')
        self.assertNotContains(my_room_resp, 'Meera')

        # Resident cannot open admin room management pages.
        self.assertEqual(self.client.get(reverse('rooms:room_list')).status_code, 403)
        self.assertEqual(self.client.get(reverse('rooms:allotment_list')).status_code, 403)
        self.assertEqual(
            self.client.get(reverse('rooms:room_detail', args=[self.room.pk])).status_code,
            403,
        )

        # Security cannot access room management or resident my_room.
        self.client.force_login(self.security)
        self.assertEqual(self.client.get(reverse('rooms:room_list')).status_code, 403)
        self.assertEqual(self.client.get(reverse('rooms:my_room')).status_code, 403)

    def test_allotment_dropdown_labels_and_empty_states(self):
        self.client.force_login(self.admin)
        # Resident dropdown displays Full Name (@username).
        resp = self.client.get(reverse('rooms:allotment_create'))
        self.assertContains(resp, 'Ravi Kumar (@res1)')

        # Delete rooms and residents to verify friendly empty-state prompts.
        Room.objects.all().delete()
        User.objects.filter(role=User.Role.RESIDENT).delete()
        empty_resp = self.client.get(reverse('rooms:allotment_create'))
        self.assertContains(empty_resp, 'No rooms yet.')
        self.assertContains(empty_resp, 'No students yet.')
        self.assertContains(empty_resp, 'Add Room')
        self.assertContains(empty_resp, 'Pending Requests')
        self.assertNotContains(empty_resp, 'Add Student')
