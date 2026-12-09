import os
import tempfile

# Keep tests away from the user's own products: point the user folder at an
# empty temporary directory before the engine is imported.
os.environ["ASSEMBLYSYNC_USER_DIR"] = tempfile.mkdtemp(prefix="assemblysync-test-")
