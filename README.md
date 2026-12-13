# NexAttend – automatic face attendance update

## Included
- Student face registration page with live face detection.
- Admin scanner that continuously checks for enrolled faces after camera start.
- Automatic `Present` attendance insert using Asia/Kolkata date/time.
- Duplicate attendance prevention using `(reg_no, date)` unique constraint.
- Admin dashboard shows face enrollment state and attendance status/method.

## Supabase setup
1. Open Supabase Dashboard → SQL Editor → New query.
2. Paste and run `supabase_setup.sql`.
3. In Render Environment, keep `SUPABASE_URL` as the full project URL and `SUPABASE_SERVICE_ROLE_KEY` as the secret service-role key. Never put the service-role key in frontend code or GitHub.

## Render
Build command: `pip install -r requirements.txt`
Start command: `gunicorn app:app`

Required environment variables: `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SECRET_KEY`, `ADMIN_USERNAME`, `ADMIN_PASSWORD`.
Optional: `FACE_MATCH_THRESHOLD` (default `0.48`; tune only after testing).

## Use
1. Register a student and check the biometric consent box.
2. Student logs in and selects **Register My Face**.
3. Select **Start Camera**, wait for the face-detected message, then select **Register Detected Face**.
4. Admin logs in, opens **Face Scanner**, and selects **Start Camera**. It continuously checks for matches and automatically records attendance as `Present`.

Camera access requires HTTPS and permission. Face detection models are loaded from a public CDN, so the browser needs internet access. Test with good lighting and one face in view.

## Important limitations
This is a prototype, not a high-security biometric attendance product. Browser-generated face descriptors can be spoofed with photos/screens and the default matching threshold must be tested with real users. Obtain informed consent, restrict access to biometric records, provide a non-biometric attendance alternative, and define deletion/retention procedures before real institutional use.
