from django.contrib import admin
from .models import ExamUpload, PageResult


@admin.register(ExamUpload)
class ExamUploadAdmin(admin.ModelAdmin):
    list_display = ("id", "exam_name", "course_id", "status", "progress_current", "progress_total", "created_at")


@admin.register(PageResult)
class PageResultAdmin(admin.ModelAdmin):
    list_display = ("id", "exam", "page_number", "digit_code", "created_at")
