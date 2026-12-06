from django.db import migrations


def seed_presentation_practice_data(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    LessonCategory = apps.get_model("core", "LessonCategory")
    Lesson = apps.get_model("core", "Lesson")
    Quiz = apps.get_model("core", "Quiz")
    QuizQuestion = apps.get_model("core", "QuizQuestion")
    GrammarExercise = apps.get_model("core", "GrammarExercise")

    author = User.objects.filter(role="ADMIN").order_by("id").first()
    if author is None:
        return

    extra_quizzes = [
        {
            "lesson_slug": "greetings",
            "quiz_slug": "greetings-quick-practice-test",
            "title": "Greetings Quick Practice Test",
            "description": "Extra everyday Cebuano courtesy, introductions, and well-wishing practice.",
            "pass_score": 70,
            "xp_reward": 25,
            "questions": [
                (
                    'What does "Salamat kaayo!" mean?',
                    "Thank you very much!",
                    "Good morning!",
                    "Where are you going?",
                    "How much is this?",
                    "A",
                    '"Kaayo" means "very", so "Salamat kaayo!" expresses warm gratitude.',
                ),
                (
                    'How do you reply "You\'re welcome." after someone thanks you?',
                    "Palihog.",
                    "Walay sapayan.",
                    "Maayong gabii!",
                    "Lugar lang!",
                    "B",
                    '"Walay sapayan." is the friendly Cebuano way to say "You\'re welcome."',
                ),
                (
                    'What does "Amping!" mean when saying goodbye?',
                    "Come inside!",
                    "Eat well!",
                    "Take care!",
                    "Wait a moment!",
                    "C",
                    '"Amping!" is a warm everyday farewell meaning "Take care!"',
                ),
                (
                    'Which phrase introduces yourself with "I am..."?',
                    "Kumusta ka?",
                    "Asa ka?",
                    "Unsay ngalan?",
                    "Ako si...",
                    "D",
                    'Use "Ako si..." followed by your name to say "I am..." in Cebuano.',
                ),
                (
                    'Which greeting fits right around lunchtime (noon)?',
                    "Maayong udto!",
                    "Maayong buntag!",
                    "Maayong gabii!",
                    "Maayo ra ko.",
                    "A",
                    '"Udto" means noon, so "Maayong udto!" means Good noon!',
                ),
            ],
        },
        {
            "lesson_slug": "ordering-food",
            "quiz_slug": "everyday-cebuano-mixed-review",
            "title": "Everyday Cebuano Mixed Review",
            "description": "Mixed practice test combining greetings, polite requests, and dining phrases.",
            "pass_score": 70,
            "xp_reward": 30,
            "questions": [
                (
                    'Which word do you add to sound polite when asking for something?',
                    "Lami",
                    "Palihog",
                    "Diri",
                    "Buntag",
                    "B",
                    '"Palihog" means "please" and works at the start or end of a request.',
                ),
                (
                    'How do you ask a server "What is delicious here?"',
                    "Kumusta ka?",
                    "Tagpila ni?",
                    "Unsay lami diri?",
                    "Asa ang kasilyas?",
                    "C",
                    '"Unsay lami diri?" asks for the best or tastiest dish available.',
                ),
                (
                    'What does "Kumusta ka?" ask?',
                    "How are you?",
                    "How much is the bill?",
                    "Where is the table?",
                    "What is your order?",
                    "A",
                    '"Kumusta ka?" is the standard greeting for asking how someone is doing.',
                ),
                (
                    'When you are ready to pay at an eatery, which word means "the bill"?',
                    "Tubig",
                    "Salamat",
                    "Hapon",
                    "Bayranan",
                    "D",
                    'Say "Palihog ko sa bayranan." to ask for the bill politely.',
                ),
                (
                    'What does "Kini lang akoa." mean when pointing at food?',
                    "Do you have water?",
                    "Just this one for me.",
                    "Turn left here.",
                    "Good afternoon!",
                    "B",
                    '"Kini" means this, so "Kini lang akoa." means "Just this one for me."',
                ),
            ],
        },
    ]

    for qdata in extra_quizzes:
        lesson = Lesson.objects.filter(slug=qdata["lesson_slug"]).first()
        if not lesson:
            continue
        quiz, created = Quiz.objects.get_or_create(
            slug=qdata["quiz_slug"],
            defaults={
                "lesson": lesson,
                "title": qdata["title"],
                "description": qdata["description"],
                "pass_score": qdata["pass_score"],
                "xp_reward": qdata["xp_reward"],
                "is_published": True,
                "created_by": author,
            },
        )
        if created or not QuizQuestion.objects.filter(quiz=quiz).exists():
            for idx, (prompt, a, b, c, d, correct, explanation) in enumerate(
                qdata["questions"], start=1
            ):
                QuizQuestion.objects.get_or_create(
                    quiz=quiz,
                    position=idx,
                    defaults={
                        "prompt": prompt,
                        "option_a": a,
                        "option_b": b,
                        "option_c": c,
                        "option_d": d,
                        "correct_answer": correct,
                        "explanation": explanation,
                    },
                )

    extra_grammar = [
        {
            "slug": "greeting-word-order-kumusta-ka",
            "title": "Asking how someone is",
            "category_slug": "greetings",
            "lesson_slug": "greetings",
            "exercise_type": "WORD_ORDER",
            "difficulty": "BEGINNER",
            "prompt": 'Arrange the two words to ask "How are you?": "ka / Kumusta"',
            "correct_answer": "Kumusta ka",
            "explanation": '"Kumusta ka?" places the greeting first followed by the pronoun "ka" (you).',
            "position": 7,
        },
        {
            "slug": "afternoon-greeting-maayong-hapon",
            "title": "Afternoon greeting pattern",
            "category_slug": "greetings",
            "lesson_slug": "greetings",
            "exercise_type": "COMPLETE_PHRASE",
            "difficulty": "BEGINNER",
            "prompt": 'Complete "Good afternoon!": "Maayong ______!"',
            "correct_answer": "hapon",
            "explanation": '"Hapon" means afternoon, so "Maayong hapon!" means Good afternoon.',
            "position": 8,
        },
        {
            "slug": "asking-recommendations-unsay",
            "title": "Asking what is good with Unsay",
            "category_slug": "ordering-food",
            "lesson_slug": "ordering-food",
            "exercise_type": "PARTICLE",
            "difficulty": "BEGINNER",
            "prompt": 'Fill in the question word for "What is delicious here?": "______ lami diri?"',
            "correct_answer": "Unsay",
            "explanation": '"Unsay" (from "Unsa ang") means "What is" when asking for recommendations.',
            "position": 9,
        },
        {
            "slug": "complimenting-food-lami-kaayo",
            "title": "Complimenting a meal",
            "category_slug": "ordering-food",
            "lesson_slug": "ordering-food",
            "exercise_type": "TRANSLATE",
            "difficulty": "BEGINNER",
            "prompt": 'Translate into Cebuano: "Very delicious, thank you!"',
            "correct_answer": "Lami kaayo, salamat!",
            "explanation": '"Lami kaayo" means "very delicious", followed by "salamat" (thank you).',
            "position": 10,
        },
    ]

    for gdata in extra_grammar:
        category = LessonCategory.objects.filter(slug=gdata["category_slug"]).first()
        if not category:
            continue
        lesson = Lesson.objects.filter(slug=gdata["lesson_slug"]).first()
        GrammarExercise.objects.get_or_create(
            slug=gdata["slug"],
            defaults={
                "title": gdata["title"],
                "category": category,
                "lesson": lesson,
                "exercise_type": gdata["exercise_type"],
                "difficulty": gdata["difficulty"],
                "prompt": gdata["prompt"],
                "correct_answer": gdata["correct_answer"],
                "explanation": gdata["explanation"],
                "position": gdata["position"],
                "is_published": True,
                "created_by": author,
            },
        )


def unseed_presentation_practice_data(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0009_seed_quizzes_and_grammar"),
    ]

    operations = [
        migrations.RunPython(
            seed_presentation_practice_data,
            unseed_presentation_practice_data,
        ),
    ]
