from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("extractor", "0008_fun_fact_updated_at"),
    ]

    operations = [
        migrations.AddField(
            model_name="examupload",
            name="fun_fact_history",
            field=models.JSONField(default=list),
        ),
    ]
