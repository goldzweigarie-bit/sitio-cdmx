# Fuentes de datos y licencias

| Capa | Fuente | Licencia | Atribución |
| --- | --- | --- | --- |
| boundaries | [INEGI, Marco Geoestadístico 2020](https://www.inegi.org.mx/app/biblioteca/ficha.html?upc=889463807469) | INEGI Términos de Libre Uso de la Información | "Fuente: INEGI, Marco Geoestadístico 2020" |
| census | [INEGI, Censo de Población y Vivienda 2020, resultados por AGEB y manzana urbana](https://www.inegi.org.mx/programas/ccpv/2020/#datos_abiertos) | INEGI Términos de Libre Uso de la Información | "Fuente: INEGI, Censo de Población y Vivienda 2020" |
| roads | OpenStreetMap vía la API de Overpass (OSMnx) | ODbL 1.0 | "© Colaboradores de OpenStreetMap" |
| denue | [INEGI, Directorio Estadístico Nacional de Unidades Económicas (API)](https://www.inegi.org.mx/servicios/api_denue.html) | INEGI Términos de Libre Uso de la Información | "Fuente: INEGI, DENUE" |
| hazards | [SGIRPC, Atlas de Riesgos de la CDMX: Indicadores a nivel AGEB](https://www.atlas.cdmx.gob.mx/descargas/) | Datos Abiertos CDMX | "Fuente: SGIRPC, Atlas de Riesgos de la Ciudad de México" |
| streetview | [Mapillary](https://www.mapillary.com/developer/api-documentation), imágenes y teselas de cobertura | CC BY-SA 4.0 | "Imágenes © colaboradores de Mapillary, CC BY-SA" |
| buildings | [Overture Maps, tema buildings](https://docs.overturemaps.org/guides/buildings/) (OpenStreetMap, Esri Community Maps, Microsoft, Google Open Buildings) | ODbL 1.0 | "© OpenStreetMap contributors, Overture Maps Foundation, Microsoft, Esri Community Maps, Google Open Buildings" |

Los datos crudos y procesados no se suben al repositorio. `make all` los reconstruye desde las fuentes.
