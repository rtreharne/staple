from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("extractor", "0005_progress_fields"),
    ]

    operations = [
        migrations.AddField(
            model_name="examupload",
            name="started_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
