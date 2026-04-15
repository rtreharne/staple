from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("extractor", "0002_thresholds"),
    ]

    operations = [
        migrations.AddField(
            model_name="pageresult",
            name="sis_user_id",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="pageresult",
            name="sortable_name",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
    ]
