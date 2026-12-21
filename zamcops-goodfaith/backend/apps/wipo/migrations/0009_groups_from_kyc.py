from django.db import migrations

SKIP = {"n/a", "na", "none", "nil", "no", "-", ""}


def fill(apps, schema_editor):
    K, G = apps.get_model("wipo", "KycRecord"), apps.get_model("wipo", "GroupMembership")
    for r in K.objects.filter(status="APPLIED").exclude(group_name="").exclude(party=None):
        name = " ".join(r.group_name.split()).strip(" .,-")[:200]
        if name.lower() not in SKIP and not G.objects.filter(party_id=r.party_id, name__iexact=name).exists():
            G.objects.create(party_id=r.party_id, name=name, source="KYC")


class Migration(migrations.Migration):
    dependencies = [("wipo", "0008_groups")]
    operations = [migrations.RunPython(fill, migrations.RunPython.noop)]
