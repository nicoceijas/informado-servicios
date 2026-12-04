# informado-servicios

Servicios de [Informado](https://github.com/nicoceijas/informado): el tiempo, las alertas del SMN y los indicadores (dólar, riesgo país e inflación). Es el **carril chico** (decisión de Nico del 4/12): datos chicos que cambian a su propio ritmo y van directo a la app, sin pasar por el clasificador ni por el agrupador.

## Cómo funciona

Una cadena de GitHub Actions corre cada 10 minutos (`.github/workflows/servicios.yml`). En cada vuelta mide lo que toca (`servicios/plan.py`, frecuencias en `config/servicios.yaml`):

| Dato | Frecuencia | Fuente |
| --- | --- | --- |
| El tiempo (Ciudad y Gran Buenos Aires) | cada 10 minutos | Open-Meteo, archivo horario del SMN |
| Alertas del SMN para el AMBA | cada 10 minutos | feed CAP oficial del SMN |
| Dólar Banco Nación | cada 30 minutos, de lunes a viernes de 10:00 a 15:30 | Banco Nación (respaldo: DolarApi) |
| Riesgo país | una vez por día, desde las 6:00 | JP Morgan (EMBI), vía ArgentinaDatos |
| Inflación oficial | el día de publicación del INDEC, cada 30 minutos desde las 16:00 hasta que aparece; el resto, una vez por día | INDEC, vía BCRA, datos.gob.ar y ArgentinaDatos |
| Inflación provisoria | el día de publicación (desde las 16:00) y el siguiente, cada 30 minutos | título y bajada de las notas que guarda Informado: vale si al menos 3 diarios coinciden |

Después **valida** cada archivo (que se lea, que tenga lo que la app necesita y que no sea más viejo) y lo publica en la rama **`publicado`**: `tiempo.json`, `alertas_smn.json`, `indicadores.json` y `estado.json`. Si un archivo no sirve, queda el anterior. Si una fuente falla, queda su último valor bueno, marcado como no actualizado.

La app de Informado lee esa rama directo (`raw.githubusercontent.com`), con la copia de su página como respaldo. «Publicar» de Informado también la copia a GitHub Pages.

## Inflación provisoria

El día en que el INDEC publica el IPC (calendario en `config/servicios.yaml`), los diarios lo titulan minutos después de las 16. `servicios/inflacion_diarios.py` busca el número en el título y la bajada de las notas publicadas desde las 16, descarta núcleo, interanual, acumulada, mayorista, la de la Ciudad y las estimaciones, y lo toma si **al menos 3 diarios coinciden**. La app lo muestra como provisorio hasta que lo carga una fuente oficial. Si después no coinciden, gana el oficial y queda anotado en `estado.json` (`inflacion.discrepancia`).

**El calendario del INDEC se actualiza una vez por semestre** desde https://www.indec.gob.ar/ftp/cuadros/publicaciones/ (`calendario_1semAAAA.pdf` y `calendario_2semAAAA.pdf`). Si falta la próxima fecha, `estado.json` lo avisa.

## Alarma

Si un dato deja de llegar, la corrida queda en rojo y se abre el issue **«Alarma: servicios»** (etiqueta `alarma`), que se cierra solo cuando se normaliza. Umbrales en `config/servicios.yaml`: tiempo o alertas sin dato bueno por más de 30 minutos, dólar por más de 1 hora en su horario, riesgo país por más de 26 horas, inflación 24 horas después de la publicación sin el mes nuevo. Si la cadena entera se corta, lo detecta «Publicar» de Informado.

## A mano

```
pip install -r requirements.txt pytest
python -m pytest -q tests
python -m servicios            # mide lo que toca y escribe en datos/
```
