from django import forms
from django.contrib.auth.password_validation import validate_password

from core.identifiers import clean_ipi, clean_iswc
from core.models import User
from memberships.models import Member, MemberDocument, Representative
from memberships.normalize import normalize_phone
from repertoire.models import Contribution, RightsClaim, Work, WorkDocument, RecordingReference


class RegisterForm(forms.Form):
    """First step is deliberately short: who you are and how to reach you. The rest is
    completed (and can be saved and resumed) from the dashboard."""

    legal_name = forms.CharField(label="Full legal name", max_length=200)
    email = forms.EmailField()
    phone = forms.CharField(label="Mobile number", max_length=20, help_text="e.g. 097 123 4567")
    password = forms.CharField(widget=forms.PasswordInput, min_length=10, help_text="At least 10 characters.")
    consent = forms.BooleanField(
        label="I agree that ZAMCOPS may process my details to administer my membership (see the privacy notice link below).",
        error_messages={"required": "You need to agree to continue."},
    )

    def clean_email(self):
        e = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email=e).exists() or Member.objects.filter(email__iexact=e).exists():
            raise forms.ValidationError("An account with this email already exists. Sign in instead.")
        return e

    def clean_phone(self):
        raw = self.cleaned_data["phone"]
        n = normalize_phone(raw)
        if len(n) < 12:
            raise forms.ValidationError("Enter a valid Zambian mobile number.")
        if Member.objects.filter(phone_normalized=n).exists():
            raise forms.ValidationError("This number is already registered. Sign in, or contact ZAMCOPS if this is a mistake.")
        return raw

    def clean(self):
        d = super().clean()
        if d.get("password"):
            try:
                validate_password(d["password"])
            except forms.ValidationError as e:
                self.add_error("password", e)
        return d


class _Base(forms.ModelForm):
    def clean_ipi_number(self):
        v = self.cleaned_data.get("ipi_number", "")
        try:
            return clean_ipi(v)
        except Exception as e:
            raise forms.ValidationError(getattr(e, "messages", [str(e)])[0])

    def clean_phone(self):
        raw = self.cleaned_data["phone"]
        n = normalize_phone(raw)
        if Member.objects.filter(phone_normalized=n).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("This number belongs to another member.")
        return raw

    def clean_national_id_number(self):
        v = self.cleaned_data.get("national_id_number", "")
        if v:
            from memberships.normalize import identity_hash

            h = identity_hash(self.cleaned_data.get("national_id_type") or self.instance.national_id_type or "ID", v)
            if Member.objects.filter(identity_hash=h).exclude(pk=self.instance.pk).exists():
                raise forms.ValidationError("A member with this ID number already exists. If this is you, sign in to your existing account.")
        return v


class _DateInput(forms.DateInput):
    input_type = "date"


class PersonProfileForm(_Base):
    class Meta:
        model = Member
        fields = ["legal_name", "stage_name", "date_of_birth", "nationality", "national_id_type", "national_id_number",
                  "phone", "physical_address", "postal_address", "ipi_number", "biography", "photo", "signature"]
        widgets = {"date_of_birth": _DateInput(), "biography": forms.Textarea(attrs={"rows": 3}), "physical_address": forms.Textarea(attrs={"rows": 2}), "postal_address": forms.Textarea(attrs={"rows": 2})}
        labels = {"ipi_number": "IPI number (if you have one)", "signature": "Signature (image)"}

    def __init__(self, *a, author=False, **kw):
        super().__init__(*a, **kw)
        for f in ("national_id_type", "national_id_number", "date_of_birth", "physical_address"):
            self.fields[f].required = True
        if author:
            self.fields["author_category"] = forms.ChoiceField(choices=Member._meta.get_field("author_category").choices, label="Type of author")
            self.fields["contribution_notes"] = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}), required=False, label="Describe your literary contribution")
            self.instance_author = True

    def save(self, commit=True):
        m = super().save(commit=False)
        for f in ("author_category", "contribution_notes"):
            if f in self.cleaned_data:
                setattr(m, f, self.cleaned_data[f])
        if commit:
            m.save()
        return m


class PublisherProfileForm(_Base):
    class Meta:
        model = Member
        fields = ["legal_name", "stage_name", "registration_number", "is_legal_entity", "contact_person", "phone", "physical_address",
                  "postal_address", "publisher_identifier", "ipi_number", "biography"]
        labels = {"legal_name": "Registered company / publisher name", "stage_name": "Trading name", "registration_number": "Company registration number (PACRA)",
                  "is_legal_entity": "We are a registered legal entity", "publisher_identifier": "Existing publisher identifier (if any)", "biography": "About the company"}
        widgets = {"biography": forms.Textarea(attrs={"rows": 3}), "physical_address": forms.Textarea(attrs={"rows": 2}), "postal_address": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        for f in ("registration_number", "contact_person", "physical_address"):
            self.fields[f].required = True


class DocumentForm(forms.ModelForm):
    class Meta:
        model = MemberDocument
        fields = ["doc_type", "file", "description"]

    def __init__(self, *a, publisher=False, **kw):
        super().__init__(*a, **kw)
        allowed = ["BUSINESS_REG", "PUBLISHING_AGREEMENT", "MANDATE", "OWNERSHIP", "ID", "ADDRESS", "OTHER"] if publisher else ["ID", "ADDRESS", "OTHER"]
        self.fields["doc_type"].choices = [c for c in MemberDocument.DocType.choices if c[0] in allowed]


class RepresentativeForm(forms.ModelForm):
    class Meta:
        model = Representative
        fields = ["full_name", "position", "national_id_number", "phone", "email", "is_authorised_signatory"]


class WorkForm(forms.ModelForm):
    alt_titles = forms.CharField(required=False, label="Other titles", help_text="One per line.", widget=forms.Textarea(attrs={"rows": 2}))

    class Meta:
        model = Work
        fields = ["title", "work_type", "language", "lyrics", "existing_cwr_reference"]
        widgets = {"lyrics": forms.Textarea(attrs={"rows": 5})}
        labels = {"existing_cwr_reference": "Work code from another society (if any)"}

    def __init__(self, *a, publisher=False, **kw):
        super().__init__(*a, **kw)
        if publisher:
            self.fields["on_behalf_of"] = forms.CharField(required=False, label="Submitting on behalf of (rights holder's name)", help_text="Leave empty if the work is your own.")


class ContributionForm(forms.Form):
    name = forms.CharField(max_length=200, label="Name")
    ipi = forms.CharField(max_length=14, required=False, label="IPI number (optional)")
    role = forms.ChoiceField(choices=Contribution.Role.choices)

    def clean_ipi(self):
        try:
            return clean_ipi(self.cleaned_data.get("ipi", ""))
        except Exception as e:
            raise forms.ValidationError(getattr(e, "messages", [str(e)])[0])


class ClaimForm(forms.Form):
    holder = forms.CharField(max_length=200, label="Rights holder", help_text="Type a name already on this work, or a new one.")
    kind = forms.ChoiceField(choices=RightsClaim.Kind.choices, label="What is being declared")
    rights_category = forms.ChoiceField(choices=RightsClaim.RightsCategory.choices, label="Right")
    percentage = forms.DecimalField(min_value=0.01, max_value=100, decimal_places=2, label="Share %")
    territory = forms.CharField(max_length=40, initial="WORLD", help_text="WORLD, or a country code such as ZM.")


class WorkDocForm(forms.ModelForm):
    class Meta:
        model = WorkDocument
        fields = ["doc_type", "file", "description"]


class AudioForm(forms.ModelForm):
    class Meta:
        model = RecordingReference
        fields = ["file", "duration_seconds"]
        labels = {"file": "Audio reference file", "duration_seconds": "Length in seconds (optional)"}


class ISWCForm(forms.Form):
    iswc = forms.CharField(max_length=20, label="Existing ISWC")


class CatalogueForm(forms.Form):
    name = forms.CharField(max_length=160, label="Catalogue name", help_text="e.g. 2026 back catalogue")


class ImportForm(forms.Form):
    file = forms.FileField(label="Worklist (.csv or .xlsx)")
