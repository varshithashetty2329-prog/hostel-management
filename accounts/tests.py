from django.test import TestCase
from django.urls import reverse

from .models import User


class AccountsModuleTests(TestCase):
    """Tests for role-specific login pages, wrong-page blocking, permissions, and user management."""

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
        )
        self.security = User.objects.create_user(
            username='guard1',
            password='StrongPassword@123',
            first_name='Suresh',
            last_name='Nair',
            role=User.Role.SECURITY,
            phone='9000000022',
        )

    def test_front_page_shows_three_login_buttons(self):
        response = self.client.get(reverse('accounts:home'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Student Login')
        self.assertContains(response, 'Warden Login')
        self.assertContains(response, 'Security Login')
        self.assertContains(response, reverse('accounts:student_login'))
        self.assertContains(response, reverse('accounts:warden_login'))
        self.assertContains(response, reverse('accounts:security_login'))

    def test_each_login_page_shows_matching_heading_and_field(self):
        student_page = self.client.get(reverse('accounts:student_login'))
        self.assertEqual(student_page.status_code, 200)
        self.assertContains(student_page, 'Student Login')
        self.assertContains(student_page, 'Mobile number')
        self.assertNotContains(student_page, 'name="username"')

        warden_page = self.client.get(reverse('accounts:warden_login'))
        self.assertEqual(warden_page.status_code, 200)
        self.assertContains(warden_page, 'Warden Login')
        self.assertContains(warden_page, 'Username')

        security_page = self.client.get(reverse('accounts:security_login'))
        self.assertEqual(security_page.status_code, 200)
        self.assertContains(security_page, 'Security Login')
        self.assertContains(security_page, 'Username')

    def test_login_redirects_each_role_to_own_dashboard(self):
        # Student logs in using Mobile number + password
        resp = self.client.post(
            reverse('accounts:student_login'),
            {'phone': '9876543210', 'password': 'StrongPassword@123'},
        )
        self.assertRedirects(resp, reverse('accounts:resident_dashboard'))
        self.client.logout()

        # Warden logs in using username + password
        resp = self.client.post(
            reverse('accounts:warden_login'),
            {'username': 'warden1', 'password': 'StrongPassword@123'},
        )
        self.assertRedirects(resp, reverse('accounts:admin_dashboard'))
        self.client.logout()

        # Security logs in using username + password
        resp = self.client.post(
            reverse('accounts:security_login'),
            {'username': 'guard1', 'password': 'StrongPassword@123'},
        )
        self.assertRedirects(resp, reverse('accounts:security_dashboard'))

    def test_wrong_login_page_blocks_login_with_friendly_message(self):
        cases = [
            # (url_name, payload, expected_hint)
            (
                'accounts:warden_login',
                {'username': 'resident1', 'password': 'StrongPassword@123'},
                'Student Login',
            ),
            (
                'accounts:security_login',
                {'username': 'resident1', 'password': 'StrongPassword@123'},
                'Student Login',
            ),
            (
                'accounts:student_login',
                {'phone': '9000000011', 'password': 'StrongPassword@123'},
                'Warden Login',
            ),
            (
                'accounts:security_login',
                {'username': 'warden1', 'password': 'StrongPassword@123'},
                'Warden Login',
            ),
            (
                'accounts:student_login',
                {'phone': '9000000022', 'password': 'StrongPassword@123'},
                'Security Login',
            ),
            (
                'accounts:warden_login',
                {'username': 'guard1', 'password': 'StrongPassword@123'},
                'Security Login',
            ),
        ]
        for url_name, payload, expected_hint in cases:
            self.client.logout()
            response = self.client.post(reverse(url_name), payload)
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, expected_hint)
            self.assertNotIn('_auth_user_id', self.client.session)

    def test_role_based_access_blocking(self):
        self.client.force_login(self.resident)
        self.assertEqual(
            self.client.get(reverse('accounts:admin_dashboard')).status_code, 403
        )
        self.assertEqual(
            self.client.get(reverse('accounts:security_dashboard')).status_code, 403
        )
        self.assertEqual(
            self.client.get(reverse('accounts:user_list')).status_code, 403
        )
        self.assertEqual(
            self.client.get(reverse('accounts:user_create')).status_code, 403
        )

        self.client.force_login(self.security)
        self.assertEqual(
            self.client.get(reverse('accounts:admin_dashboard')).status_code, 403
        )
        self.assertEqual(
            self.client.get(reverse('accounts:resident_dashboard')).status_code, 403
        )

    def test_admin_can_create_resident_account(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse('accounts:user_create'),
            {
                'full_name': 'Meera Patel',
                'username': 'resident2',
                'phone': '9123456789',
                'role': User.Role.RESIDENT,
                'password1': 'SafePass@2026',
                'password2': 'SafePass@2026',
            },
        )
        self.assertRedirects(response, reverse('accounts:user_list'))
        created = User.objects.get(username='resident2')
        self.assertEqual(created.first_name, 'Meera')
        self.assertEqual(created.last_name, 'Patel')
        self.assertEqual(created.phone, '9123456789')
        self.assertEqual(created.role, User.Role.RESIDENT)

    def test_student_requires_unique_mobile_number_on_create(self):
        self.client.force_login(self.admin)
        # Missing mobile number
        resp = self.client.post(
            reverse('accounts:user_create'),
            {
                'full_name': 'No Phone',
                'username': 'nophone1',
                'phone': '',
                'role': User.Role.RESIDENT,
                'password1': 'SafePass@2026',
                'password2': 'SafePass@2026',
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Mobile number is required')

        # Duplicate mobile number used by existing student
        resp_dup = self.client.post(
            reverse('accounts:user_create'),
            {
                'full_name': 'Dup Phone',
                'username': 'dupphone1',
                'phone': '9876543210',
                'role': User.Role.RESIDENT,
                'password1': 'SafePass@2026',
                'password2': 'SafePass@2026',
            },
        )
        self.assertEqual(resp_dup.status_code, 200)
        self.assertContains(resp_dup, 'Another student already uses this mobile number.')

    def test_add_person_form_has_only_essential_fields(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('accounts:user_create') + '?role=RESIDENT')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Add Student')
        self.assertEqual(
            list(response.context['form'].fields.keys()),
            ['full_name', 'username', 'phone', 'role', 'password1', 'password2'],
        )
        self.assertNotContains(response, 'Optional details')
        self.assertNotContains(response, 'Email address')
        self.assertNotContains(response, 'guardian_phone')
        self.assertEqual(response.context['form'].initial.get('role'), User.Role.RESIDENT)

    def test_admin_dashboard_shows_residents_without_room(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('accounts:admin_dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['residents_without_room'], 1)
        self.assertContains(response, 'Add Student')
        self.assertContains(response, 'Add Room')
        self.assertContains(response, 'Give Room')

    def test_admin_cannot_deactivate_self(self):
        self.client.force_login(self.admin)
        self.client.post(
            reverse('accounts:user_toggle_active', args=[self.admin.pk])
        )
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)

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
