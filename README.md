# LoToROS

Ruteador web de Logística Total para el reparto en Neuquén y Cipolletti.
Calcula las rutas con [OR-Tools](https://developers.google.com/optimization) y
las distancias por calle con [OSRM](https://project-osrm.org/) sobre datos de
OpenStreetMap.

> **Este repositorio es público.** Acá va solo código y configuración.
> Clientes, pedidos, flota y resultados viven en Firestore (proyecto `lotoros-c0308`)
> detrás de un login. Las claves van en los secretos de GitHub, nunca en archivos.

## Cómo está armado

| Pieza | Dónde |
| --- | --- |
| Web (mapa, tarjetas por camión, CSV) | GitHub Pages, carpeta `web/` |
| Cálculo de rutas | GitHub Actions, workflow `rutear` |
| Grafo de calles | GitHub Actions, workflow `mapa` (semanal), release `mapa-osrm` |
| Datos propios | Firestore del proyecto Firebase `lotoros-c0308` (Santiago) |
| Disparo y archivos en Drive | Apps Script que corre como el dueño de la carpeta de LoToROS |

## Workflows

- **mapa**: baja Argentina de Geofabrik, recorta el Alto Valle
  (`config/region.json`), prepara el grafo de OSRM y lo publica como asset de la
  release `mapa-osrm`. Corre los domingos y se puede lanzar a mano.

## Secretos necesarios (Settings → Secrets and variables → Actions)

| Secreto | Para qué |
| --- | --- |
| (ninguno para Google) | Actions entra a Google Cloud sin claves, por federación de identidad (`config/google.json`, `scripts/wif.sh`) |
| `LOTODELIVER_RO_EMAIL` / `LOTODELIVER_RO_PASSWORD` | Usuario de solo lectura del Firebase de LoToDeliver (demoras) |
| `LOTODELIVER_FIREBASE_API_KEY` | API key web de LoToDeliver, para el login de ese usuario |

## Licencia de datos

Datos de calles © colaboradores de OpenStreetMap, bajo licencia ODbL.
