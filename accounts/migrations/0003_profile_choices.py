import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0002_phone_login'),
    ]

    operations = [
        migrations.AlterField(
            model_name='profile',
            name='city',
            field=models.CharField(blank=True, choices=[('الرياض', 'الرياض'), ('جدة', 'جدة'), ('مكة المكرمة', 'مكة المكرمة'), ('المدينة المنورة', 'المدينة المنورة'), ('الدمام', 'الدمام'), ('الخبر', 'الخبر'), ('الظهران', 'الظهران'), ('الأحساء', 'الأحساء'), ('القطيف', 'القطيف'), ('الجبيل', 'الجبيل'), ('الطائف', 'الطائف'), ('تبوك', 'تبوك'), ('بريدة', 'بريدة'), ('عنيزة', 'عنيزة'), ('الرس', 'الرس'), ('حائل', 'حائل'), ('أبها', 'أبها'), ('خميس مشيط', 'خميس مشيط'), ('جازان', 'جازان'), ('نجران', 'نجران'), ('الباحة', 'الباحة'), ('ينبع', 'ينبع'), ('رابغ', 'رابغ'), ('القنفذة', 'القنفذة'), ('بيشة', 'بيشة'), ('عرعر', 'عرعر'), ('سكاكا', 'سكاكا'), ('القريات', 'القريات'), ('حفر الباطن', 'حفر الباطن'), ('الخرج', 'الخرج'), ('المجمعة', 'المجمعة'), ('الزلفي', 'الزلفي'), ('الدوادمي', 'الدوادمي'), ('وادي الدواسر', 'وادي الدواسر'), ('شرورة', 'شرورة'), ('الوجه', 'الوجه'), ('العلا', 'العلا')], max_length=60, verbose_name='المدينة'),
        ),
        migrations.AlterField(
            model_name='profile',
            name='preferred_foot',
            field=models.CharField(blank=True, choices=[('right', 'اليمين'), ('left', 'اليسار'), ('both', 'الثنتين')], max_length=5, verbose_name='القدم المفضلة'),
        ),
        migrations.AlterField(
            model_name='profile',
            name='skill_level',
            field=models.PositiveSmallIntegerField(default=3, help_text='١ يعني مبتدئ، و٥ يعني محترف', validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(5)], verbose_name='المستوى'),
        ),
        migrations.AlterField(
            model_name='user',
            name='phone',
            field=models.CharField(blank=True, error_messages={'unique': 'هالرقم مسجّل قبل.'}, max_length=13, null=True, unique=True, validators=[django.core.validators.RegexValidator(message='الرقم غلط، اكتبه يبدأ بـ 5 مثل 5XXXXXXXX.', regex='^\\+9665\\d{8}$')], verbose_name='رقم الجوال'),
        ),
        migrations.AlterField(
            model_name='user',
            name='role',
            field=models.CharField(choices=[('player', 'لاعب'), ('stadium_owner', 'مالك ملعب'), ('organizer', 'منظم بطولات'), ('provider', 'مقدم خدمة رياضية')], default='player', max_length=20, verbose_name='وش تبي تكون؟'),
        ),
    ]
