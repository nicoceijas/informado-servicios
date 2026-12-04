# informado-servicios

Las reglas de trabajo del proyecto están en el CLAUDE.md de `nicoceijas/informado`: valen también acá (ningún cambio sin consulta a Nico, castellano rioplatense, nada que dependa de Chrome). El estado y los pendientes están en el `ESTADO.md` de Informado.

Esta pieza:
- Mide el tiempo, las alertas del SMN y los indicadores a su ritmo (`config/servicios.yaml`) y los publica en la rama `publicado`. La app de Informado los lee de ahí.
- Cambiar frecuencias, fuentes, umbrales de alarma o la regla de la inflación provisoria es un cambio de criterio: se propone a Nico.
- Reparar una fuente que cambió de dirección o de formato para volver a lo acordado se puede hacer sin consultar, informándolo.
- Actualizar el calendario del INDEC (fechas ya publicadas por el INDEC) es mantenimiento: se puede hacer sin consultar, informándolo.
- Antes de subir: `python -m pytest -q tests`. Todo lo que se sube a `main` entra en la vuelta siguiente.
- El formato de los archivos publicados está en `docs/formato.md` de `nicoceijas/informado-procesamiento`: no se cambia sin acordarlo, porque rompe a la app.
