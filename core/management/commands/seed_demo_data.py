from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import Profile, User
from core.models import (
    GrammarExercise,
    GrammarExerciseAttempt,
    LearnerFeedback,
    Lesson,
    LessonAttempt,
    LessonProgress,
    Phrase,
    PhraseCategory,
    PhrasePractice,
    PhraseRequest,
    Quiz,
    QuizAnswer,
    QuizAttempt,
)


def _ensure_user(username, email, password, first_name, last_name, role, location="", learning_goal=""):
    user, created = User.objects.get_or_create(
        username=username,
        defaults={
            "email": email,
            "first_name": first_name,
            "last_name": last_name,
            "role": role,
            "is_active": True,
            "is_staff": role == User.Role.ADMIN,
            "is_superuser": role == User.Role.ADMIN,
        },
    )
    if created:
        user.set_password(password)
        user.save(update_fields=["password"])
    if role == User.Role.LEARNER:
        profile, _ = Profile.objects.get_or_create(user=user)
        updates = []
        if location and not profile.location:
            profile.location = location
            updates.append("location")
        if learning_goal and not profile.learning_goal:
            profile.learning_goal = learning_goal
            updates.append("learning_goal")
        if updates:
            profile.save(update_fields=updates)
    return user


def _mark_lesson_completed(user, lesson, completed_at, practice_limit=None):
    progress, created = LessonProgress.objects.get_or_create(
        user=user,
        lesson=lesson,
        defaults={"completed_at": completed_at},
    )
    if not created and progress.completed_at is None:
        progress.completed_at = completed_at
        progress.save(update_fields=["completed_at"])

    phrases = list(lesson.phrases.order_by("position", "id"))
    if practice_limit is not None:
        phrases = phrases[:practice_limit]
    for phrase in phrases:
        PhrasePractice.objects.get_or_create(user=user, phrase=phrase)


def _record_quiz_attempt(user, quiz, miss_positions=()):
    if QuizAttempt.objects.filter(user=user, quiz=quiz).exists():
        return
    questions = list(quiz.questions.order_by("position", "id"))
    if not questions:
        return

    miss_set = set(miss_positions)
    choices_order = ("A", "B", "C", "D")
    correct_count = 0
    answers_payload = []
    for idx, question in enumerate(questions, start=1):
        if idx in miss_set:
            wrong_choice = next(
                (c for c in choices_order if c != question.correct_answer),
                "A",
            )
            selected = wrong_choice
            is_correct = False
        else:
            selected = question.correct_answer
            is_correct = True
            correct_count += 1
        answers_payload.append((question, selected, is_correct))

    total = len(questions)
    score = round(correct_count / total * 100)
    passed = score >= quiz.pass_score
    attempt = QuizAttempt.objects.create(
        user=user,
        quiz=quiz,
        score=score,
        correct_count=correct_count,
        total_questions=total,
        passed=passed,
        xp_awarded=quiz.xp_reward if passed else 0,
    )
    QuizAnswer.objects.bulk_create(
        [
            QuizAnswer(
                attempt=attempt,
                question=question,
                selected_answer=selected,
                is_correct=is_correct,
            )
            for question, selected, is_correct in answers_payload
        ]
    )


def _record_grammar_attempt(user, exercise, is_correct=True, wrong_answer="try"):
    if GrammarExerciseAttempt.objects.filter(user=user, exercise=exercise).exists():
        return
    GrammarExerciseAttempt.objects.create(
        user=user,
        exercise=exercise,
        submitted_answer=exercise.correct_answer if is_correct else wrong_answer,
        is_correct=is_correct,
    )


class Command(BaseCommand):
    help = "Seed idempotent presentation accounts, learner activity, and admin moderation queues."

    @transaction.atomic
    def handle(self, *args, **options):
        now = timezone.now()
        yesterday = now - timezone.timedelta(days=1)
        two_days_ago = now - timezone.timedelta(days=2)

        admin_user = _ensure_user(
            username="admin.test",
            email="admin.test@bisdakbasics.local",
            password="AdminTest123!",
            first_name="Admin",
            last_name="Tester",
            role=User.Role.ADMIN,
        )
        learner_test = _ensure_user(
            username="learner.test",
            email="learner.test@bisdakbasics.local",
            password="LearnerTest123!",
            first_name="Learner",
            last_name="Tester",
            role=User.Role.LEARNER,
            location="Cebu City",
            learning_goal="Practice 15 minutes daily",
        )
        maya = _ensure_user(
            username="maya.santos",
            email="maya.santos@bisdakbasics.local",
            password="DemoLearner123!",
            first_name="Maya",
            last_name="Santos",
            role=User.Role.LEARNER,
            location="Cebu City",
            learning_goal="Practice 15 minutes daily",
        )
        carlo = _ensure_user(
            username="carlo.reyes",
            email="carlo.reyes@bisdakbasics.local",
            password="DemoLearner123!",
            first_name="Carlo",
            last_name="Reyes",
            role=User.Role.LEARNER,
            location="Mandaue City",
            learning_goal="Practice 10 minutes daily",
        )
        ana = _ensure_user(
            username="ana.villanueva",
            email="ana.villanueva@bisdakbasics.local",
            password="DemoLearner123!",
            first_name="Ana",
            last_name="Villanueva",
            role=User.Role.LEARNER,
            location="Lapu-Lapu City",
            learning_goal="Practice 10 minutes daily",
        )

        lessons = {
            lesson.slug: lesson
            for lesson in Lesson.objects.filter(
                slug__in=["greetings", "ordering-food", "asking-for-directions"]
            ).prefetch_related("phrases")
        }
        quizzes = {
            quiz.slug: quiz
            for quiz in Quiz.objects.filter(
                slug__in=["greetings-confidence-check", "ordering-food-confidence-check"]
            ).prefetch_related("questions")
        }
        exercises = {
            ex.slug: ex
            for ex in GrammarExercise.objects.filter(is_published=True)
        }

        greetings = lessons.get("greetings")
        ordering_food = lessons.get("ordering-food")
        directions = lessons.get("asking-for-directions")
        q_greetings = quizzes.get("greetings-confidence-check")
        q_ordering = quizzes.get("ordering-food-confidence-check")

        # 1. learner.test — completed Lesson 1 + 1 quiz (4/5 so mistake review works) + 2 grammar drills,
        # leaving practice tests & remaining lessons/grammar fresh for live presentation.
        if greetings:
            _mark_lesson_completed(learner_test, greetings, now)
            if not LessonAttempt.objects.filter(user=learner_test, lesson=greetings).exists():
                LessonAttempt.objects.create(
                    user=learner_test,
                    lesson=greetings,
                    selected_answer=greetings.checkpoint_correct_answer or "A",
                    is_correct=True,
                    score=100,
                )
        if q_greetings:
            _record_quiz_attempt(learner_test, q_greetings, miss_positions=(5,))
        for slug in ("polite-requests-with-palihog", "morning-greeting-maayong-buntag"):
            if slug in exercises:
                _record_grammar_attempt(learner_test, exercises[slug], is_correct=True)

        # 2. maya.santos — 3-day streak, 3 lessons completed, 2 quizzes passed, 4 grammar solved
        if greetings:
            _mark_lesson_completed(maya, greetings, two_days_ago)
        if ordering_food:
            _mark_lesson_completed(maya, ordering_food, yesterday)
        if directions:
            _mark_lesson_completed(maya, directions, now)
        if q_greetings:
            _record_quiz_attempt(maya, q_greetings, miss_positions=())
        if q_ordering:
            _record_quiz_attempt(maya, q_ordering, miss_positions=(4,))
        for slug in (
            "polite-requests-with-palihog",
            "asking-where-with-asa-ang",
            "asking-prices-with-tagpila",
            "morning-greeting-maayong-buntag",
        ):
            if slug in exercises:
                _record_grammar_attempt(maya, exercises[slug], is_correct=True)

        # 3. carlo.reyes — 2 lessons completed, 1 passed + 1 retry quiz, 3 grammar attempts
        if greetings:
            _mark_lesson_completed(carlo, greetings, yesterday)
        if ordering_food:
            _mark_lesson_completed(carlo, ordering_food, now)
        if q_greetings:
            _record_quiz_attempt(carlo, q_greetings, miss_positions=(3,))
        if q_ordering:
            _record_quiz_attempt(carlo, q_ordering, miss_positions=(2, 5))
        for slug, ok in (
            ("polite-requests-with-palihog", True),
            ("morning-greeting-maayong-buntag", True),
            ("stopping-a-jeepney-lugar-lang", False),
        ):
            if slug in exercises:
                _record_grammar_attempt(carlo, exercises[slug], is_correct=ok)

        # 4. ana.villanueva — Lesson 1 completed, Lesson 2 in progress, 2 grammar solved
        if greetings:
            _mark_lesson_completed(ana, greetings, yesterday)
        if ordering_food:
            for phrase in list(ordering_food.phrases.order_by("position", "id"))[:3]:
                PhrasePractice.objects.get_or_create(user=ana, phrase=phrase)
        for slug in ("warm-gratitude-daghang-salamat", "greeting-word-order-kumusta-ka"):
            if slug in exercises:
                _record_grammar_attempt(ana, exercises[slug], is_correct=True)

        # 5. Balanced Phrase Requests (2 pending, 1 approved)
        phrase_categories = {
            cat.slug: cat for cat in PhraseCategory.objects.all()
        }
        default_cat = next(iter(phrase_categories.values()), None)
        greetings_cat = phrase_categories.get("greetings", default_cat)
        directions_cat = phrase_categories.get(
            "asking-for-directions", phrase_categories.get("getting-around", default_cat)
        )

        if not PhraseRequest.objects.filter(
            submitted_by=maya, requested_phrase__iexact="Walay sapayan."
        ).exists():
            PhraseRequest.objects.create(
                submitted_by=maya,
                requested_phrase="Walay sapayan.",
                english_translation="You're welcome.",
                situation="Replying politely after someone says salamat",
                requested_category=greetings_cat,
                status=PhraseRequest.Status.PENDING,
            )

        if not PhraseRequest.objects.filter(
            submitted_by=carlo, requested_phrase__iexact="Pila ang plete?"
        ).exists():
            PhraseRequest.objects.create(
                submitted_by=carlo,
                requested_phrase="Pila ang plete?",
                english_translation="How much is the fare?",
                situation="Paying fare inside a jeepney",
                requested_category=directions_cat,
                status=PhraseRequest.Status.PENDING,
            )

        if greetings_cat and not PhraseRequest.objects.filter(
            submitted_by=ana, requested_phrase__iexact="Maayong udto!"
        ).exists():
            approved_phrase, _ = Phrase.objects.get_or_create(
                category=greetings_cat,
                cebuano_text="Maayong udto!",
                defaults={
                    "english_translation": "Good noon!",
                    "situation": "Greeting someone around lunchtime",
                    "pronunciation_note": "Use from 11:30 AM to 1:00 PM.",
                    "is_published": True,
                    "created_by": admin_user,
                },
            )
            PhraseRequest.objects.create(
                submitted_by=ana,
                requested_phrase="Maayong udto!",
                english_translation="Good noon!",
                situation="Greeting someone around lunchtime",
                requested_category=greetings_cat,
                status=PhraseRequest.Status.APPROVED,
                admin_note="Approved and published to Greetings.",
                reviewed_by=admin_user,
                reviewed_at=yesterday,
                created_phrase=approved_phrase,
            )

        # 6. Balanced Learner Feedback (1 open, 1 in review, 1 resolved)
        if not LearnerFeedback.objects.filter(
            submitted_by=maya, subject="More everyday listening prompts in practice tests"
        ).exists():
            LearnerFeedback.objects.create(
                submitted_by=maya,
                subject="More everyday listening prompts in practice tests",
                topic=LearnerFeedback.Topic.QUIZZES,
                message="The quick practice tests are super helpful! Would love more listening items.",
                status=LearnerFeedback.Status.OPEN,
            )

        if not LearnerFeedback.objects.filter(
            submitted_by=carlo, subject="Add a beginner lesson on Cebuano numbers and time"
        ).exists():
            LearnerFeedback.objects.create(
                submitted_by=carlo,
                subject="Add a beginner lesson on Cebuano numbers and time",
                topic=LearnerFeedback.Topic.LESSONS,
                message="Counting money and telling time would help when shopping at markets.",
                status=LearnerFeedback.Status.IN_REVIEW,
                internal_note="Planned for Unit 2 content expansion.",
                reviewed_by=admin_user,
                reviewed_at=yesterday,
            )

        if not LearnerFeedback.objects.filter(
            submitted_by=learner_test, subject="Include jeepney fare expressions"
        ).exists():
            LearnerFeedback.objects.create(
                submitted_by=learner_test,
                subject="Include jeepney fare expressions",
                topic=LearnerFeedback.Topic.PHRASEBOOK,
                message="Adding how to ask for the fare would make commuting easier.",
                status=LearnerFeedback.Status.RESOLVED,
                internal_note="Reviewed and queued in phrase requests.",
                reviewed_by=admin_user,
                reviewed_at=now,
            )

        self.stdout.write(self.style.SUCCESS("Presentation demo data is ready."))
