import gc

from django.apps import apps as django_apps
from django.contrib.admin.sites import AdminSite
from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured, PermissionDenied, ValidationError
from django.db import transaction
from django.db.models.signals import post_migrate
from django.test import RequestFactory, TestCase, override_settings
from django.utils.inspect import _get_func_parameters

from ledger.admin import ProtectedAdminUserCreationForm, ProtectedUserAdmin
from ledger.admin_identity import (
    check_admin_in_sync,
    sync_admin_account,
    validate_not_admin_username,
)

TEST_USERNAME = 'test-admin-identity'
TEST_PASSWORD = 'first-configured-password'
STRONG_PASSWORD = 'Correct-Horse-Battery-Staple-42'


@override_settings(ADMIN_USERNAME=TEST_USERNAME, ADMIN_PASSWORD=TEST_PASSWORD)
class SyncAdminAccountTests(TestCase):
    def setUp(self):
        # The test DB's own initial migrate runs post_migrate (and sync_admin_account)
        # against the real local .env admin username, leaving a baseline admin row that
        # would otherwise masquerade as "an admin already exists elsewhere" in every test.
        get_user_model().objects.all().delete()

    def test_creates_account_when_absent(self):
        User = get_user_model()
        self.assertFalse(User.objects.filter(username=TEST_USERNAME).exists())

        sync_admin_account('default')

        user = User.objects.get(username=TEST_USERNAME)
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.is_active)
        self.assertTrue(user.check_password(TEST_PASSWORD))

    def test_adopts_existing_row_without_creating_a_second(self):
        User = get_user_model()
        User.objects.create_user(username=TEST_USERNAME, password=TEST_PASSWORD)

        sync_admin_account('default')

        self.assertEqual(User.objects.filter(username=TEST_USERNAME).count(), 1)

    def test_promotes_adopted_non_staff_row(self):
        User = get_user_model()
        User.objects.create_user(
            username=TEST_USERNAME,
            password=TEST_PASSWORD,
            is_staff=False,
            is_superuser=False,
            is_active=False,
        )

        sync_admin_account('default')

        user = User.objects.get(username=TEST_USERNAME)
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.is_active)

    def test_rotates_password_when_configured_value_changes(self):
        User = get_user_model()
        sync_admin_account('default')

        with override_settings(
            ADMIN_USERNAME=TEST_USERNAME, ADMIN_PASSWORD='second-configured-password'
        ):
            sync_admin_account('default')

        user = User.objects.get(username=TEST_USERNAME)
        self.assertTrue(user.check_password('second-configured-password'))
        self.assertFalse(user.check_password(TEST_PASSWORD))

    def test_leaves_stored_hash_unchanged_when_password_unchanged(self):
        User = get_user_model()
        sync_admin_account('default')
        stored_hash = User.objects.get(username=TEST_USERNAME).password

        sync_admin_account('default')

        self.assertEqual(User.objects.get(username=TEST_USERNAME).password, stored_hash)

    def test_rotating_admin_username_deletes_the_stale_privileged_row(self):
        User = get_user_model()
        sync_admin_account('default')  # creates the original admin under TEST_USERNAME

        with override_settings(ADMIN_USERNAME='renamed-admin', ADMIN_PASSWORD=TEST_PASSWORD):
            sync_admin_account('default')

        self.assertFalse(User.objects.filter(username=TEST_USERNAME).exists())
        self.assertTrue(User.objects.filter(username='renamed-admin', is_superuser=True).exists())

    def test_sync_does_not_touch_an_ordinary_saver(self):
        User = get_user_model()
        saver = User.objects.create_user(username='a-saver', password='irrelevant')

        sync_admin_account('default')

        self.assertTrue(User.objects.filter(pk=saver.pk).exists())

    def test_refuses_to_promote_an_existing_saver_when_an_admin_already_exists(self):
        User = get_user_model()
        sync_admin_account('default')  # the real admin, under TEST_USERNAME
        saver = User.objects.create_user(username='a-saver', password='irrelevant')

        with override_settings(ADMIN_USERNAME='a-saver', ADMIN_PASSWORD=TEST_PASSWORD):
            with self.assertRaises(ImproperlyConfigured):
                sync_admin_account('default')

        saver.refresh_from_db()
        self.assertFalse(saver.is_staff)
        self.assertFalse(saver.is_superuser)
        self.assertTrue(User.objects.filter(username=TEST_USERNAME, is_superuser=True).exists())

    def test_still_adopts_a_non_staff_row_at_first_boot(self):
        User = get_user_model()
        User.objects.create_user(username=TEST_USERNAME, password='irrelevant', is_staff=False)

        sync_admin_account('default')  # must not raise: no other admin exists yet

        self.assertTrue(User.objects.get(username=TEST_USERNAME).is_staff)


@override_settings(ADMIN_USERNAME=TEST_USERNAME, ADMIN_PASSWORD=TEST_PASSWORD)
class ValidateNotAdminUsernameTests(TestCase):
    def test_rejects_reserved_username(self):
        with self.assertRaises(ValidationError):
            validate_not_admin_username(TEST_USERNAME)

    def test_rejects_differently_cased_variant(self):
        with self.assertRaises(ValidationError):
            validate_not_admin_username(TEST_USERNAME.upper())

    def test_accepts_unrelated_username(self):
        validate_not_admin_username('an-unrelated-saver')  # must not raise

    def test_boundary_substring_is_not_rejected(self):
        validate_not_admin_username(TEST_USERNAME + '-2')  # must not raise


@override_settings(ADMIN_USERNAME=TEST_USERNAME, ADMIN_PASSWORD=TEST_PASSWORD)
class ProtectedAdminUserCreationFormTests(TestCase):
    def _form_data(self, username):
        return {
            'username': username,
            'usable_password': 'true',
            'password1': STRONG_PASSWORD,
            'password2': STRONG_PASSWORD,
        }

    def test_rejects_reserved_username_as_username_field_error(self):
        form = ProtectedAdminUserCreationForm(data=self._form_data(TEST_USERNAME))

        self.assertFalse(form.is_valid())
        self.assertIn('username', form.errors)

    def test_rejects_differently_cased_variant_as_username_field_error(self):
        form = ProtectedAdminUserCreationForm(data=self._form_data(TEST_USERNAME.upper()))

        self.assertFalse(form.is_valid())
        self.assertIn('username', form.errors)

    def test_accepts_unrelated_username(self):
        form = ProtectedAdminUserCreationForm(data=self._form_data('brand-new-saver'))

        self.assertTrue(form.is_valid(), form.errors)

    def test_rejects_disabled_password_authentication(self):
        data = {**self._form_data('brand-new-saver'), 'usable_password': 'false'}
        form = ProtectedAdminUserCreationForm(data=data)

        self.assertFalse(form.is_valid())
        self.assertIn('usable_password', form.errors)
        self.assertEqual(form.errors.as_data()['usable_password'][0].code,
                         'unusable_password_not_allowed')

    def test_accepts_an_absent_usable_password_key(self):
        data = self._form_data('brand-new-saver')
        del data['usable_password']
        form = ProtectedAdminUserCreationForm(data=data)

        self.assertTrue(form.is_valid(), form.errors)

    def test_save_creates_an_unprivileged_saver_with_a_working_password(self):
        form = ProtectedAdminUserCreationForm(data=self._form_data('brand-new-saver'))
        self.assertTrue(form.is_valid(), form.errors)

        saver = form.save()

        saver.refresh_from_db()
        self.assertFalse(saver.is_staff)
        self.assertFalse(saver.is_superuser)
        self.assertTrue(saver.check_password(STRONG_PASSWORD))


@override_settings(ADMIN_USERNAME=TEST_USERNAME, ADMIN_PASSWORD=TEST_PASSWORD)
class AdminDeletionGuardTests(TestCase):
    def test_deleting_admin_instance_raises_permission_denied(self):
        User = get_user_model()
        sync_admin_account('default')
        admin_user = User.objects.get(username=TEST_USERNAME)

        # delete() runs inside its own savepoint-less atomic block; wrap it in an
        # explicit savepoint so the caught exception doesn't poison later queries.
        with transaction.atomic():
            with self.assertRaises(PermissionDenied):
                admin_user.delete()

        self.assertTrue(User.objects.filter(username=TEST_USERNAME).exists())

    def test_queryset_delete_matching_admin_is_blocked(self):
        User = get_user_model()
        sync_admin_account('default')

        with transaction.atomic():
            with self.assertRaises(PermissionDenied):
                User.objects.filter(username=TEST_USERNAME).delete()

        self.assertTrue(User.objects.filter(username=TEST_USERNAME).exists())

    def test_ordinary_saver_deletes_successfully(self):
        User = get_user_model()
        saver = User.objects.create_user(username='a-saver', password='irrelevant')

        saver.delete()

        self.assertFalse(User.objects.filter(username='a-saver').exists())


@override_settings(ADMIN_USERNAME=TEST_USERNAME, ADMIN_PASSWORD=TEST_PASSWORD)
class AdminIntegrityGuardTests(TestCase):
    def test_demoting_the_protected_admin_via_save_is_blocked(self):
        User = get_user_model()
        sync_admin_account('default')
        admin_user = User.objects.get(username=TEST_USERNAME)
        admin_user.is_staff = False

        with transaction.atomic():
            with self.assertRaises(PermissionDenied):
                admin_user.save()

        self.assertTrue(User.objects.get(username=TEST_USERNAME).is_staff)

    def test_renaming_the_protected_admin_via_save_is_blocked(self):
        User = get_user_model()
        sync_admin_account('default')
        admin_user = User.objects.get(username=TEST_USERNAME)
        admin_user.username = 'renamed-away'

        with transaction.atomic():
            with self.assertRaises(PermissionDenied):
                admin_user.save()

        self.assertTrue(User.objects.filter(username=TEST_USERNAME).exists())

    def test_renaming_another_user_into_the_reserved_username_is_blocked(self):
        User = get_user_model()
        sync_admin_account('default')
        saver = User.objects.create_user(username='a-saver', password='irrelevant')
        saver.username = TEST_USERNAME

        with transaction.atomic():
            with self.assertRaises(PermissionDenied):
                saver.save()

        self.assertFalse(User.objects.filter(pk=saver.pk, username=TEST_USERNAME).exists())

    def test_promoting_a_saver_to_staff_is_blocked(self):
        User = get_user_model()
        saver = User.objects.create_user(username='a-saver', password='irrelevant')
        saver.is_staff = True

        with transaction.atomic():
            with self.assertRaises(PermissionDenied):
                saver.save()

        self.assertFalse(User.objects.get(pk=saver.pk).is_staff)

    def test_promoting_a_saver_to_superuser_is_blocked(self):
        User = get_user_model()
        saver = User.objects.create_user(username='a-saver', password='irrelevant')
        saver.is_superuser = True

        with transaction.atomic():
            with self.assertRaises(PermissionDenied):
                saver.save()

        self.assertFalse(User.objects.get(pk=saver.pk).is_superuser)

    def test_ordinary_saver_edits_are_unaffected(self):
        User = get_user_model()
        saver = User.objects.create_user(username='a-saver', password='irrelevant')
        saver.first_name = 'Changed'

        saver.save()  # must not raise

        self.assertEqual(User.objects.get(pk=saver.pk).first_name, 'Changed')


@override_settings(ADMIN_USERNAME=TEST_USERNAME, ADMIN_PASSWORD=TEST_PASSWORD)
class HasDeletePermissionTests(TestCase):
    def setUp(self):
        self.model_admin = ProtectedUserAdmin(get_user_model(), AdminSite())
        self.request = RequestFactory().get('/admin/auth/user/')
        self.request.user = get_user_model().objects.create_superuser(
            username='requesting-superuser', password='irrelevant',
        )

    def test_false_for_the_protected_admin(self):
        sync_admin_account('default')
        admin_user = get_user_model().objects.get(username=TEST_USERNAME)

        self.assertFalse(self.model_admin.has_delete_permission(self.request, admin_user))

    def test_true_for_an_ordinary_saver(self):
        saver = get_user_model().objects.create_user(username='a-saver', password='irrelevant')

        self.assertTrue(self.model_admin.has_delete_permission(self.request, saver))


@override_settings(ADMIN_USERNAME=TEST_USERNAME, ADMIN_PASSWORD=TEST_PASSWORD)
class HasChangePermissionTests(TestCase):
    def setUp(self):
        self.model_admin = ProtectedUserAdmin(get_user_model(), AdminSite())
        self.request = RequestFactory().get('/admin/auth/user/')
        self.request.user = get_user_model().objects.create_superuser(
            username='requesting-superuser', password='irrelevant',
        )

    def test_false_for_an_ordinary_saver(self):
        saver = get_user_model().objects.create_user(username='a-saver', password='irrelevant')

        self.assertFalse(self.model_admin.has_change_permission(self.request, saver))

    def test_true_for_the_protected_admin(self):
        sync_admin_account('default')
        admin_user = get_user_model().objects.get(username=TEST_USERNAME)

        self.assertTrue(self.model_admin.has_change_permission(self.request, admin_user))

    def test_true_when_no_object_is_given(self):
        # Django's add view checks change permission with no object; denying here breaks creation.
        self.assertTrue(self.model_admin.has_change_permission(self.request))


@override_settings(ADMIN_USERNAME=TEST_USERNAME, ADMIN_PASSWORD=TEST_PASSWORD)
class PostMigrateReceiverSurvivesGcTests(TestCase):
    def test_sync_runs_on_post_migrate_after_forced_gc(self):
        # The receiver connected in LedgerConfig.ready() is a local closure; a plain
        # (default weak=True) connect() leaves it with no intentional strong referrer, so
        # it can be garbage-collected before `migrate` ever emits the signal, unless
        # weak=False is passed. Django's own connect() incidentally caches this closure
        # via @lru_cache in django.utils.inspect._get_func_parameters (receiver-signature
        # validation), which can mask the bug by keeping it alive by accident — clear that
        # cache first so only a real weak=False pins it.
        _get_func_parameters.cache_clear()
        gc.collect()
        User = get_user_model()
        self.assertFalse(User.objects.filter(username=TEST_USERNAME).exists())

        ledger_config = django_apps.get_app_config('ledger')
        post_migrate.send(
            sender=ledger_config,
            app_config=ledger_config,
            using='default',
            verbosity=0,
            interactive=False,
            apps=django_apps,
            plan=[],
        )

        self.assertTrue(User.objects.filter(username=TEST_USERNAME).exists())


@override_settings(ADMIN_USERNAME=TEST_USERNAME, ADMIN_PASSWORD=TEST_PASSWORD)
class CheckAdminInSyncTests(TestCase):
    def setUp(self):
        # Same baseline-row artifact as SyncAdminAccountTests: the test DB's own initial
        # migrate already ran sync_admin_account under the real local .env admin username.
        get_user_model().objects.all().delete()

    def test_passes_when_the_admin_account_is_in_sync(self):
        sync_admin_account('default')

        check_admin_in_sync('default')  # must not raise

    def test_raises_when_no_admin_account_exists_yet(self):
        with self.assertRaises(ImproperlyConfigured):
            check_admin_in_sync('default')

    def test_raises_when_the_configured_username_was_rotated_without_a_migrate(self):
        # Mirrors the real incident: an ordinary saver happens to share the username the
        # env file now points at, but `migrate` (which would reconcile this) never ran.
        User = get_user_model()
        sync_admin_account('default')  # the real admin, still under TEST_USERNAME
        User.objects.create_user(username='a-saver', password='irrelevant')

        with override_settings(ADMIN_USERNAME='a-saver', ADMIN_PASSWORD=TEST_PASSWORD):
            with self.assertRaises(ImproperlyConfigured):
                check_admin_in_sync('default')

    def test_raises_when_more_than_one_privileged_account_exists(self):
        User = get_user_model()
        sync_admin_account('default')
        User.objects.create_superuser(username='a-second-admin', password='irrelevant')

        with self.assertRaises(ImproperlyConfigured):
            check_admin_in_sync('default')

