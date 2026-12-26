from django.test import TestCase
from django.urls import reverse

from .models import User


class AccountsModuleTests(TestCase):
    """Tests for unified Login/Sign Up, approval workflow, student creation, and permissions."""

    def setUp(self):
        self.admin = User.objects.create_user(
            username='warden1',
            password='StrongPassword@123',
            first_name='Asha',
            last_name='Rao',
            role=User.Role.ADMIN,
            phone='9000000011',
        )
        self.resident = User.objects.create_user(
            username='resident1',
            password='StrongPassword@123',
            first_name='Ravi',
            last_name='Kumar',
            role=User.Role.RESIDENT,
            phone='9876543210',
            parent_name='Suresh Kumar',
        )
        self.security = User.objects.create_user(
            username='guard1',
            password='StrongPassword@123',
            first_name='Suresh',
            last_name='Nair',
            role=User.Role.SECURITY,
            phone='9000000022',
        )

    def test_single_auth_page_has_login_and_signup_options(self):
        resp = self.client.get(reverse('accounts:home'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Login')
        self.assertContains(resp, 'Sign Up')
        self.assertContains(resp, 'Login as')
        self.assertContains(resp, 'Mobile number or username')
        self.assertContains(resp, 'Sign up as')
        self.assertContains(resp, "Parent&#x27;s name")

        # Separate old role login routes no longer exist.
        self.assertEqual(self.client.get('/login/student/').status_code, 404)
        self.assertEqual(self.client.get('/login/warden/').status_code, 404)
        self.assertEqual(self.client.get('/login/security/').status_code, 404)

    def test_login_works_with_mobile_or_username_and_routes_by_role(self):
        # Student by mobile number
        resp = self.client.post(
            reverse('accounts:login'),
            {
                'action': 'login',
                'role': User.Role.RESIDENT,
                'identifier': '9876543210',
                'password': 'StrongPassword@123',
            },
        )
        self.assertRedirects(resp, reverse('accounts:resident_dashboard'))
        self.client.logout()

        # Student by username
        resp = self.client.post(
            reverse('accounts:login'),
            {
                'action': 'login',
                'role': User.Role.RESIDENT,
                'identifier': 'resident1',
                'password': 'StrongPassword@123',
            },
        )
        self.assertRedirects(resp, reverse('accounts:resident_dashboard'))
        self.client.logout()

        # Warden by username
        resp = self.client.post(
            reverse('accounts:login'),
            {
                'action': 'login',
                'role': User.Role.ADMIN,
                'identifier': 'warden1',
                'password': 'StrongPassword@123',
            },
        )
        self.assertRedirects(resp, reverse('accounts:admin_dashboard'))
        self.client.logout()

        # Security by mobile number
        resp = self.client.post(
            reverse('accounts:login'),
            {
                'action': 'login',
                'role': User.Role.SECURITY,
                'identifier': '9000000022',
                'password': 'StrongPassword@123',
            },
        )
        self.assertRedirects(resp, reverse('accounts:security_dashboard'))

    def test_wrong_role_in_login_as_shows_friendly_error_and_blocks_login(self):
        cases = [
            (User.Role.ADMIN, '9876543210', 'Student'),
            (User.Role.SECURITY, 'resident1', 'Student'),
            (User.Role.RESIDENT, 'warden1', 'Warden'),
            (User.Role.SECURITY, '9000000011', 'Warden'),
            (User.Role.RESIDENT, 'guard1', 'Security'),
            (User.Role.ADMIN, '9000000022', 'Security'),
        ]
        for wrong_role, identifier, expected_role_name in cases:
            self.client.logout()
            resp = self.client.post(
                reverse('accounts:login'),
                {
                    'action': 'login',
                    'role': wrong_role,
                    'identifier': identifier,
                    'password': 'StrongPassword@123',
                },
            )
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, f'This is a {expected_role_name} account.')
            self.assertNotIn('_auth_user_id', self.client.session)

    def test_student_signup_requires_approval_and_never_grants_staff_or_superuser(self):
        # Missing parent's name for Student is blocked.
        bad = self.client.post(
            reverse('accounts:login'),
            {
                'action': 'signup',
                'role': User.Role.RESIDENT,
                'full_name': 'Kiran Rao',
                'phone': '9111122222',
                'parent_name': '',
                'password1': 'SafePass@2026',
                'password2': 'SafePass@2026',
            },
        )
        self.assertEqual(bad.status_code, 200)
        self.assertEqual(bad.context['active_tab'], 'signup')
        self.assertContains(bad, "Parent&#x27;s name is required")

        # Valid student sign-up — even with tampered privilege flags in POST!
        resp = self.client.post(
            reverse('accounts:login'),
            {
                'action': 'signup',
                'role': User.Role.RESIDENT,
                'full_name': 'Kiran Rao',
                'phone': '9111122222',
                'parent_name': 'Mahesh Rao',
                'password1': 'SafePass@2026',
                'password2': 'SafePass@2026',
                'is_staff': 'true',
                'is_superuser': 'true',
                'is_active': 'true',
                'approval_status': 'APPROVED',
            },
            follow=True,
        )
        self.assertRedirects(resp, reverse('accounts:login'))
        self.assertContains(resp, 'Warden approves')

        user = User.objects.get(phone='9111122222')
        self.assertEqual(user.username, '9111122222')
        self.assertEqual(user.role, User.Role.RESIDENT)
        self.assertEqual(user.parent_name, 'Mahesh Rao')
        self.assertEqual(user.approval_status, User.ApprovalStatus.PENDING)
        self.assertFalse(user.is_active)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

        # Cannot log in while pending.
        pending_login = self.client.post(
            reverse('accounts:login'),
            {
                'action': 'login',
                'role': User.Role.RESIDENT,
                'identifier': '9111122222',
                'password': 'SafePass@2026',
            },
        )
        self.assertEqual(pending_login.status_code, 200)
        self.assertContains(pending_login, 'waiting for Warden approval')
        self.assertNotIn('_auth_user_id', self.client.session)

        # Warden sees request on Pending Requests and approves it.
        self.client.force_login(self.admin)
        pending_page = self.client.get(reverse('accounts:pending_requests'))
        self.assertContains(pending_page, 'Kiran Rao')
        self.assertContains(pending_page, 'Mahesh Rao')

        self.client.post(reverse('accounts:approve_request', args=[user.pk]))
        user.refresh_from_db()
        self.assertEqual(user.approval_status, User.ApprovalStatus.APPROVED)
        self.assertTrue(user.is_active)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

        # Now the student can log in!
        self.client.logout()
        ok_login = self.client.post(
            reverse('accounts:login'),
            {
                'action': 'login',
                'role': User.Role.RESIDENT,
                'identifier': '9111122222',
                'password': 'SafePass@2026',
            },
        )
        self.assertRedirects(ok_login, reverse('accounts:resident_dashboard'))

    def test_warden_signup_and_reject_never_grants_staff_or_superuser(self):
        self.client.post(
            reverse('accounts:login'),
            {
                'action': 'signup',
                'role': User.Role.ADMIN,
                'full_name': 'Fake Warden',
                'phone': '9222233333',
                'parent_name': 'Should Be Ignored',
                'password1': 'SafePass@2026',
                'password2': 'SafePass@2026',
            },
        )
        pending = User.objects.get(phone='9222233333')
        self.assertEqual(pending.parent_name, '')
        self.assertEqual(pending.role, User.Role.ADMIN)
        self.assertFalse(pending.is_active)
        self.assertFalse(pending.is_staff)
        self.assertFalse(pending.is_superuser)

        # Rejecting keeps user blocked and shows friendly message.
        self.client.force_login(self.admin)
        self.client.post(reverse('accounts:reject_request', args=[pending.pk]))
        pending.refresh_from_db()
        self.assertEqual(pending.approval_status, User.ApprovalStatus.REJECTED)
        self.assertFalse(pending.is_active)

        self.client.logout()
        rejected_login = self.client.post(
            reverse('accounts:login'),
            {
                'action': 'login',
                'role': User.Role.ADMIN,
                'identifier': '9222233333',
                'password': 'SafePass@2026',
            },
        )
        self.assertContains(rejected_login, 'rejected by the Warden')
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_student_create_form_has_only_three_required_fields(self):
        self.client.force_login(self.admin)
        redirect_resp = self.client.get(reverse('accounts:user_create') + '?role=RESIDENT')
        self.assertRedirects(redirect_resp, reverse('accounts:student_create'))

        response = self.client.get(reverse('accounts:student_create'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            list(response.context['form'].fields.keys()),
            ['full_name', 'phone', 'parent_name'],
        )
        self.assertNotContains(response, 'name="username"')
        self.assertNotContains(response, 'name="password1"')
        self.assertContains(response, "Parent&#x27;s name")

    def test_add_student_auto_creates_login_and_shows_temp_password_once(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse('accounts:student_create'),
            {
                'full_name': 'Meera Patel',
                'phone': '9123456789',
                'parent_name': 'Kishore Patel',
            },
            follow=True,
        )
        self.assertRedirects(response, reverse('accounts:student_credentials'))
        creds = response.context['credentials']
        temp_password = creds['temp_password']
        self.assertEqual(len(temp_password), 8)
        self.assertContains(response, temp_password)

        created = User.objects.get(username='9123456789')
        self.assertEqual(created.approval_status, User.ApprovalStatus.APPROVED)
        self.assertTrue(created.is_active)
        self.assertFalse(created.is_staff)
        self.assertFalse(created.is_superuser)

        second_view = self.client.get(reverse('accounts:student_credentials'))
        self.assertIsNone(second_view.context['credentials'])
        self.assertNotContains(second_view, temp_password)

        self.client.logout()
        login_resp = self.client.post(
            reverse('accounts:login'),
            {
                'action': 'login',
                'role': User.Role.RESIDENT,
                'identifier': '9123456789',
                'password': temp_password,
            },
        )
        self.assertRedirects(login_resp, reverse('accounts:resident_dashboard'))

    def test_student_mobile_must_be_10_digits_and_unique(self):
        self.client.force_login(self.admin)
        for bad in ['12345', '98765abcde', '98765432101', '']:
            resp = self.client.post(
                reverse('accounts:student_create'),
                {
                    'full_name': 'Bad Phone',
                    'phone': bad,
                    'parent_name': 'Parent One',
                },
            )
            self.assertEqual(resp.status_code, 200)
            self.assertTrue(resp.context['form'].errors.get('phone'))

        dup_resp = self.client.post(
            reverse('accounts:student_create'),
            {
                'full_name': 'Dup Student',
                'phone': '9876543210',
                'parent_name': 'Parent Two',
            },
        )
        self.assertEqual(dup_resp.status_code, 200)
        self.assertContains(dup_resp, 'already used')

    def test_warden_can_reset_student_password_once(self):
        self.client.force_login(self.admin)
        reset_url = reverse('accounts:student_reset_password', args=[self.resident.pk])
        self.assertEqual(self.client.get(reset_url).status_code, 405)

        response = self.client.post(reset_url, follow=True)
        self.assertRedirects(response, reverse('accounts:student_credentials'))
        new_password = response.context['credentials']['temp_password']
        self.assertEqual(len(new_password), 8)
        self.resident.refresh_from_db()
        self.assertTrue(self.resident.check_password(new_password))

    def test_role_based_access_blocking(self):
        pending_user = User.objects.create_user(
            username='9333344444',
            phone='9333344444',
            password='SafePass@2026',
            role=User.Role.RESIDENT,
            is_active=False,
            approval_status=User.ApprovalStatus.PENDING,
        )

        self.client.force_login(self.resident)
        for url_name in (
            'accounts:admin_dashboard',
            'accounts:security_dashboard',
            'accounts:user_list',
            'accounts:pending_requests',
            'accounts:user_create',
            'accounts:student_create',
            'accounts:student_credentials',
        ):
            self.assertEqual(self.client.get(reverse(url_name)).status_code, 403)
        self.assertEqual(
            self.client.post(
                reverse('accounts:approve_request', args=[pending_user.pk])
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse('accounts:reject_request', args=[pending_user.pk])
            ).status_code,
            403,
        )

        self.client.force_login(self.security)
        self.assertEqual(
            self.client.get(reverse('accounts:admin_dashboard')).status_code, 403
        )
        self.assertEqual(
            self.client.get(reverse('accounts:resident_dashboard')).status_code, 403
        )
        self.assertEqual(
            self.client.get(reverse('accounts:pending_requests')).status_code, 403
        )

    def test_logout_requires_post_and_redirects_to_home(self):
        self.client.force_login(self.resident)
        self.assertEqual(
            self.client.get(reverse('accounts:logout')).status_code, 405
        )
        response = self.client.post(reverse('accounts:logout'))
        self.assertRedirects(response, reverse('accounts:home'))

    def test_superuser_automatically_gets_admin_role(self):
        su = User.objects.create_superuser(
            username='superadmin',
            email='admin@example.com',
            password='StrongPassword@123',
        )
        self.assertEqual(su.role, User.Role.ADMIN)
        self.assertEqual(su.approval_status, User.ApprovalStatus.APPROVED)
