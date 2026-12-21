from django.db import migrations


def fix(apps, schema_editor):
    from apps.wipo.kyc import _phone

    K = apps.get_model("wipo", "KycRecord")
    for r in K.objects.all():
        new = {f: _phone(getattr(r, f)) for f in ("mobile", "mobile_money", "kin_phone")}
        if any(new[f] != getattr(r, f) for f in new):
            K.objects.filter(pk=r.pk).update(**new)


class Migration(migrations.Migration):
    dependencies = [("wipo", "0005_kyc")]
    operations = [migrations.RunPython(fix, migrations.RunPython.noop)]
