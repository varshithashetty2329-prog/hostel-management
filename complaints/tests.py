from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from rooms.models import Allotment, Room

from .models import Complaint


class ComplaintsModuleTests(TestCase):
    """Tests for raising, filtering, updating complaints, privacy, and role permissions."""

    def setUp(self):
        self.warden = User.objects.create_user(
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
        self.s1 = User.objects.create_user(
            username='9876543210',
            password='StrongPassword@123',
            first_name='Ravi',
            last_name='Kumar',
            phone='9876543210',
            role=User.Role.RESIDENT,
        )
        self.s2 = User.objects.create_user(
            username='9123456789',
            password='StrongPassword@123',
            first_name='Meera',
            last_name='Patel',
            phone='9123456789',
            role=User.Role.RESIDENT,
        )
        self.room = Room.objects.create(
            room_number='101',
            room_type=Room.RoomType.DOUBLE,
            capacity=2,
            monthly_rent=Decimal('6000.00'),
        )
        Allotment.objects.create(room=self.room, resident=self.s1)

    def test_student_raises_complaint_auto_fills_room_and_defaults_open(self):
        self.client.force_login(self.s1)
        resp = self.client.post(
            reverse('complaints:create'),
            {
                'category': Complaint.Category.ELECTRICITY,
                'description': 'Ceiling fan is not working in my room.',
            },
            follow=True,
        )
        complaint = Complaint.objects.get(resident=self.s1)
        self.assertRedirects(resp, reverse('complaints:detail', args=[complaint.pk]))
        self.assertEqual(complaint.status, Complaint.Status.OPEN)
        self.assertEqual(complaint.room, self.room)
        self.assertEqual(complaint.category, Complaint.Category.ELECTRICITY)
        self.assertIsNone(complaint.resolved_at)

    def test_warden_assigns_staff_adds_remark_and_updates_status(self):
        complaint = Complaint.objects.create(
            resident=self.s1,
            room=self.room,
            category=Complaint.Category.WATER,
            description='Tap is leaking in bathroom.',
        )
        self.client.force_login(self.warden)

        # Move to In Progress
        resp = self.client.post(
            reverse('complaints:detail', args=[complaint.pk]),
            {
                'status': Complaint.Status.IN_PROGRESS,
                'assigned_to': 'Ramesh - Plumber',
                'admin_remarks': 'Plumber will visit at 4 PM today.',
            },
            follow=True,
        )
        self.assertRedirects(resp, reverse('complaints:detail', args=[complaint.pk]))
        complaint.refresh_from_db()
        self.assertEqual(complaint.status, Complaint.Status.IN_PROGRESS)
        self.assertEqual(complaint.assigned_to, 'Ramesh - Plumber')
        self.assertIsNone(complaint.resolved_at)

        # Move to Resolved -> resolved_at stamped automatically
        self.client.post(
            reverse('complaints:detail', args=[complaint.pk]),
            {
                'status': Complaint.Status.RESOLVED,
                'assigned_to': 'Ramesh - Plumber',
                'admin_remarks': 'Washer replaced, leak fixed.',
            },
        )
        complaint.refresh_from_db()
        self.assertEqual(complaint.status, Complaint.Status.RESOLVED)
        self.assertIsNotNone(complaint.resolved_at)

        # Student sees updated status, staff name, and Warden's remark.
        self.client.force_login(self.s1)
        student_view = self.client.get(reverse('complaints:detail', args=[complaint.pk]))
        self.assertEqual(student_view.status_code, 200)
        self.assertContains(student_view, 'Resolved')
        self.assertContains(student_view, 'Ramesh - Plumber')
        self.assertContains(student_view, 'Washer replaced, leak fixed.')

        # Reopening clears resolved_at.
        self.client.force_login(self.warden)
        self.client.post(
            reverse('complaints:detail', args=[complaint.pk]),
            {
                'status': Complaint.Status.OPEN,
                'assigned_to': 'Ramesh - Plumber',
                'admin_remarks': 'Leaking again, checking again.',
            },
        )
        complaint.refresh_from_db()
        self.assertIsNone(complaint.resolved_at)

    def test_warden_filters_complaints_by_status(self):
        Complaint.objects.create(
            resident=self.s1,
            room=self.room,
            category=Complaint.Category.ROOM,
            description='Broken latch.',
            status=Complaint.Status.OPEN,
        )
        Complaint.objects.create(
            resident=self.s2,
            category=Complaint.Category.FOOD,
            description='Dinner was cold.',
            status=Complaint.Status.IN_PROGRESS,
        )
        Complaint.objects.create(
            resident=self.s1,
            room=self.room,
            category=Complaint.Category.CLEANING,
            description='Corridor cleaned late.',
            status=Complaint.Status.RESOLVED,
        )

        self.client.force_login(self.warden)
        for status_val in ('OPEN', 'IN_PROGRESS', 'RESOLVED'):
            resp = self.client.get(reverse('complaints:complaint_list') + f'?status={status_val}')
            self.assertEqual(len(resp.context['complaints']), 1)

    def test_student_privacy_and_role_permissions(self):
        c1 = Complaint.objects.create(
            resident=self.s1,
            room=self.room,
            category=Complaint.Category.ROOM,
            description='My private room issue.',
        )
        c2 = Complaint.objects.create(
            resident=self.s2,
            category=Complaint.Category.OTHER,
            description='Meera secret complaint.',
        )

        # Student 1 sees only own complaints.
        self.client.force_login(self.s1)
        my_resp = self.client.get(reverse('complaints:my_complaints'))
        self.assertEqual(my_resp.status_code, 200)
        self.assertContains(my_resp, 'My private room issue.')
        self.assertNotContains(my_resp, 'Meera secret complaint.')

        # Student 1 cannot open Student 2's complaint URL.
        self.assertEqual(
            self.client.get(reverse('complaints:detail', args=[c2.pk])).status_code,
            404,
        )
        # Student 1 cannot update status via POST on their own complaint.
        self.client.post(
            reverse('complaints:detail', args=[c1.pk]),
            {'status': Complaint.Status.RESOLVED, 'admin_remarks': 'Hacked'},
        )
        c1.refresh_from_db()
        self.assertEqual(c1.status, Complaint.Status.OPEN)

        # Student cannot open Warden complaint list.
        self.assertEqual(
            self.client.get(reverse('complaints:complaint_list')).status_code,
            403,
        )

        # Security receives 403 on all complaint pages.
        self.client.force_login(self.security)
        self.assertEqual(self.client.get(reverse('complaints:complaint_list')).status_code, 403)
        self.assertEqual(self.client.get(reverse('complaints:my_complaints')).status_code, 403)
        self.assertEqual(self.client.get(reverse('complaints:create')).status_code, 403)
        self.assertEqual(
            self.client.get(reverse('complaints:detail', args=[c1.pk])).status_code, 403
        )
