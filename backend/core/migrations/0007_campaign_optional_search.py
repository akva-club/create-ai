from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0006_conversation_project")]
    operations = [
        migrations.AlterField(
            model_name="campaignrun",
            name="search",
            field=models.ForeignKey(null=True, on_delete=models.PROTECT, to="core.searchrun"),
        ),
    ]
