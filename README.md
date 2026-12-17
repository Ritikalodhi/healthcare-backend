# Healthcare Backend API

A REST API for managing patients, doctors and patient-doctor assignments, built with **Django REST Framework**, **PostgreSQL** and **JWT authentication**.

**Live demo:** `<add your deployed URL here>` &nbsp;|&nbsp; **Swagger docs:** `<your-url>/api/docs/`

## Features

- JWT authentication (register, login, refresh) using `djangorestframework-simplejwt`
- Full CRUD for patients and doctors, plus patient-doctor mappings
- **Ownership-based permissions**: users only see and modify their own patients; only a doctor's creator can edit or delete that doctor
- Pagination, search, filtering and ordering on list endpoints
- Rate limiting on login and register (brute-force protection)
- Auto-generated interactive API docs (Swagger UI and ReDoc) via `drf-spectacular`
- Dockerised (`docker compose up`) and deploy-ready (gunicorn, WhiteNoise, `DATABASE_URL` support)

## Tech stack

Python 3.12 · Django 5 · Django REST Framework · PostgreSQL · SimpleJWT · drf-spectacular · django-filter · Docker

## Data model

```mermaid
erDiagram
    USER ||--o{ PATIENT : creates
    USER ||--o{ DOCTOR : creates
    USER ||--o{ MAPPING : assigns
    PATIENT ||--o{ MAPPING : has
    DOCTOR ||--o{ MAPPING : has
    PATIENT {
        int id
        string name
        int age
        string gender
        string phone
        text address
        text medical_history
    }
    DOCTOR {
        int id
        string name
        string email "unique"
        string specialization
        int experience_years
    }
    MAPPING {
        int id
        int patient_id
        int doctor_id
    }
```

A unique constraint on `(patient, doctor)` prevents assigning the same doctor to a patient twice.

## API endpoints

| Method | Endpoint                      | Auth          | Description                                                             |
| ------ | ----------------------------- | ------------- | ----------------------------------------------------------------------- |
| POST   | `/api/auth/register/`         | No            | Register; returns user and JWT tokens                                   |
| POST   | `/api/auth/login/`            | No            | Log in; returns `access` and `refresh` tokens                           |
| POST   | `/api/auth/token/refresh/`    | No            | Exchange a refresh token for a new access token                         |
| POST   | `/api/patients/`              | Yes           | Create a patient                                                        |
| GET    | `/api/patients/`              | Yes           | List **your** patients (`?search=`, `?gender=`, `?ordering=`, `?page=`) |
| GET    | `/api/patients/<id>/`         | Yes (owner)   | Patient details                                                         |
| PUT    | `/api/patients/<id>/`         | Yes (owner)   | Update a patient                                                        |
| DELETE | `/api/patients/<id>/`         | Yes (owner)   | Delete a patient                                                        |
| POST   | `/api/doctors/`               | Yes           | Create a doctor                                                         |
| GET    | `/api/doctors/`               | Yes           | List all doctors (`?search=`, `?specialization=`, `?ordering=`)         |
| GET    | `/api/doctors/<id>/`          | Yes           | Doctor details                                                          |
| PUT    | `/api/doctors/<id>/`          | Yes (creator) | Update a doctor                                                         |
| DELETE | `/api/doctors/<id>/`          | Yes (creator) | Delete a doctor                                                         |
| POST   | `/api/mappings/`              | Yes           | Assign a doctor to one of your patients                                 |
| GET    | `/api/mappings/`              | Yes           | List all mappings (`?patient=`, `?doctor=`)                             |
| GET    | `/api/mappings/<patient_id>/` | Yes (owner)   | All doctors assigned to a patient                                       |
| DELETE | `/api/mappings/<id>/`         | Yes (owner)   | Remove a mapping                                                        |
| GET    | `/api/health/`                | No            | Health check                                                            |

Send the token as `Authorization: Bearer <access_token>`. Interactive docs are at `/api/docs/` (Swagger) and `/api/redoc/`.

> Note: `/api/mappings/<id>/` has two meanings by design: GET treats the number as a **patient ID**, DELETE treats it as a **mapping ID**.

## Quick start with Docker

```bash
docker compose up --build
```

The API is now at http://localhost:8000 and the docs at http://localhost:8000/api/docs/. Migrations run automatically.

## Local setup (without Docker)

```bash
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env              # then edit values
```

Create the database in `psql`:

```sql
CREATE USER healthcare_user WITH PASSWORD 'healthcare_pass';
CREATE DATABASE healthcare_db OWNER healthcare_user;
\c healthcare_db
GRANT ALL ON SCHEMA public TO healthcare_user;
```

Then:

```bash
python manage.py migrate
python manage.py createsuperuser   # optional, for /admin/
python manage.py runserver
```

## Running tests

```bash
python manage.py test
```

The user needs the `CREATEDB` privilege (`ALTER USER healthcare_user CREATEDB;`) so Django can create a temporary test database.

## Example requests

```bash
# Register (returns tokens)
curl -X POST http://127.0.0.1:8000/api/auth/register/ \
  -H "Content-Type: application/json" \
  -d '{"name":"Asha","email":"asha@example.com","password":"StrongPass#123"}'

# Create a patient
curl -X POST http://127.0.0.1:8000/api/patients/ \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"name":"Ravi","age":40,"gender":"male"}'

# Search patients
curl "http://127.0.0.1:8000/api/patients/?search=ravi&ordering=-age" \
  -H "Authorization: Bearer $TOKEN"
```

A ready-to-import Postman collection is in `postman/healthcare_api.postman_collection.json` (tokens and IDs are saved automatically between requests).

## Project structure

```
healthcare_backend/
├── api/                  # models, serializers, views, permissions, urls, tests
├── healthcare_project/   # settings and root urls
├── postman/              # Postman collection
├── Dockerfile
├── docker-compose.yml
└── requirements.txt
```

## Design decisions

- **JWT**: stateless authentication; short-lived access tokens (60 min) and longer refresh tokens (7 days).
- **Object-level permissions** (`api/permissions.py`) keep patient data private to the user who created it.
- **Unique constraint** at the database level, not only in the serializer, so duplicate mappings are impossible even under concurrent requests.
- **`select_related`** on mapping queries avoids N+1 queries.
- **Throttling** on auth endpoints slows brute-force attempts.

## Notes on behaviour beyond the spec

- **Pagination:** list endpoints return `{count, next, previous, results}` with 10 items per page. Use `?page=2` for the next page. To change the page size, edit `PAGE_SIZE` in `settings.py`. This keeps responses fast as data grows.
- **Doctor ownership:** any authenticated user can create and view doctors, but only the user who created a doctor can update or delete it. This prevents one user from altering another user's records.
- **Mappings:** a doctor can only be assigned to a patient you created, and the same doctor cannot be assigned to the same patient twice.
- **Registration** also returns JWT tokens so a new user is logged in immediately.

## Deploying (Render / Railway)

1. Create a PostgreSQL instance and set `DATABASE_URL`.
2. Set `SECRET_KEY` (long random string), `DEBUG=False`, `ALLOWED_HOSTS=<your-domain>` and `CSRF_TRUSTED_ORIGINS=https://<your-domain>`.
3. Build command: `pip install -r requirements.txt && python manage.py collectstatic --noinput`
4. Start command: `python manage.py migrate && gunicorn healthcare_project.wsgi:application`

## Possible improvements

Token blacklisting on logout, role-based access (admin / doctor / receptionist), appointment scheduling, caching, and per-user rate limits.
