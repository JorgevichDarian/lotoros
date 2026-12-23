"""Ayudas para leer números, fechas y horas tal como vienen de planillas y del ERP."""
from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, time


def numero(valor) -> float | None:
    """'1.234,5', '1234.5', '.02', 8 → float. Vacío o texto → None."""
    if valor is None:
        return None
    if isinstance(valor, (int, float)):
        return float(valor)
    s = str(valor).strip().replace(" ", "")
    if not s:
        return None
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def fecha(valor) -> date | None:
    """Acepta date/datetime, 'dd/mm/aa', 'dd/mm/aaaa' y 'aaaa-mm-dd'."""
    if valor is None or valor == "":
        return None
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    s = str(valor).strip()
    for formato in ("%d/%m/%y", "%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, formato).date()
        except ValueError:
            pass
    return None


def hora(valor) -> time | None:
    """'8', '8:30', '08:30:00', time, fracción de día de Excel → time."""
    if valor is None or valor == "":
        return None
    if isinstance(valor, time):
        return valor
    if isinstance(valor, datetime):
        return valor.time()
    if isinstance(valor, (int, float)) and 0 <= valor < 1:
        minutos = round(valor * 24 * 60)
        return time(minutos // 60, minutos % 60)
    m = re.fullmatch(r"(\d{1,2})(?:[:.](\d{2}))?(?::\d{2})?\s*(?:hs?)?", str(valor).strip().lower())
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2) or 0)
    if h > 23 or mi > 59:
        return None
    return time(h, mi)


def clave(texto: str) -> str:
    """Normaliza nombres de columnas o zonas: sin tildes, minúsculas, espacios simples."""
    t = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", t).strip().lower()


_VENTANA = re.compile(r"(\d{1,2})[:.](\d{2})\s*(?:a|-|hasta)\s*(\d{1,2})[:.](\d{2})", re.IGNORECASE)


def ventanas(valor) -> tuple[list[tuple[int, int]], str]:
    """'09:30 a 14:00; 18:00 a 22:00' → ([(34200, 50400), (64800, 79200)], '').
    Lo que no es horario ('LLAMAR 15 MIN ANTES', 'AVISAR') vuelve como nota. '00:00 a 23:59'
    es "todo el día": no se toma como ventana."""
    s = str(valor or "").strip()
    out = []
    for h1, m1, h2, m2 in _VENTANA.findall(s):
        a, b = int(h1) * 3600 + int(m1) * 60, int(h2) * 3600 + int(m2) * 60
        if b > a and not (a == 0 and b >= 23 * 3600 + 59 * 60):
            out.append((a, b))
    nota = "" if _VENTANA.search(s) or s in ("", "0") else s
    return sorted(out), nota
