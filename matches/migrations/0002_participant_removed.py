from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('matches', '0001_initial'),
    ]

    operations = [
        migrations.AlterField(
            model_name='participant',
            name='status',
            field=models.CharField(choices=[('joined', 'مشارك'), ('waiting', 'قائمة الانتظار'), ('left', 'انسحب'), ('removed', 'استبعده المنظم')], default='joined', max_length=8, verbose_name='الحالة'),
        ),
    ]
