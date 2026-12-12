from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0010_marketing_trends")]

    operations = [
        migrations.AddField(
            model_name="marketingplan",
            name="trend_digest",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
    ]
