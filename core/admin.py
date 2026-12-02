from django.contrib import admin

from .models import (
    GrammarExercise,
    LearnerFeedback,
    Lesson,
    LessonCategory,
    LessonPhrase,
    Phrase,
    PhraseCategory,
    PhraseRequest,
    Quiz,
    QuizAttempt,
    QuizQuestion,
)


class LessonPhraseInline(admin.TabularInline):
    model = LessonPhrase
    extra = 1


@admin.register(LessonCategory)
class LessonCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "slug")
    search_fields = ("name",)
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Lesson)
class LessonAdmin(admin.ModelAdmin):
    inlines = [LessonPhraseInline]
    list_display = ("title", "category", "is_published", "created_by", "updated_at")
    list_filter = ("category", "is_published")
    list_select_related = ("category", "created_by")
    search_fields = ("title", "situation", "summary")


@admin.register(PhraseCategory)
class PhraseCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "slug")
    search_fields = ("name",)
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Phrase)
class PhraseAdmin(admin.ModelAdmin):
    list_display = ("cebuano_text", "english_translation", "category", "is_published")
    list_filter = ("category", "is_published")
    list_select_related = ("category",)
    search_fields = ("cebuano_text", "english_translation", "situation")


@admin.register(PhraseRequest)
class PhraseRequestAdmin(admin.ModelAdmin):
    list_display = ("requested_phrase", "submitted_by", "status", "created_at")
    list_filter = ("status", "requested_category")
    list_select_related = ("submitted_by", "requested_category")
    search_fields = ("requested_phrase", "english_translation", "submitted_by__username")
    readonly_fields = ("created_at", "reviewed_at")


class QuizQuestionInline(admin.TabularInline):
    model = QuizQuestion
    extra = 1


@admin.register(Quiz)
class QuizAdmin(admin.ModelAdmin):
    inlines = [QuizQuestionInline]
    list_display = ("title", "lesson", "pass_score", "xp_reward", "is_published", "updated_at")
    list_filter = ("is_published", "lesson__category")
    list_select_related = ("lesson", "created_by")
    search_fields = ("title", "description", "lesson__title")


@admin.register(QuizAttempt)
class QuizAttemptAdmin(admin.ModelAdmin):
    list_display = ("user", "quiz", "score", "passed", "completed_at")
    list_filter = ("passed", "quiz")
    list_select_related = ("user", "quiz")
    search_fields = ("user__username", "quiz__title")
    readonly_fields = ("completed_at",)


@admin.register(GrammarExercise)
class GrammarExerciseAdmin(admin.ModelAdmin):
    list_display = ("title", "exercise_type", "category", "difficulty", "is_published")
    list_filter = ("exercise_type", "difficulty", "is_published", "category")
    list_select_related = ("category", "lesson")
    search_fields = ("title", "prompt", "correct_answer")


@admin.register(LearnerFeedback)
class LearnerFeedbackAdmin(admin.ModelAdmin):
    list_display = ("subject", "topic", "submitted_by", "status", "created_at")
    list_filter = ("status", "topic")
    list_select_related = ("submitted_by", "reviewed_by")
    search_fields = ("subject", "message", "submitted_by__username")
    readonly_fields = ("created_at", "updated_at", "reviewed_at")
