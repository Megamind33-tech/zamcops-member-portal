"""Finding the people on a song. Members and everyone on the ZAMCOPS register can be picked by any name they are known by,
so a song reaches the right person, with the IPI number they already have. Nobody picking a name ever sees that number."""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import CharField, F, Q, Value
from django.db.models.functions import Concat, Replace

from apps.memberships.models import Member
from apps.zcore.identifiers import clean_ipi

from .models import Party
from .services import RepertoireError, party_for_member

GAPS = " -'.’"


def _tight(*fields):
    """The fields joined with no spaces or punctuation, so "Slap D" finds "Slapdee"."""
    x = Concat(*(F(f) for f in fields), Value(""), output_field=CharField())
    for ch in GAPS:
        x = Replace(x, Value(ch), Value(""))
    return x


def _matches(q: str, tight: str, *fields):
    words = [w for w in q.split() if len(w) >= 2]
    cond = Q(pk__in=[])
    if words:
        cond = Q()
        for w in words:
            one = Q()
            for f in fields:
                one |= Q(**{f"{f}__icontains": w})
            cond &= one
    squeezed = "".join(c for c in q if c not in GAPS)
    return cond | Q(**{f"{tight}__icontains": squeezed}) if len(squeezed) >= 3 else cond


def _main(names):
    return sorted(names, key=lambda n: (n.name_type != "PA", n.name_id))[0]


def find(q: str, me: Member, limit: int = 8) -> tuple[list, list[dict]]:
    """(active members, people on the register without an active account). `q` is a legal or stage name."""
    from apps.wipo.models import KycRecord, WipoName, WipoParty

    known = {}  # register party → the name that matched
    for n in WipoName.objects.annotate(tight=_tight("first_name", "name")).filter(_matches(q, "tight", "first_name", "name")).order_by("name", "name_id")[:60]:
        known.setdefault(n.party_id, n.full_name)
    for pid, stage in KycRecord.objects.filter(party__isnull=False, status__in=["MATCHED", "APPLIED"]).annotate(tight=_tight("stage_name")).filter(_matches(q, "tight", "stage_name")).values_list("party__party_id", "stage_name")[:30]:
        known.setdefault(pid, stage)
    names, linked = {}, {}
    for n in WipoName.objects.filter(party_id__in=known).select_related("member"):
        names.setdefault(n.party_id, []).append(n)
        if n.member_id and n.match == WipoName.Match.CONFIRMED:
            linked[n.party_id] = n.member
    base = Member.objects.filter(status=Member.Status.ACTIVE).exclude(pk=me.pk)
    direct = base.annotate(t1=_tight("legal_name"), t2=_tight("stage_name")).filter(_matches(q, "t1", "legal_name", "stage_name") | _matches(q, "t2", "legal_name", "stage_name"))
    members = list(base.filter(Q(pk__in=direct.values("pk")) | Q(pk__in=[m.pk for m in linked.values()])).order_by("legal_name")[:limit])
    register = []
    for pid in WipoParty.objects.filter(party_id__in=known).order_by("sort_name", "party_id").values_list("party_id", flat=True):
        m = linked.get(pid)
        if pid not in names or (m and (m.pk == me.pk or m.status == Member.Status.ACTIVE)):
            continue
        name = _main(names[pid]).full_name.title()
        also = known[pid].title()
        register.append({"register_id": pid, "name": name, "stage_name": "" if also == name else also})
    return members, register[: max(limit - len(members), 0)]


def register_party(register_id) -> Party:
    """The person behind one register record, with their IPI number. Always the same Party, whoever picks them."""
    from apps.wipo.models import WipoName, WipoParty

    pid = int(register_id) if str(register_id).isdigit() else 0
    names = list(WipoName.objects.filter(party_id=pid).select_related("member"))
    if not names or not WipoParty.objects.filter(party_id=pid).exists():
        raise RepertoireError("That person is not on the ZAMCOPS register.")
    if m := next((n.member for n in names if n.member_id and n.match == WipoName.Match.CONFIRMED), None):
        return party_for_member(m)
    ipi = ""
    for n in sorted(names, key=lambda n: (n.name_type != "PA", n.name_id)):
        try:
            ipi = ipi or clean_ipi(n.ipi)
        except ValidationError:
            continue
    p, _ = Party.objects.get_or_create(wipo_party_id=pid, defaults={"name": _main(names).full_name.title()[:200], "ipi_number": ipi,
                                       "is_publisher": WipoParty.objects.filter(party_id=pid, party_type="L").exists()})
    return p


@transaction.atomic
def adopt(member: Member, party_id: int) -> None:
    """The member is now linked to this register record: songs that already named them there become theirs."""
    theirs = Party.objects.select_for_update().filter(wipo_party_id=party_id, member__isnull=True).first()
    if not theirs:
        return
    if not Party.objects.filter(member=member).exists():
        theirs.member = member
        theirs.save(update_fields=["member"])
        return
    mine = party_for_member(member)
    for c in theirs.contributions.all():
        if not mine.contributions.filter(work_id=c.work_id, role=c.role).exists():
            c.party = mine
            c.save(update_fields=["party"])
    theirs.claims.update(holder=mine)
    theirs.wipo_party_id = None
    theirs.save(update_fields=["wipo_party_id"])
