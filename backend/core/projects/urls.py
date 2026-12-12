from django.urls import path

from backend.core.projects.views import project_export

urlpatterns = [path("<str:project_id>/export", project_export, name="project-export")]
