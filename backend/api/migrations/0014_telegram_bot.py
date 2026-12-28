from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('api', '0013_telegram')]
    operations = [
        migrations.AddField(model_name='telegramlink', name='muted', field=models.BooleanField(default=False)),
        migrations.CreateModel(
            name='TelegramNote',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('key', models.CharField(max_length=80, unique=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
        ),
    ]
