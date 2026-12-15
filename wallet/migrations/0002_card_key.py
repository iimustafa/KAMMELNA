import secrets

from django.db import migrations, models

import wallet.models


def give_each_card_its_own_key(apps, schema_editor):
    WalletPass = apps.get_model("wallet", "WalletPass")
    for record in WalletPass.objects.all():
        record.card_key = secrets.token_urlsafe(24)
        record.save(update_fields=["card_key"])


class Migration(migrations.Migration):
    dependencies = [("wallet", "0001_initial")]

    operations = [
        migrations.AddField(model_name="walletpass", name="card_key", field=models.CharField(default="", editable=False, max_length=64)),
        migrations.RunPython(give_each_card_its_own_key, migrations.RunPython.noop),
        migrations.AlterField(model_name="walletpass", name="card_key",
                              field=models.CharField(default=wallet.models.new_token, editable=False, max_length=64)),
    ]
