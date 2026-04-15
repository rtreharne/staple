from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("extractor", "0006_started_at"),
    ]

    operations = [
        migrations.AddField(
            model_name="examupload",
            name="fun_fact",
            field=models.TextField(blank=True, default=""),
        ),
    ]
