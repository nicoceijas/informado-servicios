"""Servicios de Informado: el tiempo, las alertas del SMN y los indicadores (dólar, riesgo país, inflación).

Es el «carril chico» (decisión de Nico del 4/12): datos chicos que cambian a su propio ritmo y van
directo a la app, sin pasar por el clasificador ni por el agrupador. Corre en las máquinas de este
repositorio y publica en la rama `publicado`. La app lee esa rama directo.

Los archivos se escriben en la carpeta de la variable SERVICIOS_DATOS (si no está, `datos/`).
"""
import os
from pathlib import Path

DATOS = Path(os.environ.get("SERVICIOS_DATOS", "datos")).resolve()
