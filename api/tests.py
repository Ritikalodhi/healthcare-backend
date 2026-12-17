from django.contrib.auth.models import User
from django.core.cache import cache
from rest_framework import status
from rest_framework.test import APITestCase

from .models import Doctor, Patient, PatientDoctorMapping

PASSWORD = "StrongPass#123"


def make_user(email="asha@example.com", name="Asha"):
    return User.objects.create_user(
        username=email, email=email, password=PASSWORD, first_name=name
    )


class BaseAPITestCase(APITestCase):
    def setUp(self):
        cache.clear()  # reset throttle counters between tests
        self.user = make_user()
        self.other = make_user("bob@example.com", "Bob")

    def login_as(self, email):
        r = self.client.post(
            "/api/auth/login/", {"email": email, "password": PASSWORD}, format="json"
        )
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {r.json()['access']}")

    def logout(self):
        self.client.credentials()


class AuthTests(BaseAPITestCase):
    def test_register_returns_user_and_tokens(self):
        r = self.client.post(
            "/api/auth/register/",
            {"name": "New", "email": "new@example.com", "password": PASSWORD},
            format="json",
        )
        self.assertEqual(r.status_code, 201)
        body = r.json()
        self.assertEqual(body["user"]["email"], "new@example.com")
        self.assertIn("access", body)
        self.assertIn("refresh", body)
        self.assertNotIn("password", body["user"])

    def test_register_token_is_usable_immediately(self):
        r = self.client.post(
            "/api/auth/register/",
            {"name": "New", "email": "new@example.com", "password": PASSWORD},
            format="json",
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {r.json()['access']}")
        self.assertEqual(self.client.get("/api/patients/").status_code, 200)

    def test_register_duplicate_email_rejected(self):
        r = self.client.post(
            "/api/auth/register/",
            {"name": "X", "email": "ASHA@example.com", "password": PASSWORD},
            format="json",
        )
        self.assertEqual(r.status_code, 400)

    def test_register_weak_password_rejected(self):
        r = self.client.post(
            "/api/auth/register/",
            {"name": "X", "email": "x@example.com", "password": "12345678"},
            format="json",
        )
        self.assertEqual(r.status_code, 400)

    def test_register_missing_fields_rejected(self):
        r = self.client.post("/api/auth/register/", {"email": "x@example.com"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("name", r.json())
        self.assertIn("password", r.json())

    def test_login_success_returns_tokens(self):
        r = self.client.post(
            "/api/auth/login/",
            {"email": "asha@example.com", "password": PASSWORD},
            format="json",
        )
        self.assertEqual(r.status_code, 200)
        self.assertIn("access", r.json())
        self.assertIn("refresh", r.json())

    def test_login_wrong_password_rejected(self):
        r = self.client.post(
            "/api/auth/login/",
            {"email": "asha@example.com", "password": "wrong"},
            format="json",
        )
        self.assertEqual(r.status_code, 400)

    def test_login_is_rate_limited(self):
        statuses = [
            self.client.post(
                "/api/auth/login/",
                {"email": "asha@example.com", "password": "wrong"},
                format="json",
            ).status_code
            for _ in range(12)
        ]
        self.assertIn(429, statuses)

    def test_refresh_token_returns_new_access_token(self):
        r = self.client.post(
            "/api/auth/login/",
            {"email": "asha@example.com", "password": PASSWORD},
            format="json",
        )
        r2 = self.client.post(
            "/api/auth/token/refresh/", {"refresh": r.json()["refresh"]}, format="json"
        )
        self.assertEqual(r2.status_code, 200)
        self.assertIn("access", r2.json())

    def test_protected_endpoints_require_token(self):
        for url in ("/api/patients/", "/api/doctors/", "/api/mappings/", "/api/patients/1/"):
            self.assertEqual(self.client.get(url).status_code, 401, url)

    def test_invalid_token_rejected(self):
        self.client.credentials(HTTP_AUTHORIZATION="Bearer not-a-real-token")
        self.assertEqual(self.client.get("/api/patients/").status_code, 401)

    def test_health_endpoint_is_public(self):
        r = self.client.get("/api/health/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"status": "ok"})


class PatientTests(BaseAPITestCase):
    def setUp(self):
        super().setUp()
        self.login_as("asha@example.com")

    def payload(self, **kw):
        data = {"name": "Ravi", "age": 40, "gender": "male", "phone": "9999999999"}
        data.update(kw)
        return data

    def test_create_patient_sets_owner(self):
        r = self.client.post("/api/patients/", self.payload(), format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["created_by"], self.user.id)

    def test_create_patient_cannot_spoof_owner(self):
        r = self.client.post(
            "/api/patients/", self.payload(created_by=self.other.id), format="json"
        )
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["created_by"], self.user.id)

    def test_create_patient_validation(self):
        r = self.client.post("/api/patients/", {"name": "x"}, format="json")
        self.assertEqual(r.status_code, 400)
        r = self.client.post("/api/patients/", self.payload(gender="alien"), format="json")
        self.assertEqual(r.status_code, 400)
        r = self.client.post("/api/patients/", self.payload(age=-3), format="json")
        self.assertEqual(r.status_code, 400)

    def test_list_only_returns_own_patients(self):
        Patient.objects.create(created_by=self.user, name="Mine", age=30, gender="male")
        Patient.objects.create(created_by=self.other, name="Theirs", age=30, gender="male")
        r = self.client.get("/api/patients/")
        self.assertEqual(r.status_code, 200)
        names = [p["name"] for p in r.json()["results"]]
        self.assertEqual(names, ["Mine"])

    def test_list_is_paginated(self):
        for i in range(15):
            Patient.objects.create(created_by=self.user, name=f"P{i}", age=20, gender="male")
        r = self.client.get("/api/patients/")
        body = r.json()
        self.assertEqual(body["count"], 15)
        self.assertEqual(len(body["results"]), 10)
        self.assertIsNotNone(body["next"])
        r2 = self.client.get("/api/patients/?page=2")
        self.assertEqual(len(r2.json()["results"]), 5)

    def test_search_filter_and_ordering(self):
        Patient.objects.create(created_by=self.user, name="Ravi", age=40, gender="male")
        Patient.objects.create(created_by=self.user, name="Sita", age=25, gender="female")
        Patient.objects.create(created_by=self.user, name="Ravina", age=30, gender="female")
        r = self.client.get("/api/patients/?search=ravi")
        self.assertEqual(sorted(p["name"] for p in r.json()["results"]), ["Ravi", "Ravina"])
        r = self.client.get("/api/patients/?gender=female")
        self.assertEqual(r.json()["count"], 2)
        r = self.client.get("/api/patients/?ordering=age")
        self.assertEqual([p["age"] for p in r.json()["results"]], [25, 30, 40])

    def test_retrieve_update_delete_own_patient(self):
        p = Patient.objects.create(created_by=self.user, name="Ravi", age=40, gender="male")
        self.assertEqual(self.client.get(f"/api/patients/{p.id}/").status_code, 200)
        r = self.client.put(
            f"/api/patients/{p.id}/", self.payload(name="Ravi K", age=41), format="json"
        )
        self.assertEqual(r.status_code, 200)
        p.refresh_from_db()
        self.assertEqual((p.name, p.age), ("Ravi K", 41))
        self.assertEqual(self.client.delete(f"/api/patients/{p.id}/").status_code, 204)
        self.assertFalse(Patient.objects.filter(id=p.id).exists())

    def test_patch_not_allowed(self):
        p = Patient.objects.create(created_by=self.user, name="Ravi", age=40, gender="male")
        r = self.client.patch(f"/api/patients/{p.id}/", {"age": 50}, format="json")
        self.assertEqual(r.status_code, 405)

    def test_cannot_access_other_users_patient(self):
        p = Patient.objects.create(created_by=self.other, name="Theirs", age=30, gender="male")
        self.assertEqual(self.client.get(f"/api/patients/{p.id}/").status_code, 403)
        r = self.client.put(f"/api/patients/{p.id}/", self.payload(), format="json")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.client.delete(f"/api/patients/{p.id}/").status_code, 403)
        self.assertTrue(Patient.objects.filter(id=p.id).exists())

    def test_missing_patient_returns_404(self):
        self.assertEqual(self.client.get("/api/patients/9999/").status_code, 404)


class DoctorTests(BaseAPITestCase):
    def setUp(self):
        super().setUp()
        self.login_as("asha@example.com")

    def payload(self, **kw):
        data = {
            "name": "Meera",
            "email": "meera@hosp.com",
            "specialization": "Cardiology",
            "experience_years": 10,
        }
        data.update(kw)
        return data

    def test_create_doctor(self):
        r = self.client.post("/api/doctors/", self.payload(), format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["created_by"], self.user.id)

    def test_duplicate_doctor_email_rejected(self):
        self.client.post("/api/doctors/", self.payload(), format="json")
        r = self.client.post("/api/doctors/", self.payload(name="Other"), format="json")
        self.assertEqual(r.status_code, 400)

    def test_all_users_can_list_all_doctors(self):
        Doctor.objects.create(created_by=self.other, name="D1", email="d1@x.com", specialization="ENT")
        Doctor.objects.create(created_by=self.user, name="D2", email="d2@x.com", specialization="ENT")
        r = self.client.get("/api/doctors/")
        self.assertEqual(r.json()["count"], 2)

    def test_search_and_filter(self):
        Doctor.objects.create(created_by=self.user, name="Meera", email="m@x.com", specialization="Cardiology")
        Doctor.objects.create(created_by=self.user, name="Arun", email="a@x.com", specialization="ENT")
        r = self.client.get("/api/doctors/?search=cardio")
        self.assertEqual([d["name"] for d in r.json()["results"]], ["Meera"])
        r = self.client.get("/api/doctors/?specialization=ENT")
        self.assertEqual([d["name"] for d in r.json()["results"]], ["Arun"])

    def test_retrieve_update_delete_own_doctor(self):
        d = Doctor.objects.create(created_by=self.user, name="Meera", email="m@x.com", specialization="ENT")
        self.assertEqual(self.client.get(f"/api/doctors/{d.id}/").status_code, 200)
        r = self.client.put(f"/api/doctors/{d.id}/", self.payload(email="m@x.com"), format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.client.delete(f"/api/doctors/{d.id}/").status_code, 204)

    def test_can_read_but_not_modify_others_doctor(self):
        d = Doctor.objects.create(created_by=self.other, name="D", email="d@x.com", specialization="ENT")
        self.assertEqual(self.client.get(f"/api/doctors/{d.id}/").status_code, 200)
        r = self.client.put(f"/api/doctors/{d.id}/", self.payload(email="d@x.com"), format="json")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.client.delete(f"/api/doctors/{d.id}/").status_code, 403)
        self.assertTrue(Doctor.objects.filter(id=d.id).exists())


class MappingTests(BaseAPITestCase):
    def setUp(self):
        super().setUp()
        self.patient = Patient.objects.create(created_by=self.user, name="Ravi", age=40, gender="male")
        self.patient2 = Patient.objects.create(created_by=self.user, name="Sita", age=30, gender="female")
        self.doctor = Doctor.objects.create(created_by=self.user, name="Meera", email="m@x.com", specialization="Cardiology")
        self.doctor2 = Doctor.objects.create(created_by=self.user, name="Arun", email="a@x.com", specialization="ENT")
        self.login_as("asha@example.com")

    def test_assign_doctor_to_patient(self):
        r = self.client.post(
            "/api/mappings/", {"patient": self.patient.id, "doctor": self.doctor.id}, format="json"
        )
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["patient_name"], "Ravi")
        self.assertEqual(r.json()["doctor_name"], "Meera")

    def test_duplicate_mapping_rejected(self):
        data = {"patient": self.patient.id, "doctor": self.doctor.id}
        self.client.post("/api/mappings/", data, format="json")
        r = self.client.post("/api/mappings/", data, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(PatientDoctorMapping.objects.count(), 1)

    def test_mapping_with_nonexistent_ids_rejected(self):
        r = self.client.post("/api/mappings/", {"patient": 999, "doctor": 999}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_cannot_assign_doctor_to_other_users_patient(self):
        self.login_as("bob@example.com")
        r = self.client.post(
            "/api/mappings/", {"patient": self.patient.id, "doctor": self.doctor.id}, format="json"
        )
        self.assertEqual(r.status_code, 400)
        self.assertEqual(PatientDoctorMapping.objects.count(), 0)

    def test_list_all_mappings(self):
        PatientDoctorMapping.objects.create(patient=self.patient, doctor=self.doctor, assigned_by=self.user)
        PatientDoctorMapping.objects.create(patient=self.patient2, doctor=self.doctor, assigned_by=self.user)
        r = self.client.get("/api/mappings/")
        self.assertEqual(r.json()["count"], 2)
        r = self.client.get(f"/api/mappings/?patient={self.patient.id}")
        self.assertEqual(r.json()["count"], 1)

    def test_get_doctors_for_patient(self):
        PatientDoctorMapping.objects.create(patient=self.patient, doctor=self.doctor, assigned_by=self.user)
        PatientDoctorMapping.objects.create(patient=self.patient, doctor=self.doctor2, assigned_by=self.user)
        PatientDoctorMapping.objects.create(patient=self.patient2, doctor=self.doctor, assigned_by=self.user)
        r = self.client.get(f"/api/mappings/{self.patient.id}/")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["patient"]["id"], self.patient.id)
        self.assertEqual(
            sorted(d["doctor"]["name"] for d in body["doctors"]), ["Arun", "Meera"]
        )

    def test_get_doctors_for_unknown_patient_404(self):
        self.assertEqual(self.client.get("/api/mappings/9999/").status_code, 404)

    def test_get_doctors_for_other_users_patient_forbidden(self):
        self.login_as("bob@example.com")
        self.assertEqual(self.client.get(f"/api/mappings/{self.patient.id}/").status_code, 403)

    def test_delete_mapping(self):
        m = PatientDoctorMapping.objects.create(patient=self.patient, doctor=self.doctor, assigned_by=self.user)
        self.assertEqual(self.client.delete(f"/api/mappings/{m.id}/").status_code, 204)
        self.assertFalse(PatientDoctorMapping.objects.filter(id=m.id).exists())

    def test_cannot_delete_other_users_mapping(self):
        m = PatientDoctorMapping.objects.create(patient=self.patient, doctor=self.doctor, assigned_by=self.user)
        self.login_as("bob@example.com")
        self.assertEqual(self.client.delete(f"/api/mappings/{m.id}/").status_code, 403)
        self.assertTrue(PatientDoctorMapping.objects.filter(id=m.id).exists())

    def test_deleting_patient_cascades_mappings(self):
        PatientDoctorMapping.objects.create(patient=self.patient, doctor=self.doctor, assigned_by=self.user)
        self.client.delete(f"/api/patients/{self.patient.id}/")
        self.assertEqual(PatientDoctorMapping.objects.count(), 0)
        self.assertTrue(Doctor.objects.filter(id=self.doctor.id).exists())


class DocsTests(APITestCase):
    def test_schema_and_swagger_available(self):
        self.assertEqual(self.client.get("/api/schema/").status_code, 200)
        self.assertEqual(self.client.get("/api/docs/").status_code, 200)
        self.assertEqual(self.client.get("/api/redoc/").status_code, 200)
