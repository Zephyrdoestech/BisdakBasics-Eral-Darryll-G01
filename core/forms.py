import os

from django import forms
from django.core.files.uploadedfile import UploadedFile
from django.forms import BaseInlineFormSet, inlineformset_factory
from django.utils.text import slugify

from .models import (
    Lesson,
    LessonPhrase,
    Phrase,
    PhraseCategory,
    PhraseRequest,
)


MAX_AUDIO_FILE_BYTES = 15 * 1024 * 1024
ALLOWED_AUDIO_EXTENSIONS = {".mp3", ".wav", ".ogg", ".m4a"}


def _validate_audio(audio):
    if not audio or not isinstance(audio, UploadedFile):
        return audio
    if audio.size == 0:
        raise forms.ValidationError("Uploaded audio file cannot be empty.")
    if audio.size > MAX_AUDIO_FILE_BYTES:
        raise forms.ValidationError("Audio files must be 15 MB or smaller.")
    _, ext = os.path.splitext(audio.name or "")
    if ext.lower() not in ALLOWED_AUDIO_EXTENSIONS:
        raise forms.ValidationError(
            "Unsupported audio format. Upload an MP3, WAV, OGG, or M4A file."
        )
    return audio


class LessonForm(forms.ModelForm):
    class Meta:
        model = Lesson
        fields = (
            "title",
            "category",
            "situation",
            "summary",
            "learning_objectives",
            "difficulty",
            "estimated_minutes",
            "cebuano_text",
            "english_translation",
            "notes",
            "audio",
            "checkpoint_question",
            "checkpoint_option_a",
            "checkpoint_option_b",
            "checkpoint_correct_answer",
            "position",
            "is_published",
        )
        widgets = {
            "cebuano_text": forms.Textarea(attrs={"rows": 6}),
            "english_translation": forms.Textarea(attrs={"rows": 6}),
            "notes": forms.Textarea(attrs={"rows": 4}),
            "learning_objectives": forms.Textarea(attrs={"rows": 3}),
            "checkpoint_question": forms.Textarea(attrs={"rows": 2}),
        }

    def clean_estimated_minutes(self):
        minutes = self.cleaned_data.get("estimated_minutes")
        if minutes is None or minutes < 1 or minutes > 180:
            raise forms.ValidationError(
                "Estimated duration must be between 1 and 180 minutes."
            )
        return minutes

    def clean(self):
        cleaned_data = super().clean()
        checkpoint_fields = (
            "checkpoint_question",
            "checkpoint_option_a",
            "checkpoint_option_b",
            "checkpoint_correct_answer",
        )
        for field in ("checkpoint_question", "checkpoint_option_a", "checkpoint_option_b"):
            if field in cleaned_data and isinstance(cleaned_data[field], str):
                cleaned_data[field] = cleaned_data[field].strip()

        if any(cleaned_data.get(field) for field in checkpoint_fields):
            for field in checkpoint_fields:
                if not cleaned_data.get(field):
                    self.add_error(
                        field, "Complete all checkpoint fields or leave them blank."
                    )

        option_a = cleaned_data.get("checkpoint_option_a", "")
        option_b = cleaned_data.get("checkpoint_option_b", "")
        if option_a and option_b and option_a.casefold() == option_b.casefold():
            self.add_error(
                "checkpoint_option_b",
                "Checkpoint option B must be different from option A.",
            )
        return cleaned_data

    def clean_audio(self):
        return _validate_audio(self.cleaned_data.get("audio"))


class LessonPhraseForm(forms.ModelForm):
    class Meta:
        model = LessonPhrase
        fields = ("cebuano_text", "english_translation", "usage_note", "audio", "position")
        widgets = {
            "usage_note": forms.TextInput(),
        }

    def clean_audio(self):
        return _validate_audio(self.cleaned_data.get("audio"))


class BaseLessonPhraseFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        seen_phrases = set()
        for form in self.forms:
            if not form.cleaned_data or form.cleaned_data.get("DELETE"):
                continue
            cebuano_text = (form.cleaned_data.get("cebuano_text") or "").strip()
            if not cebuano_text:
                continue
            key = cebuano_text.casefold()
            if key in seen_phrases:
                form.add_error(
                    "cebuano_text",
                    "Duplicate phrase in this lesson. Each Cebuano phrase must be unique.",
                )
            else:
                seen_phrases.add(key)


LessonPhraseFormSet = inlineformset_factory(
    Lesson,
    LessonPhrase,
    form=LessonPhraseForm,
    formset=BaseLessonPhraseFormSet,
    extra=5,
    can_delete=True,
    max_num=20,
    validate_max=True,
)


class PhraseForm(forms.ModelForm):
    class Meta:
        model = Phrase
        fields = (
            "cebuano_text",
            "english_translation",
            "category",
            "situation",
            "pronunciation_note",
            "audio",
            "is_published",
        )
        widgets = {"pronunciation_note": forms.Textarea(attrs={"rows": 3})}

    def clean_audio(self):
        return _validate_audio(self.cleaned_data.get("audio"))

    def clean(self):
        cleaned_data = super().clean()
        category = cleaned_data.get("category")
        cebuano_text = (cleaned_data.get("cebuano_text") or "").strip()
        if category and cebuano_text:
            qs = Phrase.objects.filter(
                category=category,
                cebuano_text__iexact=cebuano_text,
            )
            if self.instance.pk:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                self.add_error(
                    "cebuano_text",
                    "This Cebuano phrase already exists in the selected category.",
                )
        return cleaned_data


class PhraseCategoryForm(forms.ModelForm):
    class Meta:
        model = PhraseCategory
        fields = ("name", "description")

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        if not name:
            raise forms.ValidationError("Enter a category name.")
        slug = slugify(name)
        if not slug:
            raise forms.ValidationError(
                "Category name must include letters or numbers."
            )
        qs = PhraseCategory.objects.all()
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.filter(name__iexact=name).exists():
            raise forms.ValidationError("A phrase category with this name already exists.")
        if qs.filter(slug=slug).exists():
            raise forms.ValidationError(
                "A phrase category with a conflicting URL name already exists. Choose a more distinct name."
            )
        return name


class PhraseSearchForm(forms.Form):
    q = forms.CharField(required=False, max_length=100, strip=True)


class PhraseRequestForm(forms.ModelForm):
    class Meta:
        model = PhraseRequest
        fields = ("requested_phrase", "english_translation", "requested_category", "situation")
        widgets = {
            "requested_phrase": forms.TextInput(attrs={"placeholder": "e.g. Can you help me?"}),
            "english_translation": forms.TextInput(attrs={"placeholder": "English meaning"}),
            "situation": forms.TextInput(attrs={"placeholder": "e.g. At a market"}),
        }

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_requested_phrase(self):
        phrase = " ".join(self.cleaned_data["requested_phrase"].split())
        if not phrase:
            raise forms.ValidationError("Enter the phrase you would like to request.")
        return phrase

    def clean_situation(self):
        situation = " ".join(self.cleaned_data["situation"].split())
        if not situation:
            raise forms.ValidationError("Describe the situation for this phrase.")
        return situation

    def clean(self):
        cleaned_data = super().clean()
        requested_phrase = cleaned_data.get("requested_phrase")
        if self.user and requested_phrase:
            if PhraseRequest.objects.filter(
                submitted_by=self.user,
                status=PhraseRequest.Status.PENDING,
                requested_phrase__iexact=requested_phrase,
            ).exists():
                self.add_error(
                    "requested_phrase",
                    "You already have a pending request for this phrase.",
                )
        return cleaned_data


class PhraseRequestReviewForm(forms.Form):
    decision = forms.ChoiceField(
        choices=(("APPROVED", "Approve and add phrase"), ("REJECTED", "Decline request"))
    )
    category = forms.ModelChoiceField(queryset=PhraseCategory.objects.none(), required=False)
    english_translation = forms.CharField(required=False, max_length=240)
    admin_note = forms.CharField(required=False, max_length=300)

    def __init__(self, *args, phrase_request=None, **kwargs):
        self.phrase_request = phrase_request
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = PhraseCategory.objects.only("id", "name")

    def clean(self):
        cleaned_data = super().clean()
        decision = cleaned_data.get("decision")
        category = cleaned_data.get("category")
        english_translation = (cleaned_data.get("english_translation") or "").strip()
        cleaned_data["english_translation"] = english_translation
        cleaned_data["admin_note"] = (cleaned_data.get("admin_note") or "").strip()

        if decision == "APPROVED":
            if not category:
                self.add_error("category", "Choose a category before approving this phrase.")
            if not english_translation:
                self.add_error(
                    "english_translation",
                    "Add an English translation before approving this phrase.",
                )
            if (
                category
                and self.phrase_request
                and Phrase.objects.filter(
                    category=category,
                    cebuano_text__iexact=self.phrase_request.requested_phrase.strip(),
                ).exists()
            ):
                self.add_error(
                    "category",
                    "This Cebuano phrase already exists in the selected category.",
                )
        return cleaned_data
