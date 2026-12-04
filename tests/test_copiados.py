"""Pruebas que vinieron de Informado con el código (4/12): mismas pruebas, otro paquete."""


def test_indicadores_sin_red(monkeypatch, tmp_path):
    import servicios.indicadores as I
    html = '<table><tr><td class="tit">Dolar U.S.A</td><td>1.440,00</td><td>1.490,00</td></tr></table> 25/11/2026'
    monkeypatch.setattr(I, "bajar", lambda url, **k: html if "bna" in url else (_ for _ in ()).throw(OSError("sin red")))
    assert I.dolar_bna() == {"compra": 1440.0, "venta": 1490.0, "fecha": "2026-11-25", "fuente": "Banco Nación",
                             "url": "https://www.bna.com.ar/Personas"}
    # Si la fuente falla, queda el último valor conocido, marcado como no actualizado.
    previo = {"valor": 650, "fecha": "2026-11-24", "fuente": "x", "url": "y"}
    reg = {}
    assert I.obtener("riesgo_pais", I.riesgo_pais, previo=previo, registro=reg) == {**previo, "actualizado": False}
    assert reg["riesgo_pais"]


def test_inflacion_mes_mas_nuevo(monkeypatch):
    import json
    import servicios.indicadores as I
    respuestas = {
        "datos.gob.ar": {"data": [["2026-09-01", 0.019]]},  # atrasada
        "bcra.gob.ar/estadisticas/v4.0": {"results": [{"idVariable": 27, "detalle": [
            {"fecha": "2026-10-31", "valor": 2.2}, {"fecha": "2026-09-30", "valor": 1.9}]}]},
        "argentinadatos": [{"fecha": "2026-09-30", "valor": 1.9}, {"fecha": "2026-10-31", "valor": 2.2}],
    }

    def bajar(url, **k):
        for clave, r in respuestas.items():
            if clave in url:
                return json.dumps(r)
        raise OSError("sin red")

    monkeypatch.setattr(I, "bajar", bajar)
    fuentes = (I.inflacion, I.inflacion_respaldo, I.inflacion_argentinadatos)
    d = I.obtener_mas_nuevo("inflacion", *fuentes)
    # Gana octubre; ante el empate entre BCRA y ArgentinaDatos, la fuente que figura primero.
    assert (d["mes"], d["valor"], d["fuente"], d["actualizado"]) == ("2026-10", 2.2, "INDEC, vía BCRA", True)
    # La v3.0 del BCRA (filas sueltas en «results») también se entiende.
    del respuestas["bcra.gob.ar/estadisticas/v4.0"]
    respuestas["bcra.gob.ar/estadisticas/v3.0"] = {"results": [{"idVariable": 27, "fecha": "2026-10-31", "valor": 2.2}]}
    assert I.inflacion_respaldo()["mes"] == "2026-10"
    # Si fallan todas, queda el valor anterior, marcado como no actualizado.
    respuestas.clear()
    previo = {"valor": 1.9, "mes": "2026-09", "fuente": "x", "url": "y"}
    reg = {}
    assert I.obtener_mas_nuevo("inflacion", *fuentes, previo=previo, registro=reg) == {**previo, "actualizado": False}
    assert len(reg["inflacion"]) == 3


def test_alertas_smn_poligono():
    import xml.etree.ElementTree as ET
    from servicios.alertas import leer_cap, zonas_por_poligono
    amba = "-34.2,-58.2 -34.2,-59.2 -35.2,-59.2 -35.2,-57.8"
    assert "Ciudad de Buenos Aires" in zonas_por_poligono(amba)
    assert zonas_por_poligono("-26.86,-58.38 -26.88,-58.38 -27.5,-59 -26.6,-58.7") == []   # Formosa/Chaco
    cap = ('<alert xmlns="urn:oasis:names:tc:emergency:cap:1.2"><info><language>es-AR</language><event>Tormentas</event>'
           f'<severity>Severe</severity><area><areaDesc></areaDesc><polygon>{amba}</polygon></area></info></alert>')
    av = leer_cap(ET.fromstring(cap))[0]
    assert av["nivel"] == "naranja" and "Ciudad de Buenos Aires" in av["amba_poligono"]


def test_tiempo_lectura_y_respaldo():
    from datetime import date, datetime
    from servicios import tiempo as t
    # formato esperado del SMN, todavía sin verificar contra el archivo real
    tp = "Buenos Aires;1-Diciembre-2026;14:00;Algo nublado;15 km;25.3;26;55;Norte  12;1015.2 /\n"
    smn = t.leer_tiepre(tp, "buenos aires")
    assert smn["temp"] == 25.3 and smn["hora"].startswith("2026-12-01T14:00")
    pr = "BUENOS_AIRES\n====\n" + "".join(f" 01/DIC/2026 {h:02d}Hs.   {v}   90 | 11   0.0\n" for h, v in ((3, 17.0), (9, 20.0), (15, 27.5), (21, 22.0)))
    assert t.leer_pron5d(pr, "buenos aires", date(2026, 12, 1)) == {"min": 17.0, "max": 27.5}
    assert t.leer_pron5d(pr.replace("BUENOS_AIRES", "EZEIZA_AERO"), "ezeiza", date(2026, 12, 1)) == {"min": 17.0, "max": 27.5}
    assert t.leer_pron5d(pr.replace(" 03Hs", " 12Hs").replace(" 09Hs", " 18Hs"), "buenos aires", date(2026, 12, 1)) is None
    om = {"temp": 24.0, "estado": "Nublado", "hora": "2026-12-01T14:15:00-03:00", "min": 16.0, "max": 28.0}
    ahora, zona = datetime.fromisoformat("2026-12-01T14:30:00-03:00"), t.ZONAS[0]
    fuentes = lambda o, s: [("openmeteo", o), ("smn_horario", s)]
    d = t.elegir(zona, fuentes(om, smn), [("SMN", None), ("Open-Meteo", om)], None, ahora)
    assert d["fuente"] == "Open-Meteo" and d["temp"] == 24.0 and d["fuente_minmax"] == "Open-Meteo"
    d = t.elegir(zona, fuentes(None, smn), [("SMN", {"min": 17.0, "max": 27.5}), ("Open-Meteo", None)], None, ahora)
    assert d["fuente"] == "SMN" and d["max"] == 27.5
    viejo = {**om, "hora": "2026-12-01T13:30:00-03:00"}   # Open-Meteo de hace 1 h: pasa al SMN horario
    assert t.elegir(zona, fuentes(viejo, smn), [], None, ahora)["fuente"] == "SMN"
    assert t.elegir(zona, fuentes(None, None), [], om, ahora) == om
    assert t.elegir(zona, fuentes(None, None), [], om, datetime.fromisoformat("2026-12-01T18:00:00-03:00")) is None


def test_tiempo_pronostico():
    # Opción C de Nico (3/12): los 3 días siguientes, desde Open-Meteo.
    from datetime import date
    from servicios.tiempo import leer_pronostico
    d = {"daily": {"time": ["2026-12-03", "2026-12-04", "2026-12-05", "2026-12-06"],
                   "weather_code": [0, 63, 95, 2], "temperature_2m_min": [14.1, 15.0, 16.2, 17.0],
                   "temperature_2m_max": [24.0, 21.5, 26.3, 28.0],
                   "precipitation_probability_max": [0, 80, 60, 10]}}
    p = leer_pronostico(d, date(2026, 12, 3))
    assert [x["fecha"] for x in p] == ["2026-12-04", "2026-12-05", "2026-12-06"]
    assert p[0] == {"fecha": "2026-12-04", "estado": "Lluvia", "min": 15.0, "max": 21.5, "lluvia": 80}
    assert p[1]["estado"] == "Tormentas"
