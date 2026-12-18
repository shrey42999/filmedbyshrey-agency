from django.db import migrations, models


def rename_default_agency(apps, schema_editor):
    settings = apps.get_model("core", "SiteSettings")
    previous_name = settings._meta.get_field("agency_name").get_default()
    settings.objects.using(schema_editor.connection.alias).filter(
        agency_name=previous_name
    ).update(agency_name="filmedbyshrey")


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0002_hero_image"),
    ]

    operations = [
        migrations.RunPython(rename_default_agency, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="sitesettings",
            name="agency_name",
            field=models.CharField(default="filmedbyshrey", max_length=120),
        ),
    ]
