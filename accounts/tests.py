from django.test import TestCase
from django.urls import reverse

from .models import User


class AccountsModuleTests(TestCase):
    """Tests for role logins, minimal student creation, one-time passwords, and permissions."""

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
        resp = self.client.post(
            reverse('accounts:student_login'),
            {'phone': '9876543210', 'password': 'StrongPassword@123'},
        )
        self.assertRedirects(resp, reverse('accounts:resident_dashboard'))
        self.client.logout()

        resp = self.client.post(
            reverse('accounts:warden_login'),
            {'username': 'warden1', 'password': 'StrongPassword@123'},
        )
        self.assertRedirects(resp, reverse('accounts:admin_dashboard'))
        self.client.logout()

        resp = self.client.post(
            reverse('accounts:security_login'),
            {'username': 'guard1', 'password': 'StrongPassword@123'},
        )
        self.assertRedirects(resp, reverse('accounts:security_dashboard'))

    def test_wrong_login_page_blocks_login_with_friendly_message(self):
        cases = [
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

    def test_student_create_form_has_only_three_required_fields(self):
        self.client.force_login(self.admin)
        # Existing ?role=RESIDENT links redirect to the minimal student form.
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
        self.assertIsNotNone(creds)
        temp_password = creds['temp_password']
        self.assertEqual(len(temp_password), 8)
        self.assertContains(response, temp_password)

        created = User.objects.get(username='9123456789')
        self.assertEqual(created.first_name, 'Meera')
        self.assertEqual(created.last_name, 'Patel')
        self.assertEqual(created.phone, '9123456789')
        self.assertEqual(created.parent_name, 'Kishore Patel')
        self.assertEqual(created.role, User.Role.RESIDENT)
        self.assertTrue(created.check_password(temp_password))

        # Refreshing the credentials page must NOT display the password again.
        second_view = self.client.get(reverse('accounts:student_credentials'))
        self.assertIsNone(second_view.context['credentials'])
        self.assertNotContains(second_view, temp_password)
        self.assertContains(second_view, 'Already Hidden')

        # The new student can immediately log in on Student Login with phone + temp password.
        self.client.logout()
        login_resp = self.client.post(
            reverse('accounts:student_login'),
            {'phone': '9123456789', 'password': temp_password},
        )
        self.assertRedirects(login_resp, reverse('accounts:resident_dashboard'))

    def test_student_mobile_must_be_10_digits_and_unique(self):
        self.client.force_login(self.admin)
        bad_numbers = ['12345', '98765abcde', '98765432101', '']
        for bad in bad_numbers:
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

        # Duplicate of existing student's phone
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
        creds = response.context['credentials']
        new_password = creds['temp_password']
        self.assertEqual(len(new_password), 8)
        self.assertNotEqual(new_password, 'StrongPassword@123')

        # Old password stopped working; new one works.
        self.resident.refresh_from_db()
        self.assertFalse(self.resident.check_password('StrongPassword@123'))
        self.assertTrue(self.resident.check_password(new_password))

        # Refresh hides the new password again.
        again = self.client.get(reverse('accounts:student_credentials'))
        self.assertIsNone(again.context['credentials'])

    def test_staff_add_form_stays_unchanged(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('accounts:user_create'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            list(response.context['form'].fields.keys()),
            ['full_name', 'username', 'phone', 'role', 'password1', 'password2'],
        )

    def test_role_based_access_blocking(self):
        self.client.force_login(self.resident)
        for url_name in (
            'accounts:admin_dashboard',
            'accounts:security_dashboard',
            'accounts:user_list',
            'accounts:user_create',
            'accounts:student_create',
            'accounts:student_credentials',
        ):
            self.assertEqual(self.client.get(reverse(url_name)).status_code, 403)
        self.assertEqual(
            self.client.post(
                reverse('accounts:student_reset_password', args=[self.resident.pk])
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
            self.client.get(reverse('accounts:student_create')).status_code, 403
        )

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
