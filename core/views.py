import csv
import re

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Avg, Case, Count, Exists, F, OuterRef, Q, Subquery, Sum, When
from django.db.models.deletion import ProtectedError
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST, require_http_methods, require_safe

from accounts.forms import AdminLearnerCreateForm, AdminLearnerUpdateForm
from accounts.models import Profile, User
from .forms import (
    FeedbackReviewForm,
    GrammarExerciseForm,
    LearnerFeedbackForm,
    LessonForm,
    LessonPhraseFormSet,
    PhraseCategoryForm,
    PhraseForm,
    PhraseRequestForm,
    PhraseRequestReviewForm,
    PhraseSearchForm,
    QuizForm,
    QuizQuestionFormSet,
)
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


@require_safe
def home(request):
    return render(request, "core/home.html")


@login_required
@require_safe
def dashboard_redirect(request):
    if request.user.role == User.Role.ADMIN:
        return redirect("core:admin_dashboard")
    return redirect("core:learner_dashboard")


def _calculate_streak_days(activity_dates, today):
    if not activity_dates:
        return 0
    if today in activity_dates:
        cursor = today
    elif (today - timezone.timedelta(days=1)) in activity_dates:
        cursor = today - timezone.timedelta(days=1)
    else:
        return 0
    streak = 0
    while cursor in activity_dates:
        streak += 1
        cursor -= timezone.timedelta(days=1)
    return streak


_DAILY_GOAL_RE = re.compile(r"(\d+)\s*(?:min|minute)", re.IGNORECASE)


def _extract_daily_goal_minutes(user):
    if hasattr(user, "_state"):
        cached_profile = user._state.fields_cache.get("profile")
        if cached_profile is not None:
            learning_goal = cached_profile.learning_goal
        elif user.pk is not None:
            learning_goal = (
                Profile.objects.filter(user_id=user.pk)
                .values_list("learning_goal", flat=True)
                .first()
            )
        else:
            learning_goal = ""
    else:
        profile = getattr(user, "profile", None)
        learning_goal = profile.learning_goal if profile else ""

    if learning_goal:
        match = _DAILY_GOAL_RE.search(learning_goal)
        if match:
            minutes = int(match.group(1))
            if 1 <= minutes <= 180:
                return minutes
    return 10


def _delete_audio_files(storage, names):
    valid_names = [name for name in names if name]
    if not valid_names:
        return
    if hasattr(storage, "delete_many"):
        storage.delete_many(valid_names)
    else:
        for audio_name in valid_names:
            storage.delete(audio_name)


_CURVE_OFFSETS = (0, -54, -76, -34, 42, 74, 38, 0)
_RING_CIRCUMFERENCE = 251.33


def _build_learning_path(user, practice_records=None):
    published_lessons = list(
        Lesson.objects.filter(is_published=True)
        .select_related("category")
        .annotate(phrase_count=Count("phrases"))
        .only(
            "id",
            "title",
            "slug",
            "situation",
            "summary",
            "estimated_minutes",
            "position",
            "category__name",
            "category__slug",
        )
        .order_by("position", "id")
    )
    published_lesson_ids = [lesson.id for lesson in published_lessons]
    progress_records = (
        list(
            LessonProgress.objects.filter(
                user=user,
                lesson_id__in=published_lesson_ids,
                completed_at__isnull=False,
            ).values_list("lesson_id", "completed_at")
        )
        if published_lesson_ids
        else []
    )
    completed_lesson_ids = {lesson_id for lesson_id, _ in progress_records}

    if practice_records is None:
        practice_records = list(
            PhrasePractice.objects.filter(user=user).values_list(
                "phrase__lesson_id", "last_practiced_at"
            )
        )
    practiced_count_by_lesson = {}
    for lesson_id, _ in practice_records:
        practiced_count_by_lesson[lesson_id] = (
            practiced_count_by_lesson.get(lesson_id, 0) + 1
        )

    unlocked_lesson_ids = set(completed_lesson_ids)
    current_lesson = next(
        (lesson for lesson in published_lessons if lesson.id not in completed_lesson_ids),
        None,
    )
    if current_lesson is not None:
        unlocked_lesson_ids.add(current_lesson.id)
    elif published_lessons:
        current_lesson = published_lessons[0]

    required_lesson_by_id = {}
    lesson_nodes_by_id = {}
    path_items = []
    current_found = False
    previous_title = ""
    visual_row = 0

    for index, lesson in enumerate(published_lessons, start=1):
        is_completed = lesson.id in completed_lesson_ids
        phrase_total = lesson.phrase_count or 0
        practiced_in_lesson = min(
            practiced_count_by_lesson.get(lesson.id, 0),
            phrase_total,
        ) if phrase_total else 0

        if is_completed:
            state = "completed"
            is_current = False
            is_unlocked = True
            progress_percent = 100
            cta_label = "PRACTICE AGAIN"
            badge_text = "DONE"
            detail = (
                f"Completed · {phrase_total} phrases · +20 XP"
                if phrase_total
                else "Completed · +20 XP"
            )
        elif not current_found:
            current_found = True
            state = "current"
            is_current = True
            is_unlocked = True
            progress_percent = (
                round(practiced_in_lesson / phrase_total * 100) if phrase_total else 0
            )
            cta_label = "CONTINUE +20 XP" if practiced_in_lesson else "START +20 XP"
            badge_text = "CONTINUE" if practiced_in_lesson else "START"
            if practiced_in_lesson and phrase_total:
                detail = f"In progress · {practiced_in_lesson}/{phrase_total} phrases"
            elif phrase_total:
                prefix = "Next up" if completed_lesson_ids else "Start here"
                detail = f"{prefix} · {phrase_total} phrases · +20 XP"
            else:
                detail = "Start here · +20 XP"
        else:
            state = "locked"
            is_current = False
            is_unlocked = False
            progress_percent = 0
            cta_label = "LOCKED"
            badge_text = "LOCKED"
            detail = (
                f"Complete {previous_title} to unlock"
                if previous_title
                else lesson.summary
            )
            required_lesson_by_id[lesson.id] = current_lesson

        unlock_message = (
            f'Complete "{current_lesson.title}" first to unlock "{lesson.title}".'
            if not is_unlocked and current_lesson
            else (
                f'Complete "{previous_title}" first to unlock this lesson.'
                if previous_title
                else ""
            )
        )
        ring_dashoffset = round(
            _RING_CIRCUMFERENCE * (1 - progress_percent / 100), 2
        )
        node = {
            "kind": "lesson",
            "index": index,
            "number": f"{index:02d}",
            "id": lesson.id,
            "title": lesson.title,
            "slug": lesson.slug,
            "category_name": lesson.category.name,
            "situation": lesson.situation,
            "summary": lesson.summary,
            "estimated_minutes": lesson.estimated_minutes,
            "state": state,
            "is_completed": is_completed,
            "is_current": is_current,
            "is_unlocked": is_unlocked,
            "phrase_total": phrase_total,
            "practiced_count": practiced_in_lesson,
            "progress_percent": progress_percent,
            "ring_dasharray": _RING_CIRCUMFERENCE,
            "ring_dashoffset": ring_dashoffset,
            "offset_px": _CURVE_OFFSETS[visual_row % len(_CURVE_OFFSETS)],
            "cta_label": cta_label,
            "badge_text": badge_text,
            "detail": detail,
            "unlock_message": unlock_message,
            "url": reverse("core:lesson_detail", kwargs={"slug": lesson.slug}),
        }
        path_items.append(node)
        lesson_nodes_by_id[lesson.id] = node
        previous_title = lesson.title
        visual_row += 1

        if index == 2 and len(published_lessons) >= 4:
            first_two_done = (
                published_lessons[0].id in completed_lesson_ids
                and published_lessons[1].id in completed_lesson_ids
            )
            path_items.append(
                {
                    "kind": "chest",
                    "title": "Milestone Chest",
                    "state": "unlocked" if first_two_done else "locked",
                    "is_unlocked": first_two_done,
                    "offset_px": _CURVE_OFFSETS[visual_row % len(_CURVE_OFFSETS)],
                    "description": (
                        "Great momentum! You completed your first 2 everyday Cebuano conversations."
                        if first_two_done
                        else "Complete the first 2 lessons in order to open this milestone chest."
                    ),
                }
            )
            visual_row += 1

    if published_lessons:
        all_done = len(completed_lesson_ids) >= len(published_lessons)
        path_items.append(
            {
                "kind": "trophy",
                "title": "Cebuano Trail Trophy",
                "state": "unlocked" if all_done else "locked",
                "is_unlocked": all_done,
                "offset_px": 0,
                "description": (
                    "Maayo kaayo! You completed every lesson in the trail from start to finish."
                    if all_done
                    else "Complete every lesson tile in order to claim your trail trophy."
                ),
            }
        )

    return {
        "published_lessons": published_lessons,
        "progress_records": progress_records,
        "completed_lesson_ids": completed_lesson_ids,
        "completed_lesson_count": len(completed_lesson_ids),
        "unlocked_lesson_ids": unlocked_lesson_ids,
        "current_lesson": current_lesson,
        "required_lesson_by_id": required_lesson_by_id,
        "lesson_nodes_by_id": lesson_nodes_by_id,
        "practiced_count_by_lesson": practiced_count_by_lesson,
        "path_items": path_items,
        "all_lessons_completed": bool(
            published_lessons and len(completed_lesson_ids) >= len(published_lessons)
        ),
    }


def _get_locked_lesson_redirect(user, lesson_id):
    ordered_lessons = list(
        Lesson.objects.filter(is_published=True)
        .order_by("position", "id")
        .values_list("id", "title", "slug")
    )
    completed_ids = set(
        LessonProgress.objects.filter(
            user=user,
            lesson__is_published=True,
            completed_at__isnull=False,
        ).values_list("lesson_id", flat=True)
    )
    if lesson_id in completed_ids:
        return None
    for lid, title, slug in ordered_lessons:
        if lid in completed_ids:
            continue
        if lid == lesson_id:
            return None
        return (lid, title, slug)
    return None


@login_required
@require_safe
def learner_dashboard(request):
    _require_role(request, User.Role.LEARNER)

    today = timezone.localdate()
    practice_records = list(
        PhrasePractice.objects.filter(user=request.user).values_list(
            "phrase__lesson_id", "last_practiced_at"
        )
    )
    path_data = _build_learning_path(request.user, practice_records=practice_records)
    published_lessons = path_data["published_lessons"]
    progress_records = path_data["progress_records"]
    completed_lesson_ids = path_data["completed_lesson_ids"]
    completed_lesson_count = path_data["completed_lesson_count"]
    current_lesson = path_data["current_lesson"]

    attempts = list(
        LessonAttempt.objects.filter(user=request.user)
        .order_by("-attempted_at")
        .values_list("score", "is_correct", "attempted_at", "lesson__title")[:20]
    )
    quiz_attempts = list(
        QuizAttempt.objects.filter(user=request.user)
        .order_by("-completed_at")
        .values_list("score", "passed", "xp_awarded", "completed_at", "quiz__title", "correct_count", "total_questions")[:20]
    )
    grammar_attempts = list(
        GrammarExerciseAttempt.objects.filter(user=request.user)
        .order_by("-attempted_at")
        .values_list("exercise_id", "is_correct", "attempted_at", "exercise__title")[:20]
    )
    latest_quiz = quiz_attempts[0] if quiz_attempts else None
    latest_attempt = attempts[0] if attempts else None

    activity_dates = set()
    minutes_practiced_today = 0
    lesson_minutes_by_id = {
        lesson.id: lesson.estimated_minutes for lesson in published_lessons
    }
    completed_today_ids = set()
    for lesson_id, completed_at in progress_records:
        if completed_at:
            completed_date = timezone.localtime(completed_at).date()
            activity_dates.add(completed_date)
            if completed_date == today:
                completed_today_ids.add(lesson_id)
                minutes_practiced_today += lesson_minutes_by_id.get(lesson_id, 5)

    for lesson_id, practiced_at in practice_records:
        if practiced_at:
            practiced_date = timezone.localtime(practiced_at).date()
            activity_dates.add(practiced_date)
            if practiced_date == today and lesson_id not in completed_today_ids:
                minutes_practiced_today += 2

    for _, _, attempted_at, _ in attempts:
        if attempted_at:
            activity_dates.add(timezone.localtime(attempted_at).date())

    for _, _, _, completed_at, _, _, _ in quiz_attempts:
        if completed_at:
            q_date = timezone.localtime(completed_at).date()
            activity_dates.add(q_date)
            if q_date == today:
                minutes_practiced_today += 5

    for _, _, attempted_at, _ in grammar_attempts:
        if attempted_at:
            g_date = timezone.localtime(attempted_at).date()
            activity_dates.add(g_date)
            if g_date == today:
                minutes_practiced_today += 2

    daily_goal_target = _extract_daily_goal_minutes(request.user)
    daily_goal_percent = min(
        100, round(minutes_practiced_today / daily_goal_target * 100)
    )
    streak_days = _calculate_streak_days(activity_dates, today)
    quiz_xp = (
        QuizAttempt.objects.filter(user=request.user).aggregate(total=Sum("xp_awarded"))[
            "total"
        ]
        or 0
    )
    solved_grammar_count = (
        GrammarExerciseAttempt.objects.filter(user=request.user, is_correct=True)
        .values("exercise_id")
        .distinct()
        .count()
    )
    xp_points = (
        (completed_lesson_count * 20)
        + (len(practice_records) * 5)
        + quiz_xp
        + (solved_grammar_count * 10)
    )

    milestones = []
    if practice_records:
        milestones.append("First conversation")
    if completed_lesson_count >= 1:
        milestones.append("First lesson complete")
    if any(is_correct for _, is_correct, _, _ in attempts) or any(
        passed for _, passed, _, _, _, _, _ in quiz_attempts
    ):
        milestones.append("Checkpoint passed")
    if solved_grammar_count >= 1:
        milestones.append("Grammar builder")
    if minutes_practiced_today >= daily_goal_target:
        milestones.append("Daily goal reached")
    if path_data["all_lessons_completed"]:
        milestones.append("Trail finisher")
    achievements_count = len(milestones)
    latest_achievement = milestones[-1] if milestones else ""
    next_milestone = (
        "Complete all beginner lessons to unlock Trail finisher."
        if not path_data["all_lessons_completed"]
        else "All beginner milestones unlocked!"
    )

    recent_events = []
    lesson_title_by_id = {l.id: l.title for l in published_lessons}
    for lesson_id, completed_at in progress_records:
        if completed_at:
            recent_events.append(
                (
                    completed_at,
                    f"Completed {lesson_title_by_id.get(lesson_id, 'lesson')}",
                    "Lesson completed · +20 XP",
                )
            )
    for score, passed, xp_awarded, completed_at, quiz_title, c_cnt, t_cnt in quiz_attempts[:5]:
        if completed_at:
            recent_events.append(
                (
                    completed_at,
                    f"Scored {score}% on {quiz_title}",
                    f"{c_cnt} of {t_cnt} correct" + (f" · +{xp_awarded} XP" if xp_awarded else ""),
                )
            )
    for _, is_correct, attempted_at, ex_title in grammar_attempts[:5]:
        if attempted_at:
            recent_events.append(
                (
                    attempted_at,
                    f"Practiced grammar: {ex_title}",
                    "Correct answer" if is_correct else "Needs another try",
                )
            )
    recent_events.sort(key=lambda item: item[0], reverse=True)
    recent_activities = []
    for dt, title, detail in recent_events[:4]:
        ev_date = timezone.localtime(dt).date()
        if ev_date == today:
            when = "Today"
        elif ev_date == today - timezone.timedelta(days=1):
            when = "Yesterday"
        else:
            when = ev_date.strftime("%d %b")
        recent_activities.append({"when": when, "title": title, "detail": detail})

    up_next_lesson = next(
        (
            lesson
            for lesson in published_lessons
            if lesson.id not in completed_lesson_ids
            and (not current_lesson or lesson.id != current_lesson.id)
        ),
        None,
    )
    if up_next_lesson and current_lesson:
        up_next_title = up_next_lesson.title
        up_next_description = (
            f"{up_next_lesson.summary} Unlock it after {current_lesson.title}."
        )
        up_next_url = reverse("core:lesson_detail", kwargs={"slug": current_lesson.slug})
        up_next_is_locked = True
    elif current_lesson and current_lesson.id not in completed_lesson_ids:
        up_next_title = current_lesson.title
        up_next_description = current_lesson.summary
        up_next_url = reverse("core:lesson_detail", kwargs={"slug": current_lesson.slug})
        up_next_is_locked = False
    else:
        up_next_title = "Explore the Phrasebook"
        up_next_description = "You completed every lesson in the trail! Review phrases or request a new one."
        up_next_url = reverse("core:phrasebook")
        up_next_is_locked = False

    if minutes_practiced_today >= daily_goal_target:
        bito_heading = "You hit today’s goal!"
        bito_copy = "Maayo kaayo! Keep practicing at your own pace or review your favorite phrases."
    elif completed_lesson_count > 0 or practice_records:
        bito_heading = "Small steps add up fast."
        bito_copy = "You’re building real Cebuano confidence. Pick up your next phrase whenever you’re ready."
    else:
        bito_heading = "Every expert starts with hello."
        bito_copy = "I’m Bito, your friendly guide. Listen first, try it aloud, and don’t worry about getting it perfect."

    total_lesson_target = len(published_lessons)

    if latest_quiz and latest_attempt:
        if latest_quiz[3] >= latest_attempt[2]:
            recent_quiz_score = latest_quiz[0]
            recent_quiz_lesson = latest_quiz[4]
        else:
            recent_quiz_score = latest_attempt[0]
            recent_quiz_lesson = latest_attempt[3]
    elif latest_quiz:
        recent_quiz_score = latest_quiz[0]
        recent_quiz_lesson = latest_quiz[4]
    elif latest_attempt:
        recent_quiz_score = latest_attempt[0]
        recent_quiz_lesson = latest_attempt[3]
    else:
        recent_quiz_score = None
        recent_quiz_lesson = ""

    return render(
        request,
        "core/learner_dashboard.html",
        {
            "completed_lesson_count": completed_lesson_count,
            "total_lesson_target": total_lesson_target,
            "all_lessons_completed": path_data["all_lessons_completed"],
            "streak_days": streak_days,
            "xp_points": xp_points,
            "minutes_practiced_today": minutes_practiced_today,
            "daily_goal_target": daily_goal_target,
            "daily_goal_percent": daily_goal_percent,
            "recent_quiz_score": recent_quiz_score,
            "recent_quiz_lesson": recent_quiz_lesson,
            "achievements_count": achievements_count,
            "latest_achievement": latest_achievement,
            "milestones": milestones,
            "next_milestone": next_milestone,
            "recent_activities": recent_activities,
            "path_items": path_data["path_items"],
            "current_lesson": current_lesson,
            "up_next_title": up_next_title,
            "up_next_description": up_next_description,
            "up_next_url": up_next_url,
            "up_next_is_locked": up_next_is_locked,
            "bito_heading": bito_heading,
            "bito_copy": bito_copy,
            "show_welcome_banner": completed_lesson_count == 0 and not practice_records,
        },
    )


@login_required
@require_safe
def admin_dashboard(request):
    _require_role(request, User.Role.ADMIN)
    learner_count = User.objects.filter(role=User.Role.LEARNER).count()
    lesson_completion_count = LessonProgress.objects.filter(
        completed_at__isnull=False
    ).count()
    quiz_avg = QuizAttempt.objects.aggregate(avg=Avg("score"))["avg"]
    if quiz_avg is None:
        quiz_avg = LessonAttempt.objects.aggregate(avg=Avg("score"))["avg"]
    pending_requests_count = PhraseRequest.objects.filter(
        status=PhraseRequest.Status.PENDING
    ).count()
    open_feedback_count = LearnerFeedback.objects.filter(
        status=LearnerFeedback.Status.OPEN
    ).count()
    draft_lesson_count = Lesson.objects.filter(is_published=False).count()
    draft_quiz_count = Quiz.objects.filter(is_published=False).count()

    top_lessons = list(
        Lesson.objects.filter(is_published=True)
        .select_related("category")
        .only("id", "title", "category__name")
        .order_by("position", "id")[:6]
    )
    lesson_ids = [lesson.id for lesson in top_lessons]
    completed_by_lesson = {}
    started_by_lesson = {lid: set() for lid in lesson_ids}
    if lesson_ids:
        for lid, uid, completed_at in LessonProgress.objects.filter(
            lesson_id__in=lesson_ids
        ).values_list("lesson_id", "user_id", "completed_at"):
            started_by_lesson[lid].add(uid)
            if completed_at is not None:
                completed_by_lesson[lid] = completed_by_lesson.get(lid, 0) + 1
        for lid, uid in PhrasePractice.objects.filter(
            phrase__lesson_id__in=lesson_ids
        ).values_list("phrase__lesson_id", "user_id"):
            started_by_lesson[lid].add(uid)
        for lid, uid in QuizAttempt.objects.filter(
            quiz__lesson_id__in=lesson_ids
        ).values_list("quiz__lesson_id", "user_id"):
            started_by_lesson[lid].add(uid)

    topic_completion = []
    for lesson in top_lessons:
        completed = completed_by_lesson.get(lesson.id, 0)
        started = max(len(started_by_lesson.get(lesson.id, ())), completed)
        rate = round(completed / started * 100) if started else 0
        topic_completion.append(
            {
                "title": lesson.title,
                "category": lesson.category.name,
                "completed": completed,
                "started": started,
                "rate": rate,
            }
        )

    workspace_events = []
    for l in Lesson.objects.order_by("-updated_at").only("title", "updated_at")[:3]:
        workspace_events.append((l.updated_at, f"Lesson updated: {l.title}"))
    for q in Quiz.objects.order_by("-updated_at").only("title", "updated_at")[:3]:
        workspace_events.append((q.updated_at, f"Quiz updated: {q.title}"))
    for req in PhraseRequest.objects.order_by("-created_at").only(
        "requested_phrase", "created_at"
    )[:3]:
        workspace_events.append(
            (req.created_at, f"Phrase request: {req.requested_phrase}")
        )
    for fb in LearnerFeedback.objects.order_by("-created_at").only("subject", "created_at")[:2]:
        workspace_events.append((fb.created_at, f"Learner feedback: {fb.subject}"))
    workspace_events.sort(key=lambda item: item[0], reverse=True)
    recent_workspace_activity = [
        {"when": timezone.localtime(dt).strftime("%d %b, %H:%M"), "label": label}
        for dt, label in workspace_events[:6]
    ]

    return render(
        request,
        "core/admin_dashboard.html",
        {
            "learner_count": learner_count,
            "lesson_completion_count": lesson_completion_count,
            "quiz_average_score": round(quiz_avg) if quiz_avg is not None else None,
            "pending_requests_count": pending_requests_count,
            "open_feedback_count": open_feedback_count,
            "draft_lesson_count": draft_lesson_count,
            "draft_quiz_count": draft_quiz_count,
            "topic_completion": topic_completion,
            "recent_workspace_activity": recent_workspace_activity,
        },
    )


def _require_role(request, role):
    if request.user.role != role:
        raise PermissionDenied


@login_required
@require_safe
def lesson_list(request):
    _require_role(request, User.Role.LEARNER)
    path_data = _build_learning_path(request.user)
    category = None
    lessons = []
    category_slug = request.GET.get("category", "")
    categories = list(
        LessonCategory.objects.annotate(
            published_count=Count("lessons", filter=Q(lessons__is_published=True)),
        )
        .filter(published_count__gt=0)
        .order_by("name")
    )
    if category_slug:
        category = next((c for c in categories if c.slug == category_slug), None)
        if category is None:
            raise Http404("No LessonCategory matches the given query.")
        nodes_by_id = path_data["lesson_nodes_by_id"]
        for lesson in path_data["published_lessons"]:
            if lesson.category.slug != category.slug:
                continue
            node = nodes_by_id.get(lesson.id, {})
            lesson.path_state = node.get("state", "locked")
            lesson.is_unlocked = node.get("is_unlocked", False)
            lesson.is_completed = node.get("is_completed", False)
            lesson.is_current = node.get("is_current", False)
            lesson.unlock_message = node.get("unlock_message", "")
            lessons.append(lesson)

    published_lesson_count = len(path_data["published_lessons"])
    completed_lesson_count = path_data["completed_lesson_count"]
    lesson_progress_percent = (
        round(completed_lesson_count / published_lesson_count * 100)
        if published_lesson_count
        else 0
    )
    return render(
        request,
        "core/lesson_list.html",
        {
            "categories": categories,
            "lessons": lessons,
            "category_filter": category,
            "path_items": path_data["path_items"],
            "current_lesson": path_data["current_lesson"],
            "all_lessons_completed": path_data["all_lessons_completed"],
            "completed_lesson_count": completed_lesson_count,
            "published_lesson_count": published_lesson_count,
            "lesson_progress_percent": lesson_progress_percent,
        },
    )


@login_required
@require_safe
def lesson_detail(request, slug):
    _require_role(request, User.Role.LEARNER)
    lesson = get_object_or_404(
        Lesson.objects.select_related("category"), slug=slug, is_published=True
    )
    locked_req = _get_locked_lesson_redirect(request.user, lesson.id)
    if locked_req is not None:
        _, req_title, _ = locked_req
        messages.info(
            request,
            f'Complete "{req_title}" first to unlock "{lesson.title}".',
        )
        return redirect("core:lesson_list")

    progress = (
        LessonProgress.objects.filter(user=request.user, lesson=lesson)
        .only("completed_at")
        .first()
    )
    lesson_completed = bool(progress and progress.completed_at)

    phrases = list(
        lesson.phrases.annotate(
            is_practiced=Exists(
                PhrasePractice.objects.filter(
                    user=request.user, phrase_id=OuterRef("pk")
                )
            )
        )
    )
    completed_count = 0
    first_unpracticed_found = False
    for display_position, phrase in enumerate(phrases, start=1):
        phrase.display_position = display_position
        if phrase.is_practiced:
            completed_count += 1
            phrase.state = "completed"
            phrase.is_unlocked = True
        elif not first_unpracticed_found:
            first_unpracticed_found = True
            phrase.state = "current"
            phrase.is_unlocked = True
        else:
            phrase.state = "locked" if not lesson_completed else "completed"
            phrase.is_unlocked = lesson_completed

    requested_phrase_id = request.GET.get("phrase")
    current_phrase = None
    if requested_phrase_id and requested_phrase_id.isdigit():
        target_id = int(requested_phrase_id)
        candidate = next((p for p in phrases if p.pk == target_id), None)
        if candidate is not None and candidate.is_unlocked:
            current_phrase = candidate
    if current_phrase is None:
        current_phrase = next(
            (phrase for phrase in phrases if not phrase.is_practiced),
            phrases[0] if phrases else None,
        )
    next_phrase = None
    if current_phrase and phrases:
        current_idx = next(
            (i for i, p in enumerate(phrases) if p.pk == current_phrase.pk), 0
        )
        if current_idx + 1 < len(phrases):
            next_phrase = phrases[current_idx + 1]
    next_lesson = (
        Lesson.objects.filter(is_published=True)
        .exclude(pk=lesson.pk)
        .filter(Q(position__gt=lesson.position) | Q(position=lesson.position, pk__gt=lesson.pk))
        .order_by("position", "pk")
        .only("title", "slug")
        .first()
        if lesson_completed
        else None
    )
    last_attempt = (
        LessonAttempt.objects.filter(user=request.user, lesson=lesson)
        .only("selected_answer", "score", "is_correct")
        .first()
        if lesson.checkpoint_question
        else None
    )
    phrase_count = len(phrases)
    practice_percent = round(completed_count / phrase_count * 100) if phrase_count else 0
    all_phrases_practiced = bool(phrase_count and completed_count >= phrase_count)
    lesson_quiz = (
        Quiz.objects.filter(lesson=lesson, is_published=True)
        .annotate(question_count=Count("questions"))
        .filter(question_count__gt=0)
        .only("id", "title", "slug")
        .first()
    )
    return render(
        request,
        "core/lesson_detail.html",
        {
            "lesson": lesson,
            "phrases": phrases,
            "current_phrase": current_phrase,
            "next_phrase": next_phrase,
            "next_lesson": next_lesson,
            "next_lesson_unlocked": bool(lesson_completed and next_lesson),
            "practiced_count": completed_count,
            "phrase_count": phrase_count,
            "practice_percent": practice_percent,
            "all_phrases_practiced": all_phrases_practiced,
            "progress": progress,
            "last_attempt": last_attempt,
            "lesson_quiz": lesson_quiz,
        },
    )


@login_required
@require_POST
def record_phrase_practice(request, slug, phrase_id):
    _require_role(request, User.Role.LEARNER)
    phrase = get_object_or_404(
        LessonPhrase.objects.only("id", "lesson_id", "position"),
        pk=phrase_id,
        lesson__slug=slug,
        lesson__is_published=True,
    )
    locked_req = _get_locked_lesson_redirect(request.user, phrase.lesson_id)
    if locked_req is not None:
        _, req_title, _ = locked_req
        return JsonResponse(
            {"error": f'Complete "{req_title}" first to unlock this lesson.'},
            status=403,
        )

    ordered_phrases = list(
        LessonPhrase.objects.filter(lesson_id=phrase.lesson_id)
        .order_by("position", "id")
        .values_list("id", flat=True)
    )
    practiced_ids = set(
        PhrasePractice.objects.filter(
            user=request.user, phrase_id__in=ordered_phrases
        ).values_list("phrase_id", flat=True)
    )
    lesson_completed = LessonProgress.objects.filter(
        user=request.user, lesson_id=phrase.lesson_id, completed_at__isnull=False
    ).exists()

    if not lesson_completed and phrase.pk not in practiced_ids:
        first_unpracticed_id = next(
            (pid for pid in ordered_phrases if pid not in practiced_ids), None
        )
        if first_unpracticed_id is not None and phrase.pk != first_unpracticed_id:
            return JsonResponse(
                {"error": "Practice the previous phrase first."},
                status=400,
            )

    now = timezone.now()
    updated = PhrasePractice.objects.filter(
        user=request.user, phrase=phrase
    ).update(
        practice_count=F("practice_count") + 1,
        last_practiced_at=now,
    )
    if not updated:
        try:
            with transaction.atomic():
                PhrasePractice.objects.create(
                    user=request.user, phrase=phrase, practice_count=1
                )
        except IntegrityError:
            PhrasePractice.objects.filter(
                user=request.user, phrase=phrase
            ).update(
                practice_count=F("practice_count") + 1,
                last_practiced_at=now,
            )
    practiced_ids.add(phrase.pk)
    phrase_count = len(ordered_phrases)
    practiced_count = len(practiced_ids)
    next_phrase_id = next(
        (pid for pid in ordered_phrases if pid not in practiced_ids), None
    )
    return JsonResponse(
        {
            "practiced_count": practiced_count,
            "phrase_count": phrase_count,
            "progress_percent": round(practiced_count / phrase_count * 100)
            if phrase_count
            else 0,
            "next_phrase_id": next_phrase_id,
            "all_phrases_practiced": bool(
                phrase_count and practiced_count >= phrase_count
            ),
            "practiced_phrase_ids": [pid for pid in ordered_phrases if pid in practiced_ids],
        }
    )


@login_required
@require_POST
def submit_lesson_checkpoint(request, slug):
    _require_role(request, User.Role.LEARNER)
    lesson = get_object_or_404(
        Lesson.objects.only("id", "title", "slug", "checkpoint_question", "checkpoint_correct_answer"),
        slug=slug,
        is_published=True,
    )
    locked_req = _get_locked_lesson_redirect(request.user, lesson.id)
    if locked_req is not None:
        _, req_title, _ = locked_req
        messages.error(
            request,
            f'Complete "{req_title}" first before taking this checkpoint.',
        )
        return redirect("core:lesson_list")

    selected_answer = request.POST.get("selected_answer", "")
    if selected_answer not in {"A", "B"} or not lesson.checkpoint_question:
        messages.error(request, "Choose an answer for this lesson checkpoint.")
        return redirect("core:lesson_detail", slug=lesson.slug)

    is_correct = selected_answer == lesson.checkpoint_correct_answer
    with transaction.atomic():
        LessonAttempt.objects.create(
            user=request.user,
            lesson=lesson,
            selected_answer=selected_answer,
            is_correct=is_correct,
            score=100 if is_correct else 0,
        )
        if is_correct:
            LessonProgress.objects.update_or_create(
                user=request.user,
                lesson=lesson,
                defaults={"completed_at": timezone.now()},
            )
    if is_correct:
        messages.success(request, "Correct! This lesson is now complete.")
    else:
        messages.error(request, "Not quite. Review the phrases and try again.")
    return redirect("core:lesson_detail", slug=lesson.slug)


@login_required
@require_POST
def complete_lesson(request, slug):
    _require_role(request, User.Role.LEARNER)
    lesson = get_object_or_404(
        Lesson.objects.only("id", "title", "slug", "checkpoint_question"),
        slug=slug,
        is_published=True,
    )
    locked_req = _get_locked_lesson_redirect(request.user, lesson.id)
    if locked_req is not None:
        _, req_title, _ = locked_req
        messages.error(
            request,
            f'Complete "{req_title}" first to unlock "{lesson.title}".',
        )
        return redirect("core:lesson_list")

    if lesson.checkpoint_question:
        messages.error(request, "Complete the lesson checkpoint to finish this lesson.")
    else:
        with transaction.atomic():
            LessonProgress.objects.update_or_create(
                user=request.user,
                lesson=lesson,
                defaults={"completed_at": timezone.now()},
            )
        messages.success(request, "Lesson completed. Nice work!")
    return redirect("core:lesson_detail", slug=lesson.slug)


@login_required
@require_safe
def phrasebook(request):
    _require_role(request, User.Role.LEARNER)
    search_form = PhraseSearchForm(request.GET or None)
    query = search_form.cleaned_data.get("q", "") if search_form.is_valid() else ""
    category_slug = request.GET.get("category", "")
    categories = list(
        PhraseCategory.objects.annotate(
            published_count=Count("phrases", filter=Q(phrases__is_published=True))
        )
        .filter(published_count__gt=0)
        .only("id", "name", "slug")
        .order_by("name")
    )
    phrases = (
        Phrase.objects.filter(is_published=True)
        .select_related("category")
        .only(
            "id",
            "cebuano_text",
            "english_translation",
            "situation",
            "pronunciation_note",
            "audio",
            "category__name",
        )
    )
    active_category = None
    if category_slug:
        active_category = next(
            (category for category in categories if category.slug == category_slug),
            None,
        )
        if active_category is None:
            raise Http404("No PhraseCategory matches the given query.")
        phrases = phrases.filter(category=active_category).order_by("cebuano_text")
    if query:
        phrases = phrases.filter(
            Q(cebuano_text__icontains=query)
            | Q(english_translation__icontains=query)
            | Q(situation__icontains=query)
            | Q(pronunciation_note__icontains=query)
            | Q(category__name__icontains=query)
        )
    page_obj = Paginator(phrases, 24).get_page(request.GET.get("page"))
    phrase_count = page_obj.paginator.count
    return render(
        request,
        "core/phrasebook.html",
        {
            "search_form": search_form,
            "query": query,
            "categories": categories,
            "active_category": active_category,
            "phrases": page_obj.object_list,
            "page_obj": page_obj,
            "phrase_count": phrase_count,
            "request_count": PhraseRequest.objects.filter(
                submitted_by=request.user, status=PhraseRequest.Status.PENDING
            ).count(),
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def phrase_request_create(request):
    _require_role(request, User.Role.LEARNER)
    form = PhraseRequestForm(request.POST or None, user=request.user)
    if request.method == "POST":
        if form.is_valid():
            phrase_request = form.save(commit=False)
            phrase_request.submitted_by = request.user
            try:
                phrase_request.save()
            except IntegrityError:
                form.add_error(
                    "requested_phrase",
                    "You already have a pending request for this phrase.",
                )
                messages.error(request, "Please correct the highlighted errors below.")
            else:
                messages.success(request, "Your phrase request was sent to the administrator.")
                return redirect("core:phrase_requests")
        else:
            messages.error(request, "Please correct the highlighted errors below.")
    return render(request, "core/phrase_request_form.html", {"form": form})


@login_required
@require_safe
def phrase_requests(request):
    _require_role(request, User.Role.LEARNER)
    requests = (
        PhraseRequest.objects.filter(submitted_by=request.user)
        .select_related("created_phrase", "requested_category")
        .only(
            "id",
            "requested_phrase",
            "situation",
            "status",
            "admin_note",
            "created_at",
            "created_phrase__english_translation",
            "requested_category__name",
        )
    )
    return render(request, "core/phrase_requests.html", {"phrase_requests": requests})


@login_required
@require_safe
def admin_phrase_list(request):
    _require_role(request, User.Role.ADMIN)
    query = (request.GET.get("q") or "").strip()
    category_slug = (request.GET.get("category") or "").strip()
    status_filter = (request.GET.get("status") or "").strip()

    phrases = Phrase.objects.select_related("category").only(
        "id",
        "cebuano_text",
        "english_translation",
        "situation",
        "audio",
        "is_published",
        "category__name",
        "category__slug",
    )
    if query or category_slug or status_filter:
        total_count = phrases.count()
        if query:
            phrases = phrases.filter(
                Q(cebuano_text__icontains=query)
                | Q(english_translation__icontains=query)
                | Q(situation__icontains=query)
            )
        if category_slug:
            phrases = phrases.filter(category__slug=category_slug)
        if status_filter == "published":
            phrases = phrases.filter(is_published=True)
        elif status_filter == "draft":
            phrases = phrases.filter(is_published=False)
    else:
        phrases = list(phrases)
        total_count = len(phrases)

    categories = PhraseCategory.objects.only("id", "name", "slug").order_by("name")
    return render(
        request,
        "core/admin_phrase_list.html",
        {
            "phrases": phrases,
            "categories": categories,
            "query": query,
            "selected_category": category_slug,
            "selected_status": status_filter,
            "total_count": total_count,
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def admin_phrase_create(request):
    _require_role(request, User.Role.ADMIN)
    form = PhraseForm(request.POST or None, request.FILES or None)
    if request.method == "POST":
        if form.is_valid():
            phrase = form.save(commit=False)
            phrase.created_by = request.user
            try:
                phrase.save()
            except IntegrityError:
                form.add_error(
                    "cebuano_text",
                    "This Cebuano phrase already exists in the selected category.",
                )
                messages.error(request, "Please fix the highlighted errors before saving.")
            else:
                messages.success(request, "Phrase added to the phrasebook.")
                return redirect("core:admin_phrase_list")
        else:
            messages.error(request, "Please fix the highlighted errors before saving.")
    return render(request, "core/phrase_form.html", {"form": form, "heading": "Add phrase"})


@login_required
@require_http_methods(["GET", "POST"])
def admin_phrase_update(request, phrase_id):
    _require_role(request, User.Role.ADMIN)
    phrase = get_object_or_404(Phrase, pk=phrase_id)
    old_audio = phrase.audio.name
    storage = phrase.audio.storage
    form = PhraseForm(request.POST or None, request.FILES or None, instance=phrase)
    if request.method == "POST":
        if form.is_valid():
            try:
                with transaction.atomic():
                    updated = form.save()
                    if old_audio and updated.audio.name != old_audio:
                        transaction.on_commit(
                            lambda: _delete_audio_files(storage, [old_audio])
                        )
            except IntegrityError:
                form.add_error(
                    "cebuano_text",
                    "This Cebuano phrase already exists in the selected category.",
                )
                messages.error(request, "Please fix the highlighted errors before saving.")
            else:
                messages.success(request, "Phrase updated successfully.")
                return redirect("core:admin_phrase_list")
        else:
            messages.error(request, "Please fix the highlighted errors before saving.")
    return render(
        request,
        "core/phrase_form.html",
        {"form": form, "heading": "Edit phrase", "phrase": phrase},
    )


@login_required
@require_POST
def admin_phrase_delete(request, phrase_id):
    _require_role(request, User.Role.ADMIN)
    phrase = get_object_or_404(Phrase, pk=phrase_id)
    old_audio = phrase.audio.name
    storage = phrase.audio.storage
    with transaction.atomic():
        phrase.delete()
        if old_audio:
            transaction.on_commit(lambda: _delete_audio_files(storage, [old_audio]))
    messages.success(request, "Phrase deleted successfully.")
    return redirect("core:admin_phrase_list")


@login_required
@require_safe
def admin_phrase_category_list(request):
    _require_role(request, User.Role.ADMIN)
    categories = PhraseCategory.objects.annotate(phrase_count=Count("phrases"))
    return render(
        request,
        "core/admin_phrase_categories.html",
        {"categories": categories},
    )


@login_required
@require_http_methods(["GET", "POST"])
def admin_phrase_category_create(request):
    _require_role(request, User.Role.ADMIN)
    form = PhraseCategoryForm(request.POST or None)
    if request.method == "POST":
        if form.is_valid():
            try:
                form.save()
            except IntegrityError:
                form.add_error("name", "A phrase category with this name already exists.")
                messages.error(request, "Please fix the highlighted errors before saving.")
            else:
                messages.success(request, "Phrase category created successfully.")
                return redirect("core:admin_phrase_categories")
        else:
            messages.error(request, "Please fix the highlighted errors before saving.")
    return render(
        request,
        "core/phrase_category_form.html",
        {"form": form, "heading": "Add phrase category"},
    )


@login_required
@require_http_methods(["GET", "POST"])
def admin_phrase_category_update(request, category_id):
    _require_role(request, User.Role.ADMIN)
    category = get_object_or_404(PhraseCategory, pk=category_id)
    form = PhraseCategoryForm(request.POST or None, instance=category)
    if request.method == "POST":
        if form.is_valid():
            try:
                form.save()
            except IntegrityError:
                form.add_error("name", "A phrase category with this name already exists.")
                messages.error(request, "Please fix the highlighted errors before saving.")
            else:
                messages.success(request, "Phrase category updated successfully.")
                return redirect("core:admin_phrase_categories")
        else:
            messages.error(request, "Please fix the highlighted errors before saving.")
    return render(
        request,
        "core/phrase_category_form.html",
        {"form": form, "heading": "Edit phrase category", "category": category},
    )


@login_required
@require_POST
def admin_phrase_category_delete(request, category_id):
    _require_role(request, User.Role.ADMIN)
    category = get_object_or_404(PhraseCategory, pk=category_id)
    try:
        category.delete()
    except ProtectedError:
        messages.error(request, "This category still has phrases. Move or delete them first.")
    else:
        messages.success(request, "Phrase category deleted successfully.")
    return redirect("core:admin_phrase_categories")


@login_required
@require_safe
def admin_phrase_requests(request):
    _require_role(request, User.Role.ADMIN)
    status = request.GET.get("status", PhraseRequest.Status.PENDING)
    if status not in PhraseRequest.Status.values:
        status = PhraseRequest.Status.PENDING
    requests = (
        PhraseRequest.objects.filter(status=status)
        .select_related("submitted_by", "requested_category")
        .only(
            "id",
            "requested_phrase",
            "english_translation",
            "situation",
            "created_at",
            "status",
            "submitted_by__username",
            "requested_category__name",
        )
    )
    return render(
        request,
        "core/admin_phrase_requests.html",
        {
            "phrase_requests": requests,
            "selected_status": status,
            "pending_requests_count": PhraseRequest.objects.filter(
                status=PhraseRequest.Status.PENDING
            ).count(),
            "open_feedback_count": LearnerFeedback.objects.filter(
                status=LearnerFeedback.Status.OPEN
            ).count(),
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def admin_phrase_request_review(request, request_id):
    _require_role(request, User.Role.ADMIN)
    phrase_request = get_object_or_404(
        PhraseRequest.objects.select_related("submitted_by"), pk=request_id
    )
    if phrase_request.status != PhraseRequest.Status.PENDING:
        messages.info(request, "This phrase request has already been reviewed.")
        return redirect("core:admin_phrase_requests")
    form = PhraseRequestReviewForm(
        request.POST or None,
        phrase_request=phrase_request,
        initial={
            "category": phrase_request.requested_category_id,
            "english_translation": phrase_request.english_translation,
        },
    )
    if request.method == "POST":
        if form.is_valid():
            try:
                with transaction.atomic():
                    locked_request = PhraseRequest.objects.select_for_update().get(
                        pk=phrase_request.pk
                    )
                    if locked_request.status != PhraseRequest.Status.PENDING:
                        messages.info(
                            request, "This phrase request has already been reviewed."
                        )
                        return redirect("core:admin_phrase_requests")
                    decision = form.cleaned_data["decision"]
                    if decision == PhraseRequest.Status.APPROVED:
                        phrase = Phrase.objects.create(
                            category=form.cleaned_data["category"],
                            cebuano_text=locked_request.requested_phrase,
                            english_translation=form.cleaned_data["english_translation"],
                            situation=locked_request.situation,
                            created_by=request.user,
                        )
                        locked_request.created_phrase = phrase
                    locked_request.status = decision
                    locked_request.admin_note = form.cleaned_data["admin_note"]
                    locked_request.reviewed_by = request.user
                    locked_request.reviewed_at = timezone.now()
                    locked_request.save()
            except IntegrityError:
                form.add_error(
                    "category",
                    "This Cebuano phrase already exists in the selected category.",
                )
                messages.error(request, "Please fix the highlighted errors before saving.")
            else:
                messages.success(request, "Phrase request reviewed successfully.")
                return redirect("core:admin_phrase_requests")
        else:
            messages.error(request, "Please fix the highlighted errors before saving.")
    return render(
        request,
        "core/admin_phrase_request_review.html",
        {"phrase_request": phrase_request, "form": form},
    )


@login_required
@require_safe
def admin_lesson_list(request):
    _require_role(request, User.Role.ADMIN)
    query = (request.GET.get("q") or "").strip()
    category_slug = (request.GET.get("category") or "").strip()
    status_filter = (request.GET.get("status") or "").strip()

    lessons = Lesson.objects.select_related("category").only(
        "id",
        "title",
        "slug",
        "situation",
        "is_published",
        "position",
        "category__name",
        "category__slug",
    )
    if query or category_slug or status_filter:
        total_count = lessons.count()
        if query:
            lessons = lessons.filter(
                Q(title__icontains=query)
                | Q(situation__icontains=query)
                | Q(summary__icontains=query)
            )
        if category_slug:
            lessons = lessons.filter(category__slug=category_slug)
        if status_filter == "published":
            lessons = lessons.filter(is_published=True)
        elif status_filter == "draft":
            lessons = lessons.filter(is_published=False)
    else:
        lessons = list(lessons)
        total_count = len(lessons)

    categories = LessonCategory.objects.only("id", "name", "slug").order_by("name")
    return render(
        request,
        "core/admin_lesson_list.html",
        {
            "lessons": lessons,
            "categories": categories,
            "query": query,
            "selected_category": category_slug,
            "selected_status": status_filter,
            "total_count": total_count,
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def admin_lesson_create(request):
    _require_role(request, User.Role.ADMIN)
    lesson = Lesson(created_by=request.user)
    form = LessonForm(request.POST or None, request.FILES or None, instance=lesson)
    phrase_formset = LessonPhraseFormSet(
        request.POST or None, request.FILES or None, instance=lesson, prefix="phrases"
    )
    if request.method == "POST":
        if form.is_valid() and phrase_formset.is_valid():
            try:
                with transaction.atomic():
                    saved_lesson = form.save(commit=False)
                    saved_lesson.created_by = request.user
                    saved_lesson.save()
                    phrase_formset.instance = saved_lesson
                    phrase_formset.save()
            except IntegrityError:
                form.add_error(None, "Could not save this lesson due to a conflicting record.")
                messages.error(request, "Please fix the highlighted errors before saving the lesson.")
            else:
                messages.success(request, "Lesson created successfully.")
                return redirect("core:admin_lesson_list")
        else:
            messages.error(request, "Please fix the highlighted errors before saving the lesson.")
    return render(
        request,
        "core/lesson_form.html",
        {"form": form, "phrase_formset": phrase_formset, "heading": "Add lesson"},
    )


@login_required
@require_http_methods(["GET", "POST"])
def admin_lesson_update(request, slug):
    _require_role(request, User.Role.ADMIN)
    lesson = get_object_or_404(Lesson, slug=slug)
    old_audio = lesson.audio.name
    storage = lesson.audio.storage
    form = LessonForm(request.POST or None, request.FILES or None, instance=lesson)
    phrase_formset = LessonPhraseFormSet(
        request.POST or None,
        request.FILES or None,
        instance=lesson,
        prefix="phrases",
    )
    if request.method == "POST":
        if form.is_valid() and phrase_formset.is_valid():
            phrase_audio_to_delete = []
            for phrase_form in phrase_formset.forms:
                if not phrase_form.instance.pk or not phrase_form.cleaned_data:
                    continue
                old_name = phrase_form.instance.audio.name
                if old_name and (
                    phrase_form.cleaned_data.get("DELETE")
                    or "audio" in phrase_form.changed_data
                ):
                    phrase_audio_to_delete.append(old_name)
            try:
                with transaction.atomic():
                    updated = form.save()
                    phrase_formset.save()
                    audio_to_delete = list(phrase_audio_to_delete)
                    if old_audio and updated.audio.name != old_audio:
                        audio_to_delete.append(old_audio)
                    if audio_to_delete:
                        transaction.on_commit(
                            lambda: _delete_audio_files(storage, audio_to_delete)
                        )
            except IntegrityError:
                form.add_error(None, "Could not update this lesson due to a conflicting record.")
                messages.error(request, "Please fix the highlighted errors before saving the lesson.")
            else:
                messages.success(request, "Lesson updated successfully.")
                return redirect("core:admin_lesson_list")
        else:
            messages.error(request, "Please fix the highlighted errors before saving the lesson.")
    return render(
        request,
        "core/lesson_form.html",
        {
            "form": form,
            "phrase_formset": phrase_formset,
            "heading": "Edit lesson",
            "lesson": lesson,
        },
    )


@login_required
@require_POST
def admin_lesson_delete(request, slug):
    _require_role(request, User.Role.ADMIN)
    lesson = get_object_or_404(Lesson, slug=slug)
    audio_to_delete = list(
        lesson.phrases.exclude(audio="").values_list("audio", flat=True)
    )
    if lesson.audio:
        audio_to_delete.append(lesson.audio.name)
    storage = lesson.audio.storage
    with transaction.atomic():
        lesson.delete()
        if audio_to_delete:
            transaction.on_commit(
                lambda: _delete_audio_files(storage, audio_to_delete)
            )
    messages.success(request, "Lesson deleted successfully.")
    return redirect("core:admin_lesson_list")


def _normalize_answer(text):
    cleaned = " ".join((text or "").strip().split()).casefold()
    return cleaned.rstrip(".!?")


def _csv_safe(value):
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


# ---------------------------------------------------------------------------
# Learner Quizzes, Grammar Exercises, and Feedback
# ---------------------------------------------------------------------------


@login_required
@require_safe
def quiz_list(request):
    _require_role(request, User.Role.LEARNER)
    path_data = _build_learning_path(request.user)
    unlocked_ids = path_data["unlocked_lesson_ids"]

    quizzes = list(
        Quiz.objects.filter(is_published=True, lesson__is_published=True)
        .select_related("lesson", "lesson__category")
        .annotate(question_count=Count("questions"))
        .filter(question_count__gt=0)
        .order_by("lesson__position", "id")
    )
    attempts_by_quiz = {}
    for attempt in (
        QuizAttempt.objects.filter(user=request.user, quiz__in=quizzes)
        .order_by("-completed_at")
    ):
        entry = attempts_by_quiz.setdefault(
            attempt.quiz_id,
            {"latest": attempt, "best_score": attempt.score, "passed": attempt.passed, "count": 0},
        )
        entry["count"] += 1
        if attempt.score > entry["best_score"]:
            entry["best_score"] = attempt.score
        if attempt.passed:
            entry["passed"] = True

    for quiz in quizzes:
        quiz.is_unlocked = quiz.lesson_id in unlocked_ids
        info = attempts_by_quiz.get(quiz.id)
        quiz.attempt_info = info

    return render(
        request,
        "core/quiz_list.html",
        {
            "quizzes": quizzes,
            "current_lesson": path_data["current_lesson"],
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def quiz_take(request, slug):
    _require_role(request, User.Role.LEARNER)
    quiz = get_object_or_404(
        Quiz.objects.select_related("lesson", "lesson__category"),
        slug=slug,
        is_published=True,
        lesson__is_published=True,
    )
    questions = list(quiz.questions.all())
    if not questions:
        raise Http404("Quiz has no questions.")

    locked_req = _get_locked_lesson_redirect(request.user, quiz.lesson_id)
    if locked_req is not None:
        _, req_title, _ = locked_req
        messages.info(
            request,
            f'Complete "{req_title}" first to unlock "{quiz.title}".',
        )
        return redirect("core:quiz_list")

    selected_answers = {}
    if request.method == "POST":
        missing = []
        for question in questions:
            choice = (request.POST.get(f"question_{question.id}") or "").strip()
            if choice not in {"A", "B", "C", "D"}:
                missing.append(question.id)
            else:
                selected_answers[question.id] = choice

        if missing:
            messages.error(
                request,
                "Please answer every question before submitting your quiz.",
            )
        else:
            total_questions = len(questions)
            correct_count = sum(
                1
                for q in questions
                if selected_answers[q.id] == q.correct_answer
            )
            score = round(correct_count / total_questions * 100)
            passed = score >= quiz.pass_score

            with transaction.atomic():
                already_passed = QuizAttempt.objects.filter(
                    user=request.user, quiz=quiz, passed=True
                ).exists()
                xp_awarded = quiz.xp_reward if (passed and not already_passed) else 0
                attempt = QuizAttempt.objects.create(
                    user=request.user,
                    quiz=quiz,
                    score=score,
                    correct_count=correct_count,
                    total_questions=total_questions,
                    passed=passed,
                    xp_awarded=xp_awarded,
                )
                QuizAnswer.objects.bulk_create(
                    [
                        QuizAnswer(
                            attempt=attempt,
                            question=q,
                            selected_answer=selected_answers[q.id],
                            is_correct=(selected_answers[q.id] == q.correct_answer),
                        )
                        for q in questions
                    ]
                )
                if passed:
                    progress, created = LessonProgress.objects.get_or_create(
                        user=request.user,
                        lesson=quiz.lesson,
                        defaults={"completed_at": timezone.now()},
                    )
                    if not created and progress.completed_at is None:
                        progress.completed_at = timezone.now()
                        progress.save(update_fields=("completed_at",))

            return redirect(
                "core:quiz_result", slug=quiz.slug, attempt_id=attempt.id
            )

    for question in questions:
        question.selected_choice = selected_answers.get(question.id, "")

    return render(
        request,
        "core/quiz_take.html",
        {
            "quiz": quiz,
            "questions": questions,
            "question_count": len(questions),
        },
    )


@login_required
@require_safe
def quiz_result(request, slug, attempt_id):
    _require_role(request, User.Role.LEARNER)
    attempt = get_object_or_404(
        QuizAttempt.objects.select_related("quiz", "quiz__lesson", "quiz__lesson__category"),
        pk=attempt_id,
        quiz__slug=slug,
        user=request.user,
    )
    answers = list(
        attempt.answers.select_related("question").order_by(
            "question__position", "question__id"
        )
    )
    missed_answers = []
    correct_answers = []
    for idx, ans in enumerate(answers, start=1):
        q = ans.question
        item = {
            "number": f"{idx:02d}",
            "prompt": q.prompt,
            "selected_text": q.get_option_text(ans.selected_answer),
            "correct_text": q.get_option_text(q.correct_answer),
            "explanation": q.explanation,
        }
        if ans.is_correct:
            correct_answers.append(item)
        else:
            missed_answers.append(item)

    next_lesson = (
        Lesson.objects.filter(is_published=True)
        .exclude(pk=attempt.quiz.lesson_id)
        .filter(
            Q(position__gt=attempt.quiz.lesson.position)
            | Q(position=attempt.quiz.lesson.position, pk__gt=attempt.quiz.lesson_id)
        )
        .order_by("position", "pk")
        .only("title", "slug")
        .first()
    )

    return render(
        request,
        "core/quiz_result.html",
        {
            "attempt": attempt,
            "quiz": attempt.quiz,
            "missed_answers": missed_answers,
            "correct_answers": correct_answers,
            "next_lesson": next_lesson,
        },
    )


@login_required
@require_safe
def grammar_list(request):
    _require_role(request, User.Role.LEARNER)
    category_slug = (request.GET.get("category") or "").strip()
    exercise_type = (request.GET.get("type") or "").strip()

    exercises_qs = GrammarExercise.objects.filter(is_published=True).select_related(
        "category", "lesson"
    )
    if category_slug:
        exercises_qs = exercises_qs.filter(category__slug=category_slug)
    if exercise_type in GrammarExercise.ExerciseType.values:
        exercises_qs = exercises_qs.filter(exercise_type=exercise_type)
    else:
        exercise_type = ""

    exercises = list(exercises_qs)
    solved_ids = set()
    latest_by_exercise = {}
    if exercises:
        for att in GrammarExerciseAttempt.objects.filter(
            user=request.user, exercise__in=exercises
        ).order_by("-attempted_at"):
            if att.is_correct:
                solved_ids.add(att.exercise_id)
            latest_by_exercise.setdefault(att.exercise_id, att)

    for ex in exercises:
        ex.is_solved = ex.id in solved_ids
        ex.latest_attempt = latest_by_exercise.get(ex.id)

    categories = LessonCategory.objects.annotate(
        ex_count=Count("grammar_exercises", filter=Q(grammar_exercises__is_published=True))
    ).filter(ex_count__gt=0)

    return render(
        request,
        "core/grammar_list.html",
        {
            "exercises": exercises,
            "categories": categories,
            "selected_category": category_slug,
            "selected_type": exercise_type,
            "exercise_types": GrammarExercise.ExerciseType.choices,
            "solved_count": len(solved_ids),
            "total_count": len(exercises),
        },
    )


@login_required
@require_POST
def grammar_submit(request, slug):
    _require_role(request, User.Role.LEARNER)
    exercise = get_object_or_404(GrammarExercise, slug=slug, is_published=True)
    submitted = " ".join((request.POST.get("submitted_answer") or "").split())
    wants_json = "application/json" in request.headers.get("Accept", "")

    if not submitted:
        if wants_json:
            return JsonResponse({"error": "Type an answer before checking."}, status=400)
        messages.error(request, "Type an answer before checking.")
        return redirect("core:grammar_list")

    is_correct = _normalize_answer(submitted) == _normalize_answer(
        exercise.correct_answer
    )
    GrammarExerciseAttempt.objects.create(
        user=request.user,
        exercise=exercise,
        submitted_answer=submitted[:240],
        is_correct=is_correct,
    )

    if wants_json:
        category_slug = (request.POST.get("category") or "").strip()
        exercise_type = (request.POST.get("type") or "").strip()
        if exercise_type not in GrammarExercise.ExerciseType.values:
            exercise_type = ""
        total_qs = GrammarExercise.objects.filter(is_published=True)
        solved_qs = GrammarExerciseAttempt.objects.filter(
            user=request.user, is_correct=True, exercise__is_published=True
        )
        if category_slug:
            total_qs = total_qs.filter(category__slug=category_slug)
            solved_qs = solved_qs.filter(exercise__category__slug=category_slug)
        if exercise_type:
            total_qs = total_qs.filter(exercise_type=exercise_type)
            solved_qs = solved_qs.filter(exercise__exercise_type=exercise_type)
        solved_count = solved_qs.values("exercise_id").distinct().count()
        total_count = total_qs.count()
        return JsonResponse(
            {
                "is_correct": is_correct,
                "correct_answer": exercise.correct_answer,
                "explanation": exercise.explanation,
                "solved_count": solved_count,
                "total_count": total_count,
            }
        )

    if is_correct:
        messages.success(request, f"Sakto! {exercise.explanation}")
    else:
        messages.error(
            request,
            f'Not quite. Expected "{exercise.correct_answer}". {exercise.explanation}',
        )
    return redirect("core:grammar_list")


@login_required
@require_http_methods(["GET", "POST"])
def learner_feedback(request):
    _require_role(request, User.Role.LEARNER)
    form = LearnerFeedbackForm(request.POST or None)
    if request.method == "POST":
        if form.is_valid():
            feedback = form.save(commit=False)
            feedback.submitted_by = request.user
            feedback.save()
            messages.success(
                request,
                "Salamat! Your feedback was sent to the Bisdak Basics team.",
            )
            return redirect("core:learner_feedback")
        messages.error(request, "Please fix the highlighted errors before sending.")

    submissions = LearnerFeedback.objects.filter(submitted_by=request.user).only(
        "id", "subject", "topic", "message", "status", "created_at"
    )
    return render(
        request,
        "core/learner_feedback.html",
        {"form": form, "submissions": submissions},
    )


# ---------------------------------------------------------------------------
# Admin Quiz Management
# ---------------------------------------------------------------------------


@login_required
@require_safe
def admin_quiz_list(request):
    _require_role(request, User.Role.ADMIN)
    query = (request.GET.get("q") or "").strip()
    lesson_slug = (request.GET.get("lesson") or "").strip()
    status_filter = (request.GET.get("status") or "").strip()

    quizzes = (
        Quiz.objects.select_related("lesson", "lesson__category")
        .annotate(question_count=Count("questions"))
        .order_by("lesson__position", "title")
    )
    if query or lesson_slug or status_filter:
        total_count = quizzes.count()
        if query:
            quizzes = quizzes.filter(
                Q(title__icontains=query)
                | Q(description__icontains=query)
                | Q(lesson__title__icontains=query)
            )
        if lesson_slug:
            quizzes = quizzes.filter(lesson__slug=lesson_slug)
        if status_filter == "published":
            quizzes = quizzes.filter(is_published=True)
        elif status_filter == "draft":
            quizzes = quizzes.filter(is_published=False)
    else:
        quizzes = list(quizzes)
        total_count = len(quizzes)

    lessons = Lesson.objects.only("id", "title", "slug").order_by("position", "title")
    return render(
        request,
        "core/admin_quiz_list.html",
        {
            "quizzes": quizzes,
            "lessons": lessons,
            "query": query,
            "selected_lesson": lesson_slug,
            "selected_status": status_filter,
            "total_count": total_count,
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def admin_quiz_create(request):
    _require_role(request, User.Role.ADMIN)
    quiz = Quiz(created_by=request.user)
    form = QuizForm(request.POST or None, instance=quiz)
    question_formset = QuizQuestionFormSet(
        request.POST or None, instance=quiz, prefix="questions"
    )
    if request.method == "POST":
        if form.is_valid():
            question_formset.instance = form.instance
            if question_formset.is_valid():
                try:
                    with transaction.atomic():
                        saved_quiz = form.save(commit=False)
                        saved_quiz.created_by = request.user
                        saved_quiz.save()
                        question_formset.instance = saved_quiz
                        question_formset.save()
                except IntegrityError:
                    form.add_error(None, "Could not save this quiz due to a conflicting record.")
                    messages.error(request, "Please fix the highlighted errors before saving.")
                else:
                    messages.success(request, "Quiz created successfully.")
                    return redirect("core:admin_quiz_list")
            else:
                messages.error(request, "Please fix the highlighted errors before saving.")
        else:
            messages.error(request, "Please fix the highlighted errors before saving.")
    return render(
        request,
        "core/quiz_form.html",
        {"form": form, "question_formset": question_formset, "heading": "Create quiz"},
    )


@login_required
@require_http_methods(["GET", "POST"])
def admin_quiz_update(request, slug):
    _require_role(request, User.Role.ADMIN)
    quiz = get_object_or_404(Quiz, slug=slug)
    form = QuizForm(request.POST or None, instance=quiz)
    question_formset = QuizQuestionFormSet(
        request.POST or None, instance=quiz, prefix="questions"
    )
    if request.method == "POST":
        if form.is_valid() and question_formset.is_valid():
            try:
                with transaction.atomic():
                    form.save()
                    question_formset.save()
            except IntegrityError:
                form.add_error(None, "Could not update this quiz due to a conflicting record.")
                messages.error(request, "Please fix the highlighted errors before saving.")
            else:
                messages.success(request, "Quiz updated successfully.")
                return redirect("core:admin_quiz_list")
        else:
            messages.error(request, "Please fix the highlighted errors before saving.")
    return render(
        request,
        "core/quiz_form.html",
        {
            "form": form,
            "question_formset": question_formset,
            "heading": f"Edit quiz · {quiz.title}",
            "quiz": quiz,
        },
    )


@login_required
@require_POST
def admin_quiz_delete(request, slug):
    _require_role(request, User.Role.ADMIN)
    quiz = get_object_or_404(Quiz, slug=slug)
    quiz.delete()
    messages.success(request, "Quiz deleted successfully.")
    return redirect("core:admin_quiz_list")


# ---------------------------------------------------------------------------
# Admin Grammar Exercises
# ---------------------------------------------------------------------------


@login_required
@require_safe
def admin_grammar_list(request):
    _require_role(request, User.Role.ADMIN)
    query = (request.GET.get("q") or "").strip()
    category_slug = (request.GET.get("category") or "").strip()
    exercise_type = (request.GET.get("type") or "").strip()
    status_filter = (request.GET.get("status") or "").strip()

    exercises = GrammarExercise.objects.select_related("category", "lesson").order_by(
        "position", "title"
    )
    if exercise_type not in GrammarExercise.ExerciseType.values:
        exercise_type = ""
    if query or category_slug or exercise_type or status_filter:
        total_count = exercises.count()
        if query:
            exercises = exercises.filter(
                Q(title__icontains=query)
                | Q(prompt__icontains=query)
                | Q(correct_answer__icontains=query)
            )
        if category_slug:
            exercises = exercises.filter(category__slug=category_slug)
        if exercise_type:
            exercises = exercises.filter(exercise_type=exercise_type)
        if status_filter == "published":
            exercises = exercises.filter(is_published=True)
        elif status_filter == "draft":
            exercises = exercises.filter(is_published=False)
    else:
        exercises = list(exercises)
        total_count = len(exercises)

    categories = LessonCategory.objects.only("id", "name", "slug").order_by("name")
    return render(
        request,
        "core/admin_grammar_list.html",
        {
            "exercises": exercises,
            "categories": categories,
            "exercise_types": GrammarExercise.ExerciseType.choices,
            "query": query,
            "selected_category": category_slug,
            "selected_type": exercise_type,
            "selected_status": status_filter,
            "total_count": total_count,
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def admin_grammar_create(request):
    _require_role(request, User.Role.ADMIN)
    form = GrammarExerciseForm(request.POST or None)
    if request.method == "POST":
        if form.is_valid():
            exercise = form.save(commit=False)
            exercise.created_by = request.user
            exercise.save()
            messages.success(request, "Grammar exercise created successfully.")
            return redirect("core:admin_grammar_list")
        messages.error(request, "Please fix the highlighted errors before saving.")
    return render(
        request,
        "core/grammar_form.html",
        {"form": form, "heading": "Create grammar exercise"},
    )


@login_required
@require_http_methods(["GET", "POST"])
def admin_grammar_update(request, slug):
    _require_role(request, User.Role.ADMIN)
    exercise = get_object_or_404(GrammarExercise, slug=slug)
    form = GrammarExerciseForm(request.POST or None, instance=exercise)
    if request.method == "POST":
        if form.is_valid():
            form.save()
            messages.success(request, "Grammar exercise updated successfully.")
            return redirect("core:admin_grammar_list")
        messages.error(request, "Please fix the highlighted errors before saving.")
    return render(
        request,
        "core/grammar_form.html",
        {
            "form": form,
            "heading": f"Edit exercise · {exercise.title}",
            "exercise": exercise,
        },
    )


@login_required
@require_POST
def admin_grammar_delete(request, slug):
    _require_role(request, User.Role.ADMIN)
    exercise = get_object_or_404(GrammarExercise, slug=slug)
    exercise.delete()
    messages.success(request, "Grammar exercise deleted successfully.")
    return redirect("core:admin_grammar_list")


# ---------------------------------------------------------------------------
# Admin Learner Accounts Management
# ---------------------------------------------------------------------------


@login_required
@require_safe
def admin_learner_list(request):
    _require_role(request, User.Role.ADMIN)
    query = (request.GET.get("q") or "").strip()
    status_filter = (request.GET.get("status") or "").strip()

    latest_quiz_subquery = (
        QuizAttempt.objects.filter(user_id=OuterRef("pk"))
        .order_by("-completed_at")
        .values("score")[:1]
    )
    learners = (
        User.objects.filter(role=User.Role.LEARNER)
        .annotate(
            completed_lessons_count=Count(
                "lesson_progress",
                filter=Q(lesson_progress__completed_at__isnull=False),
                distinct=True,
            ),
            recent_quiz_score=Subquery(latest_quiz_subquery),
        )
        .order_by("-date_joined", "username")
    )
    total_count = learners.count()
    if query:
        learners = learners.filter(
            Q(username__icontains=query)
            | Q(first_name__icontains=query)
            | Q(last_name__icontains=query)
            | Q(email__icontains=query)
        )
    if status_filter == "active":
        learners = learners.filter(is_active=True)
    elif status_filter == "inactive":
        learners = learners.filter(is_active=False)

    page_obj = Paginator(learners, 25).get_page(request.GET.get("page"))
    return render(
        request,
        "core/admin_learner_list.html",
        {
            "learners": page_obj.object_list,
            "page_obj": page_obj,
            "query": query,
            "selected_status": status_filter,
            "total_count": total_count,
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def admin_learner_create(request):
    _require_role(request, User.Role.ADMIN)
    form = AdminLearnerCreateForm(request.POST or None)
    if request.method == "POST":
        if form.is_valid():
            try:
                with transaction.atomic():
                    form.save()
            except IntegrityError:
                form.add_error(
                    None, "That username or email is already registered."
                )
                messages.error(request, "Please fix the highlighted errors before saving.")
            else:
                messages.success(request, "Learner account created successfully.")
                return redirect("core:admin_learner_list")
        else:
            messages.error(request, "Please fix the highlighted errors before saving.")
    return render(
        request,
        "core/admin_learner_form.html",
        {"form": form, "heading": "Create learner account"},
    )


@login_required
@require_http_methods(["GET", "POST"])
def admin_learner_update(request, learner_id):
    _require_role(request, User.Role.ADMIN)
    learner = get_object_or_404(User, pk=learner_id, role=User.Role.LEARNER)
    form = AdminLearnerUpdateForm(request.POST or None, learner=learner)
    if request.method == "POST":
        if form.is_valid():
            try:
                with transaction.atomic():
                    form.save()
            except IntegrityError:
                form.add_error(
                    None, "That username or email is already registered."
                )
                messages.error(request, "Please fix the highlighted errors before saving.")
            else:
                messages.success(request, "Learner account updated successfully.")
                return redirect("core:admin_learner_list")
        else:
            messages.error(request, "Please fix the highlighted errors before saving.")

    completed_count = LessonProgress.objects.filter(
        user=learner, completed_at__isnull=False
    ).count()
    latest_quiz = (
        QuizAttempt.objects.filter(user=learner)
        .only("score", "completed_at")
        .order_by("-completed_at")
        .first()
    )
    return render(
        request,
        "core/admin_learner_form.html",
        {
            "form": form,
            "learner": learner,
            "heading": f"Learner details · {learner.get_full_name() or learner.username}",
            "completed_count": completed_count,
            "latest_quiz": latest_quiz,
        },
    )


# ---------------------------------------------------------------------------
# Admin Feedback Queue
# ---------------------------------------------------------------------------


@login_required
@require_safe
def admin_feedback_list(request):
    _require_role(request, User.Role.ADMIN)
    status = request.GET.get("status", LearnerFeedback.Status.OPEN)
    if status != "ALL" and status not in LearnerFeedback.Status.values:
        status = LearnerFeedback.Status.OPEN
    topic = (request.GET.get("topic") or "").strip()

    feedback_items = LearnerFeedback.objects.select_related(
        "submitted_by", "reviewed_by"
    ).order_by("-created_at")
    if status != "ALL":
        feedback_items = feedback_items.filter(status=status)
    if topic in LearnerFeedback.Topic.values:
        feedback_items = feedback_items.filter(topic=topic)
    else:
        topic = ""

    return render(
        request,
        "core/admin_feedback_list.html",
        {
            "feedback_items": feedback_items,
            "selected_status": status,
            "selected_topic": topic,
            "topic_choices": LearnerFeedback.Topic.choices,
            "pending_requests_count": PhraseRequest.objects.filter(
                status=PhraseRequest.Status.PENDING
            ).count(),
            "open_feedback_count": LearnerFeedback.objects.filter(
                status=LearnerFeedback.Status.OPEN
            ).count(),
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def admin_feedback_review(request, feedback_id):
    _require_role(request, User.Role.ADMIN)
    feedback = get_object_or_404(
        LearnerFeedback.objects.select_related("submitted_by"), pk=feedback_id
    )
    form = FeedbackReviewForm(request.POST or None, instance=feedback)
    if request.method == "POST":
        if form.is_valid():
            updated = form.save(commit=False)
            updated.reviewed_by = request.user
            updated.reviewed_at = timezone.now()
            updated.save()
            messages.success(request, "Feedback review saved.")
            return redirect("core:admin_feedback_list")
        messages.error(request, "Please fix the highlighted errors before saving.")
    return render(
        request,
        "core/admin_feedback_review.html",
        {"feedback": feedback, "form": form},
    )


# ---------------------------------------------------------------------------
# Admin Reports & CSV Export
# ---------------------------------------------------------------------------


def _build_report_data(period="all", category_slug=""):
    now = timezone.now()
    days_map = {"7d": 7, "30d": 30, "90d": 90}
    cutoff = (
        now - timezone.timedelta(days=days_map[period])
        if period in days_map
        else None
    )

    lessons_qs = (
        Lesson.objects.filter(is_published=True)
        .select_related("category")
        .only("id", "title", "position", "category__name")
    )
    if category_slug:
        lessons_qs = lessons_qs.filter(category__slug=category_slug)
    lessons = list(lessons_qs.order_by("position", "id"))
    lesson_ids = [lesson.id for lesson in lessons]

    completed_by_lesson = {}
    started_by_lesson = {lid: set() for lid in lesson_ids}
    quiz_scores_by_lesson = {}
    all_quiz_scores = []
    passed_quiz_attempts = 0
    checkpoint_stats_by_lesson = {}

    if lesson_ids:
        progress_qs = LessonProgress.objects.filter(lesson_id__in=lesson_ids)
        if cutoff:
            progress_qs = progress_qs.filter(
                Q(completed_at__gte=cutoff) | Q(completed_at__isnull=True)
            )
        for lid, uid, completed_at in progress_qs.values_list(
            "lesson_id", "user_id", "completed_at"
        ):
            started_by_lesson[lid].add(uid)
            if completed_at is not None:
                completed_by_lesson[lid] = completed_by_lesson.get(lid, 0) + 1

        practice_qs = PhrasePractice.objects.filter(phrase__lesson_id__in=lesson_ids)
        if cutoff:
            practice_qs = practice_qs.filter(last_practiced_at__gte=cutoff)
        for lid, uid in practice_qs.values_list("phrase__lesson_id", "user_id"):
            started_by_lesson[lid].add(uid)

        quiz_attempts_qs = QuizAttempt.objects.filter(quiz__lesson_id__in=lesson_ids)
        if cutoff:
            quiz_attempts_qs = quiz_attempts_qs.filter(completed_at__gte=cutoff)
        for lid, uid, score, passed in quiz_attempts_qs.values_list(
            "quiz__lesson_id", "user_id", "score", "passed"
        ):
            started_by_lesson[lid].add(uid)
            quiz_scores_by_lesson.setdefault(lid, []).append(score)
            all_quiz_scores.append(score)
            if passed:
                passed_quiz_attempts += 1

        missing_quiz_lesson_ids = [
            lid for lid in lesson_ids if not quiz_scores_by_lesson.get(lid)
        ]
        if missing_quiz_lesson_ids:
            cp_qs = LessonAttempt.objects.filter(lesson_id__in=missing_quiz_lesson_ids)
            if cutoff:
                cp_qs = cp_qs.filter(attempted_at__gte=cutoff)
            for row in cp_qs.values("lesson_id").annotate(
                avg=Avg("score"),
                cnt=Count("id"),
                passed_cnt=Count("id", filter=Q(is_correct=True)),
            ):
                checkpoint_stats_by_lesson[row["lesson_id"]] = row

    lesson_rows = []
    total_started = 0
    total_completed = 0
    for lesson in lessons:
        completed = completed_by_lesson.get(lesson.id, 0)
        started = max(len(started_by_lesson.get(lesson.id, ())), completed)
        completion_rate = round(completed / started * 100) if started else 0
        total_started += started
        total_completed += completed

        scores = quiz_scores_by_lesson.get(lesson.id)
        if scores:
            avg_quiz = sum(scores) / len(scores)
            attempt_count = len(scores)
        else:
            cp_row = checkpoint_stats_by_lesson.get(lesson.id)
            avg_quiz = cp_row["avg"] if cp_row else None
            attempt_count = cp_row["cnt"] if cp_row else 0

        lesson_rows.append(
            {
                "title": lesson.title,
                "category": lesson.category.name,
                "started": started,
                "completed": completed,
                "completion_rate": completion_rate,
                "quiz_avg": round(avg_quiz) if avg_quiz is not None else 0,
                "quiz_has_data": avg_quiz is not None,
                "quiz_attempts": attempt_count,
            }
        )

    overall_completion = (
        round(total_completed / total_started * 100) if total_started else 0
    )
    if all_quiz_scores:
        overall_quiz_avg = sum(all_quiz_scores) / len(all_quiz_scores)
        total_quiz_attempts = len(all_quiz_scores)
    elif checkpoint_stats_by_lesson:
        cp_all_qs = LessonAttempt.objects.filter(lesson_id__in=lesson_ids)
        if cutoff:
            cp_all_qs = cp_all_qs.filter(attempted_at__gte=cutoff)
        agg = cp_all_qs.aggregate(
            avg=Avg("score"),
            cnt=Count("id"),
            passed_cnt=Count("id", filter=Q(is_correct=True)),
        )
        overall_quiz_avg = agg["avg"]
        total_quiz_attempts = agg["cnt"] or 0
        passed_quiz_attempts = agg["passed_cnt"] or 0
    else:
        overall_quiz_avg = None
        total_quiz_attempts = 0
        passed_quiz_attempts = 0

    grammar_qs = GrammarExerciseAttempt.objects.all()
    if category_slug:
        grammar_qs = grammar_qs.filter(exercise__category__slug=category_slug)
    if cutoff:
        grammar_qs = grammar_qs.filter(attempted_at__gte=cutoff)
    grammar_agg = grammar_qs.aggregate(
        total=Count("id"),
        correct=Count("id", filter=Q(is_correct=True)),
    )
    grammar_total = grammar_agg["total"] or 0
    grammar_correct = grammar_agg["correct"] or 0
    grammar_accuracy = (
        round(grammar_correct / grammar_total * 100) if grammar_total else None
    )

    started_rows = [r for r in lesson_rows if r["started"] > 0]
    lowest_lesson = min(
        started_rows, key=lambda r: r["completion_rate"], default=None
    )
    if lowest_lesson:
        focus_message = (
            f'{lowest_lesson["title"]} currently has {lowest_lesson["completion_rate"]}% '
            f'completion ({lowest_lesson["completed"]} of {lowest_lesson["started"]} started learners). '
            "Review its phrases and quiz checkpoints to support learners."
        )
    elif lesson_rows:
        focus_message = (
            "Learners have not started these lessons in this period yet. "
            "Verify published lessons and share the learning path."
        )
    else:
        focus_message = "No published lessons match the selected filter."

    return {
        "period": period,
        "category_slug": category_slug,
        "lesson_rows": lesson_rows,
        "overall_completion": overall_completion,
        "total_started": total_started,
        "total_completed": total_completed,
        "overall_quiz_avg": round(overall_quiz_avg) if overall_quiz_avg is not None else None,
        "total_quiz_attempts": total_quiz_attempts,
        "quiz_pass_rate": (
            round(passed_quiz_attempts / total_quiz_attempts * 100)
            if total_quiz_attempts
            else None
        ),
        "grammar_total": grammar_total,
        "grammar_accuracy": grammar_accuracy,
        "learner_count": User.objects.filter(role=User.Role.LEARNER).count(),
        "phrase_count": Phrase.objects.filter(is_published=True).count(),
        "pending_requests_count": PhraseRequest.objects.filter(
            status=PhraseRequest.Status.PENDING
        ).count(),
        "open_feedback_count": LearnerFeedback.objects.filter(
            status=LearnerFeedback.Status.OPEN
        ).count(),
        "focus_message": focus_message,
    }


@login_required
@require_safe
def admin_reports(request):
    _require_role(request, User.Role.ADMIN)
    period = request.GET.get("period", "all")
    if period not in {"7d", "30d", "90d", "all"}:
        period = "all"
    category_slug = (request.GET.get("category") or "").strip()

    report = _build_report_data(period=period, category_slug=category_slug)
    categories = LessonCategory.objects.only("id", "name", "slug").order_by("name")
    return render(
        request,
        "core/admin_reports.html",
        {
            "report": report,
            "categories": categories,
            "periods": (
                ("all", "All time"),
                ("7d", "Last 7 days"),
                ("30d", "Last 30 days"),
                ("90d", "Last 90 days"),
            ),
        },
    )


@login_required
@require_safe
def admin_reports_export(request):
    _require_role(request, User.Role.ADMIN)
    period = request.GET.get("period", "all")
    if period not in {"7d", "30d", "90d", "all"}:
        period = "all"
    category_slug = (request.GET.get("category") or "").strip()
    report = _build_report_data(period=period, category_slug=category_slug)

    today_str = timezone.localdate().isoformat()
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = (
        f'attachment; filename="bisdak-basics-report-{today_str}.csv"'
    )
    writer = csv.writer(response)
    writer.writerow(
        [
            "Lesson",
            "Category",
            "Started Learners",
            "Completed Learners",
            "Completion Rate (%)",
            "Quiz Average (%)",
            "Quiz Attempts",
        ]
    )
    for row in report["lesson_rows"]:
        writer.writerow(
            [
                _csv_safe(row["title"]),
                _csv_safe(row["category"]),
                row["started"],
                row["completed"],
                row["completion_rate"],
                row["quiz_avg"] if row["quiz_has_data"] else "",
                row["quiz_attempts"],
            ]
        )
    writer.writerow([])
    writer.writerow(["Summary Metric", "Value"])
    writer.writerow(["Period", period])
    writer.writerow(["Registered Learners", report["learner_count"]])
    writer.writerow(["Overall Lesson Completion (%)", report["overall_completion"]])
    writer.writerow(
        [
            "Overall Quiz Average (%)",
            report["overall_quiz_avg"] if report["overall_quiz_avg"] is not None else "",
        ]
    )
    writer.writerow(["Total Quiz Attempts", report["total_quiz_attempts"]])
    writer.writerow(["Published Phrases", report["phrase_count"]])
    writer.writerow(["Pending Phrase Requests", report["pending_requests_count"]])
    writer.writerow(["Open Feedback", report["open_feedback_count"]])
    return response
