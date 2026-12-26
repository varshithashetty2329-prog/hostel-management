from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from complaints.models import Complaint
from fees.models import Fee
from rooms.models import Allotment, Room
from visitors.models import VisitorLog


class ReportsModuleTests(TestCase):
    """Tests for Warden-only summary reports covering occupancy, fees, complaints, and visitors."""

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
        self.room1 = Room.objects.create(
            room_number='101',
            room_type=Room.RoomType.DOUBLE,
            capacity=2,
            monthly_rent=Decimal('6000.00'),
        )
        self.room2 = Room.objects.create(
            room_number='102',
            room_type=Room.RoomType.SINGLE,
            capacity=1,
            monthly_rent=Decimal('8000.00'),
        )
        Allotment.objects.create(room=self.room1, resident=self.s1)
        Allotment.objects.create(room=self.room2, resident=self.s2)

        today = timezone.localdate()
        # Paid fee
        Fee.objects.create(
            resident=self.s1,
            room=self.room1,
            month=11,
            year=2026,
            base_amount=Decimal('6000.00'),
            due_date=today - timedelta(days=30),
            status=Fee.Status.PAID,
            total_paid=Decimal('6000.00'),
            paid_at=timezone.now(),
            receipt_number='RCP-2026-0001',
            transaction_ref='SIM-20261101-0001',
        )
        # Pending fee (not yet due)
        Fee.objects.create(
            resident=self.s1,
            room=self.room1,
            month=12,
            year=2026,
            base_amount=Decimal('6000.00'),
            due_date=today + timedelta(days=5),
            status=Fee.Status.PENDING,
        )
        # Overdue fee (past due + late fine)
        Fee.objects.create(
            resident=self.s2,
            room=self.room2,
            month=11,
            year=2026,
            base_amount=Decimal('8000.00'),
            due_date=today - timedelta(days=5),
            late_fine=Decimal('250.00'),
            status=Fee.Status.PENDING,
        )

        # Complaints
        Complaint.objects.create(
            resident=self.s1,
            room=self.room1,
            category=Complaint.Category.WATER,
            description='Tap leaking.',
            status=Complaint.Status.OPEN,
        )
        Complaint.objects.create(
            resident=self.s2,
            room=self.room2,
            category=Complaint.Category.ROOM,
            description='Door lock tight.',
            status=Complaint.Status.IN_PROGRESS,
        )
        Complaint.objects.create(
            resident=self.s1,
            room=self.room1,
            category=Complaint.Category.CLEANING,
            description='Floor cleaned.',
            status=Complaint.Status.RESOLVED,
        )

        # Visitors (one checked out, one still inside)
        now = timezone.now()
        VisitorLog.objects.create(
            resident=self.s1,
            logged_by=self.security,
            visitor_name='Anil Kumar',
            visitor_phone='9000011111',
            purpose='Parent visit',
            check_in_time=now - timedelta(minutes=30),
            check_out_time=now,
        )
        VisitorLog.objects.create(
            resident=self.s2,
            logged_by=self.security,
            visitor_name='Kiran Patel',
            visitor_phone='9000022222',
            purpose='Delivery',
        )

    def test_warden_sees_all_report_sections_and_accurate_totals(self):
        self.client.force_login(self.warden)
        resp = self.client.get(reverse('reports:summary'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Print Report')

        # Occupancy: 2 rooms, 3 beds, 2 filled, 1 vacant
        self.assertEqual(resp.context['total_rooms'], 2)
        self.assertEqual(resp.context['total_beds'], 3)
        self.assertEqual(resp.context['filled_beds'], 2)
        self.assertEqual(resp.context['vacant_beds'], 1)

        # Fees: 6000 collected, 6000 pending, 8250 overdue (incl. 250 late fine)
        self.assertEqual(resp.context['fees_collected'], Decimal('6000.00'))
        self.assertEqual(resp.context['fees_pending'], Decimal('6000.00'))
        self.assertEqual(resp.context['fees_overdue'], Decimal('8250.00'))
        self.assertEqual(len(resp.context['unpaid_fees']), 2)
        self.assertContains(resp, 'Meera Patel')
        self.assertContains(resp, 'Ravi Kumar')

        # Complaints: 1 open, 1 in progress, 1 resolved
        self.assertEqual(resp.context['open_complaints_count'], 1)
        self.assertEqual(resp.context['in_progress_complaints_count'], 1)
        self.assertEqual(resp.context['resolved_complaints_count'], 1)

        # Visitors: 2 today, 1 still inside
        self.assertEqual(resp.context['visitors_today_count'], 2)
        self.assertEqual(resp.context['visitors_inside_count'], 1)
        self.assertContains(resp, 'Kiran Patel')

    def test_reports_fee_month_filter(self):
        self.client.force_login(self.warden)
        resp = self.client.get(reverse('reports:summary') + '?month=12&year=2026')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['fees_collected'], Decimal('0.00'))
        self.assertEqual(resp.context['fees_pending'], Decimal('6000.00'))
        self.assertEqual(resp.context['fees_overdue'], Decimal('0.00'))
        self.assertEqual(len(resp.context['unpaid_fees']), 1)

    def test_only_warden_can_access_reports(self):
        # Unauthenticated redirects to login chooser.
        anon = self.client.get(reverse('reports:summary'))
        self.assertEqual(anon.status_code, 302)

        # Student and Security get 403.
        self.client.force_login(self.s1)
        self.assertEqual(self.client.get(reverse('reports:summary')).status_code, 403)

        self.client.force_login(self.security)
        self.assertEqual(self.client.get(reverse('reports:summary')).status_code, 403)
