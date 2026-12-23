"""Works, contributions and the rights-ownership engine."""
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.zcore import audit
from apps.zcore.models import Notification, Sequence
from apps.memberships.models import Member

from .models import Album, Contribution, Party, RightsClaim, Work

HUNDRED = Decimal("100")
C = RightsClaim


def models_q_not_current():
    from django.db.models import Q

    return Q(superseded_at__isnull=False) | Q(verification=C.Verification.REJECTED)


class RepertoireError(Exception):
    pass


def party_for_member(member: Member) -> Party:
    p, _ = Party.objects.get_or_create(
        member=member,
        defaults={"name": member.legal_name, "ipi_number": member.ipi_number, "is_publisher": member.is_publisher, "email": member.email},
    )
    return p


def has_approved_work(member: Member) -> bool:
    """A song they sent, or one they are credited on, has been approved. Only then can ZAMCOPS issue them an IPI number."""
    from django.db.models import Q

    credited = Q(contributions__in=Contribution.objects.filter(party__member=member).exclude(confirmation=Contribution.Confirmation.DISPUTED))
    return Work.objects.filter(Q(submitted_by=member) | credited, status=Work.Status.APPROVED).exists()


def find_or_create_party(name: str, ipi: str = "") -> Party:
    """Re-use a party with the same name key (and IPI if given); never silently merge two different IPIs."""
    from apps.memberships.normalize import normalize_name

    key = normalize_name(name)
    qs = Party.objects.filter(name_key=key)
    if ipi:
        qs = qs.filter(ipi_number=ipi) | qs.filter(ipi_number="")
    hit = qs.order_by("-member_id").first()
    return hit or Party.objects.create(name=name.strip(), ipi_number=ipi)


YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"}


def clean_youtube(url: str) -> str:
    """Accept only a https YouTube link; '' clears it."""
    from urllib.parse import urlparse

    url = (url or "").strip()
    if not url:
        return ""
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    u = urlparse(url)
    if (u.hostname or "").lower() not in YOUTUBE_HOSTS or not (u.path.strip("/") or u.query):
        raise RepertoireError("That is not a YouTube link. Copy the link from the Share button on YouTube.")
    return "https://" + u.netloc.lower() + u.path + ("?" + u.query if u.query else "")


@transaction.atomic
def create_work(member: Member, title: str, imported: bool = False, **fields) -> Work:
    if member.status != Member.Status.ACTIVE and not member.is_applicant and not imported:
        raise RepertoireError("Works can be registered once the registration fee is paid.")
    from .releases import featured

    fields.setdefault("performers", featured(title))
    w = Work.objects.create(reference=f"ZW-{Sequence.next('work'):07d}", title=title.strip(), submitted_by=member, **fields)
    flag_duplicates(w)
    return w


def flag_duplicates(work: Work):
    """Probable duplicates: same title key AND a shared contributor, or same ISWC. Flag, never merge."""
    others = Work.objects.filter(title_key=work.title_key).exclude(pk=work.pk)
    names = []
    for o in others:
        shared = set(o.contributions.values_list("party_id", flat=True)) & set(work.contributions.values_list("party_id", flat=True))
        if shared or not work.contributions.exists():
            names.append(o.reference)
    work.duplicate_flag = ("Same title as: " + ", ".join(names[:5])) if names else ""
    work.save(update_fields=["duplicate_flag"])


def add_contribution(work: Work, party: Party, role: str) -> Contribution:
    c, _ = Contribution.objects.get_or_create(work=work, party=party, role=role)
    flag_duplicates(work)
    return c


@transaction.atomic
def add_claim(work: Work, kind: str, holder: Party, percentage, rights_category=C.RightsCategory.PERFORMING,
              territory="WORLD", source=C.Source.MEMBER, actor=None, **extra) -> RightsClaim:
    pct = Decimal(str(percentage))
    if not Decimal("0") < pct <= HUNDRED:
        raise RepertoireError("A share must be between 0 and 100%.")
    if kind == C.Kind.PUBLISHER_OWNERSHIP and not holder.is_publisher:
        raise RepertoireError("Publisher ownership must be held by a publisher.")
    claim = RightsClaim.objects.create(
        work=work, kind=kind, holder=holder, percentage=pct, rights_category=rights_category,
        territory=territory.upper(), source=source, created_by=actor, **extra,
    )
    reconcile(work)
    return claim


def _groups(work: Work):
    """Current claims grouped by (rights_category, territory)."""
    out: dict = {}
    for c in work.claims.select_related("holder"):
        if c.is_current:
            out.setdefault((c.rights_category, c.territory), []).append(c)
    return out


def reconcile(work: Work) -> dict:
    """Check ownership per rights category and territory.

    * OWNERSHIP (copyright + publisher ownership) must total 100.
    * An administration mandate is NOT ownership and never counts toward it,
      but admin shares may not exceed 100 either.
    * Any disputed claim blocks the group.
    Also (re)sets `conflict` on claims in over-allocated groups."""
    issues, status = [], "complete"
    # a claim that is no longer current (rejected / superseded) cannot be in conflict
    work.claims.filter(conflict=True).filter(models_q_not_current()).update(conflict=False)
    for (cat, terr), claims in _groups(work).items():
        owned = sum((c.percentage for c in claims if c.counts_as_ownership), Decimal("0"))
        admin = sum((c.percentage for c in claims if not c.counts_as_ownership), Decimal("0"))
        label = f"{cat.title()} / {terr}"
        over = owned > HUNDRED or admin > HUNDRED
        for c in claims:
            want = over and ((c.counts_as_ownership and owned > HUNDRED) or (not c.counts_as_ownership and admin > HUNDRED))
            if c.conflict != want:
                C.objects.filter(pk=c.pk).update(conflict=want)
        if owned > HUNDRED:
            issues.append(f"{label}: ownership adds up to {owned}% (over 100%) — conflict")
            status = "conflict"
        elif owned < HUNDRED:
            issues.append(f"{label}: ownership adds up to {owned}% — incomplete")
            status = status if status == "conflict" else "incomplete"
        if admin > HUNDRED:
            issues.append(f"{label}: administration mandates add up to {admin}% — conflict")
            status = "conflict"
        if any(c.verification == C.Verification.DISPUTED for c in claims):
            issues.append(f"{label}: has a disputed claim")
            status = "disputed"
    if not _groups(work):
        issues.append("No ownership has been declared")
        status = "incomplete"
    return {"status": status, "issues": issues}


def _check_claim_actionable(claim):
    if not claim.is_current:
        raise RepertoireError("That claim is no longer current.")


@transaction.atomic
def verify_claim(claim: RightsClaim, officer, request=None):
    _check_claim_actionable(claim)
    if claim.verification == C.Verification.DISPUTED:
        raise RepertoireError("A disputed claim cannot be verified until the dispute is resolved.")
    claim.verification, claim.approved_by, claim.approved_at = C.Verification.VERIFIED, officer, timezone.now()
    claim.save(update_fields=["verification", "approved_by", "approved_at"])
    audit.log(officer, "claim.verify", claim, str(claim), request)
    reconcile(claim.work)


@transaction.atomic
def dispute_claim(claim: RightsClaim, officer, note: str, request=None):
    if not note.strip():
        raise RepertoireError("Explain the dispute.")
    from .cases import open_dispute

    _check_claim_actionable(claim)
    open_dispute(claim.work, officer, note, claims=[claim], staff=True)
    audit.log(officer, "claim.dispute", claim, note, request)


@transaction.atomic
def reject_claim(claim: RightsClaim, officer, note: str, request=None):
    if not note.strip():
        raise RepertoireError("Give a reason.")
    claim.verification, claim.dispute_note = C.Verification.REJECTED, note
    claim.save(update_fields=["verification", "dispute_note"])
    audit.log(officer, "claim.reject", claim, note, request)
    reconcile(claim.work)


@transaction.atomic
def resolve_dispute(claim: RightsClaim, officer, note: str, request=None):
    if claim.verification != C.Verification.DISPUTED:
        raise RepertoireError("That claim is not disputed.")
    if claim.disputes.filter(status__in=["OPEN", "UNDER_REVIEW"]).exists():
        raise RepertoireError("This claim is part of an open dispute case. Decide the case instead.")
    claim.verification, claim.dispute_note = C.Verification.UNVERIFIED, f"{claim.dispute_note}\nResolved: {note}"
    claim.save(update_fields=["verification", "dispute_note"])
    audit.log(officer, "claim.resolve", claim, note, request)
    reconcile(claim.work)


@transaction.atomic
def assign_claim(claim: RightsClaim, to: Party, percentage, officer, agreement=None, note="", request=None) -> RightsClaim:
    """Transfer (all or part of) a claim. The old claim is superseded — kept for history — and the
    new holder's claim points back via assigned_from. A partial transfer leaves the remainder with the assignor."""
    _check_claim_actionable(claim)
    if claim.kind == C.Kind.ADMIN_MANDATE:
        raise RepertoireError("A mandate is not assignable ownership; end the mandate and create a new one.")
    pct = Decimal(str(percentage))
    if not Decimal("0") < pct <= claim.percentage:
        raise RepertoireError("Cannot assign more than the claim holds.")
    now = timezone.now()
    kind = C.Kind.PUBLISHER_OWNERSHIP if to.is_publisher else C.Kind.COPYRIGHT_OWNERSHIP
    new = C.objects.create(
        work=claim.work, kind=kind, holder=to, percentage=pct, rights_category=claim.rights_category,
        territory=claim.territory, source=C.Source.ASSIGNMENT, agreement=agreement, assigned_from=claim,
        created_by=officer, note=note,
    )
    rest = claim.percentage - pct
    remainder = None
    if rest > 0:
        remainder = C.objects.create(
            work=claim.work, kind=claim.kind, holder=claim.holder, percentage=rest, rights_category=claim.rights_category,
            territory=claim.territory, source=claim.source, created_by=officer, verification=claim.verification,
            approved_by=claim.approved_by, approved_at=claim.approved_at, note="Remainder after assignment",
        )
    claim.superseded_at, claim.superseded_by = now, new
    claim.save(update_fields=["superseded_at", "superseded_by"])
    audit.log(officer, "claim.assign", claim, f"{pct}% to {to.name}", request)
    reconcile(claim.work)
    return new


@transaction.atomic
def approve_work(work: Work, officer, override_note: str = "", request=None):
    """Approval requires: a creator on the work, no conflicts or disputes, and ownership at 100%.
    An officer may approve INCOMPLETE ownership only with a written note; conflicts and disputes never."""
    work = Work.objects.select_for_update().get(pk=work.pk)
    if work.status != Work.Status.SUBMITTED:
        raise RepertoireError("Only a submitted work can be approved.")
    if not work.contributions.exists():
        raise RepertoireError("A work needs at least one creator.")
    r = reconcile(work)
    open_case = work.disputes.filter(status__in=["OPEN", "UNDER_REVIEW"]).first()
    if open_case:
        raise RepertoireError(f"Dispute {open_case.reference} is still open. Decide it before approving.")
    if r["status"] in {"conflict", "disputed"}:
        raise RepertoireError("Resolve first: " + "; ".join(r["issues"]))
    from .credits import waiting_message

    if (wait := waiting_message(work)) and not override_note.strip():
        raise RepertoireError(wait)
    if wait:
        work.ownership_override_note = override_note
    if r["status"] == "incomplete":
        if not override_note.strip():
            raise RepertoireError("Ownership is incomplete: " + "; ".join(r["issues"]) + ". Add a note to approve anyway.")
        work.ownership_override_note = override_note
    work.status, work.reviewed_by, work.reviewed_at, work.rejection_reason = Work.Status.APPROVED, officer, timezone.now(), ""
    work.save()
    # claims the officer saw and accepted become verified (never a disputed/rejected one)
    work.claims.filter(superseded_at__isnull=True, verification=C.Verification.UNVERIFIED).update(
        verification=C.Verification.VERIFIED, approved_by=officer, approved_at=timezone.now()
    )
    audit.log(officer, "work.approve", work, work.reference, request, override=bool(override_note))
    from apps.memberships.services import MembershipError, confirm_membership

    try:
        confirm_membership(work.submitted_by, officer, request)
    except MembershipError as e:
        raise RepertoireError(str(e)) from e
    Notification.objects.create(user=work.submitted_by.user, title="Work approved", body=f"{work.title} ({work.reference}) was approved. Your letter of clearance is ready to download from the work's page.")
    _tell_album_letter(work)


@transaction.atomic
def reject_work(work: Work, officer, reason: str, request=None):
    if not reason.strip():
        raise RepertoireError("A reason is required.")
    if work.status != Work.Status.SUBMITTED:
        raise RepertoireError("Only a submitted work can be rejected.")
    work.status, work.rejection_reason, work.reviewed_by, work.reviewed_at = Work.Status.REJECTED, reason, officer, timezone.now()
    work.save()
    audit.log(officer, "work.reject", work, reason, request)
    Notification.objects.create(user=work.submitted_by.user, title="Work needs changes", body=f"{work.title}: {reason}")
    _tell_album_letter(work)


def check_can_submit(work: Work):
    if work.status not in {Work.Status.DRAFT, Work.Status.REJECTED}:
        raise RepertoireError("Already submitted.")
    if work.catalogue_id and work.catalogue.status != "SUBMITTED":
        raise RepertoireError("Works in a catalogue are submitted when the catalogue fee is paid.")
    if not work.contributions.exists():
        raise RepertoireError("Add at least one creator first.")
    r = reconcile(work)
    if r["status"] != "complete":
        raise RepertoireError("Shares must add up to exactly 100% before this can be submitted. " + "; ".join(r["issues"]) + ".")


def submit_work(work: Work):
    """A member sends a single work for review. (Catalogue works are submitted by paying for the catalogue.)"""
    check_can_submit(work)
    work.status, work.submitted_at = Work.Status.SUBMITTED, timezone.now()
    work.save(update_fields=["status", "submitted_at", "declared_at"])
    # they ticked that it is all true, so their own credit is not waiting for anyone
    work.contributions.filter(party__member=work.submitted_by, confirmation="PENDING").update(confirmation="CONFIRMED", confirmed_at=timezone.now())


def declare(item, user, request=None):
    """The member ticked that everything they are submitting is true and complete. The date is kept, and the letter of clearance says so."""
    item.declared_at = timezone.now()
    item.save(update_fields=["declared_at"])
    audit.log(user, "declaration.accept", item, item.reference, request)


def album_letter_songs(album, tracks=None) -> list:
    """The songs for the album's letter of clearance: the approved ones, once ZAMCOPS has decided on every song. Empty until then."""
    tracks = list(album.tracks.order_by("id")) if tracks is None else tracks
    if not album.submitted_at or album.songs_missing or any(t.status not in {Work.Status.APPROVED, Work.Status.REJECTED} for t in tracks):
        return []
    return [t for t in tracks if t.status == Work.Status.APPROVED]


def _tell_album_letter(work: Work):
    if work.album_id and (songs := album_letter_songs(work.album)):
        Notification.objects.create(user=work.album.member.user, title="Album letter ready", url=f"/albums/{work.album_id}",
                                    body=f"ZAMCOPS has decided on every song of {work.album.title}. One letter of clearance now covers the {len(songs)} approved song{'s' if len(songs) != 1 else ''}.")


def check_song_files(work: Work):
    if work.work_type in ("SONG", "INSTRUMENTAL") and not work.has_front:
        raise RepertoireError("Add the front cover you will use to market this work. Generic or placeholder covers are not accepted.")


def _simple_whole(t: Work) -> bool:
    """The usual case, from rows already read: one right, worldwide, nothing in question, exactly 100%. Anything else gets the full check."""
    now = [c for c in t.claims.all() if c.is_current]
    return (len({(c.rights_category, c.territory) for c in now}) == 1 and all(c.counts_as_ownership and not c.conflict and c.verification != C.Verification.DISPUTED for c in now)
            and sum(c.percentage for c in now) == HUNDRED)


def album_missing(album) -> list[str]:
    from .credits import missing as credits_missing

    missing = []
    if not album.artwork_thumb:
        missing.append("front cover")
    tracks = list(album.tracks.order_by("id").prefetch_related("contributions__party__member", "claims", "recordings"))
    if not tracks:
        missing.append("at least one song")
    for t in (t for t in tracks if t.status == Work.Status.DRAFT):
        if not (album.release_url or album.audio_url or t.listen_url or t.recordings.all()):
            missing.append(f"the recording of “{t.title}”")
        if not t.contributions.all():
            missing.append(f"writers for “{t.title}”")
        elif not _simple_whole(t) and reconcile(t)["status"] != "complete":
            missing.append(f"shares totalling 100% for “{t.title}”")
    if tracks and not missing:
        missing += credits_missing(album, tracks)
    return missing


@transaction.atomic
def submit_album(album):
    """Send every song not sent yet. After an officer finds songs missing, that is only the ones added since."""
    new = list(album.tracks.filter(status=Work.Status.DRAFT))
    if album.submitted_at and not new:
        raise RepertoireError("Already submitted.")
    missing = album_missing(album)
    if missing:
        raise RepertoireError("Before submitting, add: " + ", ".join(missing) + ".")
    if registration_fee(album):
        raise RepertoireError("You have added songs since. Pay for those too.")
    album.submitted_at = album.submitted_at or timezone.now()
    album.save(update_fields=["submitted_at"])
    for t in new:
        t.declared_at = album.declared_at
        submit_work(t)
    notify_collaborators(*new)


def _has_paid(item):
    return item.payments.filter(status__in=["SUCCEEDED", "PARTIALLY_REFUNDED"])


def blocks_owed(item) -> int:
    """Blocks of 10 songs still to pay for before this song or album can be sent. A song alone is one block. Songs in a
    catalogue or album are covered by it, and songs already sent are never charged again."""
    from django.db.models import Sum

    from apps.memberships.tariffs import song_blocks

    if isinstance(item, Work):
        return 0 if item.submitted_at or item.catalogue_id or item.album_id or _has_paid(item).exists() else 1
    songs = list(item.tracks.values_list("status", flat=True))
    sent = sum(s != Work.Status.DRAFT for s in songs)
    if item.submitted_at and sent == len(songs):
        return 0
    paid = _has_paid(item).aggregate(n=Sum("blocks"))["n"] or 0
    return max(song_blocks(max(len(songs), 1)) - max(paid, song_blocks(sent)), 0)


def registration_fee(item):
    """What is still owed before this song or album can be sent. Nothing is owed until members can actually pay online."""
    from apps.memberships.tariffs import block_price, song_discount
    from apps.payments.services import payments_open

    n = blocks_owed(item)
    off = song_discount(item.tracks.filter(status=Work.Status.DRAFT).count(), n) if n and isinstance(item, Album) and item.is_profile else Decimal("0.00")
    return n * block_price() - off if n and payments_open(item.member if isinstance(item, Album) else item.submitted_by) else Decimal("0.00")


def start_registration_payment(member: Member, item):
    """The invoice for a song or album: a payment waiting for the member, and an email with what it is for."""
    from apps.payments.models import Payment
    from apps.payments.services import start_payment

    if isinstance(item, Work):
        p = start_payment(member, Payment.Purpose.SONG, work=item)[0]
    else:
        p = start_payment(member, Payment.Purpose.ALBUM, album=item, blocks=blocks_owed(item), amount=registration_fee(item) if item.is_profile else None)[0]
    _send_invoice(p)
    return p


def _send_invoice(p):
    from django.core.cache import cache

    from .tasks import email_invoice

    if cache.add(f"invoice:{p.reference}", 1, 7 * 24 * 3600):  # pressing the button again does not send it again
        transaction.on_commit(lambda: email_invoice.delay(p.pk))


def on_registration_paid(payment):
    """The money is in, so nothing here may undo the payment. If the song was changed while the payment was open and
    is no longer complete, it stays a draft and the member submits it again without paying."""
    try:
        with transaction.atomic():
            if payment.album_id:
                submit_album(payment.album)
            else:
                check_song_files(payment.work)
                submit_work(payment.work)
                notify_collaborators(payment.work)
    except RepertoireError as e:
        url = f"/albums/{payment.album_id}" if payment.album_id else f"/works/{payment.work_id}"
        Notification.objects.create(user=payment.member.user, title="Paid, but not submitted yet",
                                    body=f"We received your payment for {payment.about}. {e} Then submit again. You will not pay twice.", url=url)


def on_catalogue_paid(payment):
    from .catalogue import on_paid

    on_paid(payment)


# ---------------------------------------------------------------- collaborators
def nonmember_party(name: str) -> Party:
    """A co-writer who is not (yet) a member. Never silently attaches to a member by name — members are chosen explicitly."""
    from apps.memberships.normalize import normalize_name

    name = name.strip()
    hit = Party.objects.filter(name_key=normalize_name(name), member__isnull=True, wipo_party_id__isnull=True).first()
    return hit or Party.objects.create(name=name)


@transaction.atomic
def set_collaborator(work: Work, party: Party, role: str, percentage, actor=None, source=C.Source.MEMBER) -> Contribution:
    """One call = one person's credit AND their share. Re-adding the same person replaces their earlier entry."""
    if work.status not in {Work.Status.DRAFT, Work.Status.REJECTED}:
        raise RepertoireError("This work has been submitted and can no longer be edited.")
    old = list(work.contributions.filter(party=party))
    for c in old:
        c.delete()
    work.claims.filter(holder=party, kind=C.Kind.COPYRIGHT_OWNERSHIP, verification=C.Verification.UNVERIFIED).delete()
    c = add_contribution(work, party, role)
    add_claim(work, C.Kind.COPYRIGHT_OWNERSHIP, party, percentage, source=source, actor=actor)
    return c


def equal_shares(n: int) -> list[Decimal]:
    """n shares that add up to exactly 100."""
    each = (HUNDRED / n).quantize(Decimal("0.01"), rounding="ROUND_DOWN")
    return [HUNDRED - each * (n - 1)] + [each] * (n - 1)


@transaction.atomic
def set_writers(works, writers, actor=None):
    """Put the same people on each of these songs, replacing who was there. `writers` is [(party, role, share)]."""
    if not writers or len(writers) > 20:
        raise RepertoireError("Add between 1 and 20 writers.")
    if len({p.id for p, _, _ in writers}) != len(writers):
        raise RepertoireError("The same person is listed twice.")
    if sum(s for _, _, s in writers) != HUNDRED or any(s <= 0 for _, _, s in writers):
        raise RepertoireError("The shares must add up to exactly 100%.")
    for w in works:
        if w.status != Work.Status.DRAFT:
            raise RepertoireError(f"“{w.title}” has been submitted and can no longer be edited.")
        w.contributions.all().delete()
        w.claims.all().delete()
        for party, role, share in writers:
            set_collaborator(w, party, role, share, actor)


def past_writers(member: Member, limit: int | None = 12) -> list[Party]:
    """People this member has written with before, and a publisher's artists, the most used first."""
    from django.db.models import Count, Q

    me = party_for_member(member)
    return list(Party.objects.filter(Q(contributions__work__submitted_by=member) | Q(rosters__publisher=member)).exclude(pk=me.pk)
                .annotate(n=Count("contributions")).select_related("member").order_by("-n", "name")[:limit])


@transaction.atomic
def set_songs(album, titles: list[dict]):
    """Make the album's unsent songs these, in this order: [{"id": existing or None, "title"}]. Songs already sent stay."""
    from .releases import featured

    rows = [(r.get("id"), " ".join(str(r.get("title") or "").split())[:250]) for r in titles if isinstance(r, dict)]
    if any(not t for _, t in rows):
        raise RepertoireError("Every song needs a title.")
    drafts = {w.id: w for w in album.tracks.filter(status=Work.Status.DRAFT)}
    sent = album.tracks.exclude(status=Work.Status.DRAFT).count()
    if len(rows) + sent > album.most_songs:
        raise RepertoireError(f"Send at most {album.most_songs} songs at a time.")
    if album.submitted_at and len(rows) and len(rows) + sent > (album.songs_counted or 0):
        raise RepertoireError(f"ZAMCOPS found {album.songs_counted or sent} songs on this release. Add only the missing ones.")
    keep = {i for i, _ in rows if i in drafts}
    for i, w in drafts.items():
        if i not in keep:
            w.delete()
    for i, t in rows:
        if i in keep:
            if drafts[i].title != t:
                w = drafts[i]
                w.title, w.performers = t, list(dict.fromkeys([*w.performers, *featured(t)]))
                w.save(update_fields=["title", "title_key", "performers"])
        else:
            create_work(album.member, t, album=album)
            if album.credits.get("nobody_left"):  # said about the songs before this one: asked again
                album.credits = {**album.credits, "nobody_left": False}
                album.save(update_fields=["credits"])


@transaction.atomic
def count_songs(album, officer, counted: int, request=None):
    """An officer listened and found more songs than were sent. The album opens for the rest, and only the extra is charged."""
    have = album.tracks.count()
    if not album.submitted_at:
        raise RepertoireError("This has not been submitted yet.")
    if not have <= counted <= album.most_songs:
        raise RepertoireError(f"Give the full number of songs, between {have} and {album.most_songs}.")
    album.songs_counted = counted if counted > have else None
    album.save(update_fields=["songs_counted"])
    audit.log(officer, "album.count", album, f"{album.reference}: {counted} songs found, {have} sent", request)
    if counted > have:
        n = counted - have
        _tell(album, "Songs are missing", f"ZAMCOPS found {counted} songs on {album.title}, and you sent {have}. Add the other {n}. If they take you past the songs you paid for, you pay only the difference.")


def ask_for_audio(album, officer, request=None):
    album.audio_asked_at = timezone.now()
    album.save(update_fields=["audio_asked_at"])
    audit.log(officer, "album.ask_audio", album, album.reference, request)
    _tell(album, "ZAMCOPS needs your recordings", f"To check {album.title}, ZAMCOPS needs the recordings. Add a shared folder link, such as Google Drive, or upload the files.")


def _tell(album, title: str, body: str):
    from .tasks import email_about_album

    Notification.objects.create(user=album.member.user, title=title, body=body, url=f"/albums/{album.pk}")
    transaction.on_commit(lambda: email_about_album.delay(album.pk, title, body))


@transaction.atomic
def remove_collaborator(work: Work, contribution: Contribution):
    if work.status not in {Work.Status.DRAFT, Work.Status.REJECTED}:
        raise RepertoireError("This work has been submitted and can no longer be edited.")
    party = contribution.party
    contribution.delete()
    if not work.contributions.filter(party=party).exists():
        work.claims.filter(holder=party, verification=C.Verification.UNVERIFIED).delete()
    reconcile(work)


def collaboration_requests(member: Member):
    """Credits on other members' submitted works that name this member — directly, or by an unclaimed name that matches theirs."""
    from apps.memberships.normalize import normalize_name

    mine = party_for_member(member)
    keys = {normalize_name(member.legal_name)}
    if member.stage_name:
        keys.add(normalize_name(member.stage_name))
    qs = Contribution.objects.select_related("work", "party", "work__submitted_by").exclude(work__submitted_by=member).exclude(work__status=Work.Status.DRAFT)
    direct = qs.filter(party=mine)
    unclaimed = qs.filter(party__member__isnull=True, party__wipo_party_id__isnull=True, party__name_key__in=keys)
    return list(direct) + [c for c in unclaimed if c not in direct]


@transaction.atomic
def respond_to_credit(member: Member, contribution: Contribution, action: str, note: str = ""):
    mine = party_for_member(member)
    if contribution not in collaboration_requests(member):
        raise RepertoireError("This credit is not addressed to you.")
    work = contribution.work
    if contribution.party_id != mine.id:
        # An unclaimed name that matches theirs: the person confirms "that's me" and the credit moves to their record.
        old = contribution.party
        if Contribution.objects.filter(work=work, party=mine, role=contribution.role).exists():
            raise RepertoireError("You already appear on this work in that role.")
        contribution.party = mine
        contribution.save(update_fields=["party"])
        work.claims.filter(holder=old).update(holder=mine)
    if action == "confirm":
        contribution.confirmation, contribution.confirmed_at = Contribution.Confirmation.CONFIRMED, timezone.now()
        contribution.dispute_note = ""
    elif action == "dispute":
        if not note.strip():
            raise RepertoireError("Say what is wrong, so ZAMCOPS can look into it.")
        contribution.confirmation, contribution.dispute_note = Contribution.Confirmation.DISPUTED, note.strip()
        contribution.save(update_fields=["confirmation", "confirmed_at", "dispute_note"])
        from .cases import open_dispute

        open_dispute(work, member.user, note, claims=list(work.claims.filter(holder=mine, superseded_at__isnull=True)), contribution=contribution)
    else:
        raise RepertoireError("action must be 'confirm' or 'dispute'.")
    contribution.save(update_fields=["confirmation", "confirmed_at", "dispute_note"])
    audit.log(member.user, f"credit.{action}", contribution, f"{work.reference}: {note[:120]}")
    reconcile(work)
    return contribution


def notify_collaborators(*works: Work):
    """Tell each member named on the submitted works what was said about them. One message each, however many songs."""
    from .credits import tell

    tell(*works)
    if keys := [w.pk for w in works if w.shop_key]:
        from .tasks import fetch_song_details

        for i in range(0, len(keys), 25):
            transaction.on_commit(lambda part=keys[i:i + 25]: fetch_song_details.delay(part))


def make_thumbnail(work: Work, upload, side: str = "front"):
    """Store the cover art privately and a 480px JPEG thumbnail for lists. Pillow re-encodes, which also strips metadata."""
    from io import BytesIO

    from django.core.files.base import ContentFile
    from PIL import Image, ImageOps

    try:
        img = Image.open(upload)
        img.load()
    except Exception as e:  # corrupt or not an image despite its extension
        raise RepertoireError("That image could not be read. Use a JPG, PNG or WebP picture.") from e
    if img.width * img.height > 40_000_000:
        raise RepertoireError("That image is too large. Use one under 40 megapixels.")
    img = ImageOps.exif_transpose(img).convert("RGB")
    full = BytesIO()
    ImageOps.contain(img, (1600, 1600)).save(full, "JPEG", quality=86)
    thumb = BytesIO()
    ImageOps.fit(img, (480, 480)).save(thumb, "JPEG", quality=80)
    if side == "back":
        work.artwork_back.save(f"{work.reference}-back.jpg", ContentFile(full.getvalue()), save=False)
        work.save(update_fields=["artwork_back"])
        return
    work.artwork.save(f"{work.reference}.jpg", ContentFile(full.getvalue()), save=False)
    work.artwork_thumb.save(f"{work.reference}.jpg", ContentFile(thumb.getvalue()), save=False)
    work.save(update_fields=["artwork", "artwork_thumb"])


# ---------------------------------------------------------------- publisher roster
def add_roster_artist(publisher: Member, *, name: str = "", party_id: int | None = None, stage_name: str = "", phone: str = "", notes: str = "", email: str = ""):
    """Put an artist on a publisher's roster. Pass `party_id` for a ZAMCOPS member the publisher picked from the member search,
    or a `name` for someone who is not (yet) a member. Never links by name to an existing member."""
    from .models import RosterArtist

    if not publisher.is_publisher:
        raise RepertoireError("Only music publishers keep a roster of artists.")
    if party_id:
        party = Party.objects.filter(pk=party_id, member__status=Member.Status.ACTIVE).exclude(member=publisher).first()
        if not party:
            raise RepertoireError("That member could not be found. Search for them by name.")
    else:
        name = (name or "").strip()
        if len(name) < 2:
            raise RepertoireError("Enter the artist's name.")
        party = nonmember_party(name)
        if email and not party.email:
            party.email = email.strip().lower()
            party.save(update_fields=["email"])
    if publisher.roster.filter(party=party).exists():
        raise RepertoireError(f"{party.name} is already on your roster.")
    return RosterArtist.objects.create(publisher=publisher, party=party, stage_name=stage_name.strip(), phone=phone.strip(), notes=notes.strip())


def roster_works(artist):
    """The publisher's works that name this artist, either 'on behalf of' them or credited as a writer."""
    from django.db.models import Q

    return (Work.objects.filter(submitted_by=artist.publisher)
            .filter(Q(on_behalf_of=artist.party) | Q(contributions__party=artist.party)).distinct())

