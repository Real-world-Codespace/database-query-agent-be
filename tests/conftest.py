import os

os.environ.update(
    DATABASE_URL="postgresql+psycopg://u:p@localhost:1/x",
    JWT_SECRET="test-secret-test-secret-test-secret",
    ENCRYPTION_KEY="test-key",
    ADMIN_PASSWORD="test-password",
)
