"""Una vuelta de la cadena de servicios: mide lo que toca, valida y deja todo listo para publicar.

1. Lee lo publicado en la vuelta anterior (estado.json, tiempo.json, alertas_smn.json, indicadores.json),
   que el workflow copia a la carpeta de datos.
2. Decide qué medir según la hora (servicios/plan.py).
3. Mide. Si una fuente falla, queda el último valor bueno.
4. Valida cada archivo: que se lea, que tenga lo que la app necesita y que no sea más viejo que el
   anterior. Si no pasa, vuelve el anterior: la app nunca recibe un archivo roto.
5. Escribe estado.json: cuándo anduvo cada servicio, la inflación oficial y la provisoria, y las alarmas.

Uso: python -m servicios [--config config/servicios.yaml]
"""
import argparse
import copy
import json
import urllib.request
from datetime import datetime, timedelta, timezone

import yaml

from . import DATOS, alertas, indicadores as I, plan, tiempo
from .inflacion_diarios import MESES, provisorio

ARCHIVOS = ("tiempo.json", "alertas_smn.json", "indicadores.json")


def leer(nombre):
    try:
        return json.loads((DATOS / nombre).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def escribir(nombre, datos):
    DATOS.mkdir(parents=True, exist_ok=True)
    (DATOS / nombre).write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")


def _hora(d, clave):
    return datetime.fromisoformat(d[clave])


def validar(nombre, nuevo, anterior):
    """Lista de problemas (vacía si el archivo sirve)."""
    try:
        if nombre == "tiempo.json":
            assert isinstance(nuevo["zonas"], list)
            clave = "actualizado"
        elif nombre == "alertas_smn.json":
            assert isinstance(nuevo["ok"], bool) and isinstance(nuevo["amba"], list)
            clave = "actualizado"
        else:
            assert all(k in nuevo for k in ("dolar", "riesgo_pais", "inflacion"))
            clave = "generado"
        hora = _hora(nuevo, clave)
    except (KeyError, TypeError, ValueError, AssertionError) as e:
        return [f"{nombre}: formato inválido ({type(e).__name__})"]
    try:
        if anterior and hora < _hora(anterior, clave):
            return [f"{nombre}: es más viejo que el publicado"]
    except (KeyError, TypeError, ValueError):
        pass
    return []


def tiempo_fresco(datos, ahora, minutos=90):
    for z in (datos or {}).get("zonas", []):
        try:
            if ahora - datetime.fromisoformat(z["hora"]) <= timedelta(minutes=minutos):
                return True
        except (KeyError, ValueError, TypeError):
            continue
    return False


def notas_del_dia(url_patron, fecha):
    url = url_patron.format(fecha=fecha.isoformat())
    req = urllib.request.Request(url, headers={"User-Agent": I.UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return list(json.loads(r.read().decode("utf-8")).values())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config/servicios.yaml")
    a = ap.parse_args()
    cfg = yaml.safe_load(open(a.config, encoding="utf-8"))
    ahora = datetime.now(timezone.utc).replace(microsecond=0)
    iso = ahora.isoformat()
    hoy = ahora.astimezone(plan.AR).date()

    estado_prev = leer("estado.json") or {}
    anteriores = {n: leer(n) for n in ARCHIVOS}
    ind_prev = anteriores["indicadores.json"] or {}
    medir = plan.que_medir(ahora, cfg, estado_prev, ind_prev)
    serv = copy.deepcopy(estado_prev.get("servicios", {}))
    inf_est = copy.deepcopy(estado_prev.get("inflacion", {}))
    avisos = []

    def marcar(servicio, ok, error=None):
        s = serv.setdefault(servicio, {})
        s["intento"] = iso
        if ok:
            s["ok"] = iso
        s["error"] = error

    if "tiempo" in medir:
        try:
            tiempo.main()
            marcar("tiempo", tiempo_fresco(leer("tiempo.json"), ahora),
                   "; ".join((leer("tiempo.json") or {}).get("errores", [])) or None)
        except Exception as e:  # noqa: BLE001 — una falla no frena a los demás servicios
            marcar("tiempo", False, f"{type(e).__name__}: {e}"[:200])

    if "alertas" in medir:
        try:
            alertas.main()
            al = leer("alertas_smn.json") or {}
            marcar("alertas", al.get("ok") is True, al.get("error"))
        except Exception as e:  # noqa: BLE001
            marcar("alertas", False, f"{type(e).__name__}: {e}"[:200])

    ind = copy.deepcopy(ind_prev)
    reg = {}
    if "dolar" in medir:
        r = I.obtener("dolar", I.dolar_bna, I.dolar_respaldo, previo=ind.get("dolar"), registro=reg)
        ok = bool(r and r.get("actualizado"))
        if r:
            ind["dolar"] = {**r, "medido": iso} if ok else r
        marcar("dolar", ok, "; ".join(reg.get("dolar", [])) or None)
    if "riesgo_pais" in medir:
        r = I.obtener("riesgo_pais", I.riesgo_pais, previo=ind.get("riesgo_pais"), registro=reg)
        ok = bool(r and r.get("actualizado"))
        if r:
            ind["riesgo_pais"] = {**r, "medido": iso} if ok else r
        marcar("riesgo_pais", ok, "; ".join(reg.get("riesgo_pais", [])) or None)

    oficial_prev = inf_est.get("oficial")
    if not oficial_prev and ind_prev.get("inflacion") and not ind_prev["inflacion"].get("provisorio"):
        oficial_prev = ind_prev["inflacion"]
    if "inflacion" in medir:
        r = I.obtener_mas_nuevo("inflacion", I.inflacion, I.inflacion_respaldo, I.inflacion_argentinadatos,
                                previo=oficial_prev, registro=reg)
        ok = bool(r and r.get("actualizado"))
        if r and r.get("mes"):
            an, m = r["mes"].split("-")
            r = {**r, "mes_nombre": f"{MESES[int(m) - 1]} {an}", **({"medido": iso} if ok else {})}
            inf_est["oficial"] = r
        marcar("inflacion", ok, "; ".join(reg.get("inflacion", [])) or None)

    pub = plan.publicacion_vigente(cfg, hoy)
    if "inflacion_diarios" in medir and pub:
        desde = datetime.combine(pub[0], plan.hora(cfg["inflacion"]["hora_publicacion"]), plan.AR)
        notas, errores = [], []
        for f in (pub[0], pub[0] + timedelta(days=1)):
            if f > hoy:
                continue
            try:
                notas += notas_del_dia(cfg["inflacion"]["notas_url"], f)
            except Exception as e:  # noqa: BLE001
                errores.append(f"{f}: {type(e).__name__}: {e}"[:150])
        p = provisorio(notas, pub[1], desde, cfg["inflacion"]["diarios_minimos"])
        if p:
            inf_est["provisorio"] = {**p, "medido": iso}
        marcar("inflacion_diarios", bool(notas), "; ".join(errores) or None)

    # Qué inflación se muestra: la oficial, salvo que haya una provisoria de un mes más nuevo.
    oficial, prov = inf_est.get("oficial"), inf_est.get("provisorio")
    if oficial and inf_est.get("discrepancia", {}).get("mes", "9999") < oficial.get("mes", ""):
        inf_est.pop("discrepancia")   # ya hay un mes más nuevo: la discrepancia vieja no se arrastra
    if prov and (not oficial or oficial.get("mes", "") < prov["mes"]):
        ind["inflacion"] = prov
    elif oficial:
        ind["inflacion"] = oficial
        if prov and oficial.get("mes") == prov["mes"]:
            if round(float(oficial["valor"]), 1) != round(float(prov["valor"]), 1):
                inf_est["discrepancia"] = {"mes": prov["mes"], "oficial": oficial["valor"], "diarios": prov["valor"],
                                           "diarios_que_lo_dijeron": prov.get("diarios", [])}
            inf_est["ultimo_provisorio"] = prov
            inf_est.pop("provisorio", None)
    if any(s in medir for s in ("dolar", "riesgo_pais", "inflacion", "inflacion_diarios")) or not ind_prev:
        ind["errores"] = reg
    ind["generado"] = iso   # se revisó en esta vuelta (cada dato trae su fecha y su «medido»)
    ind.setdefault("dolar", None)
    ind.setdefault("riesgo_pais", None)
    ind.setdefault("inflacion", None)
    escribir("indicadores.json", ind)

    # Validación: un archivo que no sirve no reemplaza al anterior.
    problemas = []
    for n in ARCHIVOS:
        nuevo = leer(n)
        p = validar(n, nuevo, anteriores[n]) if nuevo is not None else [f"{n}: no se generó"]
        if p:
            problemas += p
            if anteriores[n] is not None:
                escribir(n, anteriores[n])

    proxima = plan.proxima_publicacion(cfg, hoy)
    if not proxima or (proxima[0] - hoy).days > 45:
        avisos.append("El calendario del INDEC en config/servicios.yaml no tiene la próxima fecha de publicación del IPC.")
    if inf_est.get("discrepancia"):
        d = inf_est["discrepancia"]
        avisos.append(f"Inflación {d['mes']}: los diarios dijeron {d['diarios']} y el dato oficial es {d['oficial']}.")
    inf_est["publicacion_vigente"] = {"fecha": pub[0].isoformat(), "mes": pub[1]} if pub else None
    inf_est["proxima_publicacion"] = {"fecha": proxima[0].isoformat(), "mes": proxima[1]} if proxima else None

    estado = {"actualizado": iso, "medido": sorted(medir), "servicios": serv, "inflacion": inf_est,
              "validacion": problemas, "avisos": avisos}
    estado["alarmas"] = plan.alarmas(ahora, cfg, estado, leer("indicadores.json"))
    escribir("estado.json", estado)
    print(json.dumps({"medido": estado["medido"], "validacion": problemas, "alarmas": estado["alarmas"],
                      "avisos": avisos}, ensure_ascii=False))


if __name__ == "__main__":
    main()
