from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0013_video_job_lyrics")]

    operations = [
        migrations.AddField(
            model_name="conversation",
            name="references",
            field=models.JSONField(default=list),
        ),
    ]
