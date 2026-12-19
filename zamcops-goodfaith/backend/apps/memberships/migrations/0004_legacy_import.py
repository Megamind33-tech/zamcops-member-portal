from django.db import migrations, models


def seed(apps, schema_editor):
    Tariff = apps.get_model("memberships", "Tariff")
    Tariff.objects.get_or_create(kind="ACTIVATION", category="", defaults={"amount": "50.00", "note": "Activation of members added by ZAMCOPS staff (K50)"})


class Migration(migrations.Migration):
    dependencies = [("memberships", "0003_seed_tariffs")]
    operations = [
        migrations.AddField(model_name="member", name="legacy_import", field=models.BooleanField(default=False, help_text="Added from a staff CSV import; becomes active only after the activation fee is paid and staff activate them.")),
        migrations.RunPython(seed, migrations.RunPython.noop),
    ]
