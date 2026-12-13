
def db_request(method, table, **kwargs):
    if not SUPABASE_URL or not SUPABASE_KEY:
        raise RuntimeError(
            "Supabase is not configured. Check your environment variables."
        )

    # Correct the Supabase URL automatically
    base_url = SUPABASE_URL.strip().rstrip("/")

    while base_url.endswith("/rest/v1"):
        base_url = base_url[:-8].rstrip("/")

    api_url = f"{base_url}/rest/v1/{table.lstrip('/')}"

    headers = {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
        "Prefer": "return=representation"
    }

    response = requests.request(
        method,
        api_url,
        headers=headers,
        timeout=20,
        **kwargs
    )

    if not response.ok:
        raise RuntimeError(
            f"Database request failed ({response.status_code}): "
            f"{response.text[:500]}"
        )

    return response.json() if response.text else []
