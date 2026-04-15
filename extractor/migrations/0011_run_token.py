from django.db import migrations, models
import uuid


class Migration(migrations.Migration):

    dependencies = [
        ("extractor", "0010_model_and_scores"),
    ]

    operations = [
        migrations.AddField(
            model_name="examupload",
            name="run_token",
            field=models.UUIDField(default=uuid.uuid4),
        ),
    ]
