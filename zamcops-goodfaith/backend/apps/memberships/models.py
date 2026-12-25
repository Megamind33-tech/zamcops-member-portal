from datetime import date
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from apps.zcore.identifiers import clean_ipi
from apps.zcore.storage import private_storage
from apps.zcore.uploads import validator_for

from .normalize import identity_hash, normalize_name, normalize_phone


class Category(models.TextChoices):
    COMPOSER = "COMPOSER", "Composer"
    AUTHOR = "AUTHOR", "Author"
    PUBLISHER = "PUBLISHER", "Music Publisher"


CATEGORY_PREFIX = {"COMPOSER": "C", "AUTHOR": "A", "PUBLISHER": "P"}


class SongDiscount(models.Model):
    """Money off for an artist who registers many songs of their profile at once. None exist until a super administrator adds one."""

    min_songs = models.PositiveSmallIntegerField(unique=True)
    percent = models.DecimalField(max_digits=4, decimal_places=1)

    class Meta:
        ordering = ["min_songs"]

    def __str__(self):
        return f"{self.percent}% from {self.min_songs} songs"


class TariffNotConfigured(Exception):
    pass


class Tariff(models.Model):
    """What ZAMCOPS charges. Configurable by staff; each payment copies the
    amount it was charged, so changing a tariff never rewrites history."""

    class Kind(models.TextChoices):
        MEMBERSHIP_FIRST = "MEMBERSHIP_FIRST", "First registration"
        MEMBERSHIP_RENEWAL = "MEMBERSHIP_RENEWAL", "Annual renewal"
        CATALOGUE_BLOCK = "CATALOGUE_BLOCK", "Publisher catalogue (per block of songs)"
        ISWC_SERVICE = "ISWC_SERVICE", "ISWC service charge"
        ACTIVATION = "ACTIVATION", "Activation fee (members added by ZAMCOPS staff)"

    kind = models.CharField(max_length=24, choices=Kind.choices)
    category = models.CharField(max_length=12, choices=Category.choices, blank=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    block_size = models.PositiveIntegerField(default=1, help_text="Songs covered by one charge (catalogue only).")
    currency = models.CharField(max_length=3, default="ZMW")
    active = models.BooleanField(default=True)
    effective_from = models.DateField(default=date(2026, 1, 1))
    note = models.CharField(max_length=240, blank=True)

    class Meta:
        ordering = ["kind", "category", "-effective_from"]

    def __str__(self):
        scope = f" · {self.get_category_display()}" if self.category else ""
        return f"{self.get_kind_display()}{scope}: {self.currency} {self.amount}"

    @classmethod
    def current(cls, kind: str, category: str = "") -> "Tariff":
        today = timezone.localdate()
        t = (
            cls.objects.filter(kind=kind, category=category, active=True, effective_from__lte=today)
            .order_by("-effective_from", "-id")
            .first()
        )
        if not t:
            raise TariffNotConfigured(f"No active tariff for {kind} {category}".strip())
        return t

    @classmethod
    def is_enabled(cls, kind: str, category: str = "") -> bool:
        try:
            return cls.current(kind, category).amount > 0
        except TariffNotConfigured:
            return False


class Member(models.Model):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft (incomplete)"
        PENDING_PAYMENT = "PENDING_PAYMENT", "Awaiting payment"
        SUBMITTED = "SUBMITTED", "Submitted for review"
        ACTIVE = "ACTIVE", "Active"
        REJECTED = "REJECTED", "Rejected"
        LAPSED = "LAPSED", "Lapsed"
        SUSPENDED = "SUSPENDED", "Suspended"
        DECEASED = "DECEASED", "Deceased (estate)"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="member")
    category = models.CharField(max_length=12, choices=Category.choices)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DRAFT, db_index=True)
    member_number = models.CharField(max_length=20, unique=True, null=True, blank=True)

    # Identity — a person, or the legal entity for a publisher
    legal_name = models.CharField(max_length=200)
    stage_name = models.CharField(max_length=200, blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    nationality = models.CharField(max_length=80, blank=True)
    national_id_type = models.CharField(max_length=20, blank=True, choices=[("NRC", "NRC"), ("PASSPORT", "Passport"), ("OTHER", "Other")])
    national_id_number = models.CharField(max_length=60, blank=True)
    phone = models.CharField(max_length=20)
    email = models.EmailField()
    physical_address = models.TextField(blank=True)
    postal_address = models.TextField(blank=True)
    biography = models.TextField(blank=True)
    photo = models.FileField(storage=private_storage, upload_to="photos/", blank=True, validators=[validator_for("image")])
    signature = models.FileField(storage=private_storage, upload_to="signatures/", blank=True, validators=[validator_for("image")])
    ipi_number = models.CharField("IPI name number", max_length=11, blank=True)
    ipi_issued_at = models.DateTimeField(null=True, blank=True, help_text="When ZAMCOPS issued the IPI number.")
    ipi_issued_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    # Author-specific
    author_category = models.CharField(
        max_length=20, blank=True, choices=[("LYRICIST", "Lyricist"), ("POET", "Poet"), ("LIBRETTIST", "Librettist"), ("OTHER", "Other literary contribution")]
    )
    contribution_notes = models.TextField(blank=True)

    # Publisher-specific
    is_legal_entity = models.BooleanField(default=False)
    legacy_import = models.BooleanField(default=False, help_text="Added from a staff CSV import; becomes active only after the activation fee is paid and staff activate them.")
    registration_number = models.CharField(max_length=60, blank=True)
    contact_person = models.CharField(max_length=160, blank=True)
    publisher_identifier = models.CharField(max_length=60, blank=True, help_text="Existing society/publisher identifier, if any.")

    # Consent
    privacy_consent_at = models.DateTimeField(null=True, blank=True)
    privacy_notice_version = models.CharField(max_length=20, blank=True)

    # Duplicate prevention (derived, indexed)
    identity_hash = models.CharField(max_length=64, blank=True, db_index=True)
    phone_normalized = models.CharField(max_length=20, blank=True, db_index=True)
    name_key = models.CharField(max_length=200, blank=True, db_index=True)
    duplicate_flag = models.TextField(blank=True, help_text="Set when another member looks like the same person.")

    # Lifecycle
    created_at = models.DateTimeField(auto_now_add=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(blank=True)
    registered_on = models.DateField(null=True, blank=True)
    expires_on = models.DateField(null=True, blank=True)

    # Registration paywall. A member is only a member once the fee is paid AND a first work is approved, within the window.
    existing_member = models.BooleanField(default=False, help_text="Was already on the ZAMCOPS register (or added by staff): pays the existing-member rate.")
    registration_deadline = models.DateField(null=True, blank=True, help_text="Last day to complete registration; after it an unfinished registration lapses and the fee is forfeited.")
    fee_paid_at = models.DateTimeField(null=True, blank=True, help_text="When a provider-verified registration/activation fee was received. Non-refundable.")
    confirmed_at = models.DateTimeField(null=True, blank=True, help_text="When the member's first work was approved. Until then they are not a member.")

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["identity_hash"], condition=~models.Q(identity_hash=""), name="uniq_member_identity"),
            models.UniqueConstraint(fields=["phone_normalized"], condition=~models.Q(phone_normalized=""), name="uniq_member_phone"),
            models.UniqueConstraint(models.functions.Lower("email"), name="uniq_member_email_ci"),
        ]

    def __str__(self):
        return f"{self.member_number or 'unnumbered'} — {self.legal_name}"

    @property
    def is_publisher(self):
        return self.category == Category.PUBLISHER

    @property
    def display_name(self):
        return self.stage_name or self.legal_name

    def clean(self):
        if self.ipi_number:
            self.ipi_number = clean_ipi(self.ipi_number)

    @property
    def is_member(self) -> bool:
        """Fee paid, first work approved, and registration not lapsed."""
        return bool(self.fee_paid_at and self.confirmed_at and self.status == self.Status.ACTIVE)

    @property
    def needs_id_back(self) -> bool:
        """An NRC has two sides. A passport is one page."""
        return not self.is_publisher and self.national_id_type not in {"PASSPORT", "OTHER"} and not self.documents.filter(doc_type="ID_BACK").exists()

    @property
    def is_applicant(self) -> bool:
        """Has paid to join and is sending in works; the first approved one makes them a candidate."""
        return self.status == self.Status.SUBMITTED and bool(self.fee_paid_at)

    @property
    def full_member_on(self) -> date | None:
        """The day a candidate becomes a full member. Members already on the ZAMCOPS register when the portal opened are full members."""
        from .services import add_months

        return add_months(self.registered_on, settings.CANDIDATE_YEARS * 12) if self.is_member and self.registered_on and not self.existing_member else None

    @property
    def from_wipo(self) -> bool:
        """Imported from the ZAMCOPS register in WIPO Connect, not registered through the portal: they are a member already."""
        return self.legacy_import and self.wipo_names.filter(match="CONFIRMED").exists()

    @property
    def standing(self) -> str:
        """What this person is to ZAMCOPS: Applicant, Candidate or Full member; otherwise the plain status.
        Someone imported from WIPO Connect is always a full member, never an applicant.
        A candidate has everything a full member has, except voting and standing in ZAMCOPS elections."""
        if self.status in {self.Status.PENDING_PAYMENT, self.Status.ACTIVE} and self.from_wipo:
            return "Full member" if self.fee_paid_at else "Full member, fee not paid"
        if self.is_applicant or (self.status == self.Status.ACTIVE and not self.confirmed_at):
            return "Applicant"
        if self.is_member:
            day = self.full_member_on
            return "Candidate" if day and day > timezone.localdate() else "Full member"
        return self.get_status_display()

    def save(self, *args, **kwargs):
        if self._state.adding and not self.registration_deadline:
            from .services import add_months

            self.registration_deadline = add_months(timezone.localdate(), settings.REGISTRATION_WINDOW_MONTHS)
        self.email = (self.email or "").strip().lower()
        self.phone_normalized = normalize_phone(self.phone)
        self.name_key = normalize_name(self.legal_name)
        self.identity_hash = identity_hash(self.national_id_type or "ID", self.national_id_number) if self.national_id_number else ""
        super().save(*args, **kwargs)


class MembershipPeriod(models.Model):
    """One paid year of membership. History is kept; nothing is overwritten."""

    member = models.ForeignKey(Member, on_delete=models.CASCADE, related_name="periods")
    starts_on = models.DateField()
    ends_on = models.DateField()
    payment = models.OneToOneField("payments.Payment", null=True, blank=True, on_delete=models.SET_NULL, related_name="period")
    is_renewal = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-ends_on"]


class MemberDocument(models.Model):
    class DocType(models.TextChoices):
        ID = "ID", "NRC front, or passport"
        ID_BACK = "ID_BACK", "NRC back"
        ADDRESS = "ADDRESS", "Proof of address"
        BUSINESS_REG = "BUSINESS_REG", "Business registration"
        PUBLISHING_AGREEMENT = "PUBLISHING_AGREEMENT", "Publishing agreement"
        MANDATE = "MANDATE", "Rights administration mandate"
        OWNERSHIP = "OWNERSHIP", "Ownership documentation"
        OTHER = "OTHER", "Other supporting document"

    class Review(models.TextChoices):
        PENDING = "PENDING", "Not yet checked"
        VERIFIED = "VERIFIED", "Verified"
        REJECTED = "REJECTED", "Rejected"

    member = models.ForeignKey(Member, on_delete=models.CASCADE, related_name="documents")
    doc_type = models.CharField(max_length=24, choices=DocType.choices)
    file = models.FileField(storage=private_storage, upload_to="member_docs/", validators=[validator_for("document")])
    description = models.CharField(max_length=200, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    review = models.CharField(max_length=10, choices=Review.choices, default=Review.PENDING)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.get_doc_type_display()} — {self.member}"


class Representative(models.Model):
    """A publisher's director or authorised representative."""

    member = models.ForeignKey(Member, on_delete=models.CASCADE, related_name="representatives")
    full_name = models.CharField(max_length=160)
    position = models.CharField(max_length=100, blank=True)
    national_id_number = models.CharField(max_length=60, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    is_authorised_signatory = models.BooleanField(default=False)

    def __str__(self):
        return self.full_name


class OfficialSignature(models.Model):
    """The Society's reusable signatures (transparent PNG data URLs), applied when documents are generated: the Board Secretary signs letters
    of clearance and certificates and counter-signs Deeds of Assignment. Uploaded by a super administrator only; never exposed to members."""

    class Office(models.TextChoices):
        GENERAL_MANAGER = "GENERAL_MANAGER", "General Manager"
        BOARD_SECRETARY = "BOARD_SECRETARY", "Board Secretary"

    office = models.CharField(max_length=20, choices=Office.choices, unique=True)
    officer_name = models.CharField(max_length=120)
    officer_title = models.CharField(max_length=120, blank=True)
    image = models.TextField()
    updated_by = models.CharField(max_length=160, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.get_office_display()} — {self.officer_name}"

    @classmethod
    def get(cls, office: str):
        return cls.objects.filter(office=office).first()


class Estate(models.Model):
    """A member who has died. Their rights pass to the heirs below; their royalties are paid to the heirs."""

    member = models.OneToOneField(Member, on_delete=models.PROTECT, related_name="estate")
    date_of_death = models.DateField()
    death_certificate = models.FileField(storage=private_storage, upload_to="estates/", validators=[validator_for("document")])
    letters_of_administration = models.FileField(storage=private_storage, upload_to="estates/", blank=True, validators=[validator_for("document")],
                                                 help_text="Court letters of administration or probate naming the executor.")
    executor_name = models.CharField(max_length=200, blank=True)
    executor_phone = models.CharField(max_length=20, blank=True)
    notes = models.TextField(blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    recorded_at = models.DateTimeField(auto_now_add=True)
    rights_passed_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"Estate of {self.member.legal_name}"


class Heir(models.Model):
    """One person who inherits part of a deceased member's rights and royalties."""

    estate = models.ForeignKey(Estate, on_delete=models.CASCADE, related_name="heirs")
    name = models.CharField(max_length=200)
    relationship = models.CharField(max_length=60)
    share = models.DecimalField(max_digits=5, decimal_places=2)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    national_id_number = models.CharField(max_length=60, blank=True)
    proof = models.FileField(storage=private_storage, upload_to="estates/", blank=True, validators=[validator_for("document")])
    party = models.ForeignKey("repertoire.Party", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    member = models.ForeignKey(Member, null=True, blank=True, on_delete=models.SET_NULL, related_name="heir_of",
                               help_text="The heir's own portal account, which manages this estate.")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-share", "name"]

    def __str__(self):
        return f"{self.name} ({self.share}%)"
