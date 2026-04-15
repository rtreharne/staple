from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("extractor", "0003_canvas_fields"),
    ]

    operations = [
        migrations.CreateModel(
            name="CanvasUser",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("sis_user_id", models.CharField(blank=True, default="", max_length=128)),
                ("sortable_name", models.CharField(blank=True, default="", max_length=255)),
                ("raw", models.JSONField(default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("exam", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="canvas_users", to="extractor.examupload")),
            ],
        ),
        migrations.AddIndex(
            model_name="canvasuser",
            index=models.Index(fields=["exam", "sis_user_id"], name="extractor__exam_sis_user_id_idx"),
        ),
    ]
