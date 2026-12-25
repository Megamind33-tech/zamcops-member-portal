from decimal import Decimal

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from apps.accounts.models import User
from apps.memberships.models import Category, Member, MemberDocument, Representative
from apps.memberships.normalize import normalize_phone
from apps.repertoire.models import (CatalogueSubmission, Contribution, RecordingReference, RightsClaim, Work,
                                    WorkDocument)


class RegisterSerializer(serializers.Serializer):
    category = serializers.ChoiceField(choices=Category.choices)
    legal_name = serializers.CharField(max_length=200)
    email = serializers.EmailField()
    phone = serializers.CharField(max_length=20)
    password = serializers.CharField(write_only=True, min_length=10)
    consent = serializers.BooleanField()

    def validate_email(self, v):
        v = v.strip().lower()
        known = Member.objects.select_related("user").filter(email__iexact=v).first()
        if known and known.legacy_import and not known.user.has_usable_password():
            raise serializers.ValidationError("ZAMCOPS has already added you to the register. Use “Claim your account” with your email and mobile number — your details and application form will be filled in for you.")
        if known or User.objects.filter(email__iexact=v).exists():
            # Say who they are to, never what we hold: no personal details are shown before sign-in.
            raise serializers.ValidationError("This email already has a ZAMCOPS account. Sign in to continue — your details and application form are filled in for you.")
        return v

    def validate_phone(self, v):
        n = normalize_phone(v)
        if len(n) < 12:
            raise serializers.ValidationError("Enter a valid Zambian mobile number.")
        if Member.objects.filter(phone_normalized=n).exists():
            raise serializers.ValidationError("This number is already registered.")
        return v

    def validate_consent(self, v):
        if not v:
            raise serializers.ValidationError("You need to agree to continue.")
        return v

    def validate(self, d):
        try:
            validate_password(d["password"])
        except DjangoValidationError as e:
            raise serializers.ValidationError({"password": list(e.messages)})
        return d


# IPI numbers are issued by ZAMCOPS staff (see staff_member_ipi); a member can never set their own.
COMMON = ["legal_name", "stage_name", "phone", "physical_address", "postal_address", "nationality", "biography"]
PERSON = ["date_of_birth", "national_id_type", "national_id_number"]
AUTHOR = ["author_category", "contribution_notes"]
PUBLISHER = ["registration_number", "is_legal_entity", "contact_person"]


def profile_fields(category):
    return COMMON + (PUBLISHER if category == Category.PUBLISHER else PERSON + (AUTHOR if category == Category.AUTHOR else []))


class MemberSerializer(serializers.ModelSerializer):
    category_label = serializers.CharField(source="get_category_display", read_only=True)
    status_label = serializers.CharField(source="standing", read_only=True)
    full_member_on = serializers.DateField(read_only=True)
    joined_on = serializers.SerializerMethodField()
    has_photo = serializers.SerializerMethodField()
    has_signature = serializers.SerializerMethodField()
    two_factor = serializers.BooleanField(source="user.is_2fa_enabled", read_only=True)

    def get_joined_on(self, obj):
        from apps.wipo.services import joined_on

        return joined_on([obj]).get(obj.pk)

    def get_has_signature(self, obj):
        return bool(obj.signature)

    def get_has_photo(self, obj):
        return bool(obj.photo)

    class Meta:
        model = Member
        fields = ["has_photo", "has_signature", "two_factor", "id", "category", "category_label", "status", "status_label", "member_number", "email", "registered_on", "joined_on", "expires_on",
                  "rejection_reason", "duplicate_flag", "legacy_import", "existing_member", "registration_deadline", "fee_paid_at", "confirmed_at", "full_member_on"] + sorted(set(COMMON + PERSON + AUTHOR + PUBLISHER)) + ["ipi_number", "ipi_issued_at"]
        read_only_fields = ["id", "category", "status", "member_number", "email", "registered_on", "expires_on", "rejection_reason", "duplicate_flag", "legacy_import", "existing_member", "registration_deadline", "fee_paid_at", "confirmed_at", "has_photo", "has_signature", "ipi_number", "ipi_issued_at"]

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        inst = self.instance
        if isinstance(inst, Member) and self.context.get("strict"):
            allowed = set(profile_fields(inst.category))
            for f in list(self.fields):
                if self.fields[f].read_only is False and f not in allowed:
                    self.fields[f].read_only = True

    def validate_ipi_number(self, v):
        from apps.zcore.identifiers import clean_ipi

        try:
            return clean_ipi(v)
        except DjangoValidationError as e:
            raise serializers.ValidationError(e.messages[0])

    def validate_phone(self, v):
        n = normalize_phone(v)
        if Member.objects.filter(phone_normalized=n).exclude(pk=self.instance.pk).exists():
            raise serializers.ValidationError("This number belongs to another member.")
        return v

    def validate(self, d):
        if "national_id_number" in d and d["national_id_number"]:
            from apps.memberships.normalize import identity_hash

            h = identity_hash(d.get("national_id_type") or self.instance.national_id_type or "ID", d["national_id_number"])
            if Member.objects.filter(identity_hash=h).exclude(pk=self.instance.pk).exists():
                raise serializers.ValidationError({"national_id_number": "A member with this ID already exists. Sign in to that account."})
        return d


class MemberDocumentSerializer(serializers.ModelSerializer):
    doc_type_label = serializers.CharField(source="get_doc_type_display", read_only=True)

    class Meta:
        model = MemberDocument
        fields = ["id", "doc_type", "doc_type_label", "file", "description", "uploaded_at", "review"]
        read_only_fields = ["id", "uploaded_at", "review"]
        extra_kwargs = {"file": {"write_only": True}}


class RepresentativeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Representative
        fields = ["id", "full_name", "position", "national_id_number", "phone", "email", "is_authorised_signatory"]


class WorkWriteSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=250)
    work_type = serializers.ChoiceField(choices=Work.WorkType.choices, default="SONG")
    language = serializers.CharField(max_length=60, required=False, allow_blank=True, default="")
    lyrics = serializers.CharField(required=False, allow_blank=True, default="")
    existing_cwr_reference = serializers.CharField(max_length=60, required=False, allow_blank=True, default="")
    alt_titles = serializers.ListField(child=serializers.CharField(max_length=250), required=False, default=list)
    on_behalf_of_party = serializers.IntegerField(required=False, allow_null=True, default=None)
    youtube_url = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


class ContributionWriteSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=200)
    ipi = serializers.CharField(max_length=14, required=False, allow_blank=True, default="")
    role = serializers.ChoiceField(choices=Contribution.Role.choices)

    def validate_ipi(self, v):
        from apps.zcore.identifiers import clean_ipi

        try:
            return clean_ipi(v)
        except DjangoValidationError as e:
            raise serializers.ValidationError(e.messages[0])


class ClaimWriteSerializer(serializers.Serializer):
    holder = serializers.CharField(max_length=200)
    kind = serializers.ChoiceField(choices=RightsClaim.Kind.choices)
    rights_category = serializers.ChoiceField(choices=RightsClaim.RightsCategory.choices, default="PERFORMING")
    percentage = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=Decimal("0.01"), max_value=Decimal("100"))
    territory = serializers.CharField(max_length=40, default="WORLD")
    effective_from = serializers.DateField(required=False, allow_null=True)
    effective_to = serializers.DateField(required=False, allow_null=True)
    agreement = serializers.PrimaryKeyRelatedField(queryset=WorkDocument.objects.all(), required=False, allow_null=True)


class WorkDocumentSerializer(serializers.ModelSerializer):
    class Meta:
        model = WorkDocument
        fields = ["id", "doc_type", "file", "description", "uploaded_at"]
        read_only_fields = ["id", "uploaded_at"]
        extra_kwargs = {"file": {"write_only": True}}


class RecordingSerializer(serializers.ModelSerializer):
    class Meta:
        model = RecordingReference
        fields = ["id", "file", "format", "duration_seconds", "uploaded_at"]
        read_only_fields = ["id", "format", "uploaded_at"]
        extra_kwargs = {"file": {"write_only": True}}


class CatalogueWriteSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=160)
