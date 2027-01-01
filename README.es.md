<h1 align="center">vbkb — VectorBrain Knowledge Base</h1>

<p align="center">
  <b>Tu servidor de archivos, legible para personas e IA, sin mover un solo archivo.</b><br>
  Pregúntale desde cualquier sitio, por correo o Telegram.
</p>

<p align="center">
  <a href="COPYING.LESSER"><img alt="Licencia: LGPL-3.0" src="https://img.shields.io/badge/license-LGPL--3.0-blue"></a>
  <img alt="Estado: beta abierta 0.9.2.0" src="https://img.shields.io/badge/status-open%20beta%200.9.2.0-orange">
  <a href="https://github.com/vectorbrain-ai/knowledge-base/actions/workflows/tests.yml"><img alt="Pruebas en Windows y Ubuntu" src="https://github.com/vectorbrain-ai/knowledge-base/actions/workflows/tests.yml/badge.svg"></a>
</p>

<p align="center">
  <a href="https://www.vectorbrain.de"><b>Sitio web</b></a> ·
  <a href="#documentación"><b>Documentación</b></a> ·
  <a href="https://github.com/vectorbrain-ai/knowledge-base/discussions"><b>Discussions</b></a>
</p>

<p align="center"><a href="README.md">English</a> · <a href="README.de.md">Deutsch</a> · <b>Español</b></p>

*Traducido del [README.md](README.md) en inglés; la versión inglesa es la que vale.*

<p align="center">
  <img src=".github/assets/admin-overview.png" width="900"
       alt="La administración en el navegador: el equipo de escaneo funciona sin averías, próximo despertar, uso de la cuota de la IA y trabajo de la IA">
</p>

vbkb es un servicio que instalas en cualquier equipo: tu propio PC, un pequeño servidor doméstico o
el servidor de archivos de una empresa. Ese equipo, el *equipo de escaneo*, lee tus carpetas donde
están, lleva un expediente por caso y lo escribe todo en Markdown en una carpeta propia, la
*memoria*. Tu IA lee la memoria, en el mismo equipo o en cualquier puesto de trabajo de la red. Tus
archivos no se tocan.

**Para situarlo:** vbkb va en la dirección de SharePoint con Copilot, no en la de Paperless-ngx. La IA
responde preguntas a partir de los documentos de tu empresa, solo que de forma abierta y en tu propio
servidor.

**Basta con un equipo.** La red es una opción, no un requisito; mira
[Dos formas de instalarlo](#dos-formas-de-instalarlo).

> [!NOTE]
> **Beta abierta, versión 0.9.2.0.** Probado en Windows 11 y Ubuntu LTS con opencode y Claude Code.
> Los ajustes y los formatos de la memoria aún pueden cambiar antes de la 1.0: lee las notas de la versión
> antes de actualizar. ¿Has encontrado un fallo?
> [Avísanos](https://github.com/vectorbrain-ai/knowledge-base/issues/new/choose). Las preguntas
> y las ideas van a [Discussions](https://github.com/vectorbrain-ai/knowledge-base/discussions).

## Para quién es

vbkb está hecho para negocios con un **gran archivo**: el trabajo de años en carpetas, en
documentos que todavía no son texto: PDF, escaneos, Word, Excel, correos. Da igual si trabaja con
él una sola persona o toda una oficina; lo que cuenta es el tamaño del archivo.

- **Lo ideal: un archivo por proyecto o cliente**: oficinas de ingeniería y de proyectos, oficios,
  construcción, empresas de proyectos y de servicios, despachos y consultorías. Tienes el texto
  completo de cada documento y, además, un expediente por proyecto o asunto.
- **También sirve: un archivo ordenado a tu manera**: ofertas en una carpeta, facturas en otra,
  correspondencia en una tercera. Todo se lee y se puede buscar, solo que sin expedientes.

No compensa si tus archivos ya son texto plano o si trabajas en un único proyecto largo: tu IA
puede leerlos directamente.

## ¿No es lo mismo que Paperless-ngx?

No, está hecho para otra tarea. **Paperless-ngx** es un archivo: metes en él facturas, recibos y
correspondencia, y allí se etiquetan y se gestionan. Eso lo hace muy bien.

**vbkb** no gestiona recibos. Lee las carpetas en las que una empresa trabaja desde hace años, con
contratos, planos, ofertas y correspondencia, y las deja donde están. Cada caso recibe un expediente,
y tu IA lo usa para responder las preguntas del día a día. En secretaría preguntan: ¿Quién es el
cliente, quién es la persona de contacto y cuál es el número de teléfono? El ingeniero pregunta:
¿Dónde se contradicen el informe pericial y las mediciones? El jefe pregunta: ¿Qué acordamos en su
día?

Los dos funcionan bien uno al lado del otro: Paperless para los recibos, vbkb para los proyectos.

## ¿Y Microsoft 365 Copilot?

Esa es la comparación más cercana: también ahí una IA responde preguntas a partir de los documentos
de la empresa. Copilot está hecho para datos que están en la nube de Microsoft. **vbkb** abre a la IA el
servidor de archivos que ha ido creciendo con los años, allí donde está, sin mudanza, y crea por sí
solo un expediente para cada caso; si quieres, solo para los casos a partir de una fecha límite. Para
esta tarea puede sustituir a Copilot. Para las reuniones y el trabajo en Word, no; con el correo, por
ahora solo ayuda en Thunderbird, y todavía no conoce permisos por persona.

- **Libre y abierto.** El código fuente es abierto y el programa no cuesta nada, tampoco por empleado.
  Solo pagas la IA que elijas.
- **Tus expedientes se quedan en tu servidor**, como archivos de texto plano que también se pueden leer
  sin vbkb.
- **Tú decides qué IA trabaja con ellos.** A su proveedor solo llega lo que la IA tiene que leer para
  su trabajo. Con un modelo local, todo se queda en casa.

## Qué lo hace distinto

Sigue trabajando en tus carpetas como antes. vbkb mantiene un reflejo de ellas como base de
conocimiento, siempre al día y como servicio, y tú accedes a él con tu IA, por correo y por
Telegram.

- **Para ti no cambia nada.** Sigue trabajando en tus carpetas exactamente como antes: la misma
  estructura, las mismas costumbres, sin migración. Abre tu IA al lado y trabaja con tus
  documentos desde el primer momento.
- **Leído una vez, listo para cada pregunta.** Cada documento, también los escaneados, se lee una
  vez y se guarda como texto plano, y solo se vuelve a leer cuando cambia. Donde tus carpetas van
  por caso, la IA escribe después los expedientes, uno tras otro; en el texto de un caso puedes
  buscar mucho antes de que su expediente esté terminado. Cuánto tarda lo explica
  [La puesta en marcha en tres fases](docs/setup-vbkb.es.md#la-puesta-en-marcha-en-tres-fases). Tu
  IA busca en texto ya hecho en lugar de abrir de nuevo los PDF en cada pregunta: más rápido, más
  barato, y encuentra lo que un escaneo esconde.
- **Todo en un paquete.** Lectura en su sitio, un expediente por caso y acceso desde fuera
  por correo y Telegram (originales enviados de vuelta, documentos guardados en la carpeta
  correcta), en un solo servicio en un solo equipo.
- **Tu sistema de archivos es la interfaz.** Pensado para datos locales, sin conectores que
  mantener. Un almacenamiento en la nube funciona en cuanto lo montas como carpeta. Todo el
  sistema funciona sin depender de servicios externos, salvo que uses un servicio de IA; con un
  modelo local, todo se queda en casa. El correo y Telegram son opcionales y se conectan
  directamente desde tu equipo: con cualquier proveedor de correo, sin servicios intermedios, sin
  puertos abiertos.

## Qué hace

<p align="center">
  <img src=".github/assets/memories.png" width="900"
       alt="Las memorias: los puestos de trabajo leen la memoria compartida, el equipo de escaneo lee los archivos del servidor y escribe la memoria">
</p>

- **Lee en su sitio.** Tus carpetas se quedan donde y como están. Sin segundo almacén de datos,
  sin migración, sin subir nada: tus carpetas siguen siendo la referencia.
- **Funciona en cualquier sitio.** Un PC, un servidor doméstico o el servidor de archivos de la
  empresa, Windows o Linux. El mismo servicio para una persona o para toda una oficina.
- **Una prueba antes de la primera lectura.** La prueba de estructura solo mira los nombres de tus
  carpetas y archivos y te dice qué faltaría o se leería mal. Si quieres, se repite periódicamente.
- **Áreas protegidas.** Un departamento, como contabilidad, puede tener una memoria propia que los
  demás no ven. Las separan los permisos de acceso de tu servidor, y la comprobación de permisos
  muestra dónde alguien podría abrir una memoria, pero no los originales. Avisa, no garantiza nada.
  Mira [Crear un área protegida](docs/setup-vbkb.es.md#crear-un-área-protegida).
- **Un expediente por caso.** Datos clave, partes, fechas, importes, puntos abiertos y un índice
  de documentos.
- **Señala las contradicciones.** Cuando la IA nota que unos documentos no coinciden, la página del
  caso muestra los dos valores y de dónde sale cada uno. Le dices a tu IA cuál es el válido, y asunto
  resuelto. En la administración describes con tus propias palabras qué contradicciones se muestran.
- **Lee casi todo.** PDF también escaneados (OCR, hasta 30 páginas escaneadas por archivo, salvo que
  subas el límite), Word, Excel, archivos antiguos de Office, correos y archivos comprimidos.
- **Archivos sencillos, cualquier IA.** La memoria es Markdown y HTML sencillo: página de inicio,
  páginas de caso, búsqueda de texto completo. Cualquier IA del puesto de trabajo puede leerla, y
  tú también.
- **Trabaja con él tu correo.** Opcional, para Thunderbird: un clic archiva un correo o sus adjuntos en
  la carpeta correcta del caso. Una frase como «responde que el viernes está bien y apunta la cita»
  prepara las dos cosas. Para algo más grande, le pasas el correo a tu IA y escribes la respuesta con
  ella. Cada respuesta la lees y la envías tú.
- **Pregunta desde fuera.** Complementos opcionales: preguntar por correo o Telegram, recibir los
  originales, guardar un documento en la carpeta correcta con una frase.
- **Funciona solo, dentro de tus límites.** Un servicio que busca cambios cada pocos minutos,
  conciliación nocturna, señal de vida y aviso de avería por correo. La ronda de IA funciona con el agente de IA opencode y el
  modelo que elijas —tu clave de API, un modelo local o uno gratuito— y se mantiene dentro de un
  presupuesto diario y mensual que tú ajustas.
- **Ajustes en el navegador.** `vbkb admin` abre la administración en el equipo de escaneo: qué está
  haciendo ahora mismo, cada ajuste con su explicación, contraseñas y claves, y copias de seguridad
  de los ajustes que puedes restaurar.
- **Expedientes a la medida de tu negocio.** Un editor en la administración muestra en forma de árbol
  qué figura en un expediente. Empieza con una plantilla, como despacho de abogados o empresa de
  construcción en alemán, o proveedor de equipamiento en inglés y español, y cámbiala. Antes de que
  guardes, te dice qué significa eso para los expedientes que ya están terminados.

<p align="center">
  <img src=".github/assets/admin-waking.png" width="900"
       alt="La página Despertar y dormir: un plan de la semana con la ventana de reposo, el horario de los casos archivados y cada hora de despertar">
</p>

<p align="center">
  <img src=".github/assets/questions-from-the-road.png" width="900"
       alt="Preguntas desde fuera: el teléfono escribe al buzón o al bot de Telegram, el equipo de escaneo recoge, responde desde la memoria y guarda documentos">
</p>

## Para qué está hecho

**Una unidad, un asunto.** vbkb supone un servidor de archivos cuyas carpetas están organizadas por
proyecto, pedido o asunto: cada carpeta de caso pertenece a una sola cosa, de modo que cada dato
tiene un único valor vigente por caso. Eso encaja con ingenierías y estudios técnicos, oficios,
empresas por proyectos, y con despachos de abogados cuyos expedientes tienen una subcarpeta por
asunto (el asunto es el caso; el cliente, una parte).

**No** encaja con una carpeta que mezcla varios asuntos en curso, como una carpeta de cliente con
cuatro procedimientos dentro. El programa funciona, pero el expediente sale mal: valores antiguos
aún válidos quedan desplazados y aparecen contradicciones que no lo son.

Las carpetas sin número de caso también se pueden leer (páginas de carpeta, índice de documentos,
texto completo), solo que sin expediente; eso lo eliges durante la instalación. Para qué sirve cada
una de esas carpetas se lo explicas tú mismo a tu IA.

## Dos formas de instalarlo

- **Con servidor:** los archivos están en el servidor de archivos, vbkb se ejecuta en un equipo
  de escaneo propio o en el propio servidor de archivos, y cada puesto de trabajo lee la memoria
  por la red.
- **En un solo equipo:** todo en el equipo en el que trabajas —los archivos en un disco de
  datos local, vbkb como servicio al lado, la memoria en una carpeta propia, y tu IA la lee ahí
  mismo—. Con los complementos de correo o Telegram sigues llegando a tus datos desde fuera.
  [Instalar a mano, con los datos de demostración](docs/setup-vbkb.es.md#instalar-a-mano-con-los-datos-de-demostración)
  funciona exactamente así.

Las reglas son las mismas para ambas. En un solo equipo, ten en cuenta: en Windows el servicio
solo funciona mientras tengas la sesión iniciada, y las preguntas desde fuera solo se
responden mientras el equipo esté despierto. En el
[modo de ahorro de energía](docs/setup-vbkb.es.md#funcionamiento-continuo-modo-de-ahorro-de-energía)
el equipo puede dormir entre medias; vbkb lo despierta a horas fijas, y entonces se responde la
pregunta que esté esperando.

## Primeros pasos

Ubuntu LTS o Windows 10/11, `uv`, Tesseract y Poppler; el agente de IA opencode para la ronda de
IA, o Claude Code si tienes una suscripción de Claude. Todo paso a paso está en la
**[guía de instalación](docs/setup-vbkb.es.md)**:

- **[Instalación con tu agente de IA](docs/setup-vbkb.es.md#instalación-con-tu-agente-de-ia)**: tu
  agente de IA hace la instalación contigo, en el equipo de escaneo y en cada puesto de trabajo. Si
  prefieres verlo antes, él mismo descarga una empresa de ejemplo inventada con expedientes terminados:
  puedes hacerle preguntas y probar ajustes.
- **[Instalar a mano](docs/setup-vbkb.es.md#instalar-a-mano-con-los-datos-de-demostración)**: unos
  15 minutos en un solo equipo, con datos de demostración inventados.
- **[Funcionamiento continuo y modo de ahorro de energía](docs/setup-vbkb.es.md#funcionamiento-continuo-modo-de-ahorro-de-energía)**,
  **[actualizar](docs/setup-vbkb.es.md#actualizar)**,
  **[comandos del día a día](docs/setup-vbkb.es.md#comandos-del-día-a-día)** y
  **[excluir carpetas](docs/setup-vbkb.es.md#excluir-carpetas)**.

## Límites conocidos

- **IA:** la ronda de IA funciona con opencode (por defecto) o, con una suscripción de Claude, con
  Claude Code. Otros agentes de IA pueden leer la memoria; para rellenar los expedientes necesitan
  un conector propio.
- **Costes:** el presupuesto cuenta lo que opencode comunica después de cada ejecución, así que una
  sola ejecución puede superarlo. A un modelo que no comunica costes no lo frena, y entonces vbkb
  detiene el trabajo en los casos archivados, salvo que los dos límites estén desactivados (`-1`).
  Con una clave de API de pago, fija además un saldo prepago o un límite mensual en el proveedor.
  Los modelos gratuitos envían tus documentos a un servidor ajeno: úsalos solo con datos de prueba.
- **Sistemas:** probado en Ubuntu LTS y Windows 10/11; macOS no está soportado.
- **Servicio en Windows:** solo funciona mientras el usuario que lo instaló tenga la sesión
  iniciada.
- **Despertar:** que vbkb pueda despertar un equipo dormido en el modo de ahorro de energía depende
  del hardware y de los ajustes de energía del sistema.
- **Asistente de correo:** Thunderbird 140 o posterior, no de Snap ni Flatpak. Outlook no es compatible.
- **Estructura de carpetas:** una carpeta de caso por asunto (mira
  [Para qué está hecho](#para-qué-está-hecho)).
- **Seguridad:** el equipo de escaneo lee documentos de desconocidos, y la IA puede dejarse engañar
  por lo que lee. Hazlo funcionar sin derechos de administrador, como describe la
  [guía de instalación](docs/setup-vbkb.es.md), y cuéntanos lo que encuentres
  ([SECURITY.md](.github/SECURITY.md)).

## Documentación

Salvo la guía de instalación y la guía para el personal, la documentación está en inglés.

- **[Guía de instalación](docs/setup-vbkb.es.md)**: requisitos, instalación con tu agente de
  IA o a mano, funcionamiento continuo y modo de ahorro de energía, comandos del día a día,
  actualizar.
- **[Tinkerer's guide](docs/tinkerers-guide.md)**: todo lo que va más allá de los valores por
  defecto: funciones opcionales, preguntas por correo y Telegram, envío de originales, guardar
  documentos desde fuera, las páginas en un servidor web propio.
- **[Configuration](docs/configuration.md)**: cada ajuste con su valor por defecto y su
  explicación, núcleo y complementos, generado a partir del programa.
- **[Admin interface](docs/ai/admin-interface.md)**: `vbkb admin`: vista general, ajustes,
  contraseñas y copias de seguridad en el navegador; técnica, escrita para una IA.
- **[Adding a language](docs/new-language.md)**: un idioma nuevo es un conjunto de archivos, sin
  código.
- **[Memory interface](docs/memory-interface.md)**: ubicaciones y formatos en la memoria, para tu
  propia supervisión o herramientas.
- **[Guía para el personal](docs/user-guide.es.md)**: para el puesto de trabajo: las páginas del
  caso, notas, contradicciones, peticiones, preguntar a la IA; preguntas desde fuera por
  [correo](docs/user-guide-mail.es.md) y [Telegram](docs/user-guide-telegram.es.md);
  el [asistente de correo para Thunderbird](docs/user-guide-mail-assistant.es.md).
- **En la memoria**: la instalación deja allí la documentación para que la IA de cada puesto de
  trabajo pueda responder preguntas sobre vbkb.

## Hecho con Claude Code

Claude (Anthropic) es coautor del código. Consulta [AI-DISCLOSURE.md](AI-DISCLOSURE.md) (en inglés).

## Licencia

GNU Lesser General Public License, versión 3 (LGPL-3.0-only): código abierto. Puedes usar, modificar
e instalar vbkb libremente, para ti o para otros, también a cambio de dinero. Quien distribuya un
vbkb modificado debe publicar sus cambios a vbkb bajo la misma licencia. Los complementos que
usan vbkb solo a través de sus interfaces pueden llevar su propia licencia. Textos completos en
[COPYING.LESSER](COPYING.LESSER) y [COPYING](COPYING); la LGPL se basa en la GPL.

Copyright 2026 Solar Software Teneriffa S.L. ([VectorBrain](https://www.vectorbrain.de)). La licencia no cubre el nombre
VectorBrain.

Las contribuciones son bienvenidas, sobre todo otros sistemas operativos, otras IA y más idiomas.
Las contribuciones se aceptan bajo un acuerdo de licencia de contribuidor (CLA).
