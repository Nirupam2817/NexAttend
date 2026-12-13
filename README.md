# NexAttend – starter project

A beginner-friendly Flask + Supabase starter for student registration, student login,
an admin dashboard, and attendance recording.

## Important scope note
This is a clean starter, not a patch of your existing NexAttend repository. It does
**not yet implement automated face matching, camera capture, WhatsApp delivery, or
student messaging**. Attendance in this starter is entered by an authenticated admin.
Do not describe it as face-recognition attendance until that feature is implemented
and tested. Biometric collection should be added only with informed consent, strict
access controls, and a retention/deletion policy.

## 1. Supabase
1. Create a Supabase project.
2. Open SQL Editor and run `supabase_setup.sql`.
3. Copy the Project URL and the Secret/service-role key.
4. Keep the secret key private. Never add it to GitHub or frontend code.

## 2. GitHub
Upload the contents of this folder to the root of a new GitHub repository.
Keep `app.py`, `requirements.txt`, `Procfile`, `render.yaml`, and `supabase_setup.sql`
at the repository root. Keep page files inside `templates/` and CSS inside `static/`.

## 3. Render
Create a new Web Service from the GitHub repository.
- Build command: `pip install -r requirements.txt`
- Start command: `gunicorn app:app`

Add these environment variables in Render:
- `SUPABASE_URL` = `https://YOUR-PROJECT-REF.supabase.co`
- `SUPABASE_SERVICE_ROLE_KEY` = your Supabase Secret/service-role key
- `SECRET_KEY` = a long random value
- `ADMIN_USERNAME` = your chosen admin username
- `ADMIN_PASSWORD` = a strong admin password

Do not share screenshots containing secret keys or passwords.

## 4. Test
1. Open `/register` and create a test student.
2. Log in at `/login`.
3. Open `/admin/login` and sign in with the admin environment variables.
4. In the admin page, enter the test student's register number to record attendance.

## Notes
- Supabase stores records persistently, but you should configure backups and retention.
- The database unique constraint prevents more than one attendance row per student per date.
- For production, add rate limiting, CSRF protection, stronger admin account management,
  audit logging, and a secure process for student data access and deletion.
