"""Alarma por issue de GitHub (aprobada por Nico el 4/12).

Si hay problemas, abre un issue «Alarma: …» con la etiqueta `alarma` (GitHub le avisa a Nico por mail
o por su app). Si los problemas cambian, lo comenta. Cuando todo vuelve a la normalidad, lo comenta y
lo cierra. Usa el token propio del workflow (GH_TOKEN) y el repositorio de GITHUB_REPOSITORY.

La tarea de errores no toca estos issues: solo lee los de la etiqueta `error` abiertos por nicoceijas.

Uso: python -m servicios.alarma --titulo "Alarma: servicios" --estado datos/estado.json
     (lee la lista «alarmas»: [{clave, texto}])
"""
import argparse
import json
import os
import re
import subprocess
import sys


def gh(*args):
    r = subprocess.run(["gh", *args, "--repo", os.environ["GITHUB_REPOSITORY"]], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip()[:300])
    return r.stdout


def cuerpo(problemas, pie):
    claves = ",".join(sorted(p["clave"] for p in problemas))
    lineas = "\n".join(f"- {p['texto']}" for p in problemas)
    return f"{lineas}\n\n{pie}\n\n<!-- claves: {claves} -->"


def claves_de(texto):
    m = re.search(r"<!-- claves: (.*?) -->", texto or "")
    return m.group(1) if m else ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--titulo", required=True)
    ap.add_argument("--estado", required=True)
    ap.add_argument("--pie", default="Se cierra solo cuando se normaliza. Detalle en la corrida del workflow.")
    a = ap.parse_args()
    problemas = json.load(open(a.estado, encoding="utf-8")).get("alarmas", [])
    try:
        gh("label", "create", "alarma", "--color", "B60205", "--description", "Alarma automática", "--force")
        abiertos = [i for i in json.loads(gh("issue", "list", "--label", "alarma", "--state", "open",
                                             "--json", "number,title,body", "--limit", "20"))
                    if i["title"] == a.titulo]
        actual = abiertos[0] if abiertos else None
        claves = ",".join(sorted(p["clave"] for p in problemas))
        if problemas and not actual:
            gh("issue", "create", "--title", a.titulo, "--label", "alarma", "--body", cuerpo(problemas, a.pie))
            print(f"Alarma abierta: {claves}")
        elif problemas and claves_de(actual["body"]) != claves:
            gh("issue", "comment", str(actual["number"]), "--body", "Cambió la situación:\n\n" + cuerpo(problemas, a.pie))
            gh("issue", "edit", str(actual["number"]), "--body", cuerpo(problemas, a.pie))
            print(f"Alarma actualizada: {claves}")
        elif not problemas and actual:
            gh("issue", "close", str(actual["number"]), "--comment", "Se normalizó: ya no hay problemas.")
            print("Alarma cerrada")
        else:
            print("Sin cambios en la alarma" if problemas else "Sin alarmas")
    except RuntimeError as e:
        # La alarma nunca frena la publicación: queda la advertencia en la corrida.
        print(f"::warning::No se pudo actualizar la alarma: {e}")
    if problemas:
        for p in problemas:
            print(f"::error::{p['texto']}")
        sys.exit(1)   # la corrida queda marcada en rojo mientras haya alarma


if __name__ == "__main__":
    main()
