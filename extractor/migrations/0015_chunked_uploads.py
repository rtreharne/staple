from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import uuid


class Migration(migrations.Migration):

    dependencies = [
        ("extractor", "0014_autofixed_db_default"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ChunkedUpload",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("upload_id", models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                ("status", models.CharField(choices=[("uploading", "Uploading"), ("assembling", "Assembling"), ("done", "Done"), ("error", "Error")], default="uploading", max_length=20)),
                ("message", models.TextField(blank=True, default="")),
                ("original_name", models.CharField(max_length=255)),
                ("size_bytes", models.BigIntegerField()),
                ("chunk_size_bytes", models.PositiveIntegerField()),
                ("total_chunks", models.PositiveIntegerField()),
                ("exam_name", models.CharField(max_length=255)),
                ("course_id", models.CharField(blank=True, max_length=100, null=True)),
                ("letter_threshold", models.FloatField(default=0.8)),
                ("digit_threshold", models.FloatField(default=0.8)),
                ("received_chunks", models.PositiveIntegerField(default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("exam", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to="extractor.examupload")),
                ("owner", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="chunked_uploads", to=settings.AUTH_USER_MODEL)),
            ],
        ),
    ]

