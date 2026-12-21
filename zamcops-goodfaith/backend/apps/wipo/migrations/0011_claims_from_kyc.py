from django.db import migrations


def fill(apps, schema_editor):
    K, C = apps.get_model("wipo", "KycRecord"), apps.get_model("wipo", "EstateClaim")
    for r in K.objects.filter(status="SUCCESSOR").exclude(party=None):
        if not C.objects.filter(kyc_id=r.id).exists():
            C.objects.create(party_id=r.party_id, kyc_id=r.id, name=" ".join(x for x in [r.first_name, r.last_name] if x)[:200],
                             phone=r.mobile, email=r.email, id_number=r.id_number, note="From the KYC form")


class Migration(migrations.Migration):
    dependencies = [("wipo", "0010_estateclaim"), ("memberships", "0010_heir_member")]
    operations = [migrations.RunPython(fill, migrations.RunPython.noop)]
