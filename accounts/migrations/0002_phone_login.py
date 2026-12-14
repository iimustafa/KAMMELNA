import django.core.validators
import re

from django.db import migrations, models


def normalize_existing(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    seen = set()
    for user in User.objects.exclude(phone__isnull=True):
        digits = re.sub(r"\D", "", user.phone or "")
        for prefix in ("00966", "966"):
            if digits.startswith(prefix):
                digits = digits[len(prefix):]
                break
        if len(digits) == 10 and digits.startswith("05"):
            digits = digits[1:]
        digits = "+966" + digits
        valid = re.fullmatch(r"\+9665\d{8}", digits) and digits not in seen
        user.phone = digits if valid else None
        if valid:
            seen.add(digits)
        user.save(update_fields=["phone"])


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0001_initial'),
    ]

    operations = [
        migrations.AlterField(
            model_name='user',
            name='phone',
            field=models.CharField(blank=True, max_length=16, null=True, verbose_name='رقم الجوال'),
        ),
        migrations.RunPython(normalize_existing, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='user',
            name='phone',
            field=models.CharField(blank=True, error_messages={'unique': 'رقم الجوال هذا مسجل مسبقًا.'}, max_length=13, null=True, unique=True, validators=[django.core.validators.RegexValidator(message='اكتب رقم جوال سعودي صحيح يبدأ بـ 5، مثل 5XXXXXXXX.', regex='^\\+9665\\d{8}$')], verbose_name='رقم الجوال'),
        ),
    ]
