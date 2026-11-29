import secrets

# Generate 32-byte (256-bit) URL-safe random tokens
service_secret = secrets.token_urlsafe(32)
admin_key = secrets.token_urlsafe(32)
jwt_secret = secrets.token_urlsafe(32)

print(f"SERVICE_SECRET={service_secret}")
print(f"ADMIN_KEY={admin_key}")
print(f"JWT_SECRET={jwt_secret}")