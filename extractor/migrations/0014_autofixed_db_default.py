from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("extractor", "0013_page_autofixed"),
    ]

    operations = [
        migrations.RunSQL(
            sql="ALTER TABLE extractor_pageresult ALTER COLUMN auto_fixed SET DEFAULT false;",
            reverse_sql="ALTER TABLE extractor_pageresult ALTER COLUMN auto_fixed DROP DEFAULT;",
        ),
    ]

