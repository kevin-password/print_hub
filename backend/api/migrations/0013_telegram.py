import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('api', '0012_expo_push'), ('stations', '0001_initial'), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]

    operations = [
        migrations.CreateModel(name='TelegramLink', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('chat_id', models.BigIntegerField()),
            ('tg_user_id', models.BigIntegerField(db_index=True)),
            ('tg_username', models.CharField(blank=True, max_length=64)),
            ('created_at', models.DateTimeField(auto_now_add=True)),
            ('user', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='telegram_link', to=settings.AUTH_USER_MODEL)),
        ]),
        migrations.CreateModel(name='TelegramChat', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('chat_id', models.BigIntegerField(unique=True)),
            ('kind', models.CharField(max_length=10)),
            ('title', models.CharField(blank=True, max_length=120)),
            ('created_at', models.DateTimeField(auto_now_add=True)),
            ('station', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='+', to='stations.station')),
        ]),
        migrations.CreateModel(name='TelegramCode', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('code', models.CharField(max_length=16, unique=True)),
            ('kind', models.CharField(max_length=10)),
            ('ref_id', models.PositiveIntegerField(blank=True, null=True)),
            ('expires_at', models.DateTimeField()),
        ]),
    ]
