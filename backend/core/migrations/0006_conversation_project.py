from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0005_conversations")]
    operations = [
        migrations.AddField(
            model_name="conversation",
            name="project",
            field=models.OneToOneField(
                null=True,
                on_delete=models.CASCADE,
                related_name="conversation",
                to="core.project",
            ),
        ),
    ]
