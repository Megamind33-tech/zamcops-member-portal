from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from apps.zcore.identifiers import clean_ipi
from apps.zcore.storage import private_storage
from apps.zcore.uploads import validator_for
from apps.memberships.normalize import normalize_name

MEMBER_CATEGORIES = ("COMPOSER", "AUTHOR", "PUBLISHER")


class Party(models.Model):
    """Anyone who can appear on a work — a ZAMCOPS member or not. Non-members
    are first-class so a work can name a co-writer who has not joined yet."""

    name = models.CharField(max_length=200)
    name_key = models.CharField(max_length=200, db_index=True, editable=False)
    member = models.OneToOneField("memberships.Member", null=True, blank=True, on_delete=models.SET_NULL, related_name="party")
    ipi_number = models.CharField(max_length=11, blank=True)
    wipo_party_id = models.BigIntegerField(null=True, blank=True, unique=True, help_text="Their record on the ZAMCOPS register, when they have no portal account yet.")
    is_publisher = models.BooleanField(default=False)
    email = models.EmailField(blank=True)
    notes = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "parties"

    def __str__(self):
        return f"{self.name}{'' if self.member_id else ' (non-member)'}"

    def save(self, *args, **kwargs):
        self.name_key = normalize_name(self.name)
        if self.ipi_number:
            self.ipi_number = clean_ipi(self.ipi_number)
        super().save(*args, **kwargs)

    @property
    def is_member(self):
        return self.member_id is not None

    @property
    def on_register(self):
        """A ZAMCOPS rights owner who has not opened a portal account yet."""
        return self.wipo_party_id is not None and self.member_id is None


class RosterArtist(models.Model):
    """An artist a publisher represents. Works the publisher registers can be made on the artist's behalf.
    The artist may or may not be a ZAMCOPS member; adding them to a roster never makes them one."""

    publisher = models.ForeignKey("memberships.Member", on_delete=models.CASCADE, related_name="roster")
    party = models.ForeignKey(Party, on_delete=models.PROTECT, related_name="rosters")
    stage_name = models.CharField(max_length=200, blank=True)
    phone = models.CharField(max_length=40, blank=True)
    notes = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["party__name"]
        constraints = [models.UniqueConstraint(fields=["publisher", "party"], name="uniq_roster_artist")]

    def __str__(self):
        return f"{self.display_name} (roster of {self.publisher_id})"

    @property
    def display_name(self):
        return self.stage_name or self.party.name


class CatalogueSubmission(models.Model):
    """A publisher's batch of works. The fee is per block of 10 songs; each work
    inside still gets its own individual review."""

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        PENDING_PAYMENT = "PENDING_PAYMENT", "Awaiting payment"
        SUBMITTED = "SUBMITTED", "Paid & submitted"

    publisher = models.ForeignKey("memberships.Member", on_delete=models.PROTECT, related_name="catalogues")
    name = models.CharField(max_length=160)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DRAFT)
    created_at = models.DateTimeField(auto_now_add=True)
    submitted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} ({self.publisher})"

    @property
    def song_count(self):
        return self.works.count()

    @property
    def paid_total(self) -> Decimal:
        from django.db.models import Sum

        return self.payments.filter(status__in=["SUCCEEDED", "PARTIALLY_REFUNDED"]).aggregate(t=Sum("amount"))["t"] or Decimal("0.00")

    @property
    def fee_total(self) -> Decimal:
        from apps.memberships.tariffs import catalogue_fee

        return catalogue_fee(self.song_count)

    @property
    def fee_outstanding(self) -> Decimal:
        return max(self.fee_total - self.paid_total, Decimal("0.00"))


class Album(models.Model):
    """A release: a single or an album. What the songs share is given ONCE here, not per track. Each track is still
    its own Work with its own writers, shares and review. Priced per 10 songs, like a catalogue.

    ZAMCOPS needs a way to hear it: the link it was released on, a shared folder, or the recordings."""

    MAX_TRACKS = 100
    MAX_PROFILE_SONGS = 200

    member = models.ForeignKey("memberships.Member", on_delete=models.PROTECT, related_name="albums")
    title = models.CharField(max_length=250)
    artwork = models.ImageField(storage=private_storage, upload_to="album_art/", null=True, blank=True, editable=False)
    artwork_thumb = models.ImageField(storage=private_storage, upload_to="album_art_thumbs/", null=True, blank=True, editable=False)
    artwork_back = models.ImageField(storage=private_storage, upload_to="album_art_back/", null=True, blank=True, editable=False)
    receipt = models.FileField(storage=private_storage, upload_to="album_receipts/", null=True, blank=True, validators=[validator_for("document")])
    artist = models.CharField(max_length=200, blank=True, help_text="The name the release came out under.")
    release_url = models.URLField(max_length=500, blank=True, help_text="Where the release can be heard.")
    link_key = models.CharField(max_length=300, blank=True, db_index=True, editable=False)
    release_key = models.CharField(max_length=40, blank=True, db_index=True, editable=False, help_text="The release this was matched to, e.g. deezer:123.")
    songs_listed = models.PositiveSmallIntegerField(null=True, blank=True, editable=False, help_text="Songs the online shop lists for it.")
    credits = models.JSONField(default=dict, blank=True, help_text="What the member answered about everyone who helped to make the songs.")
    audio_url = models.URLField(max_length=500, blank=True, help_text="A shared folder with the recordings.")
    audio_asked_at = models.DateTimeField(null=True, blank=True, editable=False)
    songs_counted = models.PositiveSmallIntegerField(null=True, blank=True, editable=False, help_text="Songs an officer found, when some were missing. Opens the album for the rest.")
    created_at = models.DateTimeField(auto_now_add=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    declared_at = models.DateTimeField(null=True, blank=True, editable=False, help_text="When the member ticked that everything submitted is true and complete.")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.reference} · {self.title}"

    @property
    def reference(self):
        return f"ZA-{self.pk:06d}" if self.pk else "ZA-new"

    @property
    def is_profile(self) -> bool:
        """The songs of an artist's whole profile, sent and paid for together."""
        return self.release_key.startswith("artist:")

    @property
    def most_songs(self) -> int:
        return self.MAX_PROFILE_SONGS if self.is_profile else self.MAX_TRACKS

    @property
    def songs_missing(self) -> int:
        """Songs still to be added after an officer found more than were sent."""
        return max((self.songs_counted or 0) - self.tracks.count(), 0) if self.submitted_at else 0

    @property
    def open(self) -> bool:
        """Can songs be added or sent now?"""
        return not self.submitted_at or bool(self.songs_missing) or self.tracks.filter(status="DRAFT").exists()


class Work(models.Model):
    class WorkType(models.TextChoices):
        SONG = "SONG", "Song (music and lyrics)"
        INSTRUMENTAL = "INSTRUMENTAL", "Instrumental"
        LYRICS = "LYRICS", "Lyrics / literary work"
        ARRANGEMENT = "ARRANGEMENT", "Arrangement or adaptation"
        OTHER = "OTHER", "Other"

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        SUBMITTED = "SUBMITTED", "Submitted"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"
        IMPORTED = "IMPORTED", "Added by ZAMCOPS — awaiting owner activation"

    reference = models.CharField(max_length=16, unique=True, editable=False)
    title = models.CharField(max_length=250)
    title_key = models.CharField(max_length=250, db_index=True, editable=False)
    work_type = models.CharField(max_length=14, choices=WorkType.choices, default=WorkType.SONG)
    language = models.CharField(max_length=60, blank=True)
    lyrics = models.TextField(blank=True)
    youtube_url = models.URLField(max_length=300, blank=True, help_text="YouTube link to the song, so officers can hear it.")
    listen_url = models.URLField(max_length=300, blank=True, help_text="Where this one song can be heard.")
    shop_key = models.CharField(max_length=40, blank=True, db_index=True, editable=False, help_text="The song in an online shop, e.g. deezer:123.")
    performers = models.JSONField(default=list, blank=True, editable=False, help_text="Other artists the shop or the title names on it.")
    existing_cwr_reference = models.CharField(max_length=60, blank=True, help_text="Work code from another society, if any.")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT, db_index=True)
    submitted_by = models.ForeignKey("memberships.Member", on_delete=models.PROTECT, related_name="submitted_works")
    on_behalf_of = models.ForeignKey(Party, null=True, blank=True, on_delete=models.SET_NULL, related_name="+", help_text="Rights holder a publisher is submitting for.")
    catalogue = models.ForeignKey(CatalogueSubmission, null=True, blank=True, on_delete=models.SET_NULL, related_name="works")
    album = models.ForeignKey("Album", null=True, blank=True, on_delete=models.SET_NULL, related_name="tracks")
    duplicate_flag = models.TextField(blank=True)
    artwork = models.ImageField(storage=private_storage, upload_to="artwork/", null=True, blank=True, validators=[validator_for("image")])
    artwork_thumb = models.ImageField(storage=private_storage, upload_to="artwork_thumbs/", null=True, blank=True, editable=False)
    artwork_back = models.ImageField(storage=private_storage, upload_to="artwork_back/", null=True, blank=True, editable=False)
    ownership_override_note = models.TextField(blank=True, help_text="Set when an officer approves with incomplete ownership.")
    rejection_reason = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    declared_at = models.DateTimeField(null=True, blank=True, editable=False, help_text="When the member ticked that everything submitted is true and complete.")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.reference} · {self.title}"

    def save(self, *args, **kwargs):
        self.title_key = normalize_name(self.title)
        super().save(*args, **kwargs)

    # Covers and receipt: a track on an album inherits the album's, so they are only ever uploaded once.
    @property
    def has_front(self) -> bool:
        return bool(self.artwork_thumb or (self.album_id and self.album.artwork_thumb))

    @property
    def has_back(self) -> bool:
        return bool(self.artwork_back or (self.album_id and self.album.artwork_back))

    @property
    def has_receipt(self) -> bool:
        return self.documents.filter(doc_type="STUDIO_RECEIPT").exists() or bool(self.album_id and self.album.receipt)


class AlternativeTitle(models.Model):
    work = models.ForeignKey(Work, on_delete=models.CASCADE, related_name="alt_titles")
    title = models.CharField(max_length=250)
    note = models.CharField(max_length=120, blank=True)

    def __str__(self):
        return self.title


class WorkDocument(models.Model):
    class DocType(models.TextChoices):
        LYRICS = "LYRICS", "Lyric sheet"
        SCORE = "SCORE", "Score / lead sheet"
        AGREEMENT = "AGREEMENT", "Agreement / assignment"
        SPLIT_SHEET = "SPLIT_SHEET", "Split sheet"
        STUDIO_RECEIPT = "STUDIO_RECEIPT", "Studio receipt"
        OTHER = "OTHER", "Other"

    work = models.ForeignKey(Work, on_delete=models.CASCADE, related_name="documents")
    doc_type = models.CharField(max_length=14, choices=DocType.choices)
    file = models.FileField(storage=private_storage, upload_to="work_docs/", validators=[validator_for("document")])
    description = models.CharField(max_length=200, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.get_doc_type_display()} — {self.work.reference}"


class RecordingReference(models.Model):
    """An optional audio reference so officers can hear the work. This is NOT a
    master recording and says nothing about who owns one."""

    work = models.ForeignKey(Work, on_delete=models.CASCADE, related_name="recordings")
    file = models.FileField(storage=private_storage, upload_to="audio_refs/", validators=[validator_for("audio")])
    format = models.CharField(max_length=10, blank=True, editable=False)
    duration_seconds = models.PositiveIntegerField(null=True, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if self.file and not self.format:
            self.format = self.file.name.rsplit(".", 1)[-1].lower()[:10]
        super().save(*args, **kwargs)


class Contribution(models.Model):
    """WHO CREATED the work. Says nothing about who owns or administers it."""

    class Role(models.TextChoices):
        COMPOSER = "COMPOSER", "Composer (music)"
        AUTHOR = "AUTHOR", "Author (lyrics)"
        COMPOSER_AUTHOR = "COMPOSER_AUTHOR", "Composer and author"
        ARRANGER = "ARRANGER", "Arranger"
        ADAPTER = "ADAPTER", "Adapter / translator"

    class Confirmation(models.TextChoices):
        PENDING = "PENDING", "Waiting for them to confirm"
        CONFIRMED = "CONFIRMED", "Confirmed by them"
        DISPUTED = "DISPUTED", "Disputed by them"

    work = models.ForeignKey(Work, on_delete=models.CASCADE, related_name="contributions")
    party = models.ForeignKey(Party, on_delete=models.PROTECT, related_name="contributions")
    role = models.CharField(max_length=16, choices=Role.choices)
    # The named person confirms (or disputes) their own credit. The submitter never has to supply their ID or a letter.
    confirmation = models.CharField(max_length=10, choices=Confirmation.choices, default=Confirmation.PENDING)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    dispute_note = models.TextField(blank=True)
    told_at = models.DateTimeField(null=True, blank=True, editable=False, help_text="When they were told that they are listed.")
    reminders = models.PositiveSmallIntegerField(default=0, editable=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["work", "party", "role"], name="uniq_contribution")]

    def __str__(self):
        return f"{self.party.name} — {self.get_role_display()}"


class PerformerNotice(models.Model):
    """A member named on a song as a performer or producer, but not as a writer, was told so, and can say that they wrote part of it."""

    class Answer(models.TextChoices):
        AGREED = "AGREED", "No share as a writer"
        WROTE = "WROTE", "Says they wrote part of it"

    work = models.ForeignKey(Work, on_delete=models.CASCADE, related_name="performer_notices")
    member = models.ForeignKey("memberships.Member", on_delete=models.CASCADE, related_name="performer_notices")
    told_at = models.DateTimeField()
    reminders = models.PositiveSmallIntegerField(default=0)
    answer = models.CharField(max_length=10, choices=Answer.choices, blank=True)
    answered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["work", "member"], name="uniq_performer_notice")]

    def __str__(self):
        return f"{self.member} on {self.work}"


class RightsClaim(models.Model):
    """One statement about who holds what share of a work.

    Three kinds, kept apart on purpose:
      COPYRIGHT_OWNERSHIP — a creator (or heir/assignee) owns this share
      PUBLISHER_OWNERSHIP — a publisher owns this share
      ADMIN_MANDATE       — a publisher/agent ADMINISTERS this share. Never counted as ownership.
    An assignment is not a field edit: it supersedes the old claim and creates a
    new one, so the chain of title is always recoverable."""

    class Kind(models.TextChoices):
        COPYRIGHT_OWNERSHIP = "COPYRIGHT_OWNERSHIP", "Copyright ownership"
        PUBLISHER_OWNERSHIP = "PUBLISHER_OWNERSHIP", "Publisher ownership"
        ADMIN_MANDATE = "ADMIN_MANDATE", "Publishing administration mandate"

    class RightsCategory(models.TextChoices):
        PERFORMING = "PERFORMING", "Performing right"
        MECHANICAL = "MECHANICAL", "Mechanical right"
        SYNCHRONISATION = "SYNCHRONISATION", "Synchronisation right"
        PRINT = "PRINT", "Print right"

    class Source(models.TextChoices):
        MEMBER = "MEMBER", "Declared by the rights holder"
        PUBLISHER = "PUBLISHER", "Submitted by a publisher on their behalf"
        STAFF = "STAFF", "Entered by ZAMCOPS staff"
        IMPORT = "IMPORT", "Catalogue import"
        ASSIGNMENT = "ASSIGNMENT", "Result of an assignment"
        SUCCESSION = "SUCCESSION", "Inherited from a deceased member"

    class Verification(models.TextChoices):
        UNVERIFIED = "UNVERIFIED", "Unverified"
        VERIFIED = "VERIFIED", "Verified"
        DISPUTED = "DISPUTED", "Disputed"
        REJECTED = "REJECTED", "Rejected"

    work = models.ForeignKey(Work, on_delete=models.CASCADE, related_name="claims")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    holder = models.ForeignKey(Party, on_delete=models.PROTECT, related_name="claims")
    rights_category = models.CharField(max_length=16, choices=RightsCategory.choices, default=RightsCategory.PERFORMING)
    percentage = models.DecimalField(max_digits=5, decimal_places=2, validators=[MinValueValidator(Decimal("0.01")), MaxValueValidator(Decimal("100"))])
    territory = models.CharField(max_length=40, default="WORLD", help_text="WORLD, or an ISO country code such as ZM.")
    effective_from = models.DateField(null=True, blank=True)
    effective_to = models.DateField(null=True, blank=True)
    source = models.CharField(max_length=12, choices=Source.choices, default=Source.MEMBER)
    agreement = models.ForeignKey(WorkDocument, null=True, blank=True, on_delete=models.SET_NULL, related_name="claims")
    verification = models.CharField(max_length=12, choices=Verification.choices, default=Verification.UNVERIFIED, db_index=True)
    dispute_note = models.TextField(blank=True)
    conflict = models.BooleanField(default=False, help_text="Set by the reconcile engine when shares overlap.")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    # history — never overwritten
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    superseded_at = models.DateTimeField(null=True, blank=True)
    superseded_by = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="supersedes")
    assigned_from = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="assigned_to")
    note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["work", "kind", "rights_category", "created_at"]

    def __str__(self):
        return f"{self.get_kind_display()}: {self.holder.name} {self.percentage}% ({self.rights_category}/{self.territory})"

    @property
    def is_current(self):
        return self.superseded_at is None and self.verification != self.Verification.REJECTED

    @property
    def counts_as_ownership(self):
        return self.kind != self.Kind.ADMIN_MANDATE


class ISWCRecord(models.Model):
    """The ISWC position of a work. ZAMCOPS never generates an ISWC: a number
    appears here only because a member declared an existing one, or because the
    officer typed in the number the official agency returned."""

    class State(models.TextChoices):
        EXISTING = "EXISTING", "Existing (declared by member)"
        PENDING = "PENDING", "Allocation requested"
        ASSIGNED = "ASSIGNED", "Officially assigned"
        REJECTED = "REJECTED", "Rejected / incomplete"

    work = models.OneToOneField(Work, on_delete=models.CASCADE, related_name="iswc")
    state = models.CharField(max_length=10, choices=State.choices)
    iswc = models.CharField(max_length=15, blank=True, db_index=True)
    duplicate_flag = models.TextField(blank=True)
    requested_at = models.DateTimeField(null=True, blank=True)
    allocated_at = models.DateTimeField(null=True, blank=True)
    agency_reference = models.CharField(max_length=80, blank=True)
    rejection_reason = models.TextField(blank=True)

    def __str__(self):
        return f"{self.work.reference}: {self.get_state_display()} {self.iswc}".strip()


class ISWCEvent(models.Model):
    record = models.ForeignKey(ISWCRecord, on_delete=models.CASCADE, related_name="events")
    at = models.DateTimeField(auto_now_add=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    from_state = models.CharField(max_length=10, blank=True)
    to_state = models.CharField(max_length=10)
    note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["at"]


class Recording(models.Model):
    """A released recording (master) of a work, identified by its ISRC. Not the same thing as
    RecordingReference, which is only an audio file so officers can hear the work."""

    work = models.ForeignKey(Work, on_delete=models.CASCADE, related_name="isrc_recordings")
    isrc = models.CharField("ISRC", max_length=12, unique=True)
    title = models.CharField(max_length=200, blank=True, help_text="Blank = same as the work.")
    performer = models.CharField(max_length=200)
    release_year = models.PositiveSmallIntegerField(null=True, blank=True)
    label = models.CharField("record label", max_length=200, blank=True)
    duration_seconds = models.PositiveIntegerField(null=True, blank=True)
    added_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["work", "created_at"]

    def __str__(self):
        return f"{self.isrc} {self.performer}"


class Dispute(models.Model):
    """A case file for a disagreement about who wrote or owns a work. While a case is open the
    claims it covers stay DISPUTED, so the work cannot be approved. Every case gets a deadline."""

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        UNDER_REVIEW = "UNDER_REVIEW", "Under review"
        RESOLVED = "RESOLVED", "Decided"
        WITHDRAWN = "WITHDRAWN", "Withdrawn"

    class Outcome(models.TextChoices):
        UPHELD = "UPHELD", "Complaint upheld"
        DISMISSED = "DISMISSED", "Complaint dismissed"
        SETTLED = "SETTLED", "Settled between the parties"

    class Ground(models.TextChoices):
        TAKEN = "TAKEN", "Someone registered my song as theirs"
        LEFT_OUT = "LEFT_OUT", "I helped make this song but I am not listed"
        WRONG_SHARE = "WRONG_SHARE", "The shares are wrong"
        NOT_MINE = "NOT_MINE", "I am listed but I had no part in it"
        OTHER = "OTHER", "Something else"

    reference = models.CharField(max_length=20, unique=True)
    work = models.ForeignKey(Work, on_delete=models.CASCADE, related_name="disputes")
    claims = models.ManyToManyField(RightsClaim, blank=True, related_name="disputes")
    contribution = models.ForeignKey(Contribution, null=True, blank=True, on_delete=models.SET_NULL, related_name="disputes")
    raised_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    raised_by_staff = models.BooleanField(default=False)
    ground = models.CharField(max_length=12, choices=Ground.choices, blank=True)
    reason = models.TextField()
    status = models.CharField(max_length=14, choices=Status.choices, default=Status.OPEN, db_index=True)
    deadline = models.DateField()
    outcome = models.CharField(max_length=10, choices=Outcome.choices, blank=True)
    decision = models.TextField(blank=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.reference} {self.work.reference}"

    @property
    def is_open(self):
        return self.status in (self.Status.OPEN, self.Status.UNDER_REVIEW)


class DisputeEntry(models.Model):
    """One line in a case: a statement, a piece of evidence (with a file), or an officer's note."""

    class Kind(models.TextChoices):
        STATEMENT = "STATEMENT", "Statement"
        EVIDENCE = "EVIDENCE", "Evidence"
        NOTE = "NOTE", "Officer note"

    class Proof(models.TextChoices):
        AGREEMENT = "AGREEMENT", "Signed split sheet or agreement"
        CONTRACT = "CONTRACT", "Contract with a producer, label or publisher"
        RECORDING = "RECORDING", "First recording or demo"
        LYRICS = "LYRICS", "Handwritten lyrics or music notes"
        STUDIO = "STUDIO", "Studio receipt or session record"
        RELEASE = "RELEASE", "Proof of release"
        MESSAGES = "MESSAGES", "Messages between the people involved"
        WITNESS = "WITNESS", "Signed letter from a witness"
        OTHER = "OTHER", "Other proof"

    dispute = models.ForeignKey(Dispute, on_delete=models.CASCADE, related_name="entries")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    text = models.TextField(blank=True)
    file = models.FileField(storage=private_storage, upload_to="dispute_evidence/", blank=True)  # a document or a recording: checked in cases.proof
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    proof = models.CharField(max_length=12, choices=Proof.choices, blank=True)
    link = models.URLField(max_length=500, blank=True)
    author_label = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]


class PublisherTransfer(models.Model):
    """Moving songs from one publisher to another. The sending publisher asks, the receiving
    publisher accepts, an officer approves. Only then are the old claims superseded and new ones
    created (source ASSIGNMENT), so the chain of title stays readable."""

    class Status(models.TextChoices):
        AWAITING_RECEIVER = "AWAITING_RECEIVER", "Waiting for the receiving publisher"
        AWAITING_STAFF = "AWAITING_STAFF", "Waiting for ZAMCOPS"
        APPROVED = "APPROVED", "Done"
        DECLINED = "DECLINED", "Declined by the receiving publisher"
        REJECTED = "REJECTED", "Rejected by ZAMCOPS"
        CANCELLED = "CANCELLED", "Cancelled"

    reference = models.CharField(max_length=20, unique=True)
    from_publisher = models.ForeignKey("memberships.Member", on_delete=models.PROTECT, related_name="transfers_out")
    to_publisher = models.ForeignKey("memberships.Member", on_delete=models.PROTECT, related_name="transfers_in")
    works = models.ManyToManyField(Work, related_name="publisher_transfers")
    effective_date = models.DateField()
    agreement = models.FileField(storage=private_storage, upload_to="transfer_agreements/", validators=[validator_for("document")])
    note = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.AWAITING_RECEIVER, db_index=True)
    receiver_answered_at = models.DateTimeField(null=True, blank=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.TextField(blank=True)
    claims_moved = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.reference
