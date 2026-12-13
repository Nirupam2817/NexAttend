NEXATTEND STUDENT REGISTRATION FACE DETECTOR

The student registration page includes a prominent FACE DETECTOR section.
Students enter their details, click START FACE DETECTOR, allow camera access,
and keep their face centered. The browser captures a 128-value face descriptor
after stable face detection. Registration is blocked until capture succeeds.
The Flask /register route stores face_descriptor with the student row in Supabase.

Before deployment, confirm Supabase public.students has: face_descriptor JSONB,
biometric_consent BOOLEAN, whatsapp_opt_in BOOLEAN. Run supabase_setup.sql if needed.
Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY in Render. Never share the key.
Camera access requires HTTPS (the Render site uses HTTPS).

This is face detection/descriptor matching, not a certified liveness system.
Test with consent and provide a non-biometric alternative where required.
