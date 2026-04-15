from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("extractor", "0012_exam_owner"),
    ]

    operations = [
        migrations.AddField(
            model_name="pageresult",
            name="auto_fixed",
            field=models.BooleanField(default=False),
        ),
    ]

