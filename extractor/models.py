from django.conf import settings
from django.db import models
import uuid


class ExamUpload(models.Model):
    STATUS_CHOICES = [
        ("queued", "Queued"),
        ("processing", "Processing"),
        ("done", "Done"),
        ("error", "Error"),
    ]

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="exam_uploads",
    )
    exam_name = models.CharField(max_length=255)
    course_id = models.CharField(max_length=100, blank=True, null=True)
    letter_threshold = models.FloatField(default=0.8)
    digit_threshold = models.FloatField(default=0.8)
    zip_file = models.FileField(upload_to="uploads/zips/")
    merged_pdf = models.FileField(upload_to="uploads/pdfs/", blank=True, null=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="queued")
    progress_current = models.PositiveIntegerField(default=0)
    progress_total = models.PositiveIntegerField(default=0)
    render_current = models.PositiveIntegerField(default=0)
    render_total = models.PositiveIntegerField(default=0)
    process_current = models.PositiveIntegerField(default=0)
    process_total = models.PositiveIntegerField(default=0)
    started_at = models.DateTimeField(blank=True, null=True)
    fun_fact = models.TextField(blank=True, default="")
    fun_fact_updated_at = models.DateTimeField(blank=True, null=True)
    fun_fact_history = models.JSONField(default=list)
    run_token = models.UUIDField(default=uuid.uuid4)
    model_page = models.ForeignKey(
        "extractor.PageResult",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="+",
    )
    message = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"{self.exam_name} ({self.id})"


class CanvasUser(models.Model):
    exam = models.ForeignKey(ExamUpload, on_delete=models.CASCADE, related_name="canvas_users")
    sis_user_id = models.CharField(max_length=128, blank=True, default="")
    sortable_name = models.CharField(max_length=255, blank=True, default="")
    raw = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["exam", "sis_user_id"]),
        ]

    def __str__(self) -> str:
        return f"{self.sis_user_id} ({self.exam_id})"


class PageResult(models.Model):
    exam = models.ForeignKey(ExamUpload, on_delete=models.CASCADE, related_name="pages")
    page_number = models.PositiveIntegerField()
    digit_code = models.CharField(max_length=32, blank=True, default="")
    sis_user_id = models.CharField(max_length=128, blank=True, default="")
    sortable_name = models.CharField(max_length=255, blank=True, default="")
    auto_fixed = models.BooleanField(default=False)
    score = models.PositiveIntegerField(default=0)
    score_total = models.PositiveIntegerField(default=0)
    answers_json = models.JSONField(default=dict)
    digits_json = models.JSONField(default=dict)
    annotated_image = models.ImageField(upload_to="outputs/annotated/", blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("exam", "page_number")
        ordering = ["page_number"]

    def __str__(self) -> str:
        return f"Exam {self.exam_id} Page {self.page_number}"


class ChunkedUpload(models.Model):
    """
    Tracks a large ZIP upload split into multiple chunks, to bypass proxy size limits.
    """

    STATUS_CHOICES = [
        ("uploading", "Uploading"),
        ("assembling", "Assembling"),
        ("done", "Done"),
        ("error", "Error"),
    ]

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="chunked_uploads")
    upload_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="uploading")
    message = models.TextField(blank=True, default="")

    original_name = models.CharField(max_length=255)
    size_bytes = models.BigIntegerField()
    chunk_size_bytes = models.PositiveIntegerField()
    total_chunks = models.PositiveIntegerField()

    # Store exam settings captured at init-time.
    exam_name = models.CharField(max_length=255)
    course_id = models.CharField(max_length=100, blank=True, null=True)
    letter_threshold = models.FloatField(default=0.8)
    digit_threshold = models.FloatField(default=0.8)

    received_chunks = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    exam = models.ForeignKey(
        ExamUpload,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )

    def __str__(self) -> str:
        return f"ChunkedUpload {self.upload_id} ({self.status})"
