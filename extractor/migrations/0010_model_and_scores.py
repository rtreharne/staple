from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("extractor", "0009_fun_fact_history"),
    ]

    operations = [
        migrations.AddField(
            model_name="pageresult",
            name="score",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="pageresult",
            name="score_total",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="examupload",
            name="model_page",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to="extractor.pageresult"),
        ),
    ]
