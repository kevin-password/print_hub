import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('api', '0010_cares'), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]

    operations = [
        migrations.AddField('caresettings', 'mtn_phone', models.CharField(blank=True, max_length=20)),
        migrations.AddField('caresettings', 'mtn_name', models.CharField(blank=True, max_length=100)),
        migrations.AddField('caresettings', 'airtel_phone', models.CharField(blank=True, max_length=20)),
        migrations.AddField('caresettings', 'airtel_name', models.CharField(blank=True, max_length=100)),
        migrations.AddField('carespend', 'receipt_photo', models.TextField(blank=True)),
        migrations.CreateModel(name='CareUpdate', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('title', models.CharField(max_length=120)),
            ('body', models.TextField(blank=True)),
            ('happened_on', models.DateField()),
            ('photo', models.TextField(blank=True)),
            ('created_at', models.DateTimeField(auto_now_add=True)),
            ('school', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='updates', to='api.careschool')),
        ], options={'ordering': ['-happened_on', '-id']}),
        migrations.CreateModel(name='ClientError', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('fingerprint', models.CharField(max_length=40, unique=True)),
            ('kind', models.CharField(default='crash', max_length=12)),
            ('message', models.CharField(max_length=300)),
            ('stack', models.TextField(blank=True)),
            ('page', models.CharField(blank=True, max_length=200)),
            ('source', models.CharField(blank=True, max_length=200)),
            ('device', models.CharField(blank=True, max_length=200)),
            ('build', models.CharField(blank=True, max_length=40)),
            ('count', models.PositiveIntegerField(default=1)),
            ('resolved', models.BooleanField(default=False)),
            ('first_seen', models.DateTimeField(auto_now_add=True)),
            ('last_seen', models.DateTimeField(auto_now=True)),
            ('user', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
        ], options={'ordering': ['resolved', '-last_seen']}),
    ]
