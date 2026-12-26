from django.test import TestCase
from django.urls import reverse

from .models import User


class AccountsModuleTests(TestCase):
    """Tests for login, role-based dashboards, access control, and user management."""

    def setUp(self):
        self.admin = User.objects.create_user(
            username='warden1',
            password='StrongPassword@123',
            first_name='Asha',
            last_name='Rao',
            role=User.Role.ADMIN,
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
        )

    def test_unauthenticated_root_redirects_to_login(self):
        response = self.client.get(reverse('accounts:home'))
        self.assertRedirects(response, reverse('accounts:login'))

    def test_login_redirects_each_role_to_own_dashboard(self):
        cases = [
            (self.admin, 'accounts:admin_dashboard'),
            (self.resident, 'accounts:resident_dashboard'),
            (self.security, 'accounts:security_dashboard'),
        ]
        for user, expected_url_name in cases:
            self.client.logout()
            response = self.client.post(
                reverse('accounts:login'),
                {'username': user.username, 'password': 'StrongPassword@123'},
            )
            self.assertRedirects(response, reverse(expected_url_name))

    def test_role_based_access_blocking(self):
        self.client.force_login(self.resident)
        # Resident cannot open Admin or Security dashboards or user management.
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

    def test_logout_requires_post(self):
        self.client.force_login(self.resident)
        self.assertEqual(
            self.client.get(reverse('accounts:logout')).status_code, 405
        )
        response = self.client.post(reverse('accounts:logout'))
        self.assertRedirects(response, reverse('accounts:login'))

    def test_superuser_automatically_gets_admin_role(self):
        su = User.objects.create_superuser(
            username='superadmin',
            email='admin@example.com',
            password='StrongPassword@123',
        )
        self.assertEqual(su.role, User.Role.ADMIN)
