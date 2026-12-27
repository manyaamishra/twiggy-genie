"""Runs every test at once against a temporary server and database. Usage: python run_tests.py"""
import os, socket, subprocess, sys, tempfile, time
import httpx

TESTS = ["test_agent.py", "test_dishes.py", "test_search.py", "test_value.py", "test_threads.py", "test_rest.py", "test_e2e.py"]

with socket.socket() as s:  # any free port, so a running app is not disturbed
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
url = f"http://127.0.0.1:{port}"
failed = []

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
    env = {**os.environ, "BASE_URL": url, "PYTHONIOENCODING": "utf-8"}
    server_env = {**env, "DB_PATH": os.path.join(folder, "server.db"), "ALLOW_TEST_USERS": "1"}
    log_path = os.path.join(folder, "server.log")
    with open(log_path, "w") as log:
        server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port)],
                                  env=server_env, stdout=log, stderr=log)
        try:
            for _ in range(60):
                try:
                    httpx.get(url)
                    break
                except httpx.HTTPError:
                    time.sleep(0.5)
            runs = {t: subprocess.Popen([sys.executable, t], env={**env, "DB_PATH": os.path.join(folder, t + ".db")},
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")
                    for t in TESTS}
            for test, run in runs.items():
                try:
                    output = run.communicate(timeout=60)[0]
                except subprocess.TimeoutExpired:
                    run.kill()
                    output = run.communicate()[0] + "\nTimed out"
                print(f"{'FAIL' if run.returncode else 'ok  '} {test}")
                if run.returncode:
                    failed.append(test)
                    print(output)
        finally:
            server.terminate()
            server.wait()
    if failed:
        print("--- server log\n" + open(log_path).read()[-3000:])

sys.exit(1 if failed else 0)
