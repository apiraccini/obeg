import os

# Skip the built-frontend check in tests (same behaviour as `fastapi dev`).
os.environ.setdefault('FASTAPI_ENV', 'development')
