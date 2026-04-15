from django.urls import path
from django.contrib.auth import views as auth_views
from . import views

urlpatterns = [
    path("", views.home_view, name="home"),
    path("upload/", views.upload_view, name="upload"),
    path("upload/init/", views.upload_init, name="upload_init"),
    path("upload/chunk/", views.upload_chunk, name="upload_chunk"),
    path("upload/complete/", views.upload_complete, name="upload_complete"),
    path("exam/<int:exam_id>/delete/", views.delete_exam, name="delete_exam"),
    path("login/", auth_views.LoginView.as_view(template_name="registration/login.html"), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("progress/<int:exam_id>/", views.progress_view, name="progress"),
    path("progress/<int:exam_id>/api/", views.progress_api, name="progress_api"),
    path("results/<int:exam_id>/", views.results_view, name="results"),
    path("results/<int:exam_id>/api/", views.results_api, name="results_api"),
    path("results/<int:exam_id>/page/<int:page_id>/update/", views.update_digit_code, name="update_digit_code"),
    path("results/<int:exam_id>/page/<int:page_id>/annotated.png", views.annotated_image, name="annotated_image"),
    path("results/<int:exam_id>/fix-digit-codes/", views.fix_digit_codes, name="fix_digit_codes"),
    path("results/<int:exam_id>/reupload/", views.reupload_exam, name="reupload_exam"),
    path("results/<int:exam_id>/export.csv", views.export_csv, name="export_csv"),
]
