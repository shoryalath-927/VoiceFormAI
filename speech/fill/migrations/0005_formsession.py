from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('fill', '0004_filledform_image_data'),
    ]

    operations = [
        migrations.CreateModel(
            name='FormSession',
            fields=[
                ('id',         models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('title',      models.CharField(max_length=200)),
                ('fields',     models.JSONField(default=list)),
                ('image_data', models.TextField(blank=True)),
                ('profile_id', models.IntegerField(null=True, blank=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
        ),
    ]
