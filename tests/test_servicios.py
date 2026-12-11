import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import yaml

from servicios import plan
from servicios.inflacion_diarios import extraer, provisorio

RAIZ = Path(__file__).resolve().parent.parent
CFG = yaml.safe_load((RAIZ / "config/servicios.yaml").read_text(encoding="utf-8"))
AR = timezone(timedelta(hours=-3))


def ar(txt):
    return datetime.fromisoformat(txt).replace(tzinfo=AR)


def est(**servicios):
    return {"servicios": {s: {"intento": t.isoformat(), "ok": t.isoformat()} for s, t in servicios.items()}}


# ---------- qué se mide en cada vuelta ----------

def test_primera_vuelta_mide_todo():
    m = plan.que_medir(ar("2026-12-05T03:00"), CFG, {}, {})
    assert m == {"tiempo", "alertas", "dolar", "riesgo_pais", "inflacion"}


def test_dolar_cada_30_minutos_en_horario_bancario():
    base = est(dolar=ar("2026-12-04T11:00"), riesgo_pais=ar("2026-12-04T06:00"), inflacion=ar("2026-12-04T10:00"))
    assert "dolar" not in plan.que_medir(ar("2026-12-04T11:20"), CFG, base, {})
    assert "dolar" in plan.que_medir(ar("2026-12-04T11:30"), CFG, base, {})
    assert "dolar" not in plan.que_medir(ar("2026-12-04T16:00"), CFG, base, {})   # fuera de horario
    assert "dolar" not in plan.que_medir(ar("2026-12-05T11:30"), CFG, base, {})   # sábado
    assert plan.que_medir(ar("2026-12-04T11:20"), CFG, base, {}) >= {"tiempo", "alertas"}


def test_riesgo_pais_una_vez_por_dia_temprano():
    base = est(riesgo_pais=ar("2026-12-03T06:00"), dolar=ar("2026-12-04T05:00"), inflacion=ar("2026-12-04T10:00"))
    assert "riesgo_pais" not in plan.que_medir(ar("2026-12-04T05:50"), CFG, base, {})
    assert "riesgo_pais" in plan.que_medir(ar("2026-12-04T06:00"), CFG, base, {})
    hecho = est(riesgo_pais=ar("2026-12-04T06:00"), dolar=ar("2026-12-04T05:00"), inflacion=ar("2026-12-04T10:00"))
    assert "riesgo_pais" not in plan.que_medir(ar("2026-12-04T09:00"), CFG, hecho, {})


def test_riesgo_pais_atrasado_se_vuelve_a_pedir():
    """11/12: a las 6 ArgentinaDatos puede tener todavía el cierre de anteayer. Mientras el dato sea de
    antes del último día hábil, se vuelve a pedir cada 30 minutos."""
    hecho = est(riesgo_pais=ar("2026-12-11T06:00"), dolar=ar("2026-12-11T05:00"), inflacion=ar("2026-12-11T10:00"))
    viejo = {"riesgo_pais": {"valor": 911, "fecha": "2026-12-09"}}
    nuevo = {"riesgo_pais": {"valor": 923, "fecha": "2026-12-10"}}
    assert "riesgo_pais" not in plan.que_medir(ar("2026-12-11T06:20"), CFG, hecho, viejo)   # menos de 30 min
    assert "riesgo_pais" in plan.que_medir(ar("2026-12-11T06:30"), CFG, hecho, viejo)
    assert "riesgo_pais" not in plan.que_medir(ar("2026-12-11T09:00"), CFG, hecho, nuevo)
    # Lunes: el último día hábil es el viernes.
    lunes = est(riesgo_pais=ar("2026-12-14T06:00"), dolar=ar("2026-12-14T05:00"), inflacion=ar("2026-12-14T10:00"))
    assert plan.dia_habil_anterior(ar("2026-12-14T09:00").date()).isoformat() == "2026-12-11"
    assert "riesgo_pais" not in plan.que_medir(ar("2026-12-14T09:00"), CFG, lunes, {"riesgo_pais": {"fecha": "2026-12-11"}})



def test_inflacion_el_dia_de_publicacion():
    ind = {"inflacion": {"mes": "2026-10", "valor": 2.2}}
    base = est(inflacion=ar("2026-12-15T10:00"), dolar=ar("2026-12-15T15:30"), riesgo_pais=ar("2026-12-15T06:00"))
    assert "inflacion" not in plan.que_medir(ar("2026-12-15T15:50"), CFG, base, ind)   # antes de las 16
    m = plan.que_medir(ar("2026-12-15T16:00"), CFG, base, ind)
    assert {"inflacion", "inflacion_diarios"} <= m
    # Cada 30 minutos, no en cada vuelta.
    luego = {"servicios": {**base["servicios"], "inflacion": {"intento": ar("2026-12-15T16:00").isoformat()},
                           "inflacion_diarios": {"intento": ar("2026-12-15T16:00").isoformat()}}}
    assert not {"inflacion", "inflacion_diarios"} & plan.que_medir(ar("2026-12-15T16:10"), CFG, luego, ind)
    assert {"inflacion", "inflacion_diarios"} <= plan.que_medir(ar("2026-12-15T16:30"), CFG, luego, ind)
    # Con el mes nuevo (aunque sea provisorio) se dejan de mirar los diarios.
    prov = {"inflacion": {"mes": "2026-11", "valor": 2.4, "provisorio": True}}
    m = plan.que_medir(ar("2026-12-15T16:30"), CFG, luego, prov)
    assert "inflacion" in m and "inflacion_diarios" not in m


def test_inflacion_control_diario():
    ind = {"inflacion": {"mes": "2026-11", "valor": 2.4}}
    base = est(inflacion=ar("2026-12-20T10:00"), dolar=ar("2026-12-21T05:00"), riesgo_pais=ar("2026-12-21T06:00"))
    assert "inflacion" not in plan.que_medir(ar("2026-12-21T09:50"), CFG, base, ind)
    assert "inflacion" in plan.que_medir(ar("2026-12-21T10:00"), CFG, base, ind)


def test_calendario():
    assert plan.publicacion_vigente(CFG, date(2026, 12, 4)) == (date(2026, 11, 12), "2026-10")
    assert plan.publicacion_vigente(CFG, date(2026, 12, 15)) == (date(2026, 12, 15), "2026-11")
    assert plan.proxima_publicacion(CFG, date(2026, 12, 15)) == (date(2027, 1, 14), "2026-12")


# ---------- alarmas ----------

def test_alarmas():
    ahora = ar("2026-12-04T12:00")
    bien = est(tiempo=ar("2026-12-04T11:50"), alertas=ar("2026-12-04T11:50"), dolar=ar("2026-12-04T11:30"),
               riesgo_pais=ar("2026-12-04T06:00"))
    ind = {"inflacion": {"mes": "2026-10"}}
    assert plan.alarmas(ahora, CFG, bien, ind) == []
    mal = est(tiempo=ar("2026-12-04T11:00"), alertas=ar("2026-12-04T11:50"), dolar=ar("2026-12-04T10:30"),
              riesgo_pais=ar("2026-12-02T06:00"))
    assert {a["clave"] for a in plan.alarmas(ahora, CFG, mal, ind)} == {"tiempo", "dolar", "riesgo_pais"}
    # Inflación: 24 h después de la publicación sin el mes nuevo.
    assert "inflacion" in {a["clave"] for a in plan.alarmas(ar("2026-12-16T16:00"), CFG, bien, ind)}
    assert "inflacion" not in {a["clave"] for a in plan.alarmas(ar("2026-12-16T15:00"), CFG, bien, ind)}


# ---------- inflación provisoria de los diarios ----------

def test_extraer():
    assert extraer("La inflación de noviembre fue de 2,4%, informó el INDEC", "noviembre") == 2.4
    assert extraer("Inflación de noviembre: 2,4% mensual y 31% interanual", "noviembre") == 2.4
    assert extraer("El IPC de noviembre de 2026 marcó 2.4% y acumula 27% en el año", "noviembre") == 2.4
    assert extraer("La inflación de noviembre en la Ciudad fue de 2,1%", "noviembre") is None
    assert extraer("Las consultoras esperan que la inflación de noviembre sea de 2,5%", "noviembre") is None
    assert extraer("La inflación de noviembre podría perforar el 2%", "noviembre") is None
    assert extraer("Inflación de noviembre: la núcleo fue de 2,1%", "noviembre") is None
    assert extraer("La inflación de octubre fue de 2,2%", "noviembre") is None


def test_provisorio_pide_tres_diarios_y_despues_de_las_16():
    desde = ar("2026-12-15T16:00")

    def nota(diario, titulo, hora="2026-12-15T16:20"):
        return {"diario": diario, "titulo": titulo, "bajada": "", "fecha": ar(hora).isoformat(), "url": f"https://{diario}/x"}

    notas = [nota("clarin", "La inflación de noviembre fue de 2,4%"),
             nota("lanacion", "Inflación de noviembre: 2,4% y acumula 27% en el año"),
             nota("infobae", "El INDEC informó que la inflación de noviembre fue del 2,4%"),
             nota("perfil", "Las consultoras esperan que la inflación de noviembre sea de 2,6%", "2026-12-15T10:00")]
    p = provisorio(notas, "2026-11", desde)
    assert p["valor"] == 2.4 and p["provisorio"] and p["diarios"] == ["clarin", "infobae", "lanacion"]
    assert p["fuente"] == "INDEC, según 3 diarios" and p["mes_nombre"] == "noviembre 2026"
    assert provisorio(notas[:2], "2026-11", desde) is None          # 2 diarios no alcanzan
    # Una nota anterior a las 16 no cuenta, aunque diga un número.
    temprano = [nota(d, "La inflación de noviembre fue de 2,5%", "2026-12-15T15:00") for d in ("a", "b", "c")]
    assert provisorio(temprano, "2026-11", desde) is None


# ---------- validación y vuelta completa sin red ----------

def test_validar():
    from servicios.__main__ import validar
    t = {"actualizado": "2026-12-04T12:00:00-03:00", "zonas": []}
    assert validar("tiempo.json", t, None) == []
    assert validar("tiempo.json", {"zonas": []}, None)                       # sin hora
    assert validar("tiempo.json", t, {**t, "actualizado": "2026-12-04T13:00:00-03:00"})   # más viejo
    i = {"generado": "2026-12-04T15:00:00+00:00", "dolar": None, "riesgo_pais": None, "inflacion": None}
    assert validar("indicadores.json", i, None) == []
    assert validar("alertas_smn.json", {"actualizado": "2026-12-04T15:00:00+00:00", "ok": "si", "amba": []}, None)


def test_vuelta_sin_red(monkeypatch, tmp_path):
    """Sin red: todo falla, quedan los valores anteriores y la vuelta igual termina con su estado."""
    import servicios.__main__ as M
    from servicios import alertas, indicadores, tiempo
    for mod in (alertas, indicadores, tiempo):
        monkeypatch.setattr(mod, "bajar", lambda *a, **k: (_ for _ in ()).throw(OSError("sin red")))
        monkeypatch.setattr(mod, "SALIDA", tmp_path / mod.SALIDA.name)
    monkeypatch.setattr(M, "DATOS", tmp_path)
    previo = {"generado": "2026-12-04T15:00:00+00:00", "dolar": {"compra": 1595.0, "venta": 1645.0, "fecha": "2026-12-04"},
              "riesgo_pais": {"valor": 984, "fecha": "2026-12-03"}, "inflacion": {"valor": 2.2, "mes": "2026-10"}}
    (tmp_path / "indicadores.json").write_text(json.dumps(previo), encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["servicios", "--config", str(RAIZ / "config/servicios.yaml")])
    M.main()
    ind = json.loads((tmp_path / "indicadores.json").read_text(encoding="utf-8"))
    assert ind["dolar"]["venta"] == 1645.0 and ind["dolar"]["actualizado"] is False
    assert ind["inflacion"]["mes"] == "2026-10"
    estado = json.loads((tmp_path / "estado.json").read_text(encoding="utf-8"))
    assert estado["validacion"] == []
    assert {"tiempo", "alertas"} <= {a["clave"] for a in estado["alarmas"]}
