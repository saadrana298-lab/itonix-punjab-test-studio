"""Start the localhost app and open the browser once it responds."""
import os
import sys
import time
import threading
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT / 'src'))

HOST = '127.0.0.1'
PORT = int(os.environ.get('PORT', '5000'))
URL = f'http://{HOST}:{PORT}/'

def open_when_ready():
    for _ in range(80):
        try:
            urllib.request.urlopen(URL, timeout=1).close()
            webbrowser.open(URL)
            print('Browser opened:', URL)
            return
        except Exception:
            time.sleep(.5)
    print('Could not confirm that the web server started:', URL)

try:
    from punjab_test_studio.web import create_app
except ModuleNotFoundError as exc:
    print('Missing Python dependency:', exc)
    print('Install with: python -m pip install -r requirements.txt')
    input('Press Enter to exit...')
    raise SystemExit(1)

if __name__ == '__main__':
    threading.Thread(target=open_when_ready, daemon=True).start()
    print('Starting Punjab Test Studio at', URL)
    create_app().run(host=HOST, port=PORT, debug=False, use_reloader=False)
