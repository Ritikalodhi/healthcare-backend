from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from . import views

urlpatterns = [
    # System
    path("health/", views.HealthView.as_view(), name="health"),
    # Auth
    path("auth/register/", views.RegisterView.as_view(), name="register"),
    path("auth/login/", views.LoginView.as_view(), name="login"),
    path("auth/token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    # Patients
    path("patients/", views.PatientListCreateView.as_view(), name="patient-list"),
    path("patients/<int:pk>/", views.PatientDetailView.as_view(), name="patient-detail"),
    # Doctors
    path("doctors/", views.DoctorListCreateView.as_view(), name="doctor-list"),
    path("doctors/<int:pk>/", views.DoctorDetailView.as_view(), name="doctor-detail"),
    # Mappings
    path("mappings/", views.MappingListCreateView.as_view(), name="mapping-list"),
    path("mappings/<int:pk>/", views.MappingDetailView.as_view(), name="mapping-detail"),
]
