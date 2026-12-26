from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from rooms.models import Allotment, Room

from .models import VisitorLog


class VisitorsModuleTests(TestCase):
    """Tests for visitor check-in, check-out, search, student privacy, and role permissions."""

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
            first_name='Suresh',
            last_name='Nair',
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
            room_number='204',
            room_type=Room.RoomType.DOUBLE,
            capacity=2,
            monthly_rent=Decimal('6000.00'),
        )
        Allotment.objects.create(room=self.room, resident=self.s1)

    def test_security_adds_visitor_and_auto_saves_check_in_time(self):
        self.client.force_login(self.security)
        form_page = self.client.get(reverse('visitors:create'))
        self.assertEqual(form_page.status_code, 200)
        self.assertContains(form_page, 'Ravi Kumar (@9876543210) - Room 204')

        resp = self.client.post(
            reverse('visitors:create'),
            {
                'visitor_name': 'Suresh Kumar',
                'visitor_phone': '9000012345',
                'purpose': 'Parent visit',
                'resident': self.s1.pk,
            },
            follow=True,
        )
        self.assertRedirects(resp, reverse('visitors:visitor_list'))
        log = VisitorLog.objects.get(visitor_name='Suresh Kumar')
        self.assertEqual(log.logged_by, self.security)
        self.assertEqual(log.resident, self.s1)
        self.assertIsNotNone(log.check_in_time)
        self.assertIsNone(log.check_out_time)
        self.assertTrue(log.is_inside)

    def test_security_checks_out_visitor_and_prevents_double_checkout(self):
        log = VisitorLog.objects.create(
            resident=self.s1,
            logged_by=self.security,
            visitor_name='Delivery Boy',
            visitor_phone='9988776655',
            purpose='Courier delivery',
        )
        self.client.force_login(self.security)
        checkout_url = reverse('visitors:checkout', args=[log.pk])
        self.assertEqual(self.client.get(checkout_url).status_code, 405)

        self.client.post(checkout_url)
        log.refresh_from_db()
        self.assertIsNotNone(log.check_out_time)
        self.assertFalse(log.is_inside)
        first_checkout = log.check_out_time

        # Clicking check out again leaves original check_out_time intact.
        resp = self.client.post(checkout_url, follow=True)
        self.assertContains(resp, 'already checked out')
        log.refresh_from_db()
        self.assertEqual(log.check_out_time, first_checkout)

    def test_warden_can_view_and_search_all_visitors(self):
        VisitorLog.objects.create(
            resident=self.s1,
            logged_by=self.security,
            visitor_name='Anil Kumar',
            visitor_phone='9111122222',
            purpose='Family visit',
        )
        VisitorLog.objects.create(
            resident=self.s2,
            logged_by=self.security,
            visitor_name='Kiran Rao',
            visitor_phone='9333344444',
            purpose='Study',
        )
        self.client.force_login(self.warden)
        all_resp = self.client.get(reverse('visitors:visitor_list'))
        self.assertEqual(all_resp.status_code, 200)
        self.assertContains(all_resp, 'Anil Kumar')
        self.assertContains(all_resp, 'Kiran Rao')

        # Search by room number finds Ravi's visitor.
        room_search = self.client.get(reverse('visitors:visitor_list') + '?q=204')
        self.assertEqual(len(room_search.context['logs']), 1)
        self.assertEqual(room_search.context['logs'][0].visitor_name, 'Anil Kumar')

        # Search by visitor name finds Meera's visitor.
        name_search = self.client.get(reverse('visitors:visitor_list') + '?q=Kiran')
        self.assertEqual(len(name_search.context['logs']), 1)

    def test_student_privacy_and_role_permissions(self):
        log1 = VisitorLog.objects.create(
            resident=self.s1,
            logged_by=self.security,
            visitor_name='Ravi Parent',
            visitor_phone='9000000001',
            purpose='Parent visit',
        )
        VisitorLog.objects.create(
            resident=self.s2,
            logged_by=self.security,
            visitor_name='Meera Private Guest',
            visitor_phone='9000000002',
            purpose='Private visit',
        )

        # Student sees strictly their own visitors (read-only).
        self.client.force_login(self.s1)
        my_resp = self.client.get(reverse('visitors:my_visitors'))
        self.assertEqual(my_resp.status_code, 200)
        self.assertContains(my_resp, 'Ravi Parent')
        self.assertNotContains(my_resp, 'Meera Private Guest')

        # Student cannot open Security/Warden visitor pages or check out visitors.
        self.assertEqual(self.client.get(reverse('visitors:visitor_list')).status_code, 403)
        self.assertEqual(self.client.get(reverse('visitors:create')).status_code, 403)
        self.assertEqual(
            self.client.post(reverse('visitors:checkout', args=[log1.pk])).status_code,
            403,
        )

        # Warden can view list, but only Security adds/checks out visitors.
        self.client.force_login(self.warden)
        self.assertEqual(self.client.get(reverse('visitors:create')).status_code, 403)
        self.assertEqual(
            self.client.post(reverse('visitors:checkout', args=[log1.pk])).status_code,
            403,
        )
        self.assertEqual(self.client.get(reverse('visitors:my_visitors')).status_code, 403)

        # Security cannot open Student's my_visitors page.
        self.client.force_login(self.security)
        self.assertEqual(self.client.get(reverse('visitors:my_visitors')).status_code, 403)
