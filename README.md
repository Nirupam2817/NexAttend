# NexAttend – Face attendance and absence alerts

## Updated workflow
1. A student completes the registration form and allows the camera.
2. The browser face detector waits for a clear, stable face and captures a 128-value face descriptor automatically.
3. When the student submits the registration form, the student details and face descriptor are saved together in Supabase. Registration is rejected if a valid face descriptor was not captured.
4. The admin opens the continuous face scanner and keeps it running during attendance. Recognized students are automatically marked `Present` with India date/time and method `Face Recognition`.
5. The database unique constraint prevents more than one attendance row per student per day.
6. The admin dashboard shows present and absent students and can send the approved WhatsApp template to absent students who opted in.

## Supabase setup
1. Open Supabase Dashboard → SQL Editor → New query.
2. Paste and run `supabase_setup.sql`.
3. Make sure Render has `SUPABASE_URL` (the project URL) and `SUPABASE_SERVICE_ROLE_KEY` (secret service-role key). Never place the service-role key in frontend code or GitHub.

The SQL script creates/adds the face and WhatsApp columns and notification table. If your existing attendance table has a different schema or existing duplicate records, review/fix those before the unique index can be created.

## Render
Build command: `pip install -r requirements.txt`
Start command: `gunicorn app:app`

Required environment variables: `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SECRET_KEY`, `ADMIN_USERNAME`, `ADMIN_PASSWORD`.
Optional face setting: `FACE_MATCH_THRESHOLD` (default `0.48`; validate this against your actual cameras and students before use).

## WhatsApp setup
Configure Meta WhatsApp Cloud API and an approved Utility template. Render variables: `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_API_VERSION`, `WHATSAPP_TEMPLATE_NAME`, `WHATSAPP_TEMPLATE_LANGUAGE`. Keep tokens secret. Students must explicitly opt in. Business-initiated messages may require an approved template and can incur charges. An accepted API response is not proof of delivery; delivery webhooks are not included.

## Important limitations
This is a prototype. A browser face descriptor alone is not strong identity proof and can be spoofed with a photo or screen. This version does not include a robust liveness/anti-spoofing check. Do not use it as the sole official attendance mechanism without proper consent, security review, alternative attendance method, retention/deletion policy, access controls, and real-world accuracy testing. Face recognition thresholds need calibration. The admin must keep the scanner page open during the attendance period; absent status is calculated from students without a record for the selected day.

Camera access requires HTTPS and permission. The browser needs internet access to load face-api.js and its model files from the CDN.
