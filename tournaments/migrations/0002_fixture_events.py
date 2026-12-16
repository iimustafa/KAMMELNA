import django.core.validators
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('tournaments', '0001_initial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='FixtureEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('kind', models.CharField(choices=[('goal', 'هدف'), ('own_goal', 'هدف عكسي'), ('yellow', 'بطاقة صفراء'), ('red', 'بطاقة حمراء')], max_length=8, verbose_name='النوع')),
                ('minute', models.PositiveSmallIntegerField(blank=True, null=True, validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(130)], verbose_name='الدقيقة')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('assist', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='tournament_assists', to=settings.AUTH_USER_MODEL, verbose_name='صانع الهدف')),
                ('entry', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='events', to='tournaments.entry', verbose_name='الفريق')),
                ('fixture', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='events', to='tournaments.fixture')),
                ('player', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='tournament_events', to=settings.AUTH_USER_MODEL, verbose_name='اللاعب')),
            ],
            options={
                'verbose_name': 'حدث مباراة',
                'verbose_name_plural': 'أحداث المباريات',
                'ordering': ['minute', 'created_at', 'pk'],
            },
        ),
    ]
