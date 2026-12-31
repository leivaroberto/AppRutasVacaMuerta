# Alertas de rutas y clima — Vaca Muerta

Bot de Telegram que construye un reporte de RN 7, RN 22, RN 151, RP 7, RP 8 y
RP 17, junto con el clima de Añelo y San Patricio del Chañar. El scheduler
envía el reporte todos los días a las 05:30 y 16:30 en la zona horaria
configurada.

## Configuración

1. Crear y activar un entorno Python 3.11 o superior.
2. Instalar dependencias con `pip install -r requirements-dev.txt`.
3. Copiar `.env.example` a `.env` y completar:
   - `TELEGRAM_BOT_TOKEN`: token obtenido de `@BotFather`.
   - `TELEGRAM_CHAT_IDS`: IDs de grupos o usuarios, separados por comas.
   - `TIMEZONE`: zona IANA; por defecto Neuquén usa
     `America/Argentina/Salta`.
   - `TOMTOM_API_KEY`: clave opcional de TomTom para demoras en tiempo real.
4. Copiar `route_sources.example.json` a `route_sources.json`.
5. Si se usa TomTom, copiar `traffic_segments.example.json` a
   `traffic_segments.json` y habilitar los tramos deseados.
6. Reemplazar el ejemplo deshabilitado por las URLs oficiales disponibles.
   Cada fuente admite:

```json
{
  "name": "Nombre visible de la fuente",
  "url": "https://...",
  "format": "html",
  "routes": ["RN 7", "RN 22", "RN 151", "RP 7", "RP 8", "RP 17"],
  "locations": ["Añelo", "San Patricio del Chañar"],
  "selector": ".selector-css-opcional",
  "enabled": true
}
```

`format` puede ser `html`, `text` o `json`. El `selector` solo aplica a HTML:
limita la extracción a los bloques de una página con estado vial. Sin selector,
el bot examina párrafos, listas, tablas y títulos. Si el sitio publica los
avisos con JavaScript o exige autenticación, se debe proporcionar una API o un
feed del organismo.

Para agregar diarios digitales se usa `"type": "news"`. Estas fuentes solo
aceptan artículos HTML con URL propia y fecha de publicación verificable. Por
defecto se descartan las notas con más de 24 horas y se eliminan duplicados:

```json
{
  "name": "Medio local — no oficial",
  "type": "news",
  "url": "https://diario-ejemplo.com.ar/rutas",
  "format": "html",
  "article_selector": "article",
  "date_selector": "time[datetime]",
  "link_selector": "a[href]",
  "max_age_hours": 12,
  "enabled": true
}
```

`article_selector` identifica cada tarjeta o artículo, `date_selector` su
fecha y `link_selector` su enlace. La fecha puede publicarse en `datetime`,
`content` o como texto ISO. Los artículos sin fecha o enlace se omiten para no
mostrar noticias antiguas o no rastreables. Las fuentes periodísticas son
complementarias y no sustituyen a Vialidad ni a los avisos oficiales.

Los bloques que mencionan solo una localidad se asocian a la ruta únicamente
cuando la fuente está configurada para una sola ruta. En fuentes con varias
rutas debe indicarse el número de ruta explícitamente, para evitar atribuir un
incidente a rutas no relacionadas.

El bot no interpreta un bloque vacío como "ruta habilitada": informa que no
encontró avisos y mantiene separado cualquier error de consulta.

## Tráfico y demoras de TomTom

TomTom se consulta únicamente si `TOMTOM_API_KEY` tiene valor. Cada tramo
configurado incluye la ruta, dos coordenadas y una descripción. La API compara
el tiempo actual con el tiempo sin tráfico y devuelve una demora estimada:

```json
{
  "route": "RN 22",
  "name": "Neuquén — San Patricio del Chañar",
  "origin": {"latitude": -38.9516, "longitude": -68.0591},
  "waypoints": [
    {"latitude": -38.6000, "longitude": -68.2000}
  ],
  "destination": {"latitude": -38.181, "longitude": -68.303},
  "enabled": true
}
```

El bot verifica todos los tramos al generar el reporte y muestra:

```text
TRÁFICO TOMTOM
RN 22 — Neuquén — San Patricio del Chañar (87.4 km):
45 min normal, 80 min actual, demora estimada 35 min.
```

Si TomTom no dispone de datos suficientes para un tramo, se informa el error
o la falta de cobertura; nunca se inventa una demora. La demora se refiere al
recorrido calculado entre las coordenadas configuradas, no necesariamente a toda
la ruta completa. Revise en cada activación que los puntos permanezcan dentro
del corredor vial deseado.

`waypoints` es opcional, pero recomendado: obliga al cálculo a pasar por puntos
intermedios de la ruta y reduce la posibilidad de que TomTom elija un desvío
por otra carretera.

## Crear el bot y el grupo

- En Telegram, crear el bot con `@BotFather` mediante `/newbot`.
- Agregarlo al grupo de choferes o supervisores.
- Obtener el ID del grupo usando el endpoint `getUpdates` después de enviar
  un mensaje al grupo:
  `https://api.telegram.org/bot<TOKEN>/getUpdates`.
- Colocar el valor de `message.chat.id` en `TELEGRAM_CHAT_IDS`. Los grupos
  suelen comenzar con `-`.

## Ejemplo del mensaje

Los horarios se muestran con la zona horaria configurada. El estado vial del
siguiente ejemplo es ilustrativo:

```text
ALERTA VIAL — VACA MUERTA
27/12/2026 — 05:30

CLIMA
Añelo: despejado, 18 °C, viento 22 km/h
(ráfagas 34 km/h), 0.0 mm, visibilidad 18.5 km
• Viento moderado

San Patricio del Chañar: niebla, 14 °C, viento 16 km/h
(ráfagas 25 km/h), 0.0 mm, visibilidad 0.6 km
⚠️ Niebla/visibilidad reducida

RUTAS
RN 7
• [Vialidad] Sin avisos que mencionen la ruta o la zona.

RN 22
• [Vialidad] Tránsito habilitado con precaución por niebla entre
  Añelo y San Patricio del Chañar.

RN 151
🚧 CORTE / DESVÍO / DEMORA [Vialidad] Corte parcial por accidente en zona de
Colonia Valentina. Circular con desvío. Demora estimada: 45 minutos.

RP 7
• [Vialidad] Sin avisos que mencionen la ruta o la zona.

RP 8
• [Vialidad] Sin avisos que mencionen la ruta o la zona.

RP 17
• [Vialidad] Sin avisos que mencionen la ruta o la zona.

Fuentes: Open-Meteo y fuentes viales configuradas.
Verifique siempre señalización y avisos oficiales antes de salir.
```

Si la fuente oficial incluye un tiempo estimado, el bot lo conserva en el
mensaje, por ejemplo: `Demora estimada: 45 minutos`. No calcula ni inventa
demoras cuando la fuente no publica esa información. Los avisos de corte,
desvío y demora se destacan con categorías y prioridad visual.

## Reportes de choferes

El servicio recibe novedades enviadas al grupo configurado mientras
`python -m app.cli --run` esté ejecutándose:

```text
/reporte RN 22 | cruce de Añelo | corte parcial | demora estimada 40 min
```

Formato:

```text
/reporte RUTA | UBICACIÓN | NOVEDAD | TIEMPO O DETALLE OPCIONAL
```

También se aceptan `RN7`, `Ruta 7`, `RP7`, `Provincial 7` y variantes
equivalentes para las rutas configuradas. Para evitar confundir RN 7 con
RP 7, debe indicarse `RN` o `RP`. El bot responde con una confirmación y
conserva reportes durante `CROWD_REPORT_MAX_AGE_HOURS` horas (18 por
defecto). Un segundo reporte idéntico del mismo chofer dentro de diez minutos
se considera duplicado.

Para ver las instrucciones desde Telegram:

```text
/ayuda
```

Los avisos de choferes aparecen separados como **no verificados**. Se muestran
junto con fuentes oficiales, pero no los reemplazan. El bot usa únicamente
los grupos listados en `TELEGRAM_CHAT_IDS`; configure esos IDs antes de
activarlo.

Para evitar spam, datos confidenciales o información falsa, asigne un
supervisor que pueda revisar los reportes del grupo. El crowdsourcing aporta
rapidez, pero ningún canal permite garantizar que todos los datos sean 100%
reales.

## Uso

Previsualizar sin publicar:

```powershell
python -m app.cli --preview
```

Enviar una vez:

```powershell
python -m app.cli --send-now
```

Mantener el scheduler activo:

```powershell
python -m app.cli --run
```

El proceso debe permanecer ejecutándose. En producción puede ejecutarse como
servicio de Windows, contenedor o tarea programada; si se reinicia, APScheduler
restaura los horarios de las siguientes ejecuciones.

Para Docker Compose, copie los archivos de fuentes a `route_sources.json` y
`traffic_segments.json`, cree la configuración `.env` y ejecute:

```powershell
docker compose up -d --build
```

La base de reportes se persiste en `data/crowd_reports.db`.

## Despliegue en Render

El proyecto incluye un Blueprint en `render.yaml` que crea un **Web Service
Docker gratuito**. Render exige que ese servicio responda por HTTP, por lo que
el scheduler incluye un endpoint de salud en `/` mientras sigue ejecutando las
tareas y escuchando Telegram.

1. Subir el proyecto a un repositorio Git accesible por Render.
2. En Render, seleccionar **New > Blueprint** y conectar ese repositorio.
3. Confirmar la creación de `alertas-rutas-vaca-muerta`.
4. Completar los secretos que solicita el Blueprint:
   - `TELEGRAM_BOT_TOKEN`
   - `TELEGRAM_CHAT_IDS`, con los IDs separados por comas
5. Si se usa TomTom, agregar `TOMTOM_API_KEY` en la sección de variables de
   entorno del servicio.
6. Aplicar el Blueprint y comprobar que los logs muestren:
   `Programados reportes diarios a las 05:30 y 16:30`.

El plan gratuito **no incluye un disco persistente**: la base de reportes en
`/tmp/crowd_reports.db` puede perderse cuando Render reinicia o despliega el
servicio. Además, Render puede suspender servicios gratuitos por inactividad.
Mientras el servicio esté suspendido, no se ejecutarán los horarios ni se
recibirán comandos de Telegram. Si se necesita funcionamiento continuo y
persistencia, hay que usar un plan de pago o una plataforma con workers gratuitos.

El archivo de ejemplo incluido en la imagen mantiene deshabilitadas las fuentes
viales no verificadas. Para habilitar fuentes oficiales, cree en Render un
Secret File llamado `route_sources.json` con el contenido real y cambie
`ROUTE_SOURCES_FILE` a `/etc/secrets/route_sources.json`. Si usa TomTom,
también puede crear `traffic_segments.json` y cambiar
`TOMTOM_SEGMENTS_FILE` a `/etc/secrets/traffic_segments.json`.

## Probar

```powershell
pytest
```

## Límites y fuentes

- Clima: API de Open-Meteo, sin clave.
- Tráfico: API de TomTom, con clave y cobertura variable según el tramo.
- Estado vial: no está codificada ninguna fuente no verificada. Configure
  únicamente URLs oficiales o feeds autorizados.
- Crowdsourcing: reportes de los choferes en los últimos 18 horas, claramente
  identificados como no verificados.
- El reporte es informativo: la decisión de circular debe contrastarse con
  señalización y canales oficiales.
