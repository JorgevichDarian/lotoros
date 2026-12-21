"""Prueba la conexión sin clave: escribe y lee sistema/conexion en Firestore."""
import datetime as dt
import json
import sys
from pathlib import Path

import google.auth
import google.auth.transport.requests
import requests

cfg = json.loads((Path(__file__).parent.parent / "config" / "google.json").read_text())
cred, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/datastore"])
cred.refresh(google.auth.transport.requests.Request())
h = {"Authorization": f"Bearer {cred.token}"}
url = f"https://firestore.googleapis.com/v1/projects/{cfg['proyecto']}/databases/(default)/documents/sistema/conexion"
ahora = dt.datetime.now(dt.timezone.utc).isoformat()
r = requests.patch(url, headers=h, json={"fields": {"ultima_prueba": {"timestampValue": ahora}}}, timeout=30)
print("escritura:", r.status_code)
r.raise_for_status()
r = requests.get(url, headers=h, timeout=30)
print("lectura:", r.status_code, r.json()["fields"])
sys.exit(0 if r.ok else 1)
