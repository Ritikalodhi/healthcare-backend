from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema, inline_serializer
from rest_framework import generics, permissions, serializers, status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from .models import Doctor, Patient, PatientDoctorMapping
from .permissions import IsCreator, IsCreatorOrReadOnly
from .serializers import (
    AssignedDoctorSerializer,
    DoctorSerializer,
    LoginSerializer,
    MappingSerializer,
    PatientSerializer,
    RegisterSerializer,
)

AuthResponseSerializer = inline_serializer(
    name="AuthResponse",
    fields={
        "user": inline_serializer(
            name="AuthUser",
            fields={
                "id": serializers.IntegerField(),
                "name": serializers.CharField(),
                "email": serializers.EmailField(),
            },
        ),
        "access": serializers.CharField(),
        "refresh": serializers.CharField(),
    },
)


def auth_payload(user):
    refresh = RefreshToken.for_user(user)
    return {
        "user": {"id": user.id, "name": user.first_name, "email": user.email},
        "access": str(refresh.access_token),
        "refresh": str(refresh),
    }


# --------------------------------------------------------------------------
# Health check
# --------------------------------------------------------------------------
class HealthView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    @extend_schema(
        responses=inline_serializer(
            name="Health", fields={"status": serializers.CharField()}
        ),
        tags=["System"],
    )
    def get(self, request):
        return Response({"status": "ok"})


# --------------------------------------------------------------------------
# Authentication
# --------------------------------------------------------------------------
@extend_schema(
    tags=["Auth"],
    summary="Register a new user and receive JWT tokens",
    responses={201: AuthResponseSerializer},
)
class RegisterView(generics.CreateAPIView):
    serializer_class = RegisterSerializer
    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "register"

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(auth_payload(user), status=status.HTTP_201_CREATED)


class LoginView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    @extend_schema(
        tags=["Auth"],
        summary="Log in and receive JWT access and refresh tokens",
        request=LoginSerializer,
        responses={200: AuthResponseSerializer},
    )
    def post(self, request):
        serializer = LoginSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]
        return Response(auth_payload(user), status=status.HTTP_200_OK)


# --------------------------------------------------------------------------
# Patients
# --------------------------------------------------------------------------
@extend_schema(tags=["Patients"])
class PatientListCreateView(generics.ListCreateAPIView):
    """List your patients (supports search, filter, ordering) or create one."""

    serializer_class = PatientSerializer
    filterset_fields = ["gender", "age"]
    search_fields = ["name", "phone", "address"]
    ordering_fields = ["name", "age", "created_at"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):  # schema generation
            return Patient.objects.none()
        return Patient.objects.filter(created_by=self.request.user)

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


@extend_schema(tags=["Patients"])
class PatientDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = PatientSerializer
    permission_classes = [permissions.IsAuthenticated, IsCreator]
    queryset = Patient.objects.all()
    http_method_names = ["get", "put", "delete", "head", "options"]


# --------------------------------------------------------------------------
# Doctors
# --------------------------------------------------------------------------
@extend_schema(tags=["Doctors"])
class DoctorListCreateView(generics.ListCreateAPIView):
    """List all doctors (supports search, filter, ordering) or create one."""

    serializer_class = DoctorSerializer
    queryset = Doctor.objects.all()
    filterset_fields = ["specialization", "experience_years"]
    search_fields = ["name", "email", "specialization"]
    ordering_fields = ["name", "experience_years", "created_at"]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


@extend_schema(tags=["Doctors"])
class DoctorDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = DoctorSerializer
    permission_classes = [permissions.IsAuthenticated, IsCreatorOrReadOnly]
    queryset = Doctor.objects.all()
    http_method_names = ["get", "put", "delete", "head", "options"]


# --------------------------------------------------------------------------
# Patient-Doctor mappings
# --------------------------------------------------------------------------
@extend_schema(tags=["Mappings"])
class MappingListCreateView(generics.ListCreateAPIView):
    """List all mappings or assign a doctor to one of your patients."""

    serializer_class = MappingSerializer
    queryset = PatientDoctorMapping.objects.select_related("patient", "doctor")
    filterset_fields = ["patient", "doctor"]
    ordering_fields = ["created_at"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return PatientDoctorMapping.objects.none()
        return super().get_queryset().filter(patient__created_by=self.request.user)

    def perform_create(self, serializer):
        serializer.save(assigned_by=self.request.user)


class MappingDetailView(APIView):
    """
    GET    /api/mappings/<patient_id>/  -> doctors assigned to that patient
    DELETE /api/mappings/<id>/          -> remove a mapping by its own id
    """

    @extend_schema(
        tags=["Mappings"],
        summary="Get all doctors assigned to a patient",
        parameters=[
            OpenApiParameter("pk", int, OpenApiParameter.PATH, description="Patient ID")
        ],
        responses=inline_serializer(
            name="PatientDoctors",
            fields={
                "patient": inline_serializer(
                    name="PatientBrief",
                    fields={
                        "id": serializers.IntegerField(),
                        "name": serializers.CharField(),
                    },
                ),
                "doctors": AssignedDoctorSerializer(many=True),
            },
        ),
    )
    def get(self, request, pk):
        patient = get_object_or_404(Patient, pk=pk)
        if patient.created_by_id != request.user.id:
            return Response(
                {"detail": "You do not have permission to view this patient."},
                status=status.HTTP_403_FORBIDDEN,
            )
        mappings = PatientDoctorMapping.objects.filter(patient=patient).select_related(
            "doctor"
        )
        return Response(
            {
                "patient": {"id": patient.id, "name": patient.name},
                "doctors": AssignedDoctorSerializer(mappings, many=True).data,
            }
        )

    @extend_schema(
        tags=["Mappings"],
        summary="Remove a patient-doctor mapping",
        parameters=[
            OpenApiParameter("pk", int, OpenApiParameter.PATH, description="Mapping ID")
        ],
        responses={204: None},
    )
    def delete(self, request, pk):
        mapping = get_object_or_404(
            PatientDoctorMapping.objects.select_related("patient"), pk=pk
        )
        if mapping.patient.created_by_id != request.user.id:
            return Response(
                {"detail": "You do not have permission to remove this mapping."},
                status=status.HTTP_403_FORBIDDEN,
            )
        mapping.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
