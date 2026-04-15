from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("extractor", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="examupload",
            name="letter_threshold",
            field=models.FloatField(default=0.8),
        ),
        migrations.AddField(
            model_name="examupload",
            name="digit_threshold",
            field=models.FloatField(default=0.8),
        ),
    ]
