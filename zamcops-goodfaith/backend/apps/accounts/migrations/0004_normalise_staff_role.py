from django.db import migrations


def forwards(apps, schema_editor):
    """Officers made by an older create_officer were saved with role "STAFF"; the real value is "staff"."""
    User = apps.get_model("accounts", "User")
    User.objects.filter(role="STAFF").update(role="staff")
    # Super administrators are staff too.
    User.objects.filter(is_superuser=True).exclude(role="staff").update(role="staff", is_staff=True)


class Migration(migrations.Migration):
    dependencies = [("accounts", "0003_alter_user_role")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
