from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from rooms.models import Allotment, Room

from .models import Fee


class FeesModuleTests(TestCase):
    """Tests for monthly fee billing, late fines, simulated payments, receipts, and privacy."""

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
            parent_name='Suresh Kumar',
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
        self.s_no_room = User.objects.create_user(
            username='9000011111',
            password='StrongPassword@123',
            first_name='No',
            last_name='Room',
            phone='9000011111',
            role=User.Role.RESIDENT,
        )
        self.room = Room.objects.create(
            room_number='101',
            room_type=Room.RoomType.DOUBLE,
            capacity=2,
            monthly_rent=Decimal('6000.00'),
        )
        self.a1 = Allotment.objects.create(room=self.room, resident=self.s1)
        self.a2 = Allotment.objects.create(room=self.room, resident=self.s2)

    def test_generate_monthly_fees_only_for_students_with_rooms_and_no_duplicates(self):
        self.client.force_login(self.warden)
        due = timezone.localdate() + timedelta(days=5)

        resp = self.client.post(
            reverse('fees:generate_monthly_fees'),
            {'month': 12, 'year': 2026, 'due_date': due.isoformat(), 'late_fine': '200.00'},
            follow=True,
        )
        self.assertRedirects(resp, reverse('fees:fee_list'))
        self.assertEqual(Fee.objects.count(), 2)
        self.assertFalse(Fee.objects.filter(resident=self.s_no_room).exists())
        fee = Fee.objects.get(resident=self.s1, month=12, year=2026)
        self.assertEqual(fee.base_amount, Decimal('6000.00'))
        self.assertEqual(fee.late_fine, Decimal('200.00'))

        # Running generate again for the same month must skip already-billed students.
        resp2 = self.client.post(
            reverse('fees:generate_monthly_fees'),
            {'month': 12, 'year': 2026, 'due_date': due.isoformat(), 'late_fine': '200.00'},
            follow=True,
        )
        self.assertEqual(Fee.objects.count(), 2)
        self.assertContains(resp2, 'already billed')

    def test_database_prevents_duplicate_fee_for_same_month(self):
        due = timezone.localdate() + timedelta(days=5)
        Fee.objects.create(
            resident=self.s1,
            room=self.room,
            month=11,
            year=2026,
            base_amount=Decimal('6000.00'),
            due_date=due,
        )
        with self.assertRaises(IntegrityError):
            Fee.objects.create(
                resident=self.s1,
                room=self.room,
                month=11,
                year=2026,
                base_amount=Decimal('6000.00'),
                due_date=due,
            )

    def test_student_single_fee_blocks_duplicate_month(self):
        self.client.force_login(self.warden)
        due = timezone.localdate() + timedelta(days=5)
        payload = {
            'allotment': self.a1.pk,
            'month': 10,
            'year': 2026,
            'due_date': due.isoformat(),
            'late_fine': '100.00',
        }
        r1 = self.client.post(reverse('fees:single_fee_create'), payload)
        self.assertRedirects(r1, reverse('fees:fee_list'))

        r2 = self.client.post(reverse('fees:single_fee_create'), payload)
        self.assertEqual(r2.status_code, 200)
        self.assertContains(r2, 'cannot be billed twice')
        self.assertEqual(Fee.objects.filter(resident=self.s1, month=10, year=2026).count(), 1)

    def test_student_pay_on_time_no_fine_and_creates_printable_receipt(self):
        due = timezone.localdate() + timedelta(days=5)
        fee = Fee.objects.create(
            resident=self.s1,
            room=self.room,
            month=12,
            year=2026,
            base_amount=Decimal('6000.00'),
            due_date=due,
            late_fine=Decimal('250.00'),
        )
        self.client.force_login(self.s1)
        resp = self.client.post(reverse('fees:pay_fee', args=[fee.pk]), follow=True)
        self.assertRedirects(resp, reverse('fees:receipt', args=[fee.pk]))
        fee.refresh_from_db()
        self.assertTrue(fee.is_paid)
        self.assertEqual(fee.fine_charged, Decimal('0.00'))
        self.assertEqual(fee.total_paid, Decimal('6000.00'))
        self.assertIsNotNone(fee.receipt_number)
        self.assertContains(resp, fee.receipt_number)
        self.assertContains(resp, 'Simulated Payment')
        self.assertContains(resp, 'Print Receipt')

        # Paying the same fee again must not overwrite paid_at or receipt number.
        old_paid_at = fee.paid_at
        old_receipt = fee.receipt_number
        resp_again = self.client.post(reverse('fees:pay_fee', args=[fee.pk]), follow=True)
        self.assertContains(resp_again, 'already paid')
        fee.refresh_from_db()
        self.assertEqual(fee.paid_at, old_paid_at)
        self.assertEqual(fee.receipt_number, old_receipt)

    def test_overdue_fee_charges_late_fine_when_paid(self):
        past_due = timezone.localdate() - timedelta(days=3)
        fee = Fee.objects.create(
            resident=self.s1,
            room=self.room,
            month=11,
            year=2026,
            base_amount=Decimal('6000.00'),
            due_date=past_due,
            late_fine=Decimal('300.00'),
        )
        self.assertTrue(fee.is_overdue)
        self.assertEqual(fee.display_status, 'Overdue')
        self.assertEqual(fee.total_due, Decimal('6300.00'))

        self.client.force_login(self.s1)
        self.client.post(reverse('fees:pay_fee', args=[fee.pk]))
        fee.refresh_from_db()
        self.assertEqual(fee.fine_charged, Decimal('300.00'))
        self.assertEqual(fee.total_paid, Decimal('6300.00'))

    def test_student_privacy_and_role_permissions(self):
        due = timezone.localdate() + timedelta(days=5)
        f1 = Fee.objects.create(
            resident=self.s1,
            room=self.room,
            month=12,
            year=2026,
            base_amount=Decimal('6000.00'),
            due_date=due,
        )
        f2 = Fee.objects.create(
            resident=self.s2,
            room=self.room,
            month=12,
            year=2026,
            base_amount=Decimal('6000.00'),
            due_date=due,
            status=Fee.Status.PAID,
            total_paid=Decimal('6000.00'),
            paid_at=timezone.now(),
            receipt_number='RCP-2026-9999',
            transaction_ref='SIM-TEST-9999',
        )

        # Student 1 sees only own fees, never Student 2's name or receipt.
        self.client.force_login(self.s1)
        my_fees_resp = self.client.get(reverse('fees:my_fees'))
        self.assertEqual(my_fees_resp.status_code, 200)
        self.assertNotContains(my_fees_resp, 'Meera')
        self.assertNotContains(my_fees_resp, 'RCP-2026-9999')

        # Student 1 cannot pay or open Student 2's receipt.
        self.assertEqual(self.client.post(reverse('fees:pay_fee', args=[f2.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse('fees:receipt', args=[f2.pk])).status_code, 404)

        # Student cannot open Warden fee pages.
        self.assertEqual(self.client.get(reverse('fees:fee_list')).status_code, 403)
        self.assertEqual(self.client.get(reverse('fees:generate_monthly_fees')).status_code, 403)
        self.assertEqual(self.client.get(reverse('fees:single_fee_create')).status_code, 403)

        # Security gets 403 on all fee pages.
        self.client.force_login(self.security)
        self.assertEqual(self.client.get(reverse('fees:fee_list')).status_code, 403)
        self.assertEqual(self.client.get(reverse('fees:my_fees')).status_code, 403)
        self.assertEqual(self.client.get(reverse('fees:receipt', args=[f2.pk])).status_code, 403)

        # Warden can view both fees and open paid receipts.
        self.client.force_login(self.warden)
        self.assertEqual(self.client.get(reverse('fees:fee_list')).status_code, 200)
        self.assertEqual(self.client.get(reverse('fees:receipt', args=[f2.pk])).status_code, 200)
        # Unpaid fee redirects cleanly with warning.
        self.assertRedirects(
            self.client.get(reverse('fees:receipt', args=[f1.pk])),
            reverse('fees:fee_list'),
        )

    def test_warden_status_filters_paid_pending_overdue(self):
        today = timezone.localdate()
        Fee.objects.create(
            resident=self.s1,
            room=self.room,
            month=12,
            year=2026,
            base_amount=Decimal('6000.00'),
            due_date=today + timedelta(days=5),
            status=Fee.Status.PENDING,
        )
        Fee.objects.create(
            resident=self.s2,
            room=self.room,
            month=11,
            year=2026,
            base_amount=Decimal('6000.00'),
            due_date=today - timedelta(days=5),
            late_fine=Decimal('150.00'),
            status=Fee.Status.PENDING,
        )
        Fee.objects.create(
            resident=self.s1,
            room=self.room,
            month=10,
            year=2026,
            base_amount=Decimal('6000.00'),
            due_date=today - timedelta(days=30),
            status=Fee.Status.PAID,
            total_paid=Decimal('6000.00'),
            paid_at=timezone.now(),
            receipt_number='RCP-2026-0100',
            transaction_ref='SIM-20261001-0100',
        )

        self.client.force_login(self.warden)
        paid = self.client.get(reverse('fees:fee_list') + '?status=paid')
        self.assertEqual(len(paid.context['fees']), 1)

        pending = self.client.get(reverse('fees:fee_list') + '?status=pending')
        self.assertEqual(len(pending.context['fees']), 1)

        overdue = self.client.get(reverse('fees:fee_list') + '?status=overdue')
        self.assertEqual(len(overdue.context['fees']), 1)

        # Verify Paid and Pending tabs and columns are rendered with totals.
        tabs_page = self.client.get(reverse('fees:fee_list'))
        self.assertContains(tabs_page, 'Pending')
        self.assertContains(tabs_page, 'Paid')
        self.assertContains(tabs_page, 'Payment Date')
        self.assertContains(tabs_page, 'Due Date')
        self.assertContains(tabs_page, 'Total Pending')
        self.assertContains(tabs_page, 'Total Paid')
        self.assertContains(tabs_page, 'Overdue')
        self.assertEqual(len(tabs_page.context['paid_fees']), 1)
        self.assertEqual(len(tabs_page.context['pending_fees']), 2)

    def test_full_student_flow_signup_approve_login_room_fee_pay_tabs(self):
        # 1. New student signs up.
        signup_resp = self.client.post(
            reverse('accounts:login'),
            {
                'action': 'signup',
                'role': User.Role.RESIDENT,
                'full_name': 'Ananya Verma',
                'phone': '9444400001',
                'parent_name': 'Rajesh Verma',
                'password1': 'Ananya@2026',
                'password2': 'Ananya@2026',
            },
            follow=True,
        )
        self.assertRedirects(signup_resp, reverse('accounts:login'))
        student = User.objects.get(phone='9444400001')
        self.assertEqual(student.approval_status, User.ApprovalStatus.PENDING)
        self.assertFalse(student.is_active)

        # 2. Cannot log in while pending (shows clear waiting message).
        blocked = self.client.post(
            reverse('accounts:login'),
            {
                'action': 'login',
                'role': User.Role.RESIDENT,
                'identifier': '9444400001',
                'password': 'Ananya@2026',
            },
        )
        self.assertContains(blocked, 'waiting for Warden approval')
        self.assertNotIn('_auth_user_id', self.client.session)

        # 3. Warden sees student ONLY in Pending Requests (not yet in Give Room / Visitors).
        self.client.force_login(self.warden)
        self.assertContains(self.client.get(reverse('accounts:pending_requests')), 'Ananya Verma')
        self.assertNotContains(self.client.get(reverse('rooms:allotment_create')), 'Ananya Verma')
        self.client.force_login(self.security)
        self.assertNotContains(self.client.get(reverse('visitors:create')), 'Ananya Verma')

        # 4. Warden approves student -> appears in People, Give Room, and Visitors dropdowns.
        self.client.force_login(self.warden)
        self.client.post(reverse('accounts:approve_request', args=[student.pk]))
        student.refresh_from_db()
        self.assertEqual(student.approval_status, User.ApprovalStatus.APPROVED)
        self.assertTrue(student.is_active)
        self.assertFalse(student.is_staff)
        self.assertFalse(student.is_superuser)

        self.assertContains(self.client.get(reverse('accounts:user_list')), 'Ananya Verma')
        self.assertContains(self.client.get(reverse('rooms:allotment_create')), 'Ananya Verma')
        self.client.force_login(self.security)
        self.assertContains(self.client.get(reverse('visitors:create')), 'Ananya Verma')

        # 5. Student tests wrong password message, then logs in with correct password.
        self.client.logout()
        wrong_pw = self.client.post(
            reverse('accounts:login'),
            {
                'action': 'login',
                'role': User.Role.RESIDENT,
                'identifier': '9444400001',
                'password': 'WrongPassword99',
            },
        )
        self.assertContains(wrong_pw, 'Wrong password')
        self.assertNotIn('_auth_user_id', self.client.session)

        ok_login = self.client.post(
            reverse('accounts:login'),
            {
                'action': 'login',
                'role': User.Role.RESIDENT,
                'identifier': '9444400001',
                'password': 'Ananya@2026',
            },
        )
        self.assertRedirects(ok_login, reverse('accounts:resident_dashboard'))

        # 6. Warden gives a room to the new student.
        room2 = Room.objects.create(
            room_number='202',
            room_type=Room.RoomType.SINGLE,
            capacity=1,
            monthly_rent=Decimal('7500.00'),
        )
        self.client.force_login(self.warden)
        self.client.post(
            reverse('rooms:allotment_create'),
            {
                'room': room2.pk,
                'resident': student.pk,
                'allotted_date': timezone.localdate().isoformat(),
            },
        )
        self.assertContains(self.client.get(reverse('fees:single_fee_create')), 'Ananya Verma')

        # 7. Warden creates one current fee and one overdue fee for Ananya.
        today = timezone.localdate()
        self.client.post(
            reverse('fees:generate_monthly_fees'),
            {'month': 12, 'year': 2026, 'due_date': (today + timedelta(days=7)).isoformat(), 'late_fine': '200.00'},
        )
        self.client.post(
            reverse('fees:generate_monthly_fees'),
            {'month': 11, 'year': 2026, 'due_date': (today - timedelta(days=5)).isoformat(), 'late_fine': '200.00'},
        )
        dec_fee = Fee.objects.get(resident=student, month=12, year=2026)
        nov_fee = Fee.objects.get(resident=student, month=11, year=2026)

        # 8. Student pays December fee (on time); November stays overdue.
        self.client.force_login(student)
        pay_resp = self.client.post(reverse('fees:pay_fee', args=[dec_fee.pk]), follow=True)
        self.assertRedirects(pay_resp, reverse('fees:receipt', args=[dec_fee.pk]))

        # 9. Warden checks Paid and Pending tabs.
        self.client.force_login(self.warden)
        fees_page = self.client.get(reverse('fees:fee_list'))
        self.assertIn(dec_fee, fees_page.context['paid_fees'])
        self.assertIn(nov_fee, fees_page.context['pending_fees'])
        self.assertEqual(fees_page.context['paid_total'], Decimal('7500.00'))
        # s1 (6000+200) + s2 (6000+200) + Ananya (7500+200) = 20100.00
        self.assertEqual(fees_page.context['overdue_total'], Decimal('20100.00'))
        self.assertContains(fees_page, 'Overdue')

        # Filtering by Ananya shows strictly her Paid (7500) and Overdue (7700) totals.
        filtered = self.client.get(reverse('fees:fee_list') + '?q=Ananya')
        self.assertEqual(filtered.context['paid_total'], Decimal('7500.00'))
        self.assertEqual(filtered.context['overdue_total'], Decimal('7700.00'))
