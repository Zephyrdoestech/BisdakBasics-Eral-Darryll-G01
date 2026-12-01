from django.contrib import messages
from django.conf import settings
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST, require_http_methods

from core.models import LessonAttempt, LessonProgress, PhrasePractice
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
    latest_attempt = (
        LessonAttempt.objects.filter(user=request.user)
        .select_related("lesson")
        .only("score", "is_correct", "lesson__title")
        .order_by("-attempted_at")
        .first()
    )
    xp_points = (completed_lesson_count * 20) + (practiced_phrase_count * 5)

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
            "xp_points": xp_points,
        },
    )
