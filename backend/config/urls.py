from django.urls import path

from planner import views

urlpatterns = [
    path("api/health", views.health),
    path("api/trips/plan", views.plan),
    path("api/geocode", views.geocode),
]
