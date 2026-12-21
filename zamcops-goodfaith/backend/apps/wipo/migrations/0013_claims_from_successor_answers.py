from django.db import migrations
from django.db.models import Q


def fill(apps, schema_editor):
    K, C = apps.get_model("wipo", "KycRecord"), apps.get_model("wipo", "EstateClaim")
    for r in K.objects.filter(Q(kind__icontains="succes") | Q(status="SUCCESSOR")).exclude(status="SUPERSEDED"):
        if C.objects.filter(kyc_id=r.id).exists():
            continue
        C.objects.create(party_id=r.party_id if r.status == "SUCCESSOR" else None, kyc_id=r.id,
                         name=" ".join(x for x in [r.first_name, r.last_name] if x)[:200] or "(no name)",
                         phone=r.mobile, email=r.email, id_number=r.id_number, note="From the KYC form")


class Migration(migrations.Migration):
    dependencies = [("wipo", "0012_claim_owner_optional")]
    operations = [migrations.RunPython(fill, migrations.RunPython.noop)]
