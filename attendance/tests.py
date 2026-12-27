from datetime import date
from decimal import Decimal
import json
from unittest.mock import MagicMock, patch
from urllib.error import URLError

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import User
from rooms.models import Allotment, Room

from .models import AttendanceRecord


class AttendanceModuleTests(TestCase):
    """Tests for CSV upload, API fetch & failure guard, Demo mode, absent emails, and privacy."""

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
            room_type=Room.RoomType.DOUBLE,
            capacity=2,
            monthly_rent=Decimal('6000.00'),
        )
        self.s1 = User.objects.create_user(
            username='9876543210',
            password='StrongPassword@123',
            first_name='Ravi',
            last_name='Kumar',
            phone='9876543210',
            email='ravi@example.com',
            role=User.Role.RESIDENT,
            approval_status=User.ApprovalStatus.APPROVED,
            is_active=True,
        )
        self.s2 = User.objects.create_user(
            username='9123456789',
            password='StrongPassword@123',
            first_name='Meera',
            last_name='Patel',
            phone='9123456789',
            email='meera@example.com',
            role=User.Role.RESIDENT,
            approval_status=User.ApprovalStatus.APPROVED,
            is_active=True,
        )
        Allotment.objects.create(room=self.room, resident=self.s1)
        Allotment.objects.create(room=self.room, resident=self.s2)

    def _csv_file(self, content):
        return SimpleUploadedFile(
            'attendance.csv',
            content.encode('utf-8'),
            content_type='text/csv',
        )

    def test_csv_upload_marks_present_absent_and_no_duplicates(self):
        self.client.force_login(self.warden)
        csv_text = (
            'mobile_number,date,punch_time\n'
            '9876543210,2026-12-27,08:45\n'
            '9999900000,2026-12-27,09:00\n'  # unknown mobile ignored
        )
        resp = self.client.post(
            reverse('attendance:upload_csv'),
            {'csv_file': self._csv_file(csv_text)},
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(AttendanceRecord.objects.count(), 2)
        r1 = AttendanceRecord.objects.get(resident=self.s1, date=date(2026, 12, 27))
        r2 = AttendanceRecord.objects.get(resident=self.s2, date=date(2026, 12, 27))
        self.assertEqual(r1.status, AttendanceRecord.Status.PRESENT)
        self.assertEqual(r1.source, AttendanceRecord.Source.CSV)
        self.assertEqual(r2.status, AttendanceRecord.Status.ABSENT)

        # Uploading again must not create duplicates or overwrite Present with Absent.
        csv_text_2 = (
            'mobile_number,date,punch_time\n'
            '9123456789,2026-12-27,09:15\n'
        )
        self.client.post(
            reverse('attendance:upload_csv'),
            {'csv_file': self._csv_file(csv_text_2)},
        )
        self.assertEqual(AttendanceRecord.objects.count(), 2)
        r1.refresh_from_db()
        r2.refresh_from_db()
        self.assertEqual(r1.status, AttendanceRecord.Status.PRESENT)
        self.assertEqual(r2.status, AttendanceRecord.Status.PRESENT)

    @override_settings(BIOMETRIC_API_URL='')
    def test_demo_mode_is_labelled_and_blocks_absent_emails(self):
        self.client.force_login(self.warden)
        resp = self.client.post(
            reverse('attendance:fetch_api'),
            {'date': '2026-12-27'},
            follow=True,
        )
        self.assertContains(resp, 'DEMO MODE')
        self.assertTrue(
            AttendanceRecord.objects.filter(
                date=date(2026, 12, 27),
                source=AttendanceRecord.Source.DEMO,
            ).exists()
        )

        # Absent emails MUST be blocked for demo data.
        email_resp = self.client.post(
            reverse('attendance:send_absent_emails'),
            {'date': '2026-12-27'},
            follow=True,
        )
        self.assertContains(email_resp, 'blocked for DEMO')
        self.assertEqual(len(mail.outbox), 0)

    @override_settings(BIOMETRIC_API_URL='https://biometric.example/api/logs', BIOMETRIC_API_KEY='secret')
    @patch('attendance.services.urlopen')
    def test_api_failure_marks_no_one_absent(self, mock_urlopen):
        mock_urlopen.side_effect = URLError('connection refused')
        self.client.force_login(self.warden)
        resp = self.client.post(
            reverse('attendance:fetch_api'),
            {'date': '2026-12-27'},
            follow=True,
        )
        self.assertContains(resp, 'No one was marked absent')
        self.assertEqual(AttendanceRecord.objects.count(), 0)

    @override_settings(BIOMETRIC_API_URL='https://biometric.example/api/logs', BIOMETRIC_API_KEY='secret')
    @patch('attendance.services.urlopen')
    def test_api_success_records_present_and_absent(self, mock_urlopen):
        fake_response = MagicMock()
        fake_response.status = 200
        fake_response.read.return_value = json.dumps(
            [{'mobile_number': '9876543210', 'date': '2026-12-27', 'punch_time': '08:50'}]
        ).encode('utf-8')
        fake_response.__enter__.return_value = fake_response
        mock_urlopen.return_value = fake_response

        self.client.force_login(self.warden)
        self.client.post(reverse('attendance:fetch_api'), {'date': '2026-12-27'})
        r1 = AttendanceRecord.objects.get(resident=self.s1, date=date(2026, 12, 27))
        r2 = AttendanceRecord.objects.get(resident=self.s2, date=date(2026, 12, 27))
        self.assertEqual(r1.status, AttendanceRecord.Status.PRESENT)
        self.assertEqual(r1.source, AttendanceRecord.Source.API)
        self.assertEqual(r2.status, AttendanceRecord.Status.ABSENT)
        self.assertEqual(r2.source, AttendanceRecord.Source.API)

    def test_send_absent_emails_once_per_student_per_date(self):
        self.client.force_login(self.warden)
        # Only Ravi punched in -> Meera is absent.
        self.client.post(
            reverse('attendance:upload_csv'),
            {'csv_file': self._csv_file('mobile_number,date,punch_time\n9876543210,2026-12-27,08:40\n')},
        )

        # First click sends 1 email to Meera.
        resp1 = self.client.post(
            reverse('attendance:send_absent_emails'),
            {'date': '2026-12-27'},
            follow=True,
        )
        self.assertContains(resp1, 'Sent 1 absent email')
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['meera@example.com'])

        # Second click does NOT send again!
        resp2 = self.client.post(
            reverse('attendance:send_absent_emails'),
            {'date': '2026-12-27'},
            follow=True,
        )
        self.assertContains(resp2, 'already sent')
        self.assertEqual(len(mail.outbox), 1)

    def test_signup_and_warden_edit_save_student_email(self):
        self.client.post(
            reverse('accounts:login'),
            {
                'action': 'signup',
                'role': User.Role.RESIDENT,
                'full_name': 'Kiran Rao',
                'phone': '9333344444',
                'email': 'kiran@example.com',
                'parent_name': 'Mahesh Rao',
                'password1': 'SafePass@2026',
                'password2': 'SafePass@2026',
            },
        )
        kiran = User.objects.get(phone='9333344444')
        self.assertEqual(kiran.email, 'kiran@example.com')

        # Warden can add/update email for an existing student.
        self.client.force_login(self.warden)
        self.client.post(
            reverse('accounts:user_edit', args=[self.s1.pk]),
            {
                'full_name': 'Ravi Kumar',
                'phone': '9876543210',
                'email': 'new.ravi@example.com',
                'parent_name': 'Suresh Kumar',
                'is_active': 'on',
            },
        )
        self.s1.refresh_from_db()
        self.assertEqual(self.s1.email, 'new.ravi@example.com')

    def test_student_privacy_and_role_permissions(self):
        AttendanceRecord.objects.create(
            resident=self.s1,
            date=date(2026, 12, 27),
            status=AttendanceRecord.Status.PRESENT,
            source=AttendanceRecord.Source.CSV,
        )
        AttendanceRecord.objects.create(
            resident=self.s2,
            date=date(2026, 12, 27),
            status=AttendanceRecord.Status.ABSENT,
            source=AttendanceRecord.Source.CSV,
        )

        # Student sees ONLY their own records.
        self.client.force_login(self.s1)
        my_resp = self.client.get(reverse('attendance:my_attendance'))
        self.assertEqual(my_resp.status_code, 200)
        self.assertEqual(len(my_resp.context['records']), 1)
        self.assertNotContains(my_resp, 'Meera')

        # Student cannot open Warden attendance or trigger uploads/emails.
        self.assertEqual(self.client.get(reverse('attendance:list')).status_code, 403)
        self.assertEqual(self.client.post(reverse('attendance:fetch_api')).status_code, 403)
        self.assertEqual(self.client.post(reverse('attendance:send_absent_emails')).status_code, 403)

        # Security receives 403 on all attendance routes.
        self.client.force_login(self.security)
        self.assertEqual(self.client.get(reverse('attendance:list')).status_code, 403)
        self.assertEqual(self.client.get(reverse('attendance:my_attendance')).status_code, 403)
