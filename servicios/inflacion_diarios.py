"""Inflación provisoria tomada de los diarios (aprobada por Nico el 4/12).

El día en que el INDEC publica el IPC, los diarios titulan «La inflación de noviembre fue de 2,4%»
minutos después de las 16. Con el título y la bajada que Informado ya guarda de cada nota, se busca
ese número. Vale solo si al menos 3 diarios coinciden en el mismo número para el mismo mes, y se
muestra como provisorio hasta que lo carga una fuente oficial.

Se descartan los números que no son el dato: núcleo, interanual, acumulada, mayorista, la de la
Ciudad y las estimaciones (consultoras, «esperan», «podría»), y las notas anteriores a las 16.
"""
import re
import unicodedata
from datetime import datetime

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]
URL_INDEC = "https://www.indec.gob.ar/indec/web/Nivel4-Tema-3-5-31"
# Palabras que, cerca del número, indican que no es la inflación mensual nacional publicada.
OTRA_COSA = ("nucleo", "mayorista", "portena", "caba", "ciudad", "interanual", "acumulad", "anual", "espera",
             "consultor", "proyect", "estim", "privad", "rem", "relevamiento", "podria", "rondaria", "seria",
             "superaria", "perfor", "debajo", "arriba", "menos de", "mas de", "alimento", "canasta", "salario",
             "regional", "gba", "patagonia", "noreste", "noroeste", "cuyo", "pampeana")


def normalizar(texto):
    t = unicodedata.normalize("NFKD", texto or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    t = t.replace("por ciento", "%")
    t = re.sub(r"[^\w\s%.,]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _patron(mes_nombre):
    return re.compile(
        r"(?:inflacion|ipc|indice de precios al consumidor)(?: minorista| mensual)?"
        r" (?:de|del mes de|en|para|correspondiente a|correspondiente al mes de) " + mes_nombre +
        r"(?: de (?:20)?\d{2})?(?P<medio>[^%\d]{0,60}?)(?P<num>\d{1,2}(?:[.,]\d{1,2})?) ?%")


def extraer(texto, mes_nombre):
    """El número de la inflación mensual de ese mes en el texto, o None."""
    t = normalizar(texto)
    for m in _patron(mes_nombre).finditer(t):
        cerca = t[max(0, m.start() - 25):m.start()] + " " + m.group("medio")
        palabras = set(cerca.split())
        if any((o in palabras) if " " not in o and len(o) <= 4 else (o in cerca) for o in OTRA_COSA):
            continue
        valor = float(m.group("num").replace(",", "."))
        if 0 < valor < 30:
            return round(valor, 1)
    return None


def provisorio(notas, mes, desde, diarios_minimos=3):
    """Dato provisorio para `mes` («2026-11») con las notas publicadas desde `desde` (datetime con zona).

    `notas`: iterable de dicts con diario, titulo, bajada, fecha (ISO) y url. Devuelve None si no hay
    al menos `diarios_minimos` diarios que coincidan, o si dos números empatan.
    """
    nombre = MESES[int(mes[5:7]) - 1]
    por_valor = {}
    for n in notas:
        try:
            if datetime.fromisoformat(n["fecha"]) < desde:
                continue
        except (KeyError, ValueError, TypeError):
            continue
        v = extraer(f"{n.get('titulo', '')}. {n.get('bajada', '')}", nombre)
        if v is not None:
            por_valor.setdefault(v, {}).setdefault(n.get("diario", "?"), n.get("url", ""))
    if not por_valor:
        return None
    orden = sorted(por_valor.items(), key=lambda kv: -len(kv[1]))
    valor, diarios = orden[0]
    if len(diarios) < diarios_minimos or (len(orden) > 1 and len(orden[1][1]) == len(diarios)):
        return None
    return {"valor": valor, "mes": mes, "mes_nombre": f"{nombre} {mes[:4]}",
            "fuente": f"INDEC, según {len(diarios)} diarios", "url": URL_INDEC, "provisorio": True,
            "diarios": sorted(diarios), "notas": [diarios[d] for d in sorted(diarios)][:5],
            "otros_valores": {str(v): sorted(d) for v, d in orden[1:]}}
