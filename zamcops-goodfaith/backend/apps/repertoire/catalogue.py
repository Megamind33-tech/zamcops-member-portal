"""Publisher catalogue: CSV/XLSX import, fee, and submission.

The fee is K250 per 10 songs (configurable tariff). Paying for a catalogue only
SUBMITS its works for review — each work is still approved or rejected on its own."""
import csv
import io
from dataclasses import dataclass, field

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.zcore.identifiers import clean_iswc
from apps.memberships.models import Member

from . import services as svc
from .models import AlternativeTitle, CatalogueSubmission, Contribution, RightsClaim, Work

COLUMNS = ["title", "alternative_titles", "work_type", "language", "existing_iswc", "composers", "authors", "publisher_share_percent", "youtube_link"]
MAX_ROWS = 2000
TYPES = {k.lower(): k for k, _ in Work.WorkType.choices}


def template_csv() -> str:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(COLUMNS)
    w.writerow(["Example Song Title", "Alt Title One | Alt Title Two", "SONG", "Bemba", "", "Jane Banda | John Mwale", "Peter Phiri", "50", "https://youtu.be/xxxxxxxxxxx"])
    return out.getvalue()


@dataclass
class ImportResult:
    created: int = 0
    errors: list = field(default_factory=list)  # (row_number, title, message)

    def error_csv(self) -> str:
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(["row", "title", "problem"])
        w.writerows(self.errors)
        return out.getvalue()


def _rows(filename: str, data: bytes):
    name = filename.lower()
    if name.endswith(".csv"):
        text = data.decode("utf-8-sig", errors="replace")
        yield from csv.DictReader(io.StringIO(text))
    elif name.endswith(".xlsx"):
        from openpyxl import load_workbook

        ws = load_workbook(io.BytesIO(data), read_only=True, data_only=True).active
        it = ws.iter_rows(values_only=True)
        header = [str(h or "").strip().lower() for h in next(it, [])]
        for r in it:
            yield {header[i]: ("" if v is None else str(v)) for i, v in enumerate(r) if i < len(header)}
    else:
        raise ValueError("Upload a .csv or .xlsx file.")


def _split(v: str):
    return [p.strip() for p in (v or "").split("|") if p.strip()]


def import_works(catalogue: CatalogueSubmission, filename: str, data: bytes, actor=None) -> ImportResult:
    if catalogue.status == CatalogueSubmission.Status.SUBMITTED and catalogue.fee_outstanding == 0:
        pass  # more works may be added; they will raise the outstanding fee
    res = ImportResult()
    pub = catalogue.publisher
    try:
        rows = list(_rows(filename, data))
    except ValueError as e:
        res.errors.append((0, "", str(e)))
        return res
    if len(rows) > MAX_ROWS:
        res.errors.append((0, "", f"Too many rows ({len(rows)}). Split the file into batches of {MAX_ROWS}."))
        return res
    for n, row in enumerate(rows, start=2):  # row 1 is the header
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        title = row.get("title", "")
        try:
            if not title:
                raise ValueError("title is required")
            wt = TYPES.get(row.get("work_type", "song").lower() or "song")
            if not wt:
                raise ValueError(f"unknown work_type {row['work_type']!r} (use one of {', '.join(TYPES)})")
            iswc = row.get("existing_iswc", "")
            if iswc:
                try:
                    iswc = clean_iswc(iswc)
                except ValidationError as e:
                    raise ValueError(e.messages[0])
            composers, authors = _split(row.get("composers", "")), _split(row.get("authors", ""))
            if not composers and not authors:
                raise ValueError("at least one composer or author is required")
            share = row.get("publisher_share_percent", "")
            if share:
                from decimal import Decimal, InvalidOperation

                try:
                    share = Decimal(share)
                except InvalidOperation:
                    raise ValueError("publisher_share_percent must be a number")
                if not 0 < share <= 100:
                    raise ValueError("publisher_share_percent must be between 0 and 100")
            yt = svc.clean_youtube(row.get("youtube_link", ""))
            with transaction.atomic():
                w = svc.create_work(pub, title, work_type=wt, language=row.get("language", ""), catalogue=catalogue, youtube_url=yt)
                for a in _split(row.get("alternative_titles", "")):
                    AlternativeTitle.objects.create(work=w, title=a)
                for name in composers:
                    svc.add_contribution(w, svc.find_or_create_party(name), Contribution.Role.COMPOSER)
                for name in authors:
                    svc.add_contribution(w, svc.find_or_create_party(name), Contribution.Role.AUTHOR)
                if share:
                    svc.add_claim(w, RightsClaim.Kind.PUBLISHER_OWNERSHIP, svc.party_for_member(pub), share,
                                  source=RightsClaim.Source.IMPORT, actor=actor)
                if iswc:
                    from . import iswc as iswc_mod

                    iswc_mod.declare_existing(w, iswc, actor)
            res.created += 1
        except (ValueError, svc.RepertoireError) as e:
            res.errors.append((n, title, str(e)))
    return res


def start_payment_for(catalogue: CatalogueSubmission):
    """Pay only the DIFFERENCE between the fee for the current song count and what is already paid."""
    from apps.payments.models import Payment
    from apps.payments.services import start_payment

    if catalogue.song_count == 0:
        raise svc.RepertoireError("The catalogue has no songs.")
    due = catalogue.fee_outstanding
    if due <= 0:
        raise svc.RepertoireError("Nothing outstanding — this catalogue is fully paid.")
    p = start_payment(catalogue.publisher, Payment.Purpose.CATALOGUE, catalogue=catalogue, amount=due)[0]
    catalogue.status = CatalogueSubmission.Status.PENDING_PAYMENT
    catalogue.save(update_fields=["status"])
    return p


@transaction.atomic
def on_paid(payment):
    cat = CatalogueSubmission.objects.select_for_update().get(pk=payment.catalogue_id)
    if cat.fee_outstanding > 0:
        return  # still short (catalogue grew while the payment was open)
    now = timezone.now()
    cat.status, cat.submitted_at = CatalogueSubmission.Status.SUBMITTED, now
    cat.save(update_fields=["status", "submitted_at"])
    # each work is submitted for ITS OWN review — never auto-approved
    for w in cat.works.filter(status=Work.Status.DRAFT):
        if w.contributions.exists():
            w.status, w.submitted_at = Work.Status.SUBMITTED, now
            w.save(update_fields=["status", "submitted_at"])
