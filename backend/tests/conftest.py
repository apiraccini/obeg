import os
import tempfile

os.environ.setdefault('FASTAPI_ENV', 'development')  # no built frontend needed, as `fastapi dev`
os.environ['OBEG_DATA_DIR'] = tempfile.mkdtemp(prefix='obeg-tests-')
