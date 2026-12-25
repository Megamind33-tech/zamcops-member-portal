"""A read-only copy of what ZAMCOPS keeps in WIPO Connect: its rights holders (names) and the statements of its closed distributions.
WIPO Connect stays the system of record. The portal never writes into it; it copies, matches names to members, and records what members say about each statement line."""
from django.conf import settings
from django.db import models

from apps.zcore.storage import private_storage
from apps.zcore.uploads import validator_for


class WipoName(models.Model):
    """One name of an interested party in WIPO Connect. Statement lines point at names, so names are what members are matched to."""

    class Match(models.TextChoices):
        NONE = "NONE", "Not matched"
        SUGGESTED = "SUGGESTED", "Suggested"
        CONFIRMED = "CONFIRMED", "Confirmed"
        REJECTED = "REJECTED", "Not this member"

    name_id = models.BigIntegerField(unique=True)
    party_id = models.BigIntegerField(db_index=True)
    party_type = models.CharField(max_length=1, blank=True, help_text="N = person, L = company.")
    name = models.CharField(max_length=255, blank=True)
    first_name = models.CharField(max_length=255, blank=True)
    ipi = models.CharField(max_length=11, blank=True, db_index=True)
    main_id = models.CharField(max_length=40, blank=True, db_index=True, help_text="WIPO Connect name number, e.g. 133-732-N.")
    name_type = models.CharField(max_length=5, blank=True, help_text="PA = patronym, PG = pseudonym, …")
    member = models.ForeignKey("memberships.Member", null=True, blank=True, on_delete=models.SET_NULL, related_name="wipo_names")
    match = models.CharField(max_length=10, choices=Match.choices, default=Match.NONE, db_index=True)
    matched_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    matched_at = models.DateTimeField(null=True, blank=True)
    match_note = models.CharField(max_length=200, blank=True, help_text="How the match was found: IPI, name and date of birth, or a code the member gave.")
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "first_name"]

    @property
    def full_name(self) -> str:
        return " ".join(p for p in [self.first_name, self.name] if p).strip()

    def __str__(self):
        return self.full_name or f"WIPO name {self.name_id}"


class WipoDistribution(models.Model):
    distribution_id = models.BigIntegerField(unique=True)
    code = models.CharField(max_length=60)
    name = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=30)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    closed_date = models.DateField(null=True, blank=True)
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-closed_date", "-distribution_id"]

    @property
    def label(self) -> str:
        return self.name or self.code

    def __str__(self):
        return f"{self.code} {self.name}".strip()


class StatementLine(models.Model):
    """What one name was allocated for one work in one closed distribution (WIPO Connect's shares for that work and name, added up)."""

    class State(models.TextChoices):
        OPEN = "OPEN", "Not answered"
        RECEIVED = "RECEIVED", "Received"
        CLAIMED = "CLAIMED", "Claimed"

    distribution = models.ForeignKey(WipoDistribution, on_delete=models.CASCADE, related_name="lines")
    wipo_name = models.ForeignKey(WipoName, on_delete=models.CASCADE, related_name="lines")
    work_id = models.BigIntegerField()
    work_title = models.CharField(max_length=255, blank=True)
    iswc = models.CharField(max_length=15, blank=True)
    roles = models.CharField(max_length=60, blank=True)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    state = models.CharField(max_length=10, choices=State.choices, default=State.OPEN, db_index=True)
    answered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-amount", "id"]
        constraints = [models.UniqueConstraint(fields=["distribution", "wipo_name", "work_id"], name="uniq_statement_line")]

    def __str__(self):
        return f"{self.distribution.code} {self.wipo_name_id} {self.work_id} {self.amount}"


class StatementClaim(models.Model):
    """A member says they were not paid a statement line. Finance checks and either credits it to their royalty balance or declines with a reason."""

    class Status(models.TextChoices):
        OPEN = "OPEN", "Waiting for finance"
        ACCEPTED = "ACCEPTED", "Credited to your balance"
        DECLINED = "DECLINED", "Declined"

    line = models.ForeignKey(StatementLine, on_delete=models.PROTECT, related_name="claims")
    member = models.ForeignKey("memberships.Member", on_delete=models.PROTECT, related_name="statement_claims")
    note = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.TextField(blank=True)
    royalty_entry = models.ForeignKey("royalties.RoyaltyEntry", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["line"], condition=models.Q(status="OPEN"), name="one_open_claim_per_line")]


class SyncRun(models.Model):
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    ok = models.BooleanField(default=False)
    names = models.PositiveIntegerField(default=0)
    distributions = models.PositiveIntegerField(default=0)
    lines = models.PositiveIntegerField(default=0)
    suggested = models.PositiveIntegerField(default=0)
    members = models.PositiveIntegerField(default=0)
    works = models.PositiveIntegerField(default=0)
    error = models.TextField(blank=True)
    started_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-started_at"]


class WipoParty(models.Model):
    """A ZAMCOPS member as WIPO Connect records them: a person or company with an open affiliation to ZAMCOPS.
    Their names are WipoName rows with the same party_id. Everything here is copied; corrections are recorded separately."""

    party_id = models.BigIntegerField(unique=True)
    party_type = models.CharField(max_length=1, blank=True, help_text="N = person, L = company.")
    main_id = models.CharField(max_length=40, blank=True, db_index=True)
    status = models.CharField(max_length=30, blank=True)
    sex = models.CharField(max_length=10, blank=True)
    birth_date = models.DateField(null=True, blank=True)
    death_date = models.DateField(null=True, blank=True)
    birth_place = models.CharField(max_length=255, blank=True)
    nationality = models.CharField(max_length=20, blank=True, help_text="Country number, e.g. 0894 for Zambia.")
    society = models.CharField(max_length=60, blank=True)
    affiliation_start = models.DateField(null=True, blank=True)
    affiliation_end = models.DateField(null=True, blank=True)
    ipi_base = models.CharField(max_length=20, blank=True, db_index=True)
    addresses = models.JSONField(default=list, blank=True)
    contacts = models.JSONField(default=list, blank=True)
    identifiers = models.JSONField(default=list, blank=True)
    affiliations = models.JSONField(default=list, blank=True)
    search_text = models.TextField(blank=True, help_text="Identifiers and contacts, for search.")
    sort_name = models.CharField(max_length=255, blank=True, db_index=True)
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_name", "party_id"]

    def __str__(self):
        return self.sort_name or f"WIPO party {self.party_id}"


class WipoWork(models.Model):
    """A work in WIPO Connect on which at least one ZAMCOPS member has a share."""

    work_id = models.BigIntegerField(unique=True)
    main_id = models.CharField(max_length=40, blank=True, db_index=True)
    title = models.CharField(max_length=255, blank=True, db_index=True)
    other_titles = models.JSONField(default=list, blank=True)
    identifiers = models.JSONField(default=list, blank=True)
    dates = models.JSONField(default=list, blank=True)
    search_text = models.TextField(blank=True, help_text="Other titles and identifiers, for search.")
    iswc = models.CharField(max_length=15, blank=True, db_index=True)
    status = models.CharField(max_length=30, blank=True)
    registration_date = models.DateField(null=True, blank=True)
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["title", "work_id"]

    def __str__(self):
        return self.title or f"WIPO work {self.work_id}"


class WipoShare(models.Model):
    """One rights holder's share in a work, by right type, as WIPO Connect's ownership records it."""

    work = models.ForeignKey(WipoWork, on_delete=models.CASCADE, related_name="shares")
    name_id = models.BigIntegerField(db_index=True)
    party_id = models.BigIntegerField(null=True, blank=True, db_index=True)
    holder = models.CharField(max_length=255, blank=True, db_index=True)
    name_number = models.CharField(max_length=40, blank=True)
    role = models.CharField(max_length=10, blank=True)
    is_publisher = models.BooleanField(default=False)
    right_type = models.CharField(max_length=30, blank=True)
    share = models.DecimalField(max_digits=7, decimal_places=4, null=True, blank=True)

    class Meta:
        ordering = ["work", "is_publisher", "holder", "right_type"]


class WipoCorrection(models.Model):
    """A correction to a member's details, a WIPO Connect work, or a song registered in the portal, raised by an officer or asked for by the owner.
    What the portal cannot write into WIPO Connect itself waits here until someone makes it there and marks it done."""

    class Kind(models.TextChoices):
        PARTY = "PARTY", "Member details"
        WORK = "WORK", "Work"
        SONG = "SONG", "Song registered in the portal"

    class Status(models.TextChoices):
        OPEN = "OPEN", "To be made in WIPO Connect"
        DONE = "DONE", "Made in WIPO Connect"
        REJECTED = "REJECTED", "Not made"

    kind = models.CharField(max_length=5, choices=Kind.choices)
    party = models.ForeignKey(WipoParty, null=True, blank=True, on_delete=models.CASCADE, related_name="corrections")
    work = models.ForeignKey(WipoWork, null=True, blank=True, on_delete=models.CASCADE, related_name="corrections")
    song = models.ForeignKey("repertoire.Work", null=True, blank=True, on_delete=models.CASCADE, related_name="corrections")
    field = models.CharField(max_length=60)
    current_value = models.TextField(blank=True)
    proposed_value = models.TextField()
    data = models.JSONField(null=True, blank=True, help_text="Writers and shares, as rows.")
    reason = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN, db_index=True)
    raised_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    raised_at = models.DateTimeField(auto_now_add=True)
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    closed_at = models.DateTimeField(null=True, blank=True)
    close_note = models.TextField(blank=True)
    written = models.BooleanField(default=False, help_text="The portal wrote this change into WIPO Connect itself.")
    recalculated_at = models.DateTimeField(null=True, blank=True, help_text="Shares only: when WIPO Connect was seen paying on the new shares.")

    class Meta:
        ordering = ["-raised_at"]


class KycRecord(models.Model):
    """One response from the members' KYC form (an Excel export). Matched to a ZAMCOPS rights owner by name and
    date of birth; the newer contact details then go into the member's portal record and into WIPO Connect.
    Bank, ID and next-of-kin details are kept here for finance staff only."""

    class Status(models.TextChoices):
        UNMATCHED = "UNMATCHED", "No match"
        AMBIGUOUS = "AMBIGUOUS", "Several possible owners"
        MATCHED = "MATCHED", "Matched, not applied yet"
        APPLIED = "APPLIED", "Applied"
        SUPERSEDED = "SUPERSEDED", "Older response; a newer one is used"
        SUCCESSOR = "SUCCESSOR", "Successor of a deceased owner"

    fingerprint = models.CharField(max_length=64, unique=True)
    row = models.PositiveIntegerField(default=0)
    batch = models.CharField(max_length=120, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    kind = models.CharField(max_length=80, blank=True)
    title = models.CharField(max_length=120, blank=True)
    last_name = models.CharField(max_length=120, blank=True)
    first_name = models.CharField(max_length=120, blank=True)
    stage_name = models.CharField(max_length=160, blank=True)
    birth_date = models.DateField(null=True, blank=True)
    nationality = models.CharField(max_length=80, blank=True)
    id_number = models.CharField(max_length=60, blank=True)
    email = models.CharField(max_length=200, blank=True)
    mobile = models.CharField(max_length=40, blank=True)
    mobile_money = models.CharField(max_length=40, blank=True)
    postal_address = models.CharField(max_length=255, blank=True)
    town = models.CharField(max_length=120, blank=True)
    home_address = models.CharField(max_length=255, blank=True)
    country = models.CharField(max_length=80, blank=True)
    bank_name = models.CharField(max_length=120, blank=True)
    bank_account = models.CharField(max_length=60, blank=True)
    bank_branch = models.CharField(max_length=160, blank=True)
    kin_name = models.CharField(max_length=160, blank=True)
    kin_phone = models.CharField(max_length=40, blank=True)
    kin_relationship = models.CharField(max_length=80, blank=True)
    group_name = models.CharField(max_length=200, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.UNMATCHED, db_index=True)
    party = models.ForeignKey(WipoParty, null=True, blank=True, on_delete=models.SET_NULL, related_name="kyc")
    candidates = models.JSONField(default=list, blank=True)
    match_note = models.CharField(max_length=200, blank=True)
    changes = models.JSONField(default=list, blank=True, help_text="What applying changed: [{where, field, old, new}].")
    wipo_error = models.TextField(blank=True)
    applied_at = models.DateTimeField(null=True, blank=True)
    applied_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["last_name", "first_name", "-submitted_at"]

    @property
    def full_name(self) -> str:
        return " ".join(p for p in [self.first_name, self.last_name] if p).strip()


class GroupMembership(models.Model):
    """A group (band, choir, duo…) a rights owner belongs to. ZAMCOPS does not administer performers' related rights;
    this is so staff and the member can see which groups someone is part of, since when, and whether the group still exists."""

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        LEFT = "LEFT", "Has left"
        DISBANDED = "DISBANDED", "Disbanded"
        UNKNOWN = "UNKNOWN", "Not confirmed"

    party = models.ForeignKey(WipoParty, on_delete=models.CASCADE, related_name="groups")
    name = models.CharField(max_length=200)
    joined_on = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.UNKNOWN)
    source = models.CharField(max_length=10, default="STAFF", help_text="KYC, STAFF or MEMBER: who added it.")
    note = models.CharField(max_length=200, blank=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["party", "name"], name="wipo_group_once_per_owner")]


class EstateClaim(models.Model):
    """Someone says they are the successor of a late ZAMCOPS rights owner: from the KYC form, or from their own
    portal account. Staff check the death certificate, proof of relationship and letters of administration; on
    approval the estate is recorded, the claimant becomes an heir, and their own account manages the late owner's record."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Waiting for ZAMCOPS"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Not approved"

    party = models.ForeignKey(WipoParty, null=True, blank=True, on_delete=models.CASCADE, related_name="estate_claims",
                              help_text="The late rights owner. Empty until staff or the successor name them.")
    claimant = models.ForeignKey("memberships.Member", null=True, blank=True, on_delete=models.SET_NULL, related_name="estate_claims")
    kyc = models.OneToOneField(KycRecord, null=True, blank=True, on_delete=models.SET_NULL, related_name="estate_claim")
    name = models.CharField(max_length=200)
    relationship = models.CharField(max_length=60, blank=True)
    phone = models.CharField(max_length=40, blank=True)
    email = models.CharField(max_length=200, blank=True)
    id_number = models.CharField(max_length=60, blank=True)
    date_of_death = models.DateField(null=True, blank=True)
    death_certificate = models.FileField(storage=private_storage, upload_to="estate_claims/", blank=True, validators=[validator_for("document")])
    relationship_proof = models.FileField(storage=private_storage, upload_to="estate_claims/", blank=True, validators=[validator_for("document")])
    letters = models.FileField(storage=private_storage, upload_to="estate_claims/", blank=True, validators=[validator_for("document")], help_text="Letters of administration or probate.")
    note = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    share = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    heir = models.ForeignKey("memberships.Heir", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
