from django.db import migrations

# The tariffs ZAMCOPS has specified. Staff can change or add rows in the admin;
# every payment copies its amount, so a later change never rewrites history.
SEED = [
    ("MEMBERSHIP_FIRST", "COMPOSER", "100.00", 1, "Composer first registration"),
    ("MEMBERSHIP_RENEWAL", "COMPOSER", "50.00", 1, "Composer annual renewal"),
    ("MEMBERSHIP_FIRST", "AUTHOR", "100.00", 1, "Author first registration"),
    ("MEMBERSHIP_RENEWAL", "AUTHOR", "50.00", 1, "Author annual renewal"),
    ("MEMBERSHIP_FIRST", "PUBLISHER", "1000.00", 1, "Music Publisher first registration"),
    ("MEMBERSHIP_RENEWAL", "PUBLISHER", "1000.00", 1, "Music Publisher annual renewal"),
    ("CATALOGUE_BLOCK", "", "250.00", 10, "Publisher catalogue: K250 per block of 10 songs"),
]


def seed(apps, schema_editor):
    Tariff = apps.get_model("memberships", "Tariff")
    for kind, cat, amount, block, note in SEED:
        Tariff.objects.get_or_create(kind=kind, category=cat, defaults={"amount": amount, "block_size": block, "note": note})
    # ISWC service charge exists but is OFF: amount 0 and inactive until ZAMCOPS approves a tariff.
    Tariff.objects.get_or_create(kind="ISWC_SERVICE", category="", defaults={"amount": "0.00", "active": False, "note": "Disabled pending ZAMCOPS approval"})


class Migration(migrations.Migration):
    dependencies = [("memberships", "0002_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
