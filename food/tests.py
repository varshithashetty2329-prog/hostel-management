from datetime import date, datetime, timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from rooms.models import Allotment, Room

from .models import IST, MealPreference, is_meal_locked


class FoodCountModuleTests(TestCase):
    """Tests for Food Count, 9 PM IST lock, default Yes, eligible students, and permissions."""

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
        self.room = Room.objects.create(
            room_number='101',
            room_type=Room.RoomType.TRIPLE,
            capacity=3,
            monthly_rent=Decimal('6000.00'),
        )
        # Eligible student 1 (approved, active, with room)
        self.s1 = User.objects.create_user(
            username='9876543210',
            password='StrongPassword@123',
            first_name='Ravi',
            last_name='Kumar',
            phone='9876543210',
            role=User.Role.RESIDENT,
            approval_status=User.ApprovalStatus.APPROVED,
            is_active=True,
        )
        Allotment.objects.create(room=self.room, resident=self.s1)

        # Eligible student 2 (approved, active, with room)
        self.s2 = User.objects.create_user(
            username='9123456789',
            password='StrongPassword@123',
            first_name='Meera',
            last_name='Patel',
            phone='9123456789',
            role=User.Role.RESIDENT,
            approval_status=User.ApprovalStatus.APPROVED,
            is_active=True,
        )
        Allotment.objects.create(room=self.room, resident=self.s2)

        # Excluded: no room
        self.s_no_room = User.objects.create_user(
            username='9000011111',
            password='StrongPassword@123',
            first_name='No',
            last_name='Room',
            phone='9000011111',
            role=User.Role.RESIDENT,
            approval_status=User.ApprovalStatus.APPROVED,
            is_active=True,
        )

        # Excluded: pending approval (even if allotted in DB)
        self.s_pending = User.objects.create_user(
            username='9000022222',
            password='StrongPassword@123',
            first_name='Pending',
            last_name='Student',
            phone='9000022222',
            role=User.Role.RESIDENT,
            approval_status=User.ApprovalStatus.PENDING,
            is_active=False,
        )
        Allotment.objects.create(room=self.room, resident=self.s_pending)

    def test_ist_cutoff_at_9pm(self):
        tomorrow = date(2026, 12, 28)
        # 20:59:59 IST (= 15:29:59 UTC) -> open
        before = datetime(2026, 12, 27, 15, 29, 59, tzinfo=dt_timezone.utc)
        self.assertFalse(is_meal_locked(tomorrow, before))

        # 21:00:00 IST (= 15:30:00 UTC) -> locked
        exact = datetime(2026, 12, 27, 15, 30, 0, tzinfo=dt_timezone.utc)
        self.assertTrue(is_meal_locked(tomorrow, exact))

        # 21:30:00 IST -> locked
        after = datetime(2026, 12, 27, 21, 30, 0, tzinfo=IST)
        self.assertTrue(is_meal_locked(tomorrow, after))

    @patch('food.views.now_ist')
    @patch('accounts.views.now_ist')
    def test_no_answer_counts_as_yes_and_only_eligible_students_counted(
        self, mock_accounts_now, mock_food_now
    ):
        fake_now = datetime(2026, 12, 27, 18, 0, 0, tzinfo=IST)
        mock_food_now.return_value = fake_now
        mock_accounts_now.return_value = fake_now

        self.client.force_login(self.warden)
        resp = self.client.get(reverse('food:summary'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Food Count')

        # Only s1 and s2 are counted (no room & pending excluded).
        for day_key in ('today_summary', 'tomorrow_summary'):
            summary = resp.context[day_key]
            self.assertEqual(summary['total_students'], 2)
            for meal in summary['meals']:
                self.assertEqual(meal['eating'], 2)
                self.assertEqual(meal['skipping'], [])

    @patch('food.views.now_ist')
    @patch('accounts.views.now_ist')
    def test_student_saves_before_9pm_and_warden_sees_skipping(
        self, mock_accounts_now, mock_food_now
    ):
        fake_now = datetime(2026, 12, 27, 20, 59, 0, tzinfo=IST)
        mock_food_now.return_value = fake_now
        mock_accounts_now.return_value = fake_now

        self.client.force_login(self.s1)
        dash = self.client.get(reverse('accounts:resident_dashboard'))
        self.assertContains(dash, 'Will you eat tomorrow?')
        self.assertFalse(dash.context['tomorrow_locked'])

        # Attempt tampering with resident & meal_date -> ignored, only own tomorrow saved.
        save_resp = self.client.post(
            reverse('food:save'),
            {
                'breakfast': 'no',
                'lunch': 'yes',
                'dinner': 'no',
                'resident': self.s2.pk,
                'meal_date': '2020-01-01',
            },
            follow=True,
        )
        self.assertRedirects(save_resp, reverse('accounts:resident_dashboard'))
        tomorrow = date(2026, 12, 28)
        pref = MealPreference.objects.get(resident=self.s1, meal_date=tomorrow)
        self.assertFalse(pref.breakfast)
        self.assertTrue(pref.lunch)
        self.assertFalse(pref.dinner)
        self.assertFalse(MealPreference.objects.filter(resident=self.s2).exists())

        # Warden sees Ravi skipping Breakfast and Dinner tomorrow, and eating Lunch.
        self.client.force_login(self.warden)
        summary_resp = self.client.get(reverse('food:summary'))
        meals = {m['label']: m for m in summary_resp.context['tomorrow_summary']['meals']}
        self.assertEqual(meals['Breakfast']['eating'], 1)
        self.assertEqual(len(meals['Breakfast']['skipping']), 1)
        self.assertEqual(meals['Breakfast']['skipping'][0]['student'], self.s1)
        self.assertEqual(meals['Lunch']['eating'], 2)
        self.assertEqual(meals['Lunch']['skipping'], [])
        self.assertEqual(meals['Dinner']['eating'], 1)
        self.assertEqual(len(meals['Dinner']['skipping']), 1)

    @patch('food.views.now_ist')
    @patch('accounts.views.now_ist')
    def test_server_blocks_changes_after_9pm_ist(
        self, mock_accounts_now, mock_food_now
    ):
        fake_now = datetime(2026, 12, 27, 21, 0, 0, tzinfo=IST)
        mock_food_now.return_value = fake_now
        mock_accounts_now.return_value = fake_now

        self.client.force_login(self.s1)
        dash = self.client.get(reverse('accounts:resident_dashboard'))
        self.assertTrue(dash.context['tomorrow_locked'])
        self.assertContains(dash, 'Locked after 9:00 PM')

        # Even a direct POST after 9 PM IST is blocked by the server.
        resp = self.client.post(
            reverse('food:save'),
            {'breakfast': 'no', 'lunch': 'no', 'dinner': 'no'},
            follow=True,
        )
        self.assertContains(resp, 'locked after 9:00 PM')
        self.assertEqual(MealPreference.objects.count(), 0)

    def test_permissions_and_roomless_student_blocked(self):
        # Student cannot open Warden food summary page.
        self.client.force_login(self.s1)
        self.assertEqual(self.client.get(reverse('food:summary')).status_code, 403)

        # Warden and Security cannot submit student meal choices.
        self.client.force_login(self.warden)
        self.assertEqual(self.client.post(reverse('food:save')).status_code, 403)

        self.client.force_login(self.security)
        self.assertEqual(self.client.get(reverse('food:summary')).status_code, 403)
        self.assertEqual(self.client.post(reverse('food:save')).status_code, 403)

        # Roomless student cannot save meal choice.
        with patch('food.views.now_ist', return_value=datetime(2026, 12, 27, 18, 0, tzinfo=IST)):
            self.client.force_login(self.s_no_room)
            resp = self.client.post(
                reverse('food:save'),
                {'breakfast': 'no', 'lunch': 'no', 'dinner': 'no'},
                follow=True,
            )
            self.assertContains(resp, 'assigned a room')
            self.assertEqual(MealPreference.objects.count(), 0)
