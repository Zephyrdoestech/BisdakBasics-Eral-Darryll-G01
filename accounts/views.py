from django.contrib import messages
from django.conf import settings
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST, require_http_methods

from core.models import (
    GrammarExerciseAttempt,
    LessonAttempt,
    LessonProgress,
    PhrasePractice,
    QuizAttempt,
)
from .forms import (
    AdministratorAuthenticationForm,
    ProfileForm,
    RegistrationForm,
    UsernameOrEmailAuthenticationForm,
)
from .models import Profile


@require_http_methods(["GET", "POST"])
def register(request):
    if request.user.is_authenticated:
        return redirect("core:dashboard_redirect")

    form = RegistrationForm(request.POST or None)
    if request.method == "POST":
        if form.is_valid():
            try:
                with transaction.atomic():
                    form.save()
            except IntegrityError:
                form.add_error(None, "That username or email is already registered. Please try another.")
                messages.error(request, "Please fix the highlighted errors below.")
                return render(request, "accounts/register.html", {"form": form})
            messages.success(request, "Your account was created. Please log in to continue.")
            return redirect("accounts:login")
        messages.error(request, "Please fix the highlighted errors below.")

    return render(request, "accounts/register.html", {"form": form})


class RememberMeLoginMixin:
    def form_valid(self, form):
        response = super().form_valid(form)
        if form.cleaned_data.get("remember_me"):
            self.request.session.set_expiry(settings.SESSION_COOKIE_AGE)
        else:
            self.request.session.set_expiry(0)
        messages.success(
            self.request,
            f"Welcome back, {self.request.user.first_name or self.request.user.username}!",
        )
        return response


class AccountLoginView(RememberMeLoginMixin, LoginView):
    template_name = "accounts/login.html"
    authentication_form = UsernameOrEmailAuthenticationForm
    redirect_authenticated_user = True


class AdministratorLoginView(RememberMeLoginMixin, LoginView):
    template_name = "accounts/login.html"
    authentication_form = AdministratorAuthenticationForm
    redirect_authenticated_user = True
    extra_context = {"is_admin_login": True}


@require_POST
def account_logout(request):
    logout(request)
    messages.success(request, "You have been logged out.")
    return redirect("core:home")


@login_required
@require_http_methods(["GET", "POST"])
def profile(request):
    profile_record, _ = Profile.objects.get_or_create(user=request.user)
    form = ProfileForm(request.POST or None, user=request.user, profile=profile_record)

    if request.method == "POST":
        if form.is_valid():
            try:
                with transaction.atomic():
                    form.save()
            except IntegrityError:
                form.add_error("email", "This email address is already in use.")
                messages.error(request, "Please fix the highlighted errors before saving your profile.")
            else:
                messages.success(request, "Your profile was saved successfully.")
                return redirect("accounts:profile")
        else:
            messages.error(request, "Please fix the highlighted errors before saving your profile.")

    completed_lessons_qs = LessonProgress.objects.filter(
        user=request.user,
        lesson__is_published=True,
        completed_at__isnull=False,
    )
    completed_lessons_page = list(
        completed_lessons_qs.select_related("lesson")
        .only("completed_at", "lesson__slug", "lesson__title")
        .order_by("-completed_at")[:6]
    )
    if len(completed_lessons_page) > 5:
        completed_lessons = completed_lessons_page[:5]
        completed_lesson_count = completed_lessons_qs.count()
    else:
        completed_lessons = completed_lessons_page
        completed_lesson_count = len(completed_lessons)
    practiced_phrase_count = PhrasePractice.objects.filter(user=request.user).count()
    quiz_rows = list(
        QuizAttempt.objects.filter(user=request.user)
        .select_related("quiz")
        .order_by("-completed_at")
        .values_list("score", "passed", "xp_awarded", "completed_at", "quiz__title")
    )
    latest_quiz_row = quiz_rows[0] if quiz_rows else None
    latest_quiz_attempt = (
        {
            "score": latest_quiz_row[0],
            "passed": latest_quiz_row[1],
            "completed_at": latest_quiz_row[3],
            "quiz": {"title": latest_quiz_row[4]},
        }
        if latest_quiz_row
        else None
    )
    latest_attempt = (
        LessonAttempt.objects.filter(user=request.user)
        .select_related("lesson")
        .only("score", "is_correct", "attempted_at", "lesson__title")
        .order_by("-attempted_at")
        .first()
    )
    quiz_xp = sum(row[2] for row in quiz_rows)
    has_passed_quiz = any(row[1] for row in quiz_rows)
    solved_grammar_count = (
        GrammarExerciseAttempt.objects.filter(user=request.user, is_correct=True)
        .values("exercise_id")
        .distinct()
        .count()
    )
    xp_points = (
        (completed_lesson_count * 20)
        + (practiced_phrase_count * 5)
        + quiz_xp
        + (solved_grammar_count * 10)
    )

    activity_dates = set()
    for completed_at in LessonProgress.objects.filter(
        user=request.user, completed_at__isnull=False
    ).values_list("completed_at", flat=True):
        activity_dates.add(timezone.localtime(completed_at).date())
    for practiced_at in PhrasePractice.objects.filter(user=request.user).values_list(
        "last_practiced_at", flat=True
    ):
        activity_dates.add(timezone.localtime(practiced_at).date())
    for _, _, _, completed_at, _ in quiz_rows:
        if completed_at:
            activity_dates.add(timezone.localtime(completed_at).date())
    for attempted_at in LessonAttempt.objects.filter(user=request.user).values_list(
        "attempted_at", flat=True
    ):
        if attempted_at:
            activity_dates.add(timezone.localtime(attempted_at).date())
    for attempted_at in GrammarExerciseAttempt.objects.filter(
        user=request.user
    ).values_list("attempted_at", flat=True):
        if attempted_at:
            activity_dates.add(timezone.localtime(attempted_at).date())

    today = timezone.localdate()
    streak_days = 0
    cursor = (
        today
        if today in activity_dates
        else (today - timezone.timedelta(days=1))
        if (today - timezone.timedelta(days=1)) in activity_dates
        else None
    )
    while cursor and cursor in activity_dates:
        streak_days += 1
        cursor -= timezone.timedelta(days=1)

    milestones = []
    if practiced_phrase_count >= 1:
        milestones.append("First conversation")
    if completed_lesson_count >= 1:
        milestones.append("First lesson complete")
    if has_passed_quiz:
        milestones.append("Quiz passed")
    if solved_grammar_count >= 1:
        milestones.append("Grammar builder")
    if streak_days >= 3:
        milestones.append("Three-day learner")

    if latest_quiz_row and latest_attempt:
        recent_quiz_score = (
            latest_quiz_row[0]
            if latest_quiz_row[3] >= latest_attempt.attempted_at
            else latest_attempt.score
        )
    elif latest_quiz_row:
        recent_quiz_score = latest_quiz_row[0]
    elif latest_attempt:
        recent_quiz_score = latest_attempt.score
    else:
        recent_quiz_score = None

    return render(
        request,
        "accounts/profile.html",
        {
            "form": form,
            "profile": profile_record,
            "completed_lessons": completed_lessons,
            "completed_lesson_count": completed_lesson_count,
            "practiced_phrase_count": practiced_phrase_count,
            "latest_attempt": latest_attempt,
            "latest_quiz_attempt": latest_quiz_attempt,
            "recent_quiz_score": recent_quiz_score,
            "streak_days": streak_days,
            "milestones": milestones,
            "xp_points": xp_points,
        },
    )
