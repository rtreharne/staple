from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("extractor", "0007_fun_fact"),
    ]

    operations = [
        migrations.AddField(
            model_name="examupload",
            name="fun_fact_updated_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
