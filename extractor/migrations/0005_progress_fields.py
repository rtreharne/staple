from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("extractor", "0004_canvas_users"),
    ]

    operations = [
        migrations.AddField(
            model_name="examupload",
            name="render_current",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="examupload",
            name="render_total",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="examupload",
            name="process_current",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="examupload",
            name="process_total",
            field=models.PositiveIntegerField(default=0),
        ),
    ]
