from django.test import TestCase
from django.urls import reverse

from .models import Batch, User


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

        # Duplicate phone number and non-10-digit phone number blocked on Sign Up.
        for bad_phone in ['12345', '98765abcde', '98765432101', '9876543210']:
            bad_signup = self.client.post(
                reverse('accounts:login'),
                {
                    'action': 'signup',
                    'role': User.Role.RESIDENT,
                    'full_name': 'Bad Phone',
                    'phone': bad_phone,
                    'parent_name': 'Parent Name',
                    'password1': 'SafePass@2026',
                    'password2': 'SafePass@2026',
                },
            )
            self.assertEqual(bad_signup.status_code, 200)
            self.assertTrue(bad_signup.context['signup_form'].errors.get('phone'))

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

    def test_add_student_page_and_buttons_are_removed(self):
        self.client.force_login(self.admin)
        # /users/students/add/ no longer exists.
        self.assertEqual(self.client.get('/users/students/add/').status_code, 404)

        # Dashboard shows Pending Requests with waiting count instead of Add Student.
        User.objects.create_user(
            username='9444455555',
            phone='9444455555',
            password='SafePass@2026',
            role=User.Role.RESIDENT,
            is_active=False,
            approval_status=User.ApprovalStatus.PENDING,
        )
        dashboard = self.client.get(reverse('accounts:admin_dashboard'))
        self.assertContains(dashboard, 'Pending Requests')
        self.assertContains(dashboard, '1')
        self.assertNotContains(dashboard, 'Add Student')
        self.assertNotContains(dashboard, 'Features')

        people = self.client.get(reverse('accounts:user_list'))
        self.assertNotContains(people, 'Add Student')
        self.assertContains(people, '+ Add Staff')

    def test_add_staff_creates_security_or_warden_and_blocks_student(self):
        self.client.force_login(self.admin)
        get_resp = self.client.get(reverse('accounts:user_create'))
        self.assertEqual(get_resp.status_code, 200)
        role_values = [v for v, _ in get_resp.context['form'].fields['role'].choices]
        self.assertEqual(role_values, [User.Role.SECURITY, User.Role.ADMIN])

        # Tampered POST attempting to create a Student via Add Staff must fail.
        bad = self.client.post(
            reverse('accounts:user_create'),
            {
                'full_name': 'Sneaky Student',
                'username': 'sneaky1',
                'phone': '9555566666',
                'role': User.Role.RESIDENT,
                'password1': 'SafePass@2026',
                'password2': 'SafePass@2026',
            },
        )
        self.assertEqual(bad.status_code, 200)
        self.assertFalse(User.objects.filter(username='sneaky1').exists())

        # Valid Security account creation works.
        ok = self.client.post(
            reverse('accounts:user_create'),
            {
                'full_name': 'Guard Two',
                'username': 'guard2',
                'phone': '9666677777',
                'role': User.Role.SECURITY,
                'password1': 'SafePass@2026',
                'password2': 'SafePass@2026',
            },
        )
        self.assertRedirects(ok, reverse('accounts:user_list'))
        created = User.objects.get(username='guard2')
        self.assertEqual(created.role, User.Role.SECURITY)
        self.assertEqual(created.approval_status, User.ApprovalStatus.APPROVED)
        self.assertTrue(created.is_active)

    def test_toggle_active_refuses_pending_signup(self):
        pending = User.objects.create_user(
            username='9777788888',
            phone='9777788888',
            password='SafePass@2026',
            role=User.Role.RESIDENT,
            is_active=False,
            approval_status=User.ApprovalStatus.PENDING,
        )
        self.client.force_login(self.admin)
        resp = self.client.post(reverse('accounts:user_toggle_active', args=[pending.pk]))
        self.assertRedirects(resp, reverse('accounts:pending_requests'))
        pending.refresh_from_db()
        self.assertFalse(pending.is_active)

    def test_student_cannot_edit_own_profile_role_room_or_status(self):
        self.client.force_login(self.resident)
        # Dashboard and My Room are strictly GET read-only (POST -> 405).
        self.assertEqual(
            self.client.post(
                reverse('accounts:resident_dashboard'),
                {'first_name': 'Hacked', 'phone': '9999999999', 'role': User.Role.ADMIN},
            ).status_code,
            405,
        )
        self.assertEqual(
            self.client.post(reverse('rooms:my_room'), {'room': 99}).status_code,
            405,
        )
        # Edit and toggle endpoints are blocked (403).
        self.assertEqual(
            self.client.post(
                reverse('accounts:user_edit', args=[self.resident.pk]),
                {
                    'full_name': 'Hacked Name',
                    'phone': '9999999999',
                    'parent_name': 'Hacked Parent',
                    'is_active': 'on',
                },
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse('accounts:user_toggle_active', args=[self.resident.pk])
            ).status_code,
            403,
        )
        self.resident.refresh_from_db()
        self.assertEqual(self.resident.first_name, 'Ravi')
        self.assertEqual(self.resident.phone, '9876543210')
        self.assertEqual(self.resident.parent_name, 'Suresh Kumar')
        self.assertEqual(self.resident.role, User.Role.RESIDENT)
        self.assertTrue(self.resident.is_active)

    def test_warden_can_edit_student_details(self):
        self.client.force_login(self.admin)
        resp = self.client.post(
            reverse('accounts:user_edit', args=[self.resident.pk]),
            {
                'full_name': 'Ravi Shankar',
                'phone': '9876543219',
                'parent_name': 'Mohan Shankar',
                'is_active': 'on',
            },
        )
        self.assertRedirects(resp, reverse('accounts:user_list'))
        self.resident.refresh_from_db()
        self.assertEqual(self.resident.first_name, 'Ravi')
        self.assertEqual(self.resident.last_name, 'Shankar')
        self.assertEqual(self.resident.phone, '9876543219')
        self.assertEqual(self.resident.parent_name, 'Mohan Shankar')

    def test_people_page_role_filter_and_reset(self):
        self.client.force_login(self.admin)

        # All roles shown by default, dropdown auto-submits on change.
        all_resp = self.client.get(reverse('accounts:user_list'))
        self.assertEqual(all_resp.status_code, 200)
        self.assertContains(all_resp, 'onchange="this.form.submit()"')
        self.assertEqual(len(all_resp.context['users']), 3)

        # Filter by Student (RESIDENT) shows ONLY students and keeps option selected.
        student_resp = self.client.get(reverse('accounts:user_list') + '?role=RESIDENT')
        self.assertEqual([u.role for u in student_resp.context['users']], [User.Role.RESIDENT])
        self.assertContains(student_resp, 'value="RESIDENT" selected')
        self.assertContains(student_resp, 'Ravi Kumar')
        self.assertNotContains(student_resp, 'Suresh Nair')

        # Filter by Security shows ONLY security.
        sec_resp = self.client.get(reverse('accounts:user_list') + '?role=SECURITY')
        self.assertEqual([u.role for u in sec_resp.context['users']], [User.Role.SECURITY])
        self.assertContains(sec_resp, 'value="SECURITY" selected')

        # Filter by Warden (ADMIN) shows ONLY warden.
        warden_resp = self.client.get(reverse('accounts:user_list') + '?role=ADMIN')
        self.assertEqual([u.role for u in warden_resp.context['users']], [User.Role.ADMIN])
        self.assertContains(warden_resp, 'value="ADMIN" selected')

        # Reset link returns to everyone.
        reset_resp = self.client.get(reverse('accounts:user_list'))
        self.assertEqual(len(reset_resp.context['users']), 3)

    def test_warden_creates_batches_and_assigns_on_approval_and_edit(self):
        self.client.force_login(self.admin)

        # Create batches (duplicate blocked case-insensitively).
        r1 = self.client.post(reverse('accounts:batch_list'), {'name': '2025 Batch'})
        self.assertRedirects(r1, reverse('accounts:batch_list'))
        r2 = self.client.post(reverse('accounts:batch_list'), {'name': '2026 Batch'})
        self.assertRedirects(r2, reverse('accounts:batch_list'))
        dup = self.client.post(reverse('accounts:batch_list'), {'name': '2025 batch'})
        self.assertEqual(dup.status_code, 200)
        self.assertContains(dup, 'already exists')

        b2025 = Batch.objects.get(name='2025 Batch')
        b2026 = Batch.objects.get(name='2026 Batch')

        # Assign batch when approving a pending student.
        pending = User.objects.create_user(
            username='9444411111',
            phone='9444411111',
            password='SafePass@2026',
            first_name='Neha',
            last_name='Singh',
            role=User.Role.RESIDENT,
            is_active=False,
            approval_status=User.ApprovalStatus.PENDING,
        )
        self.client.post(
            reverse('accounts:approve_request', args=[pending.pk]),
            {'batch': b2026.pk},
        )
        pending.refresh_from_db()
        self.assertEqual(pending.batch, b2026)

        # Assign/change batch for an existing student.
        self.client.post(
            reverse('accounts:user_edit', args=[self.resident.pk]),
            {
                'full_name': 'Ravi Kumar',
                'phone': '9876543210',
                'email': '',
                'parent_name': 'Suresh Kumar',
                'batch': b2025.pk,
                'is_active': 'on',
            },
        )
        self.resident.refresh_from_db()
        self.assertEqual(self.resident.batch, b2025)

        # People batch filter returns strictly students in that batch.
        filtered = self.client.get(reverse('accounts:user_list') + f'?batch={b2025.pk}')
        self.assertEqual(list(filtered.context['users']), [self.resident])

        # Students and Security cannot access Batches or change their own batch.
        self.client.force_login(self.resident)
        self.assertEqual(self.client.get(reverse('accounts:batch_list')).status_code, 403)
        self.assertEqual(
            self.client.post(
                reverse('accounts:user_edit', args=[self.resident.pk]),
                {'batch': b2026.pk},
            ).status_code,
            403,
        )
        self.resident.refresh_from_db()
        self.assertEqual(self.resident.batch, b2025)

        self.client.force_login(self.security)
        self.assertEqual(self.client.get(reverse('accounts:batch_list')).status_code, 403)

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
