import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.contrib.messages import get_messages
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db.models import F, Q
from django.db.models.functions import Lower
from django.template.loader import render_to_string
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.forms import ProfileForm
from accounts.models import Profile, User
from .models import (
    GrammarExercise,
    GrammarExerciseAttempt,
    LearnerFeedback,
    Lesson,
    LessonAttempt,
    LessonCategory,
    LessonPhrase,
    LessonProgress,
    Phrase,
    PhraseCategory,
    PhrasePractice,
    PhraseRequest,
    Quiz,
    QuizAnswer,
    QuizAttempt,
    QuizQuestion,
)
from .storage import SupabaseAudioStorage
from .views import _calculate_streak_days, _delete_audio_files, _extract_daily_goal_minutes


TEST_STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


class StaticAssetURLTests(SimpleTestCase):
    def test_nested_login_page_uses_root_relative_static_assets(self):
        response = self.client.get("/accounts/login/", secure=True)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'href="/static/')
        self.assertContains(response, 'width="48" height="41" decoding="async"')

    def test_home_hero_image_sets_fetchpriority_and_dimensions(self):
        response = self.client.get("/", secure=True)

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response, 'width="340" height="210" decoding="async" fetchpriority="high"'
        )


class LearnerDashboardStreakTests(SimpleTestCase):
    def test_calculate_streak_days_counts_consecutive_days(self):
        today = datetime.date(2026, 11, 22)
        dates = {
            datetime.date(2026, 11, 22),
            datetime.date(2026, 11, 21),
            datetime.date(2026, 11, 20),
            datetime.date(2026, 11, 18),
        }
        self.assertEqual(_calculate_streak_days(dates, today), 3)

    def test_calculate_streak_days_returns_zero_when_broken(self):
        today = datetime.date(2026, 11, 22)
        dates = {datetime.date(2026, 11, 19)}
        self.assertEqual(_calculate_streak_days(dates, today), 0)

    def test_extract_daily_goal_minutes_parses_goal_and_defaults(self):
        user_with_goal = SimpleNamespace(
            profile=SimpleNamespace(learning_goal="Practice 25 minutes daily")
        )
        user_out_of_range = SimpleNamespace(
            profile=SimpleNamespace(learning_goal="500 minutes")
        )
        user_without_profile = SimpleNamespace(profile=None)

        self.assertEqual(_extract_daily_goal_minutes(user_with_goal), 25)
        self.assertEqual(_extract_daily_goal_minutes(user_out_of_range), 10)
        self.assertEqual(_extract_daily_goal_minutes(user_without_profile), 10)


class QueryAndFormOptimizationTests(SimpleTestCase):
    def test_lower_alias_query_aligns_with_case_insensitive_indexes(self):
        sql = str(
            User.objects.alias(
                username_lower=Lower("username"),
                email_lower=Lower("email"),
            )
            .filter(Q(username_lower="maria") | Q(email_lower="maria"))
            .query
        )
        self.assertIn('LOWER("accounts_user"."username")', sql)
        self.assertIn('LOWER("accounts_user"."email")', sql)
        self.assertNotIn("UPPER(", sql)

    def test_profile_form_skips_db_check_and_writes_when_unchanged(self):
        user = MagicMock(
            pk=1,
            first_name="Maria",
            last_name="Santos",
            email="maria@example.com",
        )
        user.get_full_name.return_value = "Maria Santos"
        profile = MagicMock(
            contact_number="09171234567",
            location="Cebu City",
            learning_goal="15 min daily",
        )
        form = ProfileForm(
            data={
                "full_name": "Maria Santos",
                "email": "MARIA@example.com",
                "contact_number": "09171234567",
                "location": "Cebu City",
                "learning_goal": "15 min daily",
            },
            user=user,
            profile=profile,
        )
        with patch.object(User.objects, "exclude") as mock_exclude:
            self.assertTrue(form.is_valid())
            mock_exclude.assert_not_called()

        form.save()
        user.save.assert_not_called()
        profile.save.assert_not_called()

    def test_delete_audio_files_batches_when_supported_and_falls_back(self):
        batched_storage = MagicMock()
        _delete_audio_files(batched_storage, ["a.mp3", "", "b.mp3"])
        batched_storage.delete_many.assert_called_once_with(["a.mp3", "b.mp3"])

        simple_storage = MagicMock(spec=["delete"])
        _delete_audio_files(simple_storage, ["a.mp3", "", "b.mp3"])
        self.assertEqual(simple_storage.delete.call_count, 2)


class SupabaseAudioStorageTests(SimpleTestCase):
    @override_settings(
        DEBUG=False,
        SUPABASE_URL="https://example.supabase.co",
        SUPABASE_SERVICE_ROLE_KEY="test-key",
        SUPABASE_STORAGE_BUCKET="lesson-audio",
    )
    def test_delete_many_batches_prefixes_in_single_request(self):
        storage = SupabaseAudioStorage()
        with patch.object(storage, "_request") as mock_request:
            storage.delete_many(["lesson-audio/a.mp3", "", "lesson-audio/b.mp3"])

            mock_request.assert_called_once_with(
                "DELETE",
                "object/lesson-audio",
                body=b'{"prefixes": ["lesson-audio/a.mp3", "lesson-audio/b.mp3"]}',
            )


@override_settings(STORAGES=TEST_STORAGES)
class CoreHardeningBaseTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin_user = User.objects.create_user(
            username="admin.suite",
            email="admin.suite@bisdakbasics.local",
            password="AdminSuite123!",
            first_name="Admin",
            last_name="Suite",
            role=User.Role.ADMIN,
            is_staff=True,
        )
        cls.learner_a = User.objects.create_user(
            username="learner.alpha",
            email="learner.alpha@bisdakbasics.local",
            password="LearnerAlpha123!",
            first_name="Ana",
            last_name="Reyes",
            role=User.Role.LEARNER,
        )
        cls.learner_b = User.objects.create_user(
            username="learner.beta",
            email="learner.beta@bisdakbasics.local",
            password="LearnerBeta123!",
            first_name="Ben",
            last_name="Cruz",
            role=User.Role.LEARNER,
        )
        Lesson.objects.filter(is_published=True).update(position=F("position") + 10)
        cls.lesson_category = LessonCategory.objects.create(
            name="Travel Essentials",
            description="Practical Cebuano for commuting and getting around.",
        )
        cls.published_lesson = Lesson.objects.create(
            category=cls.lesson_category,
            title="Riding a Jeepney",
            situation="Commuting around Cebu",
            summary="Pay your fare and ask the driver to stop.",
            learning_objectives="State your stop and say thank you politely.",
            difficulty=Lesson.Difficulty.BEGINNER,
            estimated_minutes=8,
            cebuano_text="Plite, palihog. Lugar lang!",
            english_translation="Fare, please. Pull over here!",
            checkpoint_question="How do you ask the jeepney driver to stop?",
            checkpoint_option_a="Lugar lang!",
            checkpoint_option_b="Maayong buntag!",
            checkpoint_correct_answer="A",
            position=0,
            is_published=True,
            created_by=cls.admin_user,
        )
        cls.published_phrase = LessonPhrase.objects.create(
            lesson=cls.published_lesson,
            cebuano_text="Plite, palihog.",
            english_translation="Fare, please.",
            usage_note="Pass your coins forward while saying this.",
            position=1,
        )
        seeded_ordered = list(
            Lesson.objects.filter(is_published=True)
            .exclude(pk=cls.published_lesson.pk)
            .order_by("position", "id")
        )
        cls.second_lesson = seeded_ordered[0]
        cls.third_lesson = seeded_ordered[1]
        cls.draft_lesson = Lesson.objects.create(
            category=cls.lesson_category,
            title="Draft Taxi Dialogue",
            situation="Airport pickup",
            summary="Unpublished lesson draft.",
            difficulty=Lesson.Difficulty.BEGINNER,
            estimated_minutes=6,
            cebuano_text="Palihog sa hotel.",
            english_translation="To the hotel, please.",
            position=11,
            is_published=False,
            created_by=cls.admin_user,
        )
        cls.draft_phrase = LessonPhrase.objects.create(
            lesson=cls.draft_lesson,
            cebuano_text="Palihog sa hotel.",
            english_translation="To the hotel, please.",
            position=1,
        )
        cls.phrase_category = PhraseCategory.objects.create(
            name="Commuting",
            description="Getting around town.",
        )
        cls.existing_phrase = Phrase.objects.create(
            category=cls.phrase_category,
            cebuano_text="Lugar lang!",
            english_translation="Pull over here!",
            situation="Riding a jeepney",
            is_published=True,
            created_by=cls.admin_user,
        )

    def _lesson_post_data(self, **overrides):
        data = {
            "title": "Coffee Shop Chat",
            "category": self.lesson_category.pk,
            "situation": "Ordering coffee",
            "summary": "Order hot or iced coffee politely.",
            "learning_objectives": "Ask for coffee and sugar in Cebuano.",
            "difficulty": Lesson.Difficulty.BEGINNER,
            "estimated_minutes": 10,
            "cebuano_text": "Kape, palihog.",
            "english_translation": "Coffee, please.",
            "notes": "Add palihog for politeness.",
            "checkpoint_question": "How do you ask for coffee politely?",
            "checkpoint_option_a": "Kape, palihog.",
            "checkpoint_option_b": "Tagpila ni?",
            "checkpoint_correct_answer": "A",
            "position": 12,
            "is_published": "on",
            "phrases-TOTAL_FORMS": "2",
            "phrases-INITIAL_FORMS": "0",
            "phrases-MIN_NUM_FORMS": "0",
            "phrases-MAX_NUM_FORMS": "20",
            "phrases-0-cebuano_text": "Kape, palihog.",
            "phrases-0-english_translation": "Coffee, please.",
            "phrases-0-usage_note": "Friendly request.",
            "phrases-0-position": "1",
            "phrases-1-cebuano_text": "Init o bugnaw?",
            "phrases-1-english_translation": "Hot or cold?",
            "phrases-1-usage_note": "Common server question.",
            "phrases-1-position": "2",
        }
        data.update(overrides)
        return data


class LessonHardeningValidationTests(CoreHardeningBaseTestCase):
    def test_admin_create_lesson_with_phrases_valid(self):
        self.client.force_login(self.admin_user)
        response = self.client.post(
            reverse("core:admin_lesson_create"),
            data=self._lesson_post_data(),
        )

        self.assertRedirects(response, reverse("core:admin_lesson_list"))
        created = Lesson.objects.get(title="Coffee Shop Chat")
        self.assertEqual(created.created_by, self.admin_user)
        self.assertEqual(created.phrases.count(), 2)
        msgs = [m.message for m in get_messages(response.wsgi_request)]
        self.assertIn("Lesson created successfully.", msgs)

    def test_admin_create_lesson_incomplete_checkpoint_rejected(self):
        self.client.force_login(self.admin_user)
        response = self.client.post(
            reverse("core:admin_lesson_create"),
            data=self._lesson_post_data(
                title="Broken Checkpoint Lesson",
                checkpoint_option_b="",
                checkpoint_correct_answer="",
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Lesson.objects.filter(title="Broken Checkpoint Lesson").exists())
        self.assertContains(
            response, "Complete all checkpoint fields or leave them blank."
        )

    def test_admin_create_lesson_duplicate_checkpoint_options_rejected(self):
        self.client.force_login(self.admin_user)
        response = self.client.post(
            reverse("core:admin_lesson_create"),
            data=self._lesson_post_data(
                title="Duplicate Options Lesson",
                checkpoint_option_a="Kape, palihog.",
                checkpoint_option_b="kape, palihog.",
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Lesson.objects.filter(title="Duplicate Options Lesson").exists())
        self.assertContains(
            response, "Checkpoint option B must be different from option A."
        )

    def test_admin_create_lesson_invalid_estimated_minutes_rejected(self):
        self.client.force_login(self.admin_user)
        response = self.client.post(
            reverse("core:admin_lesson_create"),
            data=self._lesson_post_data(
                title="Zero Minute Lesson",
                estimated_minutes=0,
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Lesson.objects.filter(title="Zero Minute Lesson").exists())
        self.assertContains(
            response, "Estimated duration must be between 1 and 180 minutes."
        )

    def test_admin_create_lesson_duplicate_phrases_in_formset_rejected(self):
        self.client.force_login(self.admin_user)
        response = self.client.post(
            reverse("core:admin_lesson_create"),
            data=self._lesson_post_data(
                title="Duplicate Phrase Lesson",
                **{
                    "phrases-0-cebuano_text": "Salamat kaayo!",
                    "phrases-1-cebuano_text": "salamat kaayo!",
                },
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Lesson.objects.filter(title="Duplicate Phrase Lesson").exists())
        self.assertContains(
            response, "Duplicate phrase in this lesson. Each Cebuano phrase must be unique."
        )

    def test_admin_create_lesson_invalid_audio_rejected(self):
        self.client.force_login(self.admin_user)
        empty_audio = SimpleUploadedFile("empty.mp3", b"", content_type="audio/mpeg")
        response_empty = self.client.post(
            reverse("core:admin_lesson_create"),
            data=self._lesson_post_data(title="Empty Audio Lesson", audio=empty_audio),
        )
        self.assertEqual(response_empty.status_code, 200)
        self.assertFalse(Lesson.objects.filter(title="Empty Audio Lesson").exists())

        bad_ext = SimpleUploadedFile("notes.txt", b"not audio", content_type="text/plain")
        response_ext = self.client.post(
            reverse("core:admin_lesson_create"),
            data=self._lesson_post_data(title="Bad Ext Lesson", audio=bad_ext),
        )
        self.assertEqual(response_ext.status_code, 200)
        self.assertFalse(Lesson.objects.filter(title="Bad Ext Lesson").exists())
        self.assertContains(response_ext, "Unsupported audio format")

    def test_learner_checkpoint_correct_completes_lesson(self):
        self.client.force_login(self.learner_a)
        response = self.client.post(
            reverse("core:submit_lesson_checkpoint", args=[self.published_lesson.slug]),
            data={"selected_answer": "A"},
        )

        self.assertRedirects(
            response, reverse("core:lesson_detail", args=[self.published_lesson.slug])
        )
        attempt = LessonAttempt.objects.get(
            user=self.learner_a, lesson=self.published_lesson
        )
        self.assertTrue(attempt.is_correct)
        self.assertEqual(attempt.score, 100)
        progress = LessonProgress.objects.get(
            user=self.learner_a, lesson=self.published_lesson
        )
        self.assertIsNotNone(progress.completed_at)

    def test_learner_checkpoint_wrong_and_invalid_answer_do_not_complete_lesson(self):
        self.client.force_login(self.learner_a)

        invalid_resp = self.client.post(
            reverse("core:submit_lesson_checkpoint", args=[self.published_lesson.slug]),
            data={"selected_answer": "C"},
        )
        self.assertRedirects(
            invalid_resp, reverse("core:lesson_detail", args=[self.published_lesson.slug])
        )
        self.assertEqual(
            LessonAttempt.objects.filter(
                user=self.learner_a, lesson=self.published_lesson
            ).count(),
            0,
        )

        wrong_resp = self.client.post(
            reverse("core:submit_lesson_checkpoint", args=[self.published_lesson.slug]),
            data={"selected_answer": "B"},
        )
        self.assertRedirects(
            wrong_resp, reverse("core:lesson_detail", args=[self.published_lesson.slug])
        )
        attempt = LessonAttempt.objects.get(
            user=self.learner_a, lesson=self.published_lesson
        )
        self.assertFalse(attempt.is_correct)
        self.assertEqual(attempt.score, 0)
        self.assertFalse(
            LessonProgress.objects.filter(
                user=self.learner_a, lesson=self.published_lesson
            ).exists()
        )

    def test_learner_cannot_bypass_checkpoint_via_complete_endpoint(self):
        self.client.force_login(self.learner_a)
        response = self.client.post(
            reverse("core:complete_lesson", args=[self.published_lesson.slug])
        )

        self.assertRedirects(
            response, reverse("core:lesson_detail", args=[self.published_lesson.slug])
        )
        self.assertFalse(
            LessonProgress.objects.filter(
                user=self.learner_a, lesson=self.published_lesson
            ).exists()
        )
        msgs = [m.message for m in get_messages(response.wsgi_request)]
        self.assertIn("Complete the lesson checkpoint to finish this lesson.", msgs)

    def test_learner_record_phrase_practice_valid(self):
        self.client.force_login(self.learner_a)
        url = reverse(
            "core:record_phrase_practice",
            args=[self.published_lesson.slug, self.published_phrase.pk],
        )
        response = self.client.post(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "practiced_count": 1,
                "phrase_count": 1,
                "progress_percent": 100,
                "next_phrase_id": None,
                "all_phrases_practiced": True,
                "practiced_phrase_ids": [self.published_phrase.pk],
            },
        )
        self.client.post(url)
        record = PhrasePractice.objects.get(
            user=self.learner_a, phrase=self.published_phrase
        )
        self.assertEqual(record.practice_count, 2)


class LessonAccessControlAndOwnershipTests(CoreHardeningBaseTestCase):
    def test_core_feature_views_require_login(self):
        protected_get_urls = [
            reverse("core:dashboard_redirect"),
            reverse("core:learner_dashboard"),
            reverse("core:admin_dashboard"),
            reverse("core:lesson_list"),
            reverse("core:lesson_detail", args=[self.published_lesson.slug]),
            reverse("core:phrasebook"),
            reverse("core:phrase_requests"),
            reverse("core:phrase_request_create"),
            reverse("core:admin_lesson_list"),
            reverse("core:admin_lesson_create"),
            reverse("core:admin_lesson_update", args=[self.published_lesson.slug]),
            reverse("core:admin_phrase_list"),
            reverse("core:admin_phrase_categories"),
            reverse("core:admin_phrase_requests"),
            reverse("accounts:profile"),
        ]
        login_url = reverse("accounts:login")
        for url in protected_get_urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response["Location"].startswith(login_url))

        post_urls = [
            reverse("core:submit_lesson_checkpoint", args=[self.published_lesson.slug]),
            reverse("core:complete_lesson", args=[self.published_lesson.slug]),
            reverse(
                "core:record_phrase_practice",
                args=[self.published_lesson.slug, self.published_phrase.pk],
            ),
            reverse("core:admin_lesson_delete", args=[self.published_lesson.slug]),
        ]
        for url in post_urls:
            with self.subTest(post_url=url):
                response = self.client.post(url)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response["Location"].startswith(login_url))

    def test_learner_blocked_from_admin_lesson_crud(self):
        self.client.force_login(self.learner_a)
        admin_urls = [
            reverse("core:admin_dashboard"),
            reverse("core:admin_lesson_list"),
            reverse("core:admin_lesson_create"),
            reverse("core:admin_lesson_update", args=[self.published_lesson.slug]),
            reverse("core:admin_phrase_list"),
            reverse("core:admin_phrase_categories"),
            reverse("core:admin_phrase_requests"),
        ]
        for url in admin_urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 403)

        delete_resp = self.client.post(
            reverse("core:admin_lesson_delete", args=[self.published_lesson.slug])
        )
        self.assertEqual(delete_resp.status_code, 403)
        self.assertTrue(Lesson.objects.filter(pk=self.published_lesson.pk).exists())

    def test_admin_blocked_from_learner_lesson_and_phrasebook_views(self):
        self.client.force_login(self.admin_user)
        learner_urls = [
            reverse("core:learner_dashboard"),
            reverse("core:lesson_list"),
            reverse("core:lesson_detail", args=[self.published_lesson.slug]),
            reverse("core:phrasebook"),
            reverse("core:phrase_requests"),
        ]
        for url in learner_urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 403)

    def test_learner_cannot_view_other_users_lesson_progress_or_attempts(self):
        self.client.force_login(self.learner_a)
        self.client.post(
            reverse(
                "core:record_phrase_practice",
                args=[self.published_lesson.slug, self.published_phrase.pk],
            )
        )
        self.client.post(
            reverse("core:submit_lesson_checkpoint", args=[self.published_lesson.slug]),
            data={"selected_answer": "A"},
        )

        self.client.force_login(self.learner_b)
        detail_resp = self.client.get(
            reverse("core:lesson_detail", args=[self.published_lesson.slug])
        )
        self.assertEqual(detail_resp.status_code, 200)
        self.assertIsNone(detail_resp.context["progress"])
        self.assertIsNone(detail_resp.context["last_attempt"])
        self.assertEqual(detail_resp.context["practiced_count"], 0)
        self.assertNotContains(detail_resp, "Lesson complete")

        dashboard_resp = self.client.get(reverse("core:learner_dashboard"))
        self.assertEqual(dashboard_resp.status_code, 200)
        self.assertEqual(dashboard_resp.context["completed_lesson_count"], 0)

    def test_learner_cannot_access_other_users_phrase_request_by_id(self):
        learner_a_req = PhraseRequest.objects.create(
            submitted_by=self.learner_a,
            requested_phrase="Asa ang sakayan?",
            english_translation="Where is the terminal?",
            situation="Commuting",
        )

        self.client.force_login(self.learner_b)
        review_url = reverse(
            "core:admin_phrase_request_review", args=[learner_a_req.pk]
        )
        self.assertEqual(self.client.get(review_url).status_code, 403)
        self.assertEqual(
            self.client.post(review_url, data={"decision": "REJECTED"}).status_code,
            403,
        )

        list_resp = self.client.get(reverse("core:phrase_requests"))
        self.assertEqual(list_resp.status_code, 200)
        self.assertNotContains(list_resp, "Asa ang sakayan?")

        learner_a_req.refresh_from_db()
        self.assertEqual(learner_a_req.status, PhraseRequest.Status.PENDING)

    def test_learner_cannot_practice_phrase_from_other_lesson_by_id(self):
        self.client.force_login(self.learner_a)
        tampered_url = reverse(
            "core:record_phrase_practice",
            args=[self.published_lesson.slug, self.draft_phrase.pk],
        )
        response = self.client.post(tampered_url)
        self.assertEqual(response.status_code, 404)
        self.assertFalse(
            PhrasePractice.objects.filter(
                user=self.learner_a, phrase=self.draft_phrase
            ).exists()
        )

    def test_profile_rejects_invalid_contact_and_ignores_tampered_role_or_user(self):
        Profile.objects.get_or_create(
            user=self.learner_a, defaults={"location": "Cebu City"}
        )
        self.client.force_login(self.learner_b)

        invalid_resp = self.client.post(
            reverse("accounts:profile"),
            data={
                "full_name": "Ben Cruz",
                "email": self.learner_b.email,
                "contact_number": "not-a-phone!!!",
                "location": "Mandaue",
                "learning_goal": "15 min daily",
                "role": User.Role.ADMIN,
                "user": str(self.learner_a.pk),
            },
        )
        self.assertEqual(invalid_resp.status_code, 200)
        self.assertContains(
            invalid_resp, "Enter a valid contact number with 7 to 15 digits."
        )

        valid_resp = self.client.post(
            reverse("accounts:profile"),
            data={
                "full_name": "Ben Cruz",
                "email": self.learner_b.email,
                "contact_number": "+63 917 555 0101",
                "location": "Mandaue City",
                "learning_goal": "15 min daily",
                "role": User.Role.ADMIN,
                "user": str(self.learner_a.pk),
            },
        )
        self.assertRedirects(valid_resp, reverse("accounts:profile"))
        self.learner_b.refresh_from_db()
        self.learner_a.refresh_from_db()
        self.assertEqual(self.learner_b.role, User.Role.LEARNER)
        self.assertEqual(self.learner_a.profile.location, "Cebu City")


class ErrorHandlingAndIntegrityTests(CoreHardeningBaseTestCase):
    def test_invalid_urls_and_draft_lessons_return_404(self):
        self.client.force_login(self.learner_a)
        self.assertEqual(
            self.client.get(
                reverse("core:lesson_detail", args=["does-not-exist"])
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                reverse("core:lesson_detail", args=[self.draft_lesson.slug])
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(reverse("core:lesson_list") + "?category=unknown").status_code,
            404,
        )
        self.assertEqual(
            self.client.get(reverse("core:phrasebook") + "?category=unknown").status_code,
            404,
        )

        self.client.force_login(self.admin_user)
        self.assertEqual(
            self.client.get(
                reverse("core:admin_lesson_update", args=["no-such-lesson"])
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                reverse("core:admin_phrase_update", args=[999999])
            ).status_code,
            404,
        )

    def test_delete_and_state_change_actions_reject_get_with_405(self):
        self.client.force_login(self.learner_a)
        for url in [
            reverse("core:submit_lesson_checkpoint", args=[self.published_lesson.slug]),
            reverse("core:complete_lesson", args=[self.published_lesson.slug]),
            reverse(
                "core:record_phrase_practice",
                args=[self.published_lesson.slug, self.published_phrase.pk],
            ),
            reverse("accounts:logout"),
        ]:
            with self.subTest(learner_get=url):
                self.assertEqual(self.client.get(url).status_code, 405)

        self.client.force_login(self.admin_user)
        for url in [
            reverse("core:admin_lesson_delete", args=[self.published_lesson.slug]),
            reverse("core:admin_phrase_delete", args=[self.existing_phrase.pk]),
            reverse("core:admin_phrase_category_delete", args=[self.phrase_category.pk]),
        ]:
            with self.subTest(admin_get=url):
                self.assertEqual(self.client.get(url).status_code, 405)
        self.assertTrue(Lesson.objects.filter(pk=self.published_lesson.pk).exists())

    @override_settings(
        DEBUG=False,
        ALLOWED_HOSTS=["testserver", "localhost", "127.0.0.1"],
        SECURE_SSL_REDIRECT=False,
        STORAGES=TEST_STORAGES,
    )
    def test_custom_404_403_and_500_pages_render_without_debug_traceback(self):
        resp_404 = self.client.get("/this-route-does-not-exist/")
        self.assertEqual(resp_404.status_code, 404)
        self.assertTemplateUsed(resp_404, "404.html")
        self.assertContains(resp_404, "Error 404", status_code=404)
        self.assertNotContains(resp_404, "Traceback", status_code=404)

        self.client.force_login(self.learner_a)
        resp_403 = self.client.get(reverse("core:admin_lesson_list"))
        self.assertEqual(resp_403.status_code, 403)
        self.assertTemplateUsed(resp_403, "403.html")
        self.assertContains(resp_403, "Error 403", status_code=403)
        self.assertNotContains(resp_403, "Traceback", status_code=403)

        rendered_500 = render_to_string("500.html", {})
        self.assertIn("Error 500", rendered_500)
        self.assertIn("Something went wrong on our end.", rendered_500)

    def test_phrase_category_slug_collision_and_protected_delete(self):
        self.client.force_login(self.admin_user)

        collision_resp = self.client.post(
            reverse("core:admin_phrase_category_create"),
            data={"name": "Commuting!", "description": "Duplicate slug test"},
        )
        self.assertEqual(collision_resp.status_code, 200)
        self.assertContains(
            collision_resp, "conflicting URL name already exists"
        )

        delete_resp = self.client.post(
            reverse("core:admin_phrase_category_delete", args=[self.phrase_category.pk])
        )
        self.assertRedirects(delete_resp, reverse("core:admin_phrase_categories"))
        self.assertTrue(PhraseCategory.objects.filter(pk=self.phrase_category.pk).exists())
        msgs = [m.message for m in get_messages(delete_resp.wsgi_request)]
        self.assertIn(
            "This category still has phrases. Move or delete them first.", msgs
        )

    def test_duplicate_pending_phrase_request_blocked_and_review_atomic(self):
        self.client.force_login(self.learner_a)
        first_resp = self.client.post(
            reverse("core:phrase_request_create"),
            data={
                "requested_phrase": "Pila ang plete?",
                "english_translation": "How much is the fare?",
                "requested_category": self.phrase_category.pk,
                "situation": "Riding a bus",
            },
        )
        self.assertRedirects(first_resp, reverse("core:phrase_requests"))

        dup_resp = self.client.post(
            reverse("core:phrase_request_create"),
            data={
                "requested_phrase": "pila ang plete?",
                "english_translation": "How much is the fare?",
                "requested_category": self.phrase_category.pk,
                "situation": "Riding a bus",
            },
        )
        self.assertEqual(dup_resp.status_code, 200)
        self.assertContains(
            dup_resp, "You already have a pending request for this phrase."
        )

        phrase_req = PhraseRequest.objects.get(
            submitted_by=self.learner_a, requested_phrase="Pila ang plete?"
        )
        self.client.force_login(self.admin_user)
        review_resp = self.client.post(
            reverse("core:admin_phrase_request_review", args=[phrase_req.pk]),
            data={
                "decision": "APPROVED",
                "category": self.phrase_category.pk,
                "english_translation": "How much is the fare?",
                "admin_note": "Added to Commuting.",
            },
        )
        self.assertRedirects(review_resp, reverse("core:admin_phrase_requests"))
        phrase_req.refresh_from_db()
        self.assertEqual(phrase_req.status, PhraseRequest.Status.APPROVED)
        self.assertIsNotNone(phrase_req.created_phrase)

        second_review = self.client.get(
            reverse("core:admin_phrase_request_review", args=[phrase_req.pk])
        )
        self.assertRedirects(second_review, reverse("core:admin_phrase_requests"))

    def test_admin_delete_lesson_removes_lesson_and_templates_include_confirm(self):
        self.client.force_login(self.admin_user)
        list_resp = self.client.get(reverse("core:admin_lesson_list"))
        self.assertContains(list_resp, "data-confirm=")
        self.assertContains(
            self.client.get(reverse("core:admin_phrase_list")), "data-confirm="
        )
        self.assertContains(
            self.client.get(reverse("core:admin_phrase_categories")), "data-confirm="
        )

        delete_resp = self.client.post(
            reverse("core:admin_lesson_delete", args=[self.draft_lesson.slug])
        )
        self.assertRedirects(delete_resp, reverse("core:admin_lesson_list"))
        self.assertFalse(Lesson.objects.filter(pk=self.draft_lesson.pk).exists())
        self.assertFalse(LessonPhrase.objects.filter(pk=self.draft_phrase.pk).exists())


class StandardFeaturesTests(CoreHardeningBaseTestCase):
    def test_registration_login_logout_dashboard_and_profile_flow(self):
        reg_resp = self.client.post(
            reverse("accounts:register"),
            data={
                "username": "new.learner",
                "full_name": "Juan Dela Cruz",
                "email": "new.learner@bisdakbasics.local",
                "password1": "StrongPass123!",
                "password2": "StrongPass123!",
            },
        )
        self.assertRedirects(reg_resp, reverse("accounts:login"))
        created_user = User.objects.get(username="new.learner")
        self.assertEqual(created_user.role, User.Role.LEARNER)

        admin_login_reject = self.client.post(
            reverse("accounts:admin_login"),
            data={"username": "new.learner", "password": "StrongPass123!"},
        )
        self.assertEqual(admin_login_reject.status_code, 200)
        self.assertContains(
            admin_login_reject, "This sign-in is for administrator accounts."
        )

        login_resp = self.client.post(
            reverse("accounts:login"),
            data={"username": "new.learner@bisdakbasics.local", "password": "StrongPass123!"},
        )
        self.assertRedirects(
            login_resp,
            reverse("core:dashboard_redirect"),
            fetch_redirect_response=False,
        )

        dash_redirect = self.client.get(reverse("core:dashboard_redirect"))
        self.assertRedirects(dash_redirect, reverse("core:learner_dashboard"))

        profile_resp = self.client.get(reverse("accounts:profile"))
        self.assertEqual(profile_resp.status_code, 200)
        self.assertContains(profile_resp, "new.learner")

        logout_resp = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(logout_resp, reverse("core:home"))
        self.assertEqual(
            self.client.get(reverse("accounts:profile")).status_code, 302
        )


class SequentialLearningPathTests(CoreHardeningBaseTestCase):
    def test_locked_lesson_blocks_direct_detail_checkpoint_complete_and_practice(self):
        self.client.force_login(self.learner_a)

        detail_resp = self.client.get(
            reverse("core:lesson_detail", args=[self.second_lesson.slug])
        )
        self.assertRedirects(detail_resp, reverse("core:lesson_list"))
        msgs = [m.message for m in get_messages(detail_resp.wsgi_request)]
        self.assertTrue(
            any("Complete" in msg and self.published_lesson.title in msg for msg in msgs)
        )

        checkpoint_resp = self.client.post(
            reverse("core:submit_lesson_checkpoint", args=[self.second_lesson.slug]),
            data={"selected_answer": self.second_lesson.checkpoint_correct_answer or "A"},
        )
        self.assertRedirects(checkpoint_resp, reverse("core:lesson_list"))
        self.assertFalse(
            LessonAttempt.objects.filter(
                user=self.learner_a, lesson=self.second_lesson
            ).exists()
        )

        complete_resp = self.client.post(
            reverse("core:complete_lesson", args=[self.second_lesson.slug])
        )
        self.assertRedirects(complete_resp, reverse("core:lesson_list"))
        self.assertFalse(
            LessonProgress.objects.filter(
                user=self.learner_a, lesson=self.second_lesson
            ).exists()
        )

        second_phrase = self.second_lesson.phrases.order_by("position", "id").first()
        self.assertIsNotNone(second_phrase)
        practice_resp = self.client.post(
            reverse(
                "core:record_phrase_practice",
                args=[self.second_lesson.slug, second_phrase.pk],
            )
        )
        self.assertEqual(practice_resp.status_code, 403)
        self.assertIn("error", practice_resp.json())
        self.assertFalse(
            PhrasePractice.objects.filter(
                user=self.learner_a, phrase=second_phrase
            ).exists()
        )

    def test_completing_lesson_unlocks_next_lesson_in_order(self):
        self.client.force_login(self.learner_a)

        # Complete Lesson #1
        self.client.post(
            reverse("core:submit_lesson_checkpoint", args=[self.published_lesson.slug]),
            data={"selected_answer": "A"},
        )

        # Lesson #2 is now unlocked, while Lesson #3 remains locked
        second_detail = self.client.get(
            reverse("core:lesson_detail", args=[self.second_lesson.slug])
        )
        self.assertEqual(second_detail.status_code, 200)

        third_detail = self.client.get(
            reverse("core:lesson_detail", args=[self.third_lesson.slug])
        )
        self.assertRedirects(third_detail, reverse("core:lesson_list"))

        # Active START tile moved to Lesson #2 on /lessons/ and /dashboard/learner/
        learn_resp = self.client.get(reverse("core:lesson_list"))
        self.assertEqual(learn_resp.context["current_lesson"], self.second_lesson)
        self.assertContains(learn_resp, "duopath-tile--completed")
        self.assertContains(learn_resp, "duopath-tile--current")

        dash_resp = self.client.get(reverse("core:learner_dashboard"))
        self.assertEqual(dash_resp.context["current_lesson"], self.second_lesson)
        self.assertContains(dash_resp, "Continue Learning:")

    def test_learning_path_renders_interactive_tiles_and_popovers_on_learn_and_dashboard(self):
        self.client.force_login(self.learner_a)

        for route in [reverse("core:lesson_list"), reverse("core:learner_dashboard")]:
            with self.subTest(route=route):
                resp = self.client.get(route)
                self.assertEqual(resp.status_code, 200)
                self.assertContains(resp, "data-path-tile")
                self.assertContains(resp, "duopath-start-pill")
                self.assertContains(resp, "duopath-tile--current")
                self.assertContains(resp, "duopath-tile--locked")
                self.assertContains(resp, "Milestone Chest")
                self.assertContains(resp, "Cebuano Trail Trophy")
                self.assertContains(resp, "learn_path.js")

    def test_filtered_category_view_respects_sequential_lock_state(self):
        self.client.force_login(self.learner_a)
        resp = self.client.get(
            reverse("core:lesson_list") + f"?category={self.second_lesson.category.slug}"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "lessons-button--locked")
        self.assertContains(resp, self.published_lesson.title)

    def test_lesson_phrases_must_be_practiced_in_order(self):
        self.client.force_login(self.learner_a)
        # Complete Lesson #1 so Lesson #2 (which has 5 seeded phrases) is unlocked
        self.client.post(
            reverse("core:submit_lesson_checkpoint", args=[self.published_lesson.slug]),
            data={"selected_answer": "A"},
        )
        phrases = list(self.second_lesson.phrases.order_by("position", "id"))
        self.assertGreaterEqual(len(phrases), 2)
        phrase_1, phrase_2 = phrases[0], phrases[1]

        # Trying to practice Phrase #2 before Phrase #1 is rejected
        out_of_order = self.client.post(
            reverse(
                "core:record_phrase_practice",
                args=[self.second_lesson.slug, phrase_2.pk],
            )
        )
        self.assertEqual(out_of_order.status_code, 400)
        self.assertEqual(
            out_of_order.json()["error"], "Practice the previous phrase first."
        )

        # Practicing Phrase #1 succeeds and points to Phrase #2
        in_order = self.client.post(
            reverse(
                "core:record_phrase_practice",
                args=[self.second_lesson.slug, phrase_1.pk],
            )
        )
        self.assertEqual(in_order.status_code, 200)
        self.assertEqual(in_order.json()["next_phrase_id"], phrase_2.pk)
        self.assertFalse(in_order.json()["all_phrases_practiced"])

        # Now Phrase #2 is unlocked and succeeds
        second_ok = self.client.post(
            reverse(
                "core:record_phrase_practice",
                args=[self.second_lesson.slug, phrase_2.pk],
            )
        )
        self.assertEqual(second_ok.status_code, 200)
        self.assertEqual(second_ok.json()["practiced_count"], 2)



@override_settings(STORAGES=TEST_STORAGES)
class LearnerQuizFlowTests(CoreHardeningBaseTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.quiz_unlocked = Quiz.objects.create(
            lesson=cls.published_lesson,
            title="Jeepney Checkpoint Quiz",
            description="Check your jeepney phrases.",
            pass_score=70,
            xp_reward=25,
            is_published=True,
            created_by=cls.admin_user,
        )
        cls.q1 = QuizQuestion.objects.create(
            quiz=cls.quiz_unlocked,
            prompt="What does Lugar lang! mean?",
            option_a="Please pull over!",
            option_b="Good morning!",
            option_c="How much?",
            option_d="Water please",
            correct_answer="A",
            explanation="Say Lugar lang! to ask the driver to stop.",
            position=1,
        )
        cls.q2 = QuizQuestion.objects.create(
            quiz=cls.quiz_unlocked,
            prompt="How do you say fare?",
            option_a="Tubig",
            option_b="Plite",
            option_c="Salamat",
            option_d="Buntag",
            correct_answer="B",
            explanation="Plite refers to your jeepney fare.",
            position=2,
        )
        cls.quiz_locked = Quiz.objects.create(
            lesson=cls.second_lesson,
            title="Locked Second Quiz",
            pass_score=70,
            xp_reward=25,
            is_published=True,
            created_by=cls.admin_user,
        )
        QuizQuestion.objects.create(
            quiz=cls.quiz_locked,
            prompt="Sample locked question",
            option_a="One",
            option_b="Two",
            option_c="Three",
            option_d="Four",
            correct_answer="A",
            position=1,
        )

    def test_quiz_list_and_locked_quiz_redirect(self):
        self.client.force_login(self.learner_a)
        list_resp = self.client.get(reverse("core:quiz_list"))
        self.assertEqual(list_resp.status_code, 200)
        self.assertContains(list_resp, "Jeepney Checkpoint Quiz")
        self.assertContains(list_resp, "Locked Second Quiz")

        locked_resp = self.client.get(
            reverse("core:quiz_take", args=[self.quiz_locked.slug]),
            follow=True,
        )
        self.assertRedirects(locked_resp, reverse("core:quiz_list"))
        self.assertTrue(
            any("unlock" in str(m).lower() for m in get_messages(locked_resp.wsgi_request))
        )

    def test_incomplete_quiz_submission_preserves_choices_and_creates_no_attempt(self):
        self.client.force_login(self.learner_a)
        resp = self.client.post(
            reverse("core:quiz_take", args=[self.quiz_unlocked.slug]),
            {f"question_{self.q1.id}": "A"},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(QuizAttempt.objects.filter(user=self.learner_a).count(), 0)
        self.assertContains(resp, f'name="question_{self.q1.id}" value="A" checked')

    def test_passing_quiz_awards_xp_once_completes_lesson_and_isolates_results(self):
        self.client.force_login(self.learner_a)
        resp = self.client.post(
            reverse("core:quiz_take", args=[self.quiz_unlocked.slug]),
            {
                f"question_{self.q1.id}": "A",
                f"question_{self.q2.id}": "B",
            },
        )
        attempt = QuizAttempt.objects.get(user=self.learner_a, quiz=self.quiz_unlocked)
        self.assertRedirects(
            resp,
            reverse("core:quiz_result", args=[self.quiz_unlocked.slug, attempt.id]),
        )
        self.assertEqual(attempt.score, 100)
        self.assertTrue(attempt.passed)
        self.assertEqual(attempt.xp_awarded, 25)
        self.assertEqual(QuizAnswer.objects.filter(attempt=attempt).count(), 2)
        self.assertTrue(
            LessonProgress.objects.filter(
                user=self.learner_a,
                lesson=self.published_lesson,
                completed_at__isnull=False,
            ).exists()
        )

        # Retaking awards 0 bonus XP
        self.client.post(
            reverse("core:quiz_take", args=[self.quiz_unlocked.slug]),
            {
                f"question_{self.q1.id}": "A",
                f"question_{self.q2.id}": "C",
            },
        )
        retake = (
            QuizAttempt.objects.filter(user=self.learner_a, quiz=self.quiz_unlocked)
            .order_by("-completed_at")
            .first()
        )
        self.assertEqual(retake.score, 50)
        self.assertFalse(retake.passed)
        self.assertEqual(retake.xp_awarded, 0)

        result_resp = self.client.get(
            reverse("core:quiz_result", args=[self.quiz_unlocked.slug, retake.id])
        )
        self.assertEqual(result_resp.status_code, 200)
        self.assertContains(result_resp, "Plite refers to your jeepney fare.")

        # Learner B cannot view Learner A's quiz result
        self.client.force_login(self.learner_b)
        other_resp = self.client.get(
            reverse("core:quiz_result", args=[self.quiz_unlocked.slug, attempt.id])
        )
        self.assertEqual(other_resp.status_code, 404)


@override_settings(STORAGES=TEST_STORAGES)
class LearnerGrammarAndFeedbackTests(CoreHardeningBaseTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.grammar_ex = GrammarExercise.objects.create(
            title="Polite fare request",
            category=cls.lesson_category,
            lesson=cls.published_lesson,
            exercise_type=GrammarExercise.ExerciseType.COMPLETE_PHRASE,
            difficulty=Lesson.Difficulty.BEGINNER,
            prompt='Complete: "Plite, ______."',
            correct_answer="palihog",
            explanation="Palihog means please.",
            position=1,
            is_published=True,
            created_by=cls.admin_user,
        )

    def test_grammar_list_and_submit_json_and_form(self):
        self.client.force_login(self.learner_a)
        list_resp = self.client.get(
            reverse("core:grammar_list"),
            {"category": self.lesson_category.slug, "type": "COMPLETE_PHRASE"},
        )
        self.assertEqual(list_resp.status_code, 200)
        self.assertContains(list_resp, "Polite fare request")

        # Case + punctuation normalized match via AJAX JSON
        json_resp = self.client.post(
            reverse("core:grammar_submit", args=[self.grammar_ex.slug]),
            {"submitted_answer": "  PALIHOG! "},
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(json_resp.status_code, 200)
        payload = json_resp.json()
        self.assertTrue(payload["is_correct"])
        self.assertEqual(payload["explanation"], "Palihog means please.")

        # Wrong answer via standard POST
        wrong_resp = self.client.post(
            reverse("core:grammar_submit", args=[self.grammar_ex.slug]),
            {"submitted_answer": "salamat"},
            follow=True,
        )
        self.assertRedirects(wrong_resp, reverse("core:grammar_list"))
        self.assertEqual(
            GrammarExerciseAttempt.objects.filter(
                user=self.learner_a, exercise=self.grammar_ex
            ).count(),
            2,
        )

    def test_learner_feedback_submission_hides_internal_note(self):
        self.client.force_login(self.learner_a)
        resp = self.client.post(
            reverse("core:learner_feedback"),
            {
                "subject": "Audio speed option",
                "topic": LearnerFeedback.Topic.LISTENING,
                "message": "A slower playback speed would help.",
            },
            follow=True,
        )
        self.assertRedirects(resp, reverse("core:learner_feedback"))
        fb = LearnerFeedback.objects.get(submitted_by=self.learner_a)
        fb.internal_note = "SECRET_TEAM_ONLY_NOTE"
        fb.save()

        page = self.client.get(reverse("core:learner_feedback"))
        self.assertContains(page, "Audio speed option")
        self.assertNotContains(page, "SECRET_TEAM_ONLY_NOTE")


@override_settings(STORAGES=TEST_STORAGES)
class AdminWorkspaceAndCrudTests(CoreHardeningBaseTestCase):
    def test_admin_dashboard_and_list_filters(self):
        self.client.force_login(self.admin_user)
        dash = self.client.get(reverse("core:admin_dashboard"))
        self.assertEqual(dash.status_code, 200)
        self.assertContains(dash, "Lesson completion by topic")
        self.assertContains(dash, "Recent workspace activity")

        lessons_filtered = self.client.get(
            reverse("core:admin_lesson_list"),
            {"q": "Jeepney", "status": "published"},
        )
        self.assertEqual(lessons_filtered.status_code, 200)
        self.assertContains(lessons_filtered, "Riding a Jeepney")

        phrases_filtered = self.client.get(
            reverse("core:admin_phrase_list"),
            {"q": "Maayong", "status": "published"},
        )
        self.assertEqual(phrases_filtered.status_code, 200)

    def test_admin_quiz_crud_and_publish_validation(self):
        self.client.force_login(self.admin_user)
        # Reject publishing quiz with 0 questions
        invalid = self.client.post(
            reverse("core:admin_quiz_create"),
            {
                "lesson": self.published_lesson.id,
                "title": "Empty Published Quiz",
                "pass_score": 70,
                "xp_reward": 20,
                "is_published": "on",
                "questions-TOTAL_FORMS": "1",
                "questions-INITIAL_FORMS": "0",
                "questions-MIN_NUM_FORMS": "0",
                "questions-MAX_NUM_FORMS": "20",
            },
        )
        self.assertEqual(invalid.status_code, 200)
        self.assertFalse(Quiz.objects.filter(title="Empty Published Quiz").exists())

        # Valid create with 1 question
        created = self.client.post(
            reverse("core:admin_quiz_create"),
            {
                "lesson": self.published_lesson.id,
                "title": "Valid Admin Quiz",
                "description": "Created in test.",
                "pass_score": 75,
                "xp_reward": 30,
                "is_published": "on",
                "questions-TOTAL_FORMS": "1",
                "questions-INITIAL_FORMS": "0",
                "questions-MIN_NUM_FORMS": "0",
                "questions-MAX_NUM_FORMS": "20",
                "questions-0-prompt": "What is Tubig?",
                "questions-0-option_a": "Water",
                "questions-0-option_b": "Rice",
                "questions-0-option_c": "Fish",
                "questions-0-option_d": "Bread",
                "questions-0-correct_answer": "A",
                "questions-0-explanation": "Tubig means water.",
                "questions-0-position": "1",
            },
        )
        quiz = Quiz.objects.get(title="Valid Admin Quiz")
        self.assertRedirects(created, reverse("core:admin_quiz_list"))
        self.assertEqual(quiz.questions.count(), 1)

        # Update & delete
        q_obj = quiz.questions.first()
        upd = self.client.post(
            reverse("core:admin_quiz_update", args=[quiz.slug]),
            {
                "lesson": self.published_lesson.id,
                "title": "Updated Admin Quiz",
                "description": "Updated.",
                "pass_score": 80,
                "xp_reward": 35,
                "is_published": "on",
                "questions-TOTAL_FORMS": "1",
                "questions-INITIAL_FORMS": "1",
                "questions-MIN_NUM_FORMS": "0",
                "questions-MAX_NUM_FORMS": "20",
                "questions-0-id": q_obj.id,
                "questions-0-quiz": quiz.id,
                "questions-0-prompt": "What is Tubig?",
                "questions-0-option_a": "Water",
                "questions-0-option_b": "Rice",
                "questions-0-option_c": "Fish",
                "questions-0-option_d": "Bread",
                "questions-0-correct_answer": "A",
                "questions-0-explanation": "Tubig means water.",
                "questions-0-position": "1",
            },
        )
        self.assertRedirects(upd, reverse("core:admin_quiz_list"))
        quiz.refresh_from_db()
        self.assertEqual(quiz.title, "Updated Admin Quiz")

        dele = self.client.post(reverse("core:admin_quiz_delete", args=[quiz.slug]))
        self.assertRedirects(dele, reverse("core:admin_quiz_list"))
        self.assertFalse(Quiz.objects.filter(pk=quiz.pk).exists())

    def test_admin_grammar_crud(self):
        self.client.force_login(self.admin_user)
        create = self.client.post(
            reverse("core:admin_grammar_create"),
            {
                "title": "Asking politely",
                "category": self.lesson_category.id,
                "lesson": self.published_lesson.id,
                "exercise_type": GrammarExercise.ExerciseType.PARTICLE,
                "difficulty": Lesson.Difficulty.BEGINNER,
                "prompt": "Fill in the particle",
                "correct_answer": "ba",
                "explanation": "ba marks yes/no questions.",
                "position": 1,
                "is_published": "on",
            },
        )
        ex = GrammarExercise.objects.get(title="Asking politely")
        self.assertRedirects(create, reverse("core:admin_grammar_list"))

        upd = self.client.post(
            reverse("core:admin_grammar_update", args=[ex.slug]),
            {
                "title": "Asking politely updated",
                "category": self.lesson_category.id,
                "lesson": self.published_lesson.id,
                "exercise_type": GrammarExercise.ExerciseType.PARTICLE,
                "difficulty": Lesson.Difficulty.BEGINNER,
                "prompt": "Fill in the question particle",
                "correct_answer": "ba",
                "explanation": "ba marks yes/no questions.",
                "position": 1,
                "is_published": "on",
            },
        )
        self.assertRedirects(upd, reverse("core:admin_grammar_list"))
        ex.refresh_from_db()
        self.assertEqual(ex.title, "Asking politely updated")

        dele = self.client.post(reverse("core:admin_grammar_delete", args=[ex.slug]))
        self.assertRedirects(dele, reverse("core:admin_grammar_list"))
        self.assertFalse(GrammarExercise.objects.filter(pk=ex.pk).exists())

    def test_admin_learner_management_crud_and_admin_exclusion(self):
        self.client.force_login(self.admin_user)
        list_resp = self.client.get(reverse("core:admin_learner_list"), {"q": "learner.alpha"})
        self.assertEqual(list_resp.status_code, 200)
        self.assertContains(list_resp, "learner.alpha")

        create_resp = self.client.post(
            reverse("core:admin_learner_create"),
            {
                "username": "new.learner",
                "full_name": "New Learner",
                "email": "new.learner@bisdakbasics.local",
                "password": "NewLearner123!",
                "is_active": "on",
            },
        )
        self.assertRedirects(create_resp, reverse("core:admin_learner_list"))
        created = User.objects.get(username="new.learner")
        self.assertEqual(created.role, User.Role.LEARNER)

        upd_resp = self.client.post(
            reverse("core:admin_learner_update", args=[created.id]),
            {
                "username": "new.learner",
                "full_name": "Updated Learner",
                "email": "new.learner@bisdakbasics.local",
                # omit is_active to deactivate
            },
        )
        self.assertRedirects(upd_resp, reverse("core:admin_learner_list"))
        created.refresh_from_db()
        self.assertFalse(created.is_active)
        self.assertEqual(created.get_full_name(), "Updated Learner")

        # Cannot manage an ADMIN account via learner management endpoint
        admin_edit = self.client.get(
            reverse("core:admin_learner_update", args=[self.admin_user.id])
        )
        self.assertEqual(admin_edit.status_code, 404)

    def test_admin_feedback_review_and_reports_csv_export(self):
        fb = LearnerFeedback.objects.create(
            submitted_by=self.learner_a,
            subject="Add Cebuano numbers",
            topic=LearnerFeedback.Topic.LESSONS,
            message="Would love a counting lesson.",
        )
        Lesson.objects.create(
            category=self.lesson_category,
            title="=SUM(1,2) Formula Lesson",
            situation="At the store",
            summary="Test formula neutralization.",
            cebuano_text="Isa, duha",
            english_translation="One, two",
            position=99,
            is_published=True,
            created_by=self.admin_user,
        )

        self.client.force_login(self.admin_user)
        q_resp = self.client.get(reverse("core:admin_feedback_list"))
        self.assertEqual(q_resp.status_code, 200)
        self.assertContains(q_resp, "Add Cebuano numbers")

        rev_resp = self.client.post(
            reverse("core:admin_feedback_review", args=[fb.id]),
            {"status": LearnerFeedback.Status.RESOLVED, "internal_note": "Planned for unit 2."},
        )
        self.assertRedirects(rev_resp, reverse("core:admin_feedback_list"))
        fb.refresh_from_db()
        self.assertEqual(fb.status, LearnerFeedback.Status.RESOLVED)
        self.assertEqual(fb.reviewed_by, self.admin_user)

        rep_resp = self.client.get(reverse("core:admin_reports"), {"period": "30d"})
        self.assertEqual(rep_resp.status_code, 200)
        self.assertContains(rep_resp, "Where to focus next")

        csv_resp = self.client.get(reverse("core:admin_reports_export"), {"period": "all"})
        self.assertEqual(csv_resp.status_code, 200)
        self.assertIn("text/csv", csv_resp["Content-Type"])
        body = csv_resp.content.decode("utf-8")
        self.assertIn("Completion Rate (%)", body)
        self.assertIn("'=SUM(1,2) Formula Lesson", body)


@override_settings(STORAGES=TEST_STORAGES)
class NewFeatureAccessControlTests(CoreHardeningBaseTestCase):
    def test_rbac_enforcement_on_new_endpoints(self):
        admin_urls = [
            reverse("core:admin_quiz_list"),
            reverse("core:admin_grammar_list"),
            reverse("core:admin_learner_list"),
            reverse("core:admin_feedback_list"),
            reverse("core:admin_reports"),
            reverse("core:admin_reports_export"),
        ]
        learner_urls = [
            reverse("core:quiz_list"),
            reverse("core:grammar_list"),
            reverse("core:learner_feedback"),
        ]

        self.client.force_login(self.learner_a)
        for url in admin_urls:
            self.assertEqual(self.client.get(url).status_code, 403, msg=f"Learner allowed on {url}")

        self.client.force_login(self.admin_user)
        for url in learner_urls:
            self.assertEqual(self.client.get(url).status_code, 403, msg=f"Admin allowed on {url}")


@override_settings(STORAGES=TEST_STORAGES)
class AuditFixAndQueryOptimizationTests(CoreHardeningBaseTestCase):
    def test_admin_dashboard_and_reports_avoid_n_plus_one_queries(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        self.client.force_login(self.admin_user)
        with CaptureQueriesContext(connection) as dash_ctx:
            dash_resp = self.client.get(reverse("core:admin_dashboard"))
        self.assertEqual(dash_resp.status_code, 200)
        self.assertLessEqual(len(dash_ctx), 18)

        with CaptureQueriesContext(connection) as rep_ctx:
            rep_resp = self.client.get(reverse("core:admin_reports"))
        self.assertEqual(rep_resp.status_code, 200)
        self.assertLessEqual(len(rep_ctx), 18)

    def test_report_period_and_category_filter_consistency(self):
        old_time = timezone.now() - timezone.timedelta(days=20)
        progress = LessonProgress.objects.create(
            user=self.learner_a,
            lesson=self.published_lesson,
            completed_at=old_time,
        )
        LessonProgress.objects.filter(pk=progress.pk).update(completed_at=old_time)

        other_cat = LessonCategory.objects.create(name="Other Cat")
        GrammarExercise.objects.create(
            title="Other Grammar",
            category=other_cat,
            exercise_type=GrammarExercise.ExerciseType.PARTICLE,
            prompt="Other",
            correct_answer="ba",
            explanation="Other",
            is_published=True,
            created_by=self.admin_user,
        )
        GrammarExerciseAttempt.objects.create(
            user=self.learner_a,
            exercise=GrammarExercise.objects.get(title="Other Grammar"),
            submitted_answer="ba",
            is_correct=True,
        )

        self.client.force_login(self.admin_user)
        resp = self.client.get(
            reverse("core:admin_reports"),
            {"period": "7d", "category": self.lesson_category.slug},
        )
        self.assertEqual(resp.status_code, 200)
        report = resp.context["report"]
        self.assertEqual(report["total_started"], 0)
        self.assertEqual(report["grammar_total"], 0)

    def test_recent_score_prefers_newer_checkpoint_over_older_quiz(self):
        quiz = Quiz.objects.create(
            lesson=self.published_lesson,
            title="Older Quiz",
            pass_score=70,
            xp_reward=25,
            is_published=True,
            created_by=self.admin_user,
        )
        old_attempt = QuizAttempt.objects.create(
            user=self.learner_a,
            quiz=quiz,
            score=75,
            correct_count=3,
            total_questions=4,
            passed=True,
            xp_awarded=25,
        )
        QuizAttempt.objects.filter(pk=old_attempt.pk).update(
            completed_at=timezone.now() - timezone.timedelta(days=2)
        )
        LessonAttempt.objects.create(
            user=self.learner_a,
            lesson=self.published_lesson,
            selected_answer="A",
            is_correct=True,
            score=100,
        )

        self.client.force_login(self.learner_a)
        dash = self.client.get(reverse("core:learner_dashboard"))
        self.assertEqual(dash.context["recent_quiz_score"], 100)

        prof = self.client.get(reverse("accounts:profile"))
        self.assertEqual(prof.context["recent_quiz_score"], 100)

    def test_feedback_topic_filter_and_quiz_progressbar_valuenow(self):
        LearnerFeedback.objects.create(
            submitted_by=self.learner_a,
            subject="Audio note",
            topic=LearnerFeedback.Topic.LISTENING,
            message="Good audio",
        )
        LearnerFeedback.objects.create(
            submitted_by=self.learner_a,
            subject="Quiz note",
            topic=LearnerFeedback.Topic.QUIZZES,
            message="Nice quiz",
        )
        self.client.force_login(self.admin_user)
        resp = self.client.get(
            reverse("core:admin_feedback_list"),
            {"status": "OPEN", "topic": LearnerFeedback.Topic.LISTENING},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, '<select name="topic"')
        self.assertContains(resp, "Audio note")
        self.assertNotContains(resp, "Quiz note")

        # Check initial aria-valuenow on quiz_take matches 1/2 = 50
        quiz = Quiz.objects.create(
            lesson=self.published_lesson,
            title="Two Question Quiz",
            is_published=True,
            created_by=self.admin_user,
        )
        QuizQuestion.objects.create(
            quiz=quiz,
            prompt="Q1",
            option_a="A1",
            option_b="B1",
            option_c="C1",
            option_d="D1",
            correct_answer="A",
            position=1,
        )
        QuizQuestion.objects.create(
            quiz=quiz,
            prompt="Q2",
            option_a="A2",
            option_b="B2",
            option_c="C2",
            option_d="D2",
            correct_answer="B",
            position=2,
        )
        self.client.force_login(self.learner_a)
        take_resp = self.client.get(reverse("core:quiz_take", args=[quiz.slug]))
        self.assertContains(take_resp, 'aria-valuenow="50"')

    def test_report_focus_message_ignores_unstarted_lessons_when_others_started(self):
        Lesson.objects.create(
            category=self.lesson_category,
            title="Unstarted Second Lesson",
            situation="At the pier",
            summary="Zero learners started.",
            cebuano_text="Asa ang pantalan?",
            english_translation="Where is the pier?",
            position=50,
            is_published=True,
            created_by=self.admin_user,
        )
        LessonProgress.objects.create(user=self.learner_a, lesson=self.published_lesson)

        self.client.force_login(self.admin_user)
        resp = self.client.get(reverse("core:admin_reports"))
        self.assertEqual(resp.status_code, 200)
        focus_msg = resp.context["report"]["focus_message"]
        self.assertIn(self.published_lesson.title, focus_msg)
        self.assertNotIn("Learners have not started these lessons", focus_msg)

    def test_profile_and_dashboard_streak_match_for_grammar_activity(self):
        exercise = GrammarExercise.objects.create(
            title="Daily Streak Grammar",
            category=self.lesson_category,
            exercise_type=GrammarExercise.ExerciseType.PARTICLE,
            prompt="Question particle",
            correct_answer="ba",
            explanation="ba marks questions.",
            is_published=True,
            created_by=self.admin_user,
        )
        GrammarExerciseAttempt.objects.create(
            user=self.learner_a,
            exercise=exercise,
            submitted_answer="ba",
            is_correct=True,
        )
        self.client.force_login(self.learner_a)
        dash = self.client.get(reverse("core:learner_dashboard"))
        prof = self.client.get(reverse("accounts:profile"))
        self.assertEqual(dash.context["streak_days"], 1)
        self.assertEqual(prof.context["streak_days"], 1)

    def test_grammar_ajax_submit_respects_active_category_filter(self):
        other_cat = LessonCategory.objects.create(name="Filtered Out Cat")
        ex1 = GrammarExercise.objects.create(
            title="Cat One Exercise",
            category=self.lesson_category,
            exercise_type=GrammarExercise.ExerciseType.PARTICLE,
            prompt="P1",
            correct_answer="ba",
            explanation="E1",
            is_published=True,
            created_by=self.admin_user,
        )
        GrammarExercise.objects.create(
            title="Cat Two Exercise",
            category=other_cat,
            exercise_type=GrammarExercise.ExerciseType.PARTICLE,
            prompt="P2",
            correct_answer="na",
            explanation="E2",
            is_published=True,
            created_by=self.admin_user,
        )
        self.client.force_login(self.learner_a)
        resp = self.client.post(
            reverse("core:grammar_submit", args=[ex1.slug]),
            {"submitted_answer": "ba", "category": self.lesson_category.slug},
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(resp.status_code, 200)
        payload = resp.json()
        self.assertTrue(payload["is_correct"])
        self.assertEqual(payload["solved_count"], 1)
        self.assertEqual(payload["total_count"], 1)

    def test_quiz_on_unpublished_lesson_hidden_and_blocked(self):
        draft_quiz = Quiz.objects.create(
            lesson=self.draft_lesson,
            title="Draft Lesson Quiz",
            is_published=True,
            created_by=self.admin_user,
        )
        QuizQuestion.objects.create(
            quiz=draft_quiz,
            prompt="Q1",
            option_a="A1",
            option_b="B1",
            option_c="C1",
            option_d="D1",
            correct_answer="A",
            position=1,
        )
        self.client.force_login(self.learner_a)
        list_resp = self.client.get(reverse("core:quiz_list"))
        self.assertNotContains(list_resp, "Draft Lesson Quiz")
        take_resp = self.client.get(reverse("core:quiz_take", args=[draft_quiz.slug]))
        self.assertEqual(take_resp.status_code, 404)

    def test_supabase_audio_storage_respects_max_length_and_posix_paths(self):
        from .storage import SupabaseAudioStorage

        storage = SupabaseAudioStorage()
        storage.local = None
        long_name = "lesson-audio/phrases/" + ("a" * 90) + ".mp3"
        available = storage.get_available_name(long_name, max_length=100)
        self.assertLessEqual(len(available), 100)
        self.assertNotIn("\\", available)
        self.assertTrue(available.endswith(".mp3"))

    def test_lesson_list_category_filter_and_grammar_list_query_counts(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        GrammarExercise.objects.create(
            title="Query Count Exercise",
            category=self.lesson_category,
            exercise_type=GrammarExercise.ExerciseType.PARTICLE,
            prompt="P",
            correct_answer="ba",
            explanation="E",
            is_published=True,
            created_by=self.admin_user,
        )
        self.client.force_login(self.learner_a)
        with CaptureQueriesContext(connection) as lesson_ctx:
            lesson_resp = self.client.get(
                reverse("core:lesson_list"),
                {"category": self.lesson_category.slug},
            )
        self.assertEqual(lesson_resp.status_code, 200)
        self.assertContains(lesson_resp, self.published_lesson.title)
        self.assertLessEqual(len(lesson_ctx), 6)

        with CaptureQueriesContext(connection) as grammar_ctx:
            grammar_resp = self.client.get(reverse("core:grammar_list"))
        self.assertEqual(grammar_resp.status_code, 200)
        self.assertLessEqual(len(grammar_ctx), 6)

    def test_seed_demo_data_command_is_idempotent_and_populates_presentation_views(self):
        from django.core.management import call_command

        self.assertGreaterEqual(Quiz.objects.filter(is_published=True).count(), 6)
        self.assertGreaterEqual(QuizQuestion.objects.count(), 30)
        self.assertGreaterEqual(GrammarExercise.objects.filter(is_published=True).count(), 10)

        call_command("seed_demo_data")
        counts_first = (
            User.objects.count(),
            QuizAttempt.objects.count(),
            GrammarExerciseAttempt.objects.count(),
            PhraseRequest.objects.count(),
            LearnerFeedback.objects.count(),
        )
        call_command("seed_demo_data")
        counts_second = (
            User.objects.count(),
            QuizAttempt.objects.count(),
            GrammarExerciseAttempt.objects.count(),
            PhraseRequest.objects.count(),
            LearnerFeedback.objects.count(),
        )
        self.assertEqual(counts_first, counts_second)

        learner_test = User.objects.get(username="learner.test")
        admin_test = User.objects.get(username="admin.test")

        self.client.force_login(learner_test)
        dash = self.client.get(reverse("core:learner_dashboard"))
        self.assertEqual(dash.status_code, 200)
        self.assertGreaterEqual(dash.context["completed_lesson_count"], 1)
        self.assertGreaterEqual(dash.context["streak_days"], 1)
        self.assertEqual(self.client.get(reverse("core:quiz_list")).status_code, 200)
        self.assertEqual(self.client.get(reverse("core:grammar_list")).status_code, 200)

        self.client.force_login(admin_test)
        admin_dash = self.client.get(reverse("core:admin_dashboard"))
        self.assertEqual(admin_dash.status_code, 200)
        self.assertGreaterEqual(admin_dash.context["pending_requests_count"], 2)
        self.assertGreaterEqual(admin_dash.context["open_feedback_count"], 1)
        admin_rep = self.client.get(reverse("core:admin_reports"))
        self.assertEqual(admin_rep.status_code, 200)
        self.assertGreater(admin_rep.context["report"]["total_started"], 0)
        self.assertIsNotNone(admin_rep.context["report"]["overall_quiz_avg"])

    def test_profile_learning_goal_dropdown_and_strict_validation(self):
        profile, _ = Profile.objects.get_or_create(user=self.learner_a)
        profile.learning_goal = "Practice 15 minutes daily"
        profile.save(update_fields=["learning_goal"])

        self.client.force_login(self.learner_a)
        page = self.client.get(reverse("accounts:profile"))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, '<select name="learning_goal"')
        self.assertContains(page, 'value="15 min daily" selected')

        bad = self.client.post(
            reverse("accounts:profile"),
            {
                "full_name": "Alpha Learner",
                "email": self.learner_a.email,
                "learning_goal": "999 arbitrary text",
            },
        )
        self.assertEqual(bad.status_code, 200)
        self.assertTrue(bad.context["form"].errors.get("learning_goal"))
        profile.refresh_from_db()
        self.assertEqual(profile.learning_goal, "Practice 15 minutes daily")

        good = self.client.post(
            reverse("accounts:profile"),
            {
                "full_name": "Alpha Learner",
                "email": self.learner_a.email,
                "learning_goal": "20 min daily",
            },
        )
        self.assertRedirects(good, reverse("accounts:profile"))
        profile.refresh_from_db()
        self.assertEqual(profile.learning_goal, "20 min daily")

    def test_learning_path_includes_connecting_dots_trail_svg(self):
        self.client.force_login(self.learner_a)
        for route in ("core:lesson_list", "core:learner_dashboard"):
            resp = self.client.get(reverse(route))
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, "data-duopath-trail")
            self.assertContains(resp, "duopath-trail-svg")


class ProductionSettingsTests(SimpleTestCase):
    def test_security_headers_and_csrf_trusted_origins_configured(self):
        from django.conf import settings

        self.assertTrue(settings.SECURE_CONTENT_TYPE_NOSNIFF)
        self.assertEqual(settings.X_FRAME_OPTIONS, "DENY")
        self.assertTrue(settings.SESSION_COOKIE_HTTPONLY)
        self.assertIsInstance(settings.CSRF_TRUSTED_ORIGINS, list)
        self.assertIsInstance(settings.SECURE_HSTS_SECONDS, int)
        if settings.RENDER_EXTERNAL_HOSTNAME:
            self.assertIn(
                f"https://{settings.RENDER_EXTERNAL_HOSTNAME}",
                settings.CSRF_TRUSTED_ORIGINS,
            )

    def test_database_url_routing_and_sqlite_fallback(self):
        from pathlib import Path
        from config.settings import BASE_DIR, _configure_database

        empty_cfg = _configure_database("")
        self.assertEqual(empty_cfg["ENGINE"], "django.db.backends.sqlite3")
        self.assertEqual(Path(empty_cfg["NAME"]), BASE_DIR / "db.sqlite3")

        sqlite_cfg = _configure_database("sqlite:///backup.sqlite3")
        self.assertEqual(sqlite_cfg["ENGINE"], "django.db.backends.sqlite3")

        pg_url = "postgresql://user:pass@localhost:5433/bisdak_basics"
        with patch("config.settings._postgres_is_reachable", return_value=True):
            pg_cfg = _configure_database(pg_url, allow_sqlite_fallback=True)
        self.assertEqual(pg_cfg["ENGINE"], "django.db.backends.postgresql")
        self.assertTrue(pg_cfg["CONN_HEALTH_CHECKS"])

        with patch("config.settings._postgres_is_reachable", return_value=False):
            fallback_cfg = _configure_database(pg_url, allow_sqlite_fallback=True)
        self.assertEqual(fallback_cfg["ENGINE"], "django.db.backends.sqlite3")

        with patch("config.settings._postgres_is_reachable", return_value=False):
            strict_pg_cfg = _configure_database(pg_url, allow_sqlite_fallback=False)
        self.assertEqual(strict_pg_cfg["ENGINE"], "django.db.backends.postgresql")
