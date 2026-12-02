from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator, MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower
from django.utils.text import slugify

from .storage import audio_storage


def _unique_slug(model_cls, value, instance_pk, fallback):
    base_slug = slugify(value) or fallback
    existing_slugs = set(
        model_cls.objects.exclude(pk=instance_pk)
        .filter(slug__startswith=base_slug)
        .values_list("slug", flat=True)
    )
    candidate = base_slug
    suffix = 2
    while candidate in existing_slugs:
        candidate = f"{base_slug}-{suffix}"
        suffix += 1
    return candidate


class LessonCategory(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=120, unique=True, blank=True)
    description = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "lesson categories"
        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                name="core_lessoncategory_name_ci_unique",
            ),
        ]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = _unique_slug(LessonCategory, self.name, self.pk, "category")
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Lesson(models.Model):
    class Difficulty(models.TextChoices):
        BEGINNER = "BEGINNER", "Beginner"
        INTERMEDIATE = "INTERMEDIATE", "Intermediate"
        ADVANCED = "ADVANCED", "Advanced"

    category = models.ForeignKey(
        LessonCategory, on_delete=models.PROTECT, related_name="lessons"
    )
    title = models.CharField(max_length=160)
    slug = models.SlugField(max_length=180, unique=True, blank=True)
    situation = models.CharField(max_length=200, help_text="For example, ordering food")
    summary = models.CharField(max_length=300)
    learning_objectives = models.TextField(blank=True)
    difficulty = models.CharField(
        max_length=12, choices=Difficulty.choices, default=Difficulty.BEGINNER
    )
    estimated_minutes = models.PositiveSmallIntegerField(
        default=10,
        validators=[MinValueValidator(1), MaxValueValidator(180)],
    )
    checkpoint_question = models.CharField(max_length=300, blank=True)
    checkpoint_option_a = models.CharField(max_length=160, blank=True)
    checkpoint_option_b = models.CharField(max_length=160, blank=True)
    checkpoint_correct_answer = models.CharField(
        max_length=1,
        choices=(("A", "Option A"), ("B", "Option B")),
        blank=True,
    )
    cebuano_text = models.TextField(help_text="Cebuano dialogue or lesson content")
    english_translation = models.TextField()
    notes = models.TextField(blank=True, help_text="Optional vocabulary or grammar notes")
    audio = models.FileField(
        storage=audio_storage,
        upload_to="lesson-audio/",
        blank=True,
        validators=[FileExtensionValidator(["mp3", "wav", "ogg", "m4a"])],
    )
    position = models.PositiveIntegerField(default=0)
    is_published = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_lessons",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["category__name", "position", "title"]
        constraints = [
            models.CheckConstraint(
                condition=Q(estimated_minutes__gte=1, estimated_minutes__lte=180),
                name="core_lesson_estimated_minutes_range",
            ),
        ]
        indexes = [
            models.Index(
                fields=["is_published", "category", "position"],
                name="core_lesson_pub_cat_pos_idx",
            ),
            models.Index(
                fields=["is_published", "position", "id"],
                name="core_lesson_pub_pos_id_idx",
            ),
        ]

    def clean(self):
        super().clean()
        checkpoint_values = {
            "checkpoint_question": (self.checkpoint_question or "").strip(),
            "checkpoint_option_a": (self.checkpoint_option_a or "").strip(),
            "checkpoint_option_b": (self.checkpoint_option_b or "").strip(),
            "checkpoint_correct_answer": (self.checkpoint_correct_answer or "").strip(),
        }
        if any(checkpoint_values.values()):
            errors = {}
            for field_name, value in checkpoint_values.items():
                if not value:
                    errors[field_name] = "Complete all checkpoint fields or leave them blank."
            if (
                checkpoint_values["checkpoint_option_a"]
                and checkpoint_values["checkpoint_option_b"]
                and checkpoint_values["checkpoint_option_a"].casefold()
                == checkpoint_values["checkpoint_option_b"].casefold()
            ):
                errors["checkpoint_option_b"] = (
                    "Checkpoint option B must be different from option A."
                )
            if errors:
                raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = _unique_slug(Lesson, self.title, self.pk, "lesson")
        super().save(*args, **kwargs)

    def __str__(self):
        return self.title


class LessonPhrase(models.Model):
    lesson = models.ForeignKey(Lesson, on_delete=models.CASCADE, related_name="phrases")
    cebuano_text = models.CharField(max_length=300)
    english_translation = models.CharField(max_length=300)
    usage_note = models.CharField(max_length=300, blank=True)
    audio = models.FileField(
        storage=audio_storage,
        upload_to="lesson-audio/phrases/",
        blank=True,
        validators=[FileExtensionValidator(["mp3", "wav", "ogg", "m4a"])],
    )
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position", "id"]
        constraints = [
            models.UniqueConstraint(
                F("lesson"),
                Lower("cebuano_text"),
                name="core_lessonphrase_unique_per_lesson",
            ),
        ]
        indexes = [
            models.Index(
                fields=["lesson", "position", "id"],
                name="core_phrase_lesson_pos_idx",
            ),
        ]

    def __str__(self):
        return f"{self.cebuano_text} ({self.lesson.title})"


class LessonProgress(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lesson_progress"
    )
    lesson = models.ForeignKey(Lesson, on_delete=models.CASCADE, related_name="progress_records")
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("user", "lesson"), name="core_unique_lesson_progress")
        ]
        indexes = [
            models.Index(
                fields=["user", "-completed_at"],
                condition=models.Q(completed_at__isnull=False),
                name="core_progress_user_comp_idx",
            ),
        ]


class PhrasePractice(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="phrase_practices"
    )
    phrase = models.ForeignKey(
        LessonPhrase, on_delete=models.CASCADE, related_name="practice_records"
    )
    practice_count = models.PositiveIntegerField(
        default=1, validators=[MinValueValidator(1)]
    )
    last_practiced_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("user", "phrase"), name="core_unique_phrase_practice"),
            models.CheckConstraint(
                condition=Q(practice_count__gte=1),
                name="core_phrasepractice_count_gte_1",
            ),
        ]


class LessonAttempt(models.Model):
    class Choice(models.TextChoices):
        A = "A", "Option A"
        B = "B", "Option B"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lesson_attempts"
    )
    lesson = models.ForeignKey(Lesson, on_delete=models.CASCADE, related_name="attempts")
    selected_answer = models.CharField(max_length=1, choices=Choice.choices)
    is_correct = models.BooleanField(default=False)
    score = models.PositiveSmallIntegerField(
        default=0, validators=[MaxValueValidator(100)]
    )
    attempted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-attempted_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(score__lte=100),
                name="core_lessonattempt_score_lte_100",
            ),
        ]
        indexes = [
            models.Index(
                fields=["user", "lesson", "-attempted_at"],
                name="core_attempt_user_les_at_idx",
            ),
            models.Index(
                fields=["user", "-attempted_at"],
                name="core_attempt_user_at_idx",
            ),
        ]


class PhraseCategory(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=120, unique=True, blank=True)
    description = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "phrase categories"
        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                name="core_phrasecategory_name_ci_unique",
            ),
        ]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = _unique_slug(PhraseCategory, self.name, self.pk, "category")
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Phrase(models.Model):
    category = models.ForeignKey(
        PhraseCategory, on_delete=models.PROTECT, related_name="phrases"
    )
    cebuano_text = models.CharField(max_length=240)
    english_translation = models.CharField(max_length=240)
    situation = models.CharField(max_length=160)
    pronunciation_note = models.CharField(max_length=300, blank=True)
    audio = models.FileField(
        storage=audio_storage,
        upload_to="phrasebook-audio/",
        blank=True,
        validators=[FileExtensionValidator(["mp3", "wav", "ogg", "m4a"])],
    )
    is_published = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_phrases",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["category__name", "cebuano_text"]
        constraints = [
            models.UniqueConstraint(
                F("category"),
                Lower("cebuano_text"),
                name="core_phrase_unique_per_category",
            ),
        ]
        indexes = [
            models.Index(
                fields=["is_published", "category"],
                name="core_phrase_pub_cat_idx",
            ),
        ]

    def __str__(self):
        return f"{self.cebuano_text} — {self.english_translation}"


class PhraseRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending review"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Declined"

    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="phrase_requests",
    )
    requested_phrase = models.CharField(max_length=240)
    english_translation = models.CharField(max_length=240, blank=True)
    situation = models.CharField(max_length=160)
    requested_category = models.ForeignKey(
        PhraseCategory,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="requests",
    )
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.PENDING
    )
    admin_note = models.CharField(max_length=300, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_phrase_requests",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_phrase = models.OneToOneField(
        Phrase,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="source_request",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["status", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                F("submitted_by"),
                Lower("requested_phrase"),
                condition=Q(status="PENDING"),
                name="core_unique_pending_phrase_request",
            ),
        ]
        indexes = [
            models.Index(
                fields=["status", "-created_at"],
                name="core_phrasereq_stat_cat_idx",
            ),
            models.Index(
                fields=["submitted_by", "status"],
                name="core_phrasereq_user_stat_idx",
            ),
        ]

    def __str__(self):
        return f"{self.requested_phrase} — {self.get_status_display()}"


class Quiz(models.Model):
    lesson = models.ForeignKey(Lesson, on_delete=models.CASCADE, related_name="quizzes")
    title = models.CharField(max_length=160)
    slug = models.SlugField(max_length=180, unique=True, blank=True)
    description = models.CharField(max_length=300, blank=True)
    pass_score = models.PositiveSmallIntegerField(
        default=70, validators=[MinValueValidator(1), MaxValueValidator(100)]
    )
    xp_reward = models.PositiveSmallIntegerField(
        default=25, validators=[MinValueValidator(1), MaxValueValidator(500)]
    )
    is_published = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_quizzes",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["lesson__position", "title"]
        verbose_name_plural = "quizzes"
        constraints = [
            models.CheckConstraint(
                condition=Q(pass_score__gte=1, pass_score__lte=100),
                name="core_quiz_pass_score_range",
            ),
            models.CheckConstraint(
                condition=Q(xp_reward__gte=1, xp_reward__lte=500),
                name="core_quiz_xp_reward_range",
            ),
        ]
        indexes = [
            models.Index(
                fields=["is_published", "lesson"],
                name="core_quiz_pub_lesson_idx",
            ),
        ]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = _unique_slug(Quiz, self.title, self.pk, "quiz")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.title} ({self.lesson.title})"


class QuizQuestion(models.Model):
    class Choice(models.TextChoices):
        A = "A", "Option A"
        B = "B", "Option B"
        C = "C", "Option C"
        D = "D", "Option D"

    quiz = models.ForeignKey(Quiz, on_delete=models.CASCADE, related_name="questions")
    prompt = models.CharField(max_length=300)
    option_a = models.CharField(max_length=200)
    option_b = models.CharField(max_length=200)
    option_c = models.CharField(max_length=200)
    option_d = models.CharField(max_length=200)
    correct_answer = models.CharField(max_length=1, choices=Choice.choices)
    explanation = models.CharField(max_length=400, blank=True)
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position", "id"]
        indexes = [
            models.Index(
                fields=["quiz", "position", "id"],
                name="core_quizq_quiz_pos_idx",
            ),
        ]

    def get_option_text(self, choice):
        return {
            self.Choice.A: self.option_a,
            self.Choice.B: self.option_b,
            self.Choice.C: self.option_c,
            self.Choice.D: self.option_d,
        }.get(choice, "")

    def clean(self):
        super().clean()
        options = [
            ("option_a", (self.option_a or "").strip()),
            ("option_b", (self.option_b or "").strip()),
            ("option_c", (self.option_c or "").strip()),
            ("option_d", (self.option_d or "").strip()),
        ]
        seen = {}
        errors = {}
        for field_name, val in options:
            setattr(self, field_name, val)
            if val:
                key = val.casefold()
                if key in seen:
                    errors[field_name] = "Each answer option must be unique."
                else:
                    seen[key] = field_name
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.prompt} ({self.quiz.title})"


class QuizAttempt(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="quiz_attempts",
    )
    quiz = models.ForeignKey(Quiz, on_delete=models.CASCADE, related_name="attempts")
    score = models.PositiveSmallIntegerField(
        default=0, validators=[MaxValueValidator(100)]
    )
    correct_count = models.PositiveSmallIntegerField(default=0)
    total_questions = models.PositiveSmallIntegerField(default=0)
    passed = models.BooleanField(default=False)
    xp_awarded = models.PositiveSmallIntegerField(default=0)
    completed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-completed_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(score__lte=100),
                name="core_quizattempt_score_lte_100",
            ),
            models.CheckConstraint(
                condition=Q(correct_count__lte=F("total_questions")),
                name="core_quizattempt_correct_lte_total",
            ),
        ]
        indexes = [
            models.Index(fields=["user", "-completed_at"], name="core_quiza_user_at_idx"),
            models.Index(fields=["quiz", "-completed_at"], name="core_quiza_quiz_at_idx"),
        ]

    def __str__(self):
        return f"{self.user.username} — {self.quiz.title} ({self.score}%)"


class QuizAnswer(models.Model):
    attempt = models.ForeignKey(
        QuizAttempt, on_delete=models.CASCADE, related_name="answers"
    )
    question = models.ForeignKey(
        QuizQuestion, on_delete=models.CASCADE, related_name="attempt_answers"
    )
    selected_answer = models.CharField(
        max_length=1, choices=QuizQuestion.Choice.choices
    )
    is_correct = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("attempt", "question"),
                name="core_unique_quiz_answer",
            ),
        ]


class GrammarExercise(models.Model):
    class ExerciseType(models.TextChoices):
        COMPLETE_PHRASE = "COMPLETE_PHRASE", "Complete the phrase"
        TRANSLATE = "TRANSLATE", "Translate to Cebuano"
        WORD_ORDER = "WORD_ORDER", "Word order"
        PARTICLE = "PARTICLE", "Choose the particle"

    title = models.CharField(max_length=160)
    slug = models.SlugField(max_length=180, unique=True, blank=True)
    category = models.ForeignKey(
        LessonCategory, on_delete=models.PROTECT, related_name="grammar_exercises"
    )
    lesson = models.ForeignKey(
        Lesson,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="grammar_exercises",
    )
    exercise_type = models.CharField(
        max_length=24,
        choices=ExerciseType.choices,
        default=ExerciseType.COMPLETE_PHRASE,
    )
    difficulty = models.CharField(
        max_length=12,
        choices=Lesson.Difficulty.choices,
        default=Lesson.Difficulty.BEGINNER,
    )
    prompt = models.TextField()
    correct_answer = models.CharField(max_length=240)
    explanation = models.TextField()
    position = models.PositiveIntegerField(default=0)
    is_published = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_grammar_exercises",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["position", "title"]
        indexes = [
            models.Index(
                fields=["is_published", "category", "position"],
                name="core_grammar_pub_cat_pos_idx",
            ),
        ]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = _unique_slug(GrammarExercise, self.title, self.pk, "exercise")
        super().save(*args, **kwargs)

    def __str__(self):
        return self.title


class GrammarExerciseAttempt(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="grammar_attempts",
    )
    exercise = models.ForeignKey(
        GrammarExercise, on_delete=models.CASCADE, related_name="attempts"
    )
    submitted_answer = models.CharField(max_length=240)
    is_correct = models.BooleanField(default=False)
    attempted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-attempted_at"]
        indexes = [
            models.Index(
                fields=["user", "-attempted_at"],
                name="core_gramatt_user_at_idx",
            ),
        ]


class LearnerFeedback(models.Model):
    class Topic(models.TextChoices):
        LISTENING = "LISTENING", "Listening experience"
        LESSONS = "LESSONS", "Lessons & content"
        PHRASEBOOK = "PHRASEBOOK", "Phrasebook"
        QUIZZES = "QUIZZES", "Quizzes & grammar"
        GENERAL = "GENERAL", "General suggestion"

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        IN_REVIEW = "IN_REVIEW", "In review"
        RESOLVED = "RESOLVED", "Resolved"

    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="feedback_messages",
    )
    subject = models.CharField(max_length=160)
    topic = models.CharField(
        max_length=20, choices=Topic.choices, default=Topic.GENERAL
    )
    message = models.TextField(max_length=2000)
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.OPEN
    )
    internal_note = models.TextField(max_length=1000, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_feedback",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["status", "-created_at"]
        indexes = [
            models.Index(
                fields=["status", "-created_at"],
                name="core_feedback_stat_at_idx",
            ),
            models.Index(
                fields=["submitted_by", "-created_at"],
                name="core_feedback_user_at_idx",
            ),
        ]

    def __str__(self):
        return f"{self.subject} ({self.get_status_display()})"
