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
