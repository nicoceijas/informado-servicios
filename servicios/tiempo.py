"""El tiempo en la Ciudad y el Gran Buenos Aires (decisión de Nico del 1/12).

Orden de respaldo, por zona (2/12: corre cada 10 minutos en tiempo.yml y se guarda en la rama «tiempo»):
  1. Open-Meteo (sin clave, uso no comercial, CC BY 4.0), con datos cada 15 minutos.
  2. SMN, datos abiertos: tiempo presente (tiepre), que se actualiza cada hora.
  3. El último dato bueno, si tiene menos de 3 horas.
  4. Nada: la app muestra un mensaje fijo con el enlace al SMN.
El servicio en vivo de la web del SMN pide una clave que se toma de su portada: no se usa.
Mínima y máxima: pronóstico a 5 días del SMN (pron5d) o, si no, Open-Meteo.
Pronóstico de los 3 días siguientes (opción C de Nico, 3/12: reemplaza a la caja «Clima»): Open-Meteo, con estado
del cielo, mínima, máxima y probabilidad de lluvia. Si falla, se conserva el anterior (solo los días que faltan).
El Gran Buenos Aires se representa con Ezeiza.

Salida: datos/tiempo.json. Uso: python -m servicios.tiempo
"""
import io
import json
import re
import urllib.request
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .texto import normalizar

from . import DATOS
SALIDA = DATOS / "tiempo.json"
UA = "InformadoBot/0.1 (+https://github.com/nicoceijas/informado)"
ART = timezone(timedelta(hours=-3))
VIGENCIA = timedelta(hours=3)
SMN = "https://ssl.smn.gob.ar/dpd/zipopendata.php?dato="
SMN_PAGINA = "https://www.smn.gob.ar"
# Un dato más viejo que esto no se usa y se pasa a la fuente siguiente.
FRESCURA = {"openmeteo": timedelta(minutes=45), "smn_horario": timedelta(minutes=90)}
OM_PAGINA = "https://open-meteo.com/"
OM = ("https://api.open-meteo.com/v1/forecast?latitude={}&longitude={}&current=temperature_2m,weather_code"
      "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max&forecast_days=4"
      "&timezone=America%2FArgentina%2FBuenos_Aires")
DIAS_PRONOSTICO = 3
ZONAS = [
    {"id": "caba", "nombre": "Ciudad de Buenos Aires", "tiepre": "buenos aires", "pron": "buenos aires",
     "coord": (-34.6037, -58.3816)},
    {"id": "gba", "nombre": "Gran Buenos Aires", "tiepre": "ezeiza", "pron": "ezeiza",
     "coord": (-34.8222, -58.5358)},
]
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
# Códigos de tiempo de la OMM que usa Open-Meteo
CODIGOS = {0: "Despejado", 1: "Mayormente despejado", 2: "Parcialmente nublado", 3: "Nublado", 45: "Niebla",
           48: "Niebla", 51: "Llovizna", 53: "Llovizna", 55: "Llovizna", 56: "Llovizna helada",
           57: "Llovizna helada", 61: "Lluvia débil", 63: "Lluvia", 65: "Lluvia fuerte", 66: "Lluvia helada",
           67: "Lluvia helada", 71: "Nieve", 73: "Nieve", 75: "Nieve", 77: "Nieve", 80: "Chaparrones",
           81: "Chaparrones", 82: "Chaparrones fuertes", 85: "Nieve", 86: "Nieve", 95: "Tormentas",
           96: "Tormentas con granizo", 99: "Tormentas con granizo"}


def bajar(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(3_000_000)


def texto_del_zip(crudo):
    with zipfile.ZipFile(io.BytesIO(crudo)) as z:
        datos = z.read(z.namelist()[0])
    try:
        return datos.decode("utf-8")
    except UnicodeDecodeError:
        return datos.decode("latin-1")


def numero(s):
    m = re.search(r"-?\d+(?:[.,]\d+)?", s or "")
    return float(m.group().replace(",", ".")) if m else None


def hora_smn(fecha, hora):
    """«1-Diciembre-2026» (o «01/12/2026») y «14:00» → fecha y hora argentina."""
    partes = re.split(r"[-/ ]+", normalizar(fecha).strip()) if "/" not in fecha else fecha.strip().split("/")
    partes = [p for p in partes if p and p != "de"]
    dia, mes, anio = partes[:3]
    mes = int(mes) if mes.isdigit() else MESES.index(mes[:3]) + 1
    h, m = hora.strip().split(":")[:2]
    return datetime(int(anio), mes, int(dia), int(h), int(m), tzinfo=ART)


def leer_tiepre(texto, estacion):
    """Líneas «estación;fecha;hora;estado;visibilidad;temperatura;sensación;humedad;viento;presión»."""
    for linea in texto.splitlines():
        c = [x.strip() for x in linea.split(";")]
        if len(c) < 6 or normalizar(c[0]).strip() != estacion:
            continue
        try:
            cuando = hora_smn(c[1], c[2])
        except ValueError:
            return None
        temp = numero(c[5])
        return None if temp is None else {"temp": temp, "estado": c[3], "hora": cuando.isoformat()}
    return None


def leer_pron5d(texto, estacion, dia):
    """Mínima y máxima del día a partir del pronóstico cada 3 horas. Solo si el archivo cubre la
    mañana y la tarde: con medio día, la «mínima» o la «máxima» saldrían mal."""
    en_estacion, horas = False, {}
    for linea in texto.splitlines():
        limpia = linea.strip()
        if re.fullmatch(r"[A-Z0-9_ÁÉÍÓÚÑ ]+", limpia) and re.search("[A-Z]", limpia):
            nombre = normalizar(limpia.replace("_", " ")).strip()
            en_estacion = nombre == estacion or nombre.startswith(estacion + " ")  # «EZEIZA_AERO»
            continue
        m = re.match(r"(\d{1,2})/([A-Za-z]{3})/(\d{4})\s+(\d{1,2})\s*Hs\.?\s+(-?\d+(?:\.\d+)?)", limpia)
        if not (en_estacion and m) or normalizar(m.group(2)) not in MESES:
            continue
        if (int(m.group(3)), MESES.index(normalizar(m.group(2))) + 1, int(m.group(1))) == (dia.year, dia.month, dia.day):
            horas[int(m.group(4))] = float(m.group(5))
    if not horas or min(horas) > 9 or max(horas) < 15:
        return None
    return {"min": min(horas.values()), "max": max(horas.values())}


def leer_openmeteo(d):
    cur, dia = d["current"], d["daily"]
    return {"temp": cur["temperature_2m"], "estado": CODIGOS.get(cur.get("weather_code"), ""),
            "hora": datetime.fromisoformat(cur["time"]).replace(tzinfo=ART).isoformat(),
            "min": dia["temperature_2m_min"][0], "max": dia["temperature_2m_max"][0]}


def leer_pronostico(d, hoy):
    """Los días siguientes a hoy: [{fecha, estado, min, max, lluvia}] (lluvia: probabilidad máxima en %)."""
    dia, out = d["daily"], []
    for i, fecha in enumerate(dia["time"]):
        if fecha <= hoy.isoformat():
            continue
        mn, mx = dia["temperature_2m_min"][i], dia["temperature_2m_max"][i]
        if mn is None or mx is None:
            continue
        lluvia = (dia.get("precipitation_probability_max") or [None] * len(dia["time"]))[i]
        out.append({"fecha": fecha, "estado": CODIGOS.get((dia.get("weather_code") or [None] * len(dia["time"]))[i], ""),
                    "min": mn, "max": mx, "lluvia": lluvia})
    return out[:DIAS_PRONOSTICO]


def vigente(dato, ahora, limite=VIGENCIA):
    return bool(dato) and ahora - datetime.fromisoformat(dato["hora"]) < limite


ETIQUETA = {"smn_horario": ("SMN", SMN_PAGINA), "openmeteo": ("Open-Meteo", OM_PAGINA)}


def elegir(zona, candidatos, minmaxs, anterior, ahora):
    """Aplica el orden de respaldo. `candidatos`: [(origen, dato)] en orden; `minmaxs`: [(fuente, dato)].
    Devuelve el dato de la zona o None."""
    for origen, dato in candidatos:
        if not vigente(dato, ahora, FRESCURA[origen]):
            continue
        fuente, url = ETIQUETA[origen]
        d = {"id": zona["id"], "nombre": zona["nombre"], "temp": dato["temp"], "estado": dato["estado"],
             "hora": dato["hora"], "fuente": fuente, "url": url}
        mm = next(((f, x) for f, x in minmaxs if x), None)
        if mm:
            d.update(min=mm[1]["min"], max=mm[1]["max"], fuente_minmax=mm[0])
        return d
    return anterior if vigente(anterior, ahora) else None


def main():
    ahora = datetime.now(ART)
    errores, muestra, textos = [], {}, {}
    for nombre in ("tiepre", "pron5d"):
        try:
            textos[nombre] = texto_del_zip(bajar(SMN + nombre))
        except (OSError, zipfile.BadZipFile, IndexError) as e:
            errores.append(f"SMN {nombre}: {type(e).__name__}: {e}"[:200])
    try:
        previo = {z["id"]: z for z in json.loads(SALIDA.read_text(encoding="utf-8"))["zonas"]}
    except (OSError, ValueError, KeyError):
        previo = {}
    zonas = []
    for z in ZONAS:
        smn = leer_tiepre(textos.get("tiepre", ""), z["tiepre"])
        minmax = leer_pron5d(textos.get("pron5d", ""), z["pron"], ahora.date())
        # Si el SMN respondió pero no se entendió, se guarda una muestra para corregir la lectura.
        for nombre, leido in (("tiepre", smn), ("pron5d", minmax)):
            if textos.get(nombre) and not leido:
                t = textos[nombre]
                i = max(normalizar(t.replace("_", " ")).find(z["pron"]), 0)
                muestra.setdefault(nombre, t[:300] + "\n[...]\n" + t[i:i + 1200])
        pron = None
        try:
            crudo = json.loads(bajar(OM.format(*z["coord"])))
            om = leer_openmeteo(crudo)
            pron = leer_pronostico(crudo, ahora.date())
        except (OSError, ValueError, KeyError, IndexError, TypeError) as e:
            om = None
            errores.append(f"Open-Meteo {z['id']}: {type(e).__name__}: {e}"[:200])
        d = elegir(z, [("openmeteo", om), ("smn_horario", smn)], [("SMN", minmax), ("Open-Meteo", om)],
                   previo.get(z["id"]), ahora)
        if d:
            if not pron:  # sin pronóstico nuevo: el anterior, sin los días que ya pasaron
                pron = [x for x in (previo.get(z["id"]) or {}).get("pronostico", []) if x["fecha"] > ahora.date().isoformat()]
            if pron:
                d = {**d, "pronostico": pron, "fuente_pronostico": "Open-Meteo", "url_pronostico": OM_PAGINA}
            zonas.append(d)
    datos = {"actualizado": ahora.isoformat(timespec="seconds"), "zonas": zonas, "errores": errores}
    if muestra:
        datos["muestra"] = muestra
    SALIDA.parent.mkdir(exist_ok=True)
    SALIDA.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(datos, ensure_ascii=False))


if __name__ == "__main__":
    main()
