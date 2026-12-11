"""Qué se mide en cada vuelta (las frecuencias que fijó Nico el 4/12).

La cadena corre cada 10 minutos. En cada vuelta:
- el tiempo y las alertas del SMN, siempre;
- el dólar, cada 30 minutos de lunes a viernes de 10:00 a 15:30;
- el riesgo país, una vez por día desde las 6:00; si el dato todavía es de antes del último día hábil
  (ArgentinaDatos lo publica más tarde), se vuelve a pedir cada 30 minutos hasta que llegue (11/12);
- la inflación oficial: el día de publicación del INDEC (calendario en config/servicios.yaml), desde
  las 16:00 y cada 30 minutos hasta que aparece el mes nuevo; el resto de los días, una vez por día;
- la inflación provisoria de los diarios: el día de publicación (desde las 16:00) y el siguiente,
  cada 30 minutos, mientras no haya dato oficial ni provisorio del mes nuevo.

`estado` es el estado.json de la vuelta anterior: para cada servicio, cuándo se intentó y cuándo
anduvo por última vez.
"""
from datetime import date, datetime, time, timedelta, timezone

AR = timezone(timedelta(hours=-3))


def hora(txt):
    h, m = txt.split(":")
    return time(int(h), int(m))


def _dt(iso):
    return datetime.fromisoformat(iso) if iso else None


def calendario(cfg):
    """Lista ordenada de (fecha de publicación, mes del índice)."""
    return sorted((date.fromisoformat(str(f)), str(m)) for f, m in (cfg["inflacion"].get("calendario") or {}).items())


def publicacion_vigente(cfg, hoy):
    """La última publicación del calendario con fecha de hoy o anterior: (fecha, mes) o None."""
    pasadas = [x for x in calendario(cfg) if x[0] <= hoy]
    return pasadas[-1] if pasadas else None


def proxima_publicacion(cfg, hoy):
    futuras = [x for x in calendario(cfg) if x[0] > hoy]
    return futuras[0] if futuras else None


def _paso(estado, servicio, ahora, minutos):
    """¿Pasaron al menos `minutos` desde el último intento? (2 de margen por el ritmo de la cadena)"""
    intento = _dt(((estado or {}).get("servicios", {}).get(servicio) or {}).get("intento"))
    return intento is None or ahora - intento >= timedelta(minutes=minutos - 2)


def _ok_hoy(estado, servicio, hoy):
    ok = _dt(((estado or {}).get("servicios", {}).get(servicio) or {}).get("ok"))
    return ok is not None and ok.astimezone(AR).date() == hoy


def dia_habil_anterior(hoy):
    """El último día de lunes a viernes antes de `hoy` (los feriados no se descuentan)."""
    d = hoy - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def riesgo_atrasado(indicadores, hoy):
    """¿El riesgo país guardado es de antes del último día hábil? (11/12: a las 6 ArgentinaDatos
    todavía no publicó el cierre del día anterior, y servicios se quedaba todo el día con el dato viejo.)"""
    fecha = ((indicadores or {}).get("riesgo_pais") or {}).get("fecha") or ""
    return bool(fecha) and fecha < dia_habil_anterior(hoy).isoformat()


def _intento_hoy(estado, servicio, hoy):
    i = _dt(((estado or {}).get("servicios", {}).get(servicio) or {}).get("intento"))
    return i is not None and i.astimezone(AR).date() == hoy


def mes_mostrado(indicadores):
    return ((indicadores or {}).get("inflacion") or {}).get("mes") or ""


def mes_oficial(estado, indicadores):
    """El último mes oficial conocido (el provisorio no cuenta)."""
    of = ((estado or {}).get("inflacion") or {}).get("oficial")
    if of:
        return of.get("mes") or ""
    inf = (indicadores or {}).get("inflacion") or {}
    return "" if inf.get("provisorio") else inf.get("mes", "")


def que_medir(ahora, cfg, estado, indicadores):
    """Conjunto de servicios a medir en esta vuelta. `ahora`: datetime con zona."""
    ahora_ar = ahora.astimezone(AR)
    hoy, hh = ahora_ar.date(), ahora_ar.time()
    primera = not (estado or {}).get("servicios")
    medir = {"tiempo", "alertas"}

    d = cfg["dolar"]
    en_horario = ahora_ar.weekday() in d["dias"] and hora(d["desde"]) <= hh <= hora(d["hasta"])
    if primera or (en_horario and _paso(estado, "dolar", ahora, d["cada_minutos"])):
        medir.add("dolar")

    if primera or (hh >= hora(cfg["riesgo_pais"]["desde"])
                   and (not _ok_hoy(estado, "riesgo_pais", hoy) or riesgo_atrasado(indicadores, hoy))
                   and _paso(estado, "riesgo_pais", ahora, 30)):
        medir.add("riesgo_pais")

    inf = cfg["inflacion"]
    pub = publicacion_vigente(cfg, hoy)
    falta_oficial = bool(pub) and mes_oficial(estado, indicadores) < pub[1]
    dia_pub = bool(pub) and pub[0] == hoy and hh >= hora(inf["hora_publicacion"])
    if primera:
        medir.add("inflacion")
    elif dia_pub and falta_oficial:
        if _paso(estado, "inflacion", ahora, inf["cada_minutos_el_dia"]):
            medir.add("inflacion")
    elif hh >= hora(inf["control_desde"]) and not _intento_hoy(estado, "inflacion", hoy):
        medir.add("inflacion")

    dia_siguiente = bool(pub) and pub[0] + timedelta(days=1) == hoy
    if falta_oficial and mes_mostrado(indicadores) < pub[1] and (dia_pub or dia_siguiente) \
            and _paso(estado, "inflacion_diarios", ahora, inf["cada_minutos_el_dia"]):
        medir.add("inflacion_diarios")
    return medir


def alarmas(ahora, cfg, estado, indicadores):
    """Problemas que justifican una alarma: lista de {clave, texto}."""
    a = cfg["alarmas"]
    ahora_ar = ahora.astimezone(AR)
    serv = (estado or {}).get("servicios", {})
    out = []

    def viejo(servicio, limite):
        ok = _dt((serv.get(servicio) or {}).get("ok"))
        return ok is None or ahora - ok > limite, ok

    def cuando(ok):
        return ok.astimezone(AR).strftime("%d/%m %H:%M") if ok else "nunca"

    for servicio, nombre, minutos in (("tiempo", "El tiempo", a["tiempo_minutos"]),
                                      ("alertas", "Las alertas del SMN", a["alertas_minutos"])):
        es_viejo, ok = viejo(servicio, timedelta(minutes=minutos))
        if es_viejo:
            out.append({"clave": servicio, "texto": f"{nombre}: sin dato bueno desde {cuando(ok)}."})

    d = cfg["dolar"]
    hh = ahora_ar.time()
    inicio = (datetime.combine(ahora_ar.date(), hora(d["desde"]), AR) + timedelta(minutes=a["dolar_minutos"])).time()
    if ahora_ar.weekday() in d["dias"] and inicio <= hh <= hora(d["hasta"]):
        es_viejo, ok = viejo("dolar", timedelta(minutes=a["dolar_minutos"]))
        if es_viejo:
            out.append({"clave": "dolar", "texto": f"Dólar: sin dato bueno desde {cuando(ok)}."})

    es_viejo, ok = viejo("riesgo_pais", timedelta(hours=a["riesgo_pais_horas"]))
    if es_viejo:
        out.append({"clave": "riesgo_pais", "texto": f"Riesgo país: sin dato bueno desde {cuando(ok)}."})

    pub = publicacion_vigente(cfg, ahora_ar.date())
    if pub:
        limite = datetime.combine(pub[0], hora(cfg["inflacion"]["hora_publicacion"]), AR) + timedelta(hours=a["inflacion_horas"])
        if ahora_ar >= limite and mes_mostrado(indicadores) < pub[1]:
            out.append({"clave": "inflacion", "texto": f"Inflación: el INDEC publicó {pub[1]} el {pub[0].strftime('%d/%m')} "
                                                       "y todavía no está (ni oficial ni provisoria)."})
    return out
