# Preguntas por correo

Lo general está en la [guía general](user-guide.es.md), sección «Preguntas desde fuera»: envías
**mensajes sueltos**, indicas cada vez **todo el contexto**, sobre todo el caso, y debes saber qué se puede
hacer fuera de la oficina y qué no. Aquí se explica en detalle cómo funciona por correo.

### Activar

El módulo adicional **«Mail»** ya viene instalado con vbkb; solo tienes que activarlo.
**Pídeselo a tu IA**, por ejemplo «activa las preguntas por correo»: te guía paso a paso y fija contigo la
**dirección de preguntas**, el **código secreto** y los remitentes que pueden preguntar. Lo mismo para el
**envío desde el móvil**: «activa el envío desde el móvil». Todos los detalles están en la guía
[setup-mail.md](setup-mail.md) de la carpeta `docs`.

### Página de administración

Con el módulo activado, gestionas los remitentes, el código secreto y las contraseñas en la **página de
administración** del navegador: se inicia con `vbkb_admin.sh` (Linux) o con doble clic en `vbkb_admin.cmd`
(Windows). Solo es accesible en el ordenador de escaneo y se cierra tras 30 minutos sin uso (por defecto).
Allí compruebas también la conexión con el buzón.

---

## De un vistazo

Por correo llegas a la memoria desde cualquier sitio, con cualquier programa de correo, también desde el
móvil. Puedes:

| Envías … | … y recibes |
|---|---|
| una **pregunta**: «¿Quién es la persona de contacto del pedido P-2026-014?» | la respuesta por correo, a partir de expedientes, páginas de proyecto y notas |
| la petición de un **archivo**: «Envíame el albarán del pedido P-2026-014.» | el archivo como adjunto; si coinciden varios, una lista para elegir |
| un archivo como **adjunto** con «Archiva esto como contrato en el pedido P-2026-014.» | el archivo en la carpeta adecuada del servidor de datos; después el ordenador de escaneo lo lee como cualquier otro |
| un correo **reenviado** | sus adjuntos archivados — con «Reenviar como datos adjuntos», también el propio correo |

Archivar y reenviar solo funcionan si además está activado el módulo adicional **«Envío desde el móvil»**;
también eso se lo pides a tu IA. Nunca se crea una carpeta y nunca se sobrescribe nada.

Solo reciben respuesta los remitentes que están en la lista de remitentes y escriben el **código secreto**
en el correo. Todos los demás no reciben nada, ni siquiera un mensaje de error. Si se pierde un móvil,
bloqueas el acceso y retiras lo archivado (última sección).

## Hacer una pregunta

1. Escribe un **correo nuevo** a la dirección de preguntas, no un «Responder» a un correo anterior.
2. Envíalo desde una **dirección registrada**. Las mayúsculas y minúsculas de la dirección no importan.
3. Escribe el **código secreto en el texto** del correo, no en el asunto. Debe estar escrito **exactamente**
   así, también en mayúsculas y minúsculas. El móvil suele poner en mayúscula la primera letra, y
   entonces no vale.
4. Haz la **pregunta completa**, con el número del caso: «¿Quién es la persona de contacto del pedido P-2026-014?»

Un ejemplo del texto:

> TU-CÓDIGO-SECRETO
> ¿Quién es la persona de contacto del pedido P-2026-014?

El correo necesita un **texto**. Un correo que solo consiste en un adjunto o una imagen no tiene texto y se
queda sin respuesta.

## Qué llega y cuándo

La respuesta llega **por correo** a la dirección del remitente, con el asunto «Re: …» seguido de tu asunto.
**No llega de inmediato**: el servicio revisa el buzón a intervalos, y la IA necesita tiempo para consultar.
Por eso no vuelvas a preguntar solo porque al cabo de un minuto no haya nada.

Si le planteas a la IA una pregunta que lleva demasiado tiempo, en lugar de la respuesta llega un aviso
(véase más abajo).

## Respuestas fijas

A veces el sistema responde con una frase fija. Las frases se pueden cambiar; por defecto dicen así:

- **Pregunta demasiado compleja.** La IA ha tardado más del tiempo permitido (por defecto 3 minutos):
  «No se ha podido responder a tu pregunta — ha tardado más de 3 minutos. Por favor, concrétala, por
  ejemplo a un solo caso.» No hay un segundo intento; concreta la pregunta.
- **No se puede responder.** «No se ha podido responder a tu pregunta.» Esto ocurre cuando la IA no ha
  estado disponible durante bastante tiempo (por defecto 5 minutos). Vuelve a preguntar más tarde.
- **Servidor de datos no disponible.** «La unidad no está disponible en este momento, por favor vuelve a
  preguntar más tarde.»

En cambio, si se atasca el **envío** de la respuesta (no se puede acceder al sistema de correo), el sistema
sigue intentándolo al principio y, pasada una hora (por defecto), se rinde **sin avisar**.

## Sin respuesta

Quien **no está en la lista**, o se deja el **código secreto** o lo escribe mal, **nunca recibe respuesta ni
mensaje de error**. Es a propósito: una dirección de remitente se puede falsificar, el código no. El correo
simplemente se ignora. Haz lo siguiente:

1. ¿Está el código en el **texto** (no en el asunto) y escrito **exactamente** así?
2. ¿Llegó el correo desde una **dirección registrada**? Cada dirección adicional tiene que estar también en la
   lista.
3. ¿Tiene el correo un **texto**, no solo un adjunto?
4. Mira en la **carpeta de spam**.
5. Si no ayuda, revisa la configuración ([setup-mail.md](setup-mail.md)) o pregunta a tu agente de IA.

Tampoco llega respuesta si de la pregunta no queda nada después del recorte (véase la sección siguiente).

## Correos antiguos y citas

El sistema lee del correo solo la **parte superior**. A partir de la **primera línea** que parezca la
cabecera de un correo anterior citado, todo lo que sigue cuenta como cita y se corta. Se reconocen como
cabecera de cita (por defecto, en español, alemán e inglés):

- una línea como «El … escribió:», «Am … schrieb …:» o «On … wrote:»,
- una línea que empiece por «-----Mensaje original», «-- Ursprüngliche …» o «-----Original Message»,
- una línea que empiece por «De:» o «Enviado:»,
- cualquier línea que empiece por «>».

¿Qué significa esto para ti?

- **Escribe la pregunta arriba del todo**, encima de cualquier cita. Lo que está debajo de la cabecera de
  la cita no se lee.
- **El código secreto** se busca en **todo el texto**, también en la parte citada. Pero solo se quita de la
  propia pregunta si está arriba. Por eso lo más seguro es ponerlo también **arriba**, junto a la pregunta.
- **Responder a un correo anterior** funciona, pues, si la pregunta y el código están encima de la cita. Un
  correo nuevo sigue siendo el camino seguro.

## Que te envíen originales

Si pides el archivo en sí, te llega como **adjunto**: «Envíame el albarán del pedido P-2026-014.»

- **Una coincidencia segura:** el archivo va adjunto. En el texto figuran el nombre, la fecha y la carpeta,
  por ejemplo «Adjunto: Albaran.pdf del 03/11/2026 — …». Así notas enseguida si se ha entendido mal un
  número.
- **Varias coincidencias:** no se adjunta nada. Recibes una **lista numerada** («Coinciden varios archivos,
  así que no se adjunta ninguno. …», en cada línea número, nombre, fecha y carpeta). Responde **solo con el
  número**, por ejemplo «2». Entonces llega ese archivo, sin que la IA tenga que volver a consultar. La
  lista vale **durante un tiempo limitado** (por defecto 30 minutos; la respuesta indica los minutos). El
  código secreto también debe figurar en la respuesta con el número. El número debe estar **justo al
  principio** de tu texto, antes de la firma o de la cita. Si en ese tiempo otra pregunta empieza con un
  número pequeño, puede confundirse con un número de la lista; formula esas preguntas como una frase
  completa.
- **Ninguna coincidencia:** «No se ha encontrado ningún archivo que coincida, no se adjunta nada.» Después
  se indica dónde se ha buscado y por qué una ruta no vale (por ejemplo «no existe»).
- **Límites que fijas tú:** los archivos que superan el límite de tamaño (por defecto 20 MB) no se envían; la
  respuesta indica el tamaño y el límite. Al día y por remitente solo sale un cierto número de archivos (por
  defecto 20): «Hoy ya se te han enviado … archivos; no se envían más de … al día. No se adjunta nada.»
- El envío de originales también se puede desactivar por completo; entonces solo llega texto.

Los archivos se envían **solo a la dirección registrada** que ha preguntado.

## Archivar archivos

Solo si está activado el módulo adicional **«Envío desde el móvil»**. Si está desactivado, los adjuntos se
ignoran y el correo se trata como una pregunta.

**Cómo se hace:** envía el archivo como **adjunto** de un correo nuevo, con el código secreto en el texto, y
di dónde debe ir: «Archiva esto como contrato en el pedido P-2026-014.»

- El archivo va a una **carpeta existente** del servidor de datos. **Nunca** se crea una carpeta nueva. La
  IA elige la carpeta según tu texto; si el destino no es seguro, no se archiva nada.
- La respuesta tiene **una línea por archivo**: «Archivado: <ruta completa>» o «No archivado: <nombre> —
  <motivo>».
- **No se sobrescribe nada.** Si ya hay allí un archivo con ese nombre, no se archiva.

**Posibles motivos de «No archivado»** (las frases aparecen así en la respuesta):

- «documento de Office con macros, nunca se acepta» y «archivo ejecutable, nunca se acepta»: esto vale
  siempre, aunque el tipo de archivo estuviera permitido por lo demás.
- «el tipo de archivo "…" no está permitido»: este tipo de archivo no está admitido. Por defecto están
  permitidos, entre otros, PDF, Word, Excel, PowerPoint, imágenes, planos (dwg, dxf), ZIP y correos (eml,
  msg).
- «archivo sin extensión, tipo de archivo desconocido» y «no es un documento de Office legible»: el archivo
  no se puede clasificar o está dañado.
- «mayor de … MB»: el archivo es demasiado grande (por defecto 50 MB).
- «alcanzado el límite de … archivos al día»: por hoy se acabó (por defecto 50 archivados al día); inténtalo
  mañana.
- «la IA no ha indicado ningún destino», «la IA no ha encontrado ningún destino en … s», «el destino "…" no
  es válido: …», «la carpeta "…" no existe en ninguna unidad del servidor de datos …; nunca se crean
  carpetas»: el destino no estaba claro o no existe. Indica en el correo con más precisión el caso y el tipo
  de archivo.
- «en el destino ya hay un archivo con este nombre (…); nunca se sobrescribe»: cambia el nombre del archivo.
- «sin permiso de escritura en el servidor de datos (…)» y «destino no permitido (…)»: es un fallo de la
  configuración; revisa los permisos del ordenador de escaneo en el servidor de datos.
- «Este identificador está bloqueado para archivar; no se ha archivado nada.»: esta dirección está
  bloqueada para archivar (véase «Móvil perdido»).

**Nota:** los **archivos ZIP** se archivan, pero nunca se descomprimen. No hay comprobación de virus.

## Reenviar

Si reenvías un correo para que se archiven sus adjuntos o el propio correo, hay dos maneras. Se diferencian
en **qué** se archiva.

### Reenviar normalmente

El sistema reconoce un correo reenviado por el **asunto**: empieza por «WG:», «Fwd:», «FW:», «Wtr:» o «TR:»
(la lista se puede cambiar; las mayúsculas y minúsculas dan igual). Si no va adjunto ningún correo como
archivo, se aplica lo siguiente:

- Se archivan **solo los adjuntos** del correo reenviado (cada uno como un archivo propio, con las reglas de
  arriba).
- El **correo en sí no se archiva**. La respuesta te lo dice en una línea bajo el archivado: «El correo
  reenviado en sí no se archiva, solo sus adjuntos. Para incluirlo en el expediente, reenvíalo de nuevo con
  «Reenviar como datos adjuntos».»

### Reenviar como adjunto

Si el **correo en sí** debe ir a la carpeta, reenvíalo con **«Reenviar como datos adjuntos»**:

- El correo llega como **archivo con la extensión .eml**. Si el adjunto no tiene nombre, el archivo se llama
  como el **asunto** del correo. Si el adjunto tiene otro nombre sin «.eml», se le añade «.eml».
- Además, **sus propios adjuntos** se archivan al lado como archivos sueltos, **un nivel de profundidad**:
  los adjuntos de adjuntos de ese correo no se extraen por separado.
- «.eml» y «.msg» están entre los tipos de archivo por defecto; si se han quitado, el correo se rechaza
  («el tipo de archivo … no está permitido»).

### ¿Dónde van la instrucción y el código secreto?

Escribe la **instrucción y el código secreto en tu propio texto, arriba**, **encima** de la parte
reenviada. Lo que está debajo de una línea de cita («-----Mensaje original-----», «El … escribió:»,
líneas con «>») no se lee. Ejemplo del texto de arriba:

> TU-CÓDIGO-SECRETO
> Archiva esto como contrato en el pedido P-2026-014.

### ¿Cómo reenvío «como adjunto»?

La mayoría de los programas de correo lo ofrecen en el **menú «Reenviar»** (por ejemplo, como una opción
aparte junto al reenvío normal). En el **móvil** esta opción suele faltar. Si no la encuentras allí,
reenvía desde el ordenador, o archiva solo los adjuntos y deja el correo fuera.

### Correo reenviado sin adjunto

Si el correo reenviado **no tiene adjunto**, no hay nada que archivar. El sistema lo trata como una
**pregunta**: se lee tu texto de arriba y la respuesta es la de una pregunta normal.

## Móvil perdido, código conocido por otros

Actúa **de inmediato**. Cómo se hace está en [setup-mail.md](setup-mail.md); tu agente de IA te guía:

- **cambiar el código secreto**, de modo que el antiguo deje de valer,
- **bloquear la dirección para archivar** y retirar lo archivado desde un momento determinado: los archivos
  que siguen **sin modificar** pasan a una **cuarentena**; lo que entretanto se ha editado se queda donde
  está y solo se te notifica, para que lo revises a mano.
