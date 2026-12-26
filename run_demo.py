"""Start both actual localhost HTTP services; Ctrl+C stops them."""
import os
import subprocess
import sys
import time
import urllib.request
import webbrowser

def main():
    env = dict(os.environ, MODE="demo", SANDBOX_URL="http://127.0.0.1:8765")
    # Enforce demo: never touch an accidentally configured live database.
    env["DATABASE_URL"] = "sqlite:///leadrelay.sqlite3"
    provider = subprocess.Popen([sys.executable,"-m","uvicorn","leadrelay.sandbox:app","--host","127.0.0.1","--port","8765"],env=env)
    api = None
    try:
        for _ in range(50):
            if provider.poll() is not None:
                raise RuntimeError("Sandbox did not start; check port 8765")
            try:
                urllib.request.urlopen("http://127.0.0.1:8765/health",timeout=.5).close()
                break
            except OSError:
                time.sleep(.1)
        else:
            raise RuntimeError("Sandbox health check timed out")
        api = subprocess.Popen([sys.executable,"-m","uvicorn","leadrelay.app:create_app","--factory","--host","127.0.0.1","--port","8000"],env=env)
        print("\nLeadRelay AI: http://127.0.0.1:8000  |  Ctrl+C to stop\n",flush=True)
        for _ in range(50):
            if api.poll() is not None:
                raise RuntimeError("API did not start; check port 8000")
            try:
                urllib.request.urlopen("http://127.0.0.1:8000/health",timeout=.5).close()
                break
            except OSError:
                time.sleep(.1)
        else:
            raise RuntimeError("API health check timed out")
        if "--no-browser" not in sys.argv:
            webbrowser.open("http://127.0.0.1:8000")
        api.wait()
    except KeyboardInterrupt:
        pass
    finally:
        for proc in (api,provider):
            if proc and proc.poll() is None:
                proc.terminate()
                try: proc.wait(timeout=5)
                except subprocess.TimeoutExpired: proc.kill(); proc.wait()

if __name__=="__main__":
    main()
