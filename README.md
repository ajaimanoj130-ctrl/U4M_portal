# U4M pilot
Extract ZIP, upload contents to a private GitHub repository, then create a Render Blueprint from that repository. Review paid service and disk costs before confirming. Set ADMIN_PASSWORD to a strong unique password. The persistent disk stores SQLite data; back it up. Sign in at /portal using U4M administration, admin, and your password. Create schools, accounts and products. No online payments. School confirms collected payments; U4M marks delivery.

Local demo: set ADMIN_PASSWORD, DEMO_MODE=1 and LOCAL_HTTP=1 in your environment, then run python app.py. Open http://localhost:8000. Demo Academy student ST100/student123; school school/school123. Never enable demo mode or LOCAL_HTTP on public hosting.

Pilot limitations: no parent OTP, password reset, rate limiting, stock by size, cancellation/restocking, order line bundles, product photos, verified business contact information or production privacy/security audit. Do not use real student data until these are addressed. SQLite is intended for a single instance. Render deployment itself has not been tested.
