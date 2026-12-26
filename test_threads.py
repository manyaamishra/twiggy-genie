"""Simultaneous signups must each get their own account. Needs no server."""
import os, tempfile
from concurrent.futures import ThreadPoolExecutor

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
    os.environ["DB_PATH"] = os.path.join(folder, "test.db")
    from app import core

    def signup(n):
        u = core.user_for(core.create_user({"diet": "veg", "city": "Mumbai", "budget": n}))
        return u["budget"] == n

    with ThreadPoolExecutor(8) as pool:
        assert all(pool.map(signup, range(1, 201)))
    core.db.conn.close()
print("THREADS PASSED")
