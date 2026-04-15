from django import forms


class UploadForm(forms.Form):
    exam_name = forms.CharField(max_length=255, label="Exam name")
    course_id = forms.CharField(max_length=100, label="Canvas course SIS ID", required=False)
    letter_threshold = forms.FloatField(label="Letter threshold", initial=0.8)
    digit_threshold = forms.FloatField(label="Digit threshold", initial=0.8)
    zip_file = forms.FileField(label="ZIP file (PDFs only)")

    def clean_zip_file(self):
        zip_file = self.cleaned_data["zip_file"]
        if not zip_file.name.lower().endswith(".zip"):
            raise forms.ValidationError("Upload must be a .zip file")
        return zip_file
