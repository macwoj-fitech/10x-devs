from django.contrib.auth import authenticate, get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from ledger.admin_identity import sync_admin_account
from ledger.models import Goal, Place, Transaction
from ledger.places import create_place
from ledger.tests.support import apply_movements, create_goal
from ledger.tests.test_admin_identity import STRONG_PASSWORD, TEST_PASSWORD, TEST_USERNAME

SAVER_USERNAME = 'a-saver'
SAVER_INITIAL_PASSWORD = 'initial-password-unchanged'

# Admin templates call {% static %}; the production manifest storage raises when
# `collectstatic` has not run, which is the case in CI (staticfiles/ is gitignored).
PLAIN_STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
}


@override_settings(
    ADMIN_USERNAME=TEST_USERNAME,
    ADMIN_PASSWORD=TEST_PASSWORD,
    SECURE_SSL_REDIRECT=False,
    STORAGES=PLAIN_STORAGES,
)
class AdminSaverRoutesTests(TestCase):
    def setUp(self):
        User = get_user_model()
        # Drop the baseline admin row the test DB's own migrate created under the real .env name.
        User.objects.all().delete()
        sync_admin_account('default')
        self.admin_user = User.objects.get(username=TEST_USERNAME)
        self.client.force_login(self.admin_user)
        self.saver = User.objects.create_user(
            username=SAVER_USERNAME, password=SAVER_INITIAL_PASSWORD,
        )

    def test_add_page_renders(self):
        response = self.client.get(reverse('admin:auth_user_add'))

        self.assertEqual(response.status_code, 200)

    def test_adding_a_saver_creates_an_unprivileged_account_that_can_authenticate(self):
        response = self.client.post(reverse('admin:auth_user_add'), {
            'username': 'brand-new-saver',
            'usable_password': 'true',
            'password1': STRONG_PASSWORD,
            'password2': STRONG_PASSWORD,
        })

        self.assertEqual(response.status_code, 302)
        created = get_user_model().objects.get(username='brand-new-saver')
        self.assertFalse(created.is_staff)
        self.assertFalse(created.is_superuser)
        self.assertIsNotNone(authenticate(username='brand-new-saver', password=STRONG_PASSWORD))

    def test_password_change_page_for_a_saver_is_forbidden(self):
        response = self.client.get(reverse('admin:auth_user_password_change', args=[self.saver.pk]))

        self.assertEqual(response.status_code, 403)

    def test_password_change_post_for_a_saver_is_forbidden_and_leaves_the_hash_alone(self):
        original_hash = self.saver.password

        response = self.client.post(
            reverse('admin:auth_user_password_change', args=[self.saver.pk]),
            {
                'usable_password': 'true',
                'password1': STRONG_PASSWORD,
                'password2': STRONG_PASSWORD,
            },
        )

        self.assertEqual(response.status_code, 403)
        self.saver.refresh_from_db()
        self.assertEqual(self.saver.password, original_hash)

    def test_promoting_a_saver_through_the_change_form_is_forbidden(self):
        response = self.client.post(
            reverse('admin:auth_user_change', args=[self.saver.pk]),
            {
                'username': SAVER_USERNAME,
                'is_active': 'on',
                'is_superuser': 'on',
                'is_staff': 'on',
                'last_login_0': '',
                'last_login_1': '',
                'date_joined_0': '2026-01-01',
                'date_joined_1': '00:00:00',
            },
        )

        self.assertEqual(response.status_code, 403)
        self.saver.refresh_from_db()
        self.assertFalse(self.saver.is_staff)
        self.assertFalse(self.saver.is_superuser)

    def test_a_harmless_edit_through_the_change_form_is_forbidden(self):
        # No promotion here, so only the has_change_permission override can produce the 403.
        response = self.client.post(
            reverse('admin:auth_user_change', args=[self.saver.pk]),
            {
                'username': SAVER_USERNAME,
                'first_name': 'Edited',
                'is_active': 'on',
                'last_login_0': '',
                'last_login_1': '',
                'date_joined_0': '2026-01-01',
                'date_joined_1': '00:00:00',
            },
        )

        self.assertEqual(response.status_code, 403)
        self.saver.refresh_from_db()
        self.assertEqual(self.saver.first_name, '')

    def test_changelist_lists_the_saver(self):
        response = self.client.get(reverse('admin:auth_user_changelist'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, SAVER_USERNAME)

    def test_deleting_a_saver_succeeds(self):
        response = self.client.post(
            reverse('admin:auth_user_delete', args=[self.saver.pk]), {'post': 'yes'},
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(get_user_model().objects.filter(pk=self.saver.pk).exists())

    def test_deleting_a_saver_with_goals_removes_the_saver_goals_and_transactions(self):
        holiday = create_goal(self.saver, 'Holiday fund', 5000)
        emergency = create_goal(self.saver, 'Emergency fund', 1234)
        apply_movements(self.saver, deposits={}, withdrawals={emergency.pk: 1234})
        goal_ids = [holiday.pk, emergency.pk]

        response = self.client.post(
            reverse('admin:auth_user_delete', args=[self.saver.pk]), {'post': 'yes'},
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(get_user_model().objects.filter(pk=self.saver.pk).exists())
        self.assertFalse(Goal.objects.filter(pk__in=goal_ids).exists())
        self.assertFalse(Transaction.objects.filter(goal_id__in=goal_ids).exists())

    def test_bulk_delete_selected_removes_selected_savers_with_goals_and_transactions(self):
        second_saver = get_user_model().objects.create_user(
            username='second-saver', password=SAVER_INITIAL_PASSWORD,
        )
        kept_saver = get_user_model().objects.create_user(
            username='kept-saver', password=SAVER_INITIAL_PASSWORD,
        )
        goal_ids = [
            create_goal(self.saver, 'Holiday fund', 5000).pk,
            create_goal(second_saver, 'New car', 9000).pk,
        ]
        kept_goal = create_goal(kept_saver, 'Untouched', 700)

        response = self.client.post(reverse('admin:auth_user_changelist'), {
            'action': 'delete_selected',
            '_selected_action': [self.saver.pk, second_saver.pk],
            'post': 'yes',
        })

        self.assertEqual(response.status_code, 302)
        self.assertFalse(get_user_model().objects.filter(
            pk__in=[self.saver.pk, second_saver.pk],
        ).exists())
        self.assertFalse(Goal.objects.filter(pk__in=goal_ids).exists())
        self.assertFalse(Transaction.objects.filter(goal_id__in=goal_ids).exists())
        self.assertTrue(get_user_model().objects.filter(pk=kept_saver.pk).exists())
        self.assertTrue(Goal.objects.filter(pk=kept_goal.pk).exists())

    def test_confirmation_page_lists_goal_counts_and_primary_keys_without_names_or_balances(self):
        holiday = create_goal(self.saver, 'Holiday fund', 5000)
        emergency = create_goal(self.saver, 'Emergency fund', 1234)
        apply_movements(self.saver, deposits={}, withdrawals={holiday.pk: 1000})
        create_place(self.saver, 'Bank')
        create_place(self.saver, 'Cash')

        response = self.client.get(reverse('admin:auth_user_delete', args=[self.saver.pk]))

        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        place_count = Place.objects.filter(saver=self.saver).count()
        goals_line = f'2 goals (primary keys: {holiday.pk}, {emergency.pk}), 3 transactions'
        self.assertIn(f'{goals_line}, {place_count} places', content)
        self.assertNotIn('Goal object', content)
        self.assertNotIn('Holiday fund', content)
        self.assertNotIn('Emergency fund', content)
        self.assertNotIn('50.00', content)
        self.assertNotIn('12.34', content)

    def test_deleting_the_protected_admin_through_the_single_delete_page_is_forbidden(self):
        response = self.client.post(
            reverse('admin:auth_user_delete', args=[self.admin_user.pk]), {'post': 'yes'},
        )

        self.assertEqual(response.status_code, 403)
        self.assertTrue(get_user_model().objects.filter(pk=self.admin_user.pk).exists())

    def test_bulk_delete_with_the_protected_admin_selected_removes_nothing(self):
        goal = create_goal(self.saver, 'Holiday fund', 5000)

        response = self.client.post(reverse('admin:auth_user_changelist'), {
            'action': 'delete_selected',
            '_selected_action': [self.saver.pk, self.admin_user.pk],
            'post': 'yes',
        })

        self.assertEqual(response.status_code, 403)
        self.assertTrue(get_user_model().objects.filter(pk=self.saver.pk).exists())
        self.assertTrue(get_user_model().objects.filter(pk=self.admin_user.pk).exists())
        self.assertTrue(Goal.objects.filter(pk=goal.pk).exists())

    def test_the_admins_own_password_page_is_still_reachable(self):
        response = self.client.get(
            reverse('admin:auth_user_password_change', args=[self.admin_user.pk]),
        )

        self.assertEqual(response.status_code, 200)
