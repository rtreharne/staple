# Generated manually
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="ExamUpload",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("exam_name", models.CharField(max_length=255)),
                ("course_id", models.CharField(blank=True, max_length=100, null=True)),
                ("zip_file", models.FileField(upload_to="uploads/zips/")),
                ("merged_pdf", models.FileField(blank=True, null=True, upload_to="uploads/pdfs/")),
                ("status", models.CharField(choices=[("queued", "Queued"), ("processing", "Processing"), ("done", "Done"), ("error", "Error")], default="queued", max_length=20)),
                ("progress_current", models.PositiveIntegerField(default=0)),
                ("progress_total", models.PositiveIntegerField(default=0)),
                ("message", models.TextField(blank=True, default="")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
        ),
        migrations.CreateModel(
            name="PageResult",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("page_number", models.PositiveIntegerField()),
                ("digit_code", models.CharField(blank=True, default="", max_length=32)),
                ("answers_json", models.JSONField(default=dict)),
                ("digits_json", models.JSONField(default=dict)),
                ("annotated_image", models.ImageField(blank=True, null=True, upload_to="outputs/annotated/")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("exam", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="pages", to="extractor.examupload")),
            ],
            options={
                "ordering": ["page_number"],
                "unique_together": {("exam", "page_number")},
            },
        ),
    ]
