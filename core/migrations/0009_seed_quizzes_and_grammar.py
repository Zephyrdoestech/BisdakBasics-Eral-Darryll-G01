from django.db import migrations


def seed_quizzes_and_grammar(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    LessonCategory = apps.get_model("core", "LessonCategory")
    Lesson = apps.get_model("core", "Lesson")
    Quiz = apps.get_model("core", "Quiz")
    QuizQuestion = apps.get_model("core", "QuizQuestion")
    GrammarExercise = apps.get_model("core", "GrammarExercise")

    author = User.objects.filter(role="ADMIN").order_by("id").first()
    if author is None:
        return

    quizzes_data = [
        {
            "lesson_slug": "greetings",
            "quiz_slug": "greetings-confidence-check",
            "title": "Greetings Confidence Check",
            "description": "Check how well you can greet people at different times of day and ask how they are.",
            "pass_score": 70,
            "xp_reward": 25,
            "questions": [
                (
                    'What does "Maayong buntag!" mean?',
                    "Good morning!",
                    "Good evening!",
                    "How much is this?",
                    "Water, please.",
                    "A",
                    'Use "Maayong buntag!" before noon to wish someone a good morning.',
                ),
                (
                    'Which greeting should you use from early afternoon until sunset?',
                    "Maayong buntag!",
                    "Maayong hapon!",
                    "Maayong gabii!",
                    "Lugar lang!",
                    "B",
                    '"Hapon" means afternoon, so "Maayong hapon!" means Good afternoon.',
                ),
                (
                    'How do you ask "How are you?" in Cebuano?',
                    "Tagpila ni?",
                    "Asa ang kasilyas?",
                    "Kumusta ka?",
                    "Palihog.",
                    "C",
                    '"Kumusta ka?" is a warm, everyday way to ask someone how they are doing.',
                ),
                (
                    'What is a natural reply to "Kumusta ka?"',
                    "Maayo ra ko, salamat.",
                    "Unsay lami diri?",
                    "Naa moy sukli?",
                    "Kini lang akoa.",
                    "A",
                    '"Maayo ra ko, salamat." means "I am doing well, thank you."',
                ),
                (
                    'Which greeting is best when meeting someone at night?',
                    "Maayong buntag!",
                    "Maayong hapon!",
                    "Maayong gabii!",
                    "Daghang salamat!",
                    "C",
                    '"Gabii" means evening or night, so "Maayong gabii!" means Good evening.',
                ),
            ],
        },
        {
            "lesson_slug": "ordering-food",
            "quiz_slug": "ordering-food-confidence-check",
            "title": "Ordering Food Confidence Check",
            "description": "Practice polite ordering phrases, asking what is delicious, and asking for the bill.",
            "pass_score": 70,
            "xp_reward": 25,
            "questions": [
                (
                    'Which word makes a request polite like "please"?',
                    "Salamat",
                    "Palihog",
                    "Lami",
                    "Tubig",
                    "B",
                    'Use "Palihog" when making a polite request. "Salamat" means thank you.',
                ),
                (
                    'Which word means "water"?',
                    "Bayranan",
                    "Kini",
                    "Tubig",
                    "Sukli",
                    "C",
                    '"Tubig" means water. Say "Tubig, palihog." for "Water, please."',
                ),
                (
                    'What does "Unsay lami diri?" ask?',
                    "How much is this?",
                    "Where is the restroom?",
                    "What is delicious here?",
                    "Do you have change?",
                    "C",
                    '"Lami" means delicious, so "Unsay lami diri?" asks for recommendations.',
                ),
                (
                    'What should you say while pointing to the dish you want?',
                    "Kini lang akoa.",
                    "Layo ba diri?",
                    "Maayong gabii!",
                    "Pwede mohangyo?",
                    "A",
                    '"Kini lang akoa." means "Just this one for me."',
                ),
                (
                    'How do you ask for the bill when you finish eating?',
                    "Kumusta ka?",
                    "Palihog ko sa bayranan.",
                    "Asa ang kasilyas?",
                    "Diretso lang.",
                    "B",
                    '"Bayranan" refers to the bill, so "Palihog ko sa bayranan." asks for it politely.',
                ),
            ],
        },
        {
            "lesson_slug": "asking-for-directions",
            "quiz_slug": "asking-for-directions-confidence-check",
            "title": "Asking for Directions Confidence Check",
            "description": "Review location questions, left and right directions, and stopping a jeepney.",
            "pass_score": 70,
            "xp_reward": 25,
            "questions": [
                (
                    'What does "Asa ang kasilyas?" mean?',
                    "How much is this?",
                    "Where is the restroom?",
                    "Is it far from here?",
                    "Water, please.",
                    "B",
                    'Start location questions with "Asa ang..." followed by the place you need.',
                ),
                (
                    'How do you ask "Is it far from here?"',
                    "Layo ba diri?",
                    "Unsay lami diri?",
                    "Tagpila ni?",
                    "Maayo ra ko.",
                    "A",
                    '"Layo" means far; "Layo ba diri?" asks if a place is far from here.',
                ),
                (
                    'In "Diretso lang, dayon liko sa tuo," what does "tuo" mean?',
                    "Left",
                    "Straight",
                    "Right",
                    "Behind",
                    "C",
                    '"Tuo" means right, while "wala" means left.',
                ),
                (
                    'What do you say to ask a jeepney driver to pull over?',
                    "Daghang salamat!",
                    "Lugar lang!",
                    "Palihog ko.",
                    "Kumusta ka?",
                    "B",
                    '"Lugar lang!" is the standard friendly phrase to stop a jeepney.',
                ),
                (
                    'Which phrase asks "How do I get to the terminal?"',
                    "Unsaon pag-adto sa terminal?",
                    "Palit ko ani, palihog.",
                    "Naa moy sukli?",
                    "Maayong hapon!",
                    "A",
                    '"Unsaon pag-adto sa..." means "How do I get to..."',
                ),
            ],
        },
        {
            "lesson_slug": "market-transactions",
            "quiz_slug": "market-transactions-confidence-check",
            "title": "Market Transactions Confidence Check",
            "description": "Check your confidence asking prices, requesting change, and buying at the market.",
            "pass_score": 70,
            "xp_reward": 25,
            "questions": [
                (
                    'What does "Tagpila ni?" mean?',
                    "How much is this?",
                    "Where is the market?",
                    "What is delicious?",
                    "Good afternoon!",
                    "A",
                    '"Tagpila" asks the price per item, so "Tagpila ni?" means "How much is this?"',
                ),
                (
                    'How do you ask a vendor "Do you have change?"',
                    "Layo ba diri?",
                    "Naa moy sukli?",
                    "Asa ang kasilyas?",
                    "Kumusta ka?",
                    "B",
                    '"Sukli" means change; "Naa moy sukli?" asks if the seller has change.',
                ),
                (
                    'What does "Pwede mohangyo?" mean?',
                    "Can I ask for a discount?",
                    "May I have water?",
                    "Turn right here.",
                    "Thank you very much.",
                    "A",
                    '"Hangyo" means to bargain or ask for a lower price politely.',
                ),
                (
                    'Which phrase means "I would like to buy this, please."?',
                    "Lugar lang!",
                    "Maayo ra ko.",
                    "Palit ko ani, palihog.",
                    "Unsay lami diri?",
                    "C",
                    '"Palit" means buy, so "Palit ko ani, palihog." states what you want to purchase.',
                ),
                (
                    'How do you say "Thank you very much!" warmly?',
                    "Daghang salamat!",
                    "Maayong buntag!",
                    "Diretso lang.",
                    "Kini lang akoa.",
                    "A",
                    '"Daghan" means many/much; "Daghang salamat!" means Thank you very much!',
                ),
            ],
        },
    ]

    for qdata in quizzes_data:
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

    grammar_data = [
        {
            "slug": "polite-requests-with-palihog",
            "title": "Polite requests with palihog",
            "category_slug": "ordering-food",
            "lesson_slug": "ordering-food",
            "exercise_type": "COMPLETE_PHRASE",
            "difficulty": "BEGINNER",
            "prompt": 'Complete the polite request for water: "Tubig, ______."',
            "correct_answer": "palihog",
            "explanation": '"Palihog" means "please" and softens requests at restaurants or shops.',
            "position": 1,
        },
        {
            "slug": "asking-where-with-asa-ang",
            "title": "Asking where with Asa ang",
            "category_slug": "asking-for-directions",
            "lesson_slug": "asking-for-directions",
            "exercise_type": "PARTICLE",
            "difficulty": "BEGINNER",
            "prompt": 'Fill in the question word for "Where is the restroom?": "______ ang kasilyas?"',
            "correct_answer": "Asa",
            "explanation": 'Start location questions with "Asa ang..." followed by the place you are looking for.',
            "position": 2,
        },
        {
            "slug": "asking-prices-with-tagpila",
            "title": "Asking prices with Tagpila",
            "category_slug": "market-transactions",
            "lesson_slug": "market-transactions",
            "exercise_type": "TRANSLATE",
            "difficulty": "BEGINNER",
            "prompt": 'Translate into Cebuano: "How much is this?"',
            "correct_answer": "Tagpila ni?",
            "explanation": '"Tagpila" asks for the price of an item, and "ni" means "this".',
            "position": 3,
        },
        {
            "slug": "morning-greeting-maayong-buntag",
            "title": "Morning greeting pattern",
            "category_slug": "greetings",
            "lesson_slug": "greetings",
            "exercise_type": "TRANSLATE",
            "difficulty": "BEGINNER",
            "prompt": 'Translate into Cebuano: "Good morning!"',
            "correct_answer": "Maayong buntag!",
            "explanation": 'Cebuano greetings pair "Maayong" (good) with the time of day such as "buntag" (morning).',
            "position": 4,
        },
        {
            "slug": "warm-gratitude-daghang-salamat",
            "title": "Expressing warm gratitude",
            "category_slug": "market-transactions",
            "lesson_slug": "market-transactions",
            "exercise_type": "COMPLETE_PHRASE",
            "difficulty": "BEGINNER",
            "prompt": 'Complete "Thank you very much!": "______ salamat!"',
            "correct_answer": "Daghang",
            "explanation": '"Daghan" means many or much; adding the linker "-ng" forms "Daghang salamat!"',
            "position": 5,
        },
        {
            "slug": "stopping-a-jeepney-lugar-lang",
            "title": "Stopping a ride politely",
            "category_slug": "asking-for-directions",
            "lesson_slug": "asking-for-directions",
            "exercise_type": "WORD_ORDER",
            "difficulty": "BEGINNER",
            "prompt": 'Arrange the two words to tell a jeepney driver to pull over: "lang / Lugar"',
            "correct_answer": "Lugar lang",
            "explanation": '"Lugar lang!" tells the driver to stop at your spot.',
            "position": 6,
        },
    ]

    for gdata in grammar_data:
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


def unseed_quizzes_and_grammar(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0008_quizzes_grammar_feedback"),
    ]

    operations = [
        migrations.RunPython(seed_quizzes_and_grammar, unseed_quizzes_and_grammar),
    ]
