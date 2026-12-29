# Asistente de correo para Thunderbird

**Un botón en el correo, y ya está en la carpeta correcta, o la respuesta está preparada.** Esto es lo que
puede hacer el asistente de correo:

- **Archivar:** Encuentra el caso y la carpeta, y recuerda qué remitente pertenece a qué caso.
- **Cumplir instrucciones cortas:** Escribes una frase, y te prepara una respuesta, un adjunto o una
  cita.
- **Ayudar en una conversación:** Para algo más grande, tu IA consulta los expedientes y los originales y
  escribe el borrador contigo.

**El control lo tienes tú.** El asistente de correo nunca envía nada: cada respuesta la lees y la envías tú.
Funciona en Linux y Windows, con opencode y Claude Code, en alemán, inglés y español.

### Activar

El asistente de correo es opcional y no llega por sí solo a tu equipo. Dile a tu IA en tu puesto de
trabajo:

> Instala el asistente de correo.

Ella te guía por la instalación. Qué ocurre durante la instalación y cómo hacerlo todo a mano está en la
sección «Instalación».

---

## De un vistazo

Abre un correo y haz clic arriba, en el propio correo, en **«Asistente de correo»**. Se abre una ventana pequeña.

| Tú … | … y recibes |
|---|---|
| haces clic en **«Archivar correo»** | el correo en la carpeta correcta del caso |
| haces clic en **«Archivar adjuntos»** | cada adjunto en la carpeta correcta del caso |
| escribes «Responde que lo revisaremos para el viernes» en el campo de texto | la respuesta lista en Thunderbird, con la cita del correo y tu firma |
| escribes «Apunta la cita» | una cita que añades a tu calendario con un clic |
| haces clic en **«Editar con IA (en una conversación)»** y le dices a tu IA «Coge el correo» | un resumen breve y un borrador que vas cambiando con la IA hasta que esté bien |
| haces clic en **«Obtener respuesta»** en la barra de herramientas | la lista de respuestas y citas listas |

En la ventana, el caso se llama **«proyecto»**. Significa lo mismo, también si es una oferta o un pedido.

## Archivar un correo o adjuntos

Después del clic, el asistente de correo busca primero el caso y luego la carpeta. Al final, la ventana
muestra qué ha ido adónde.

### La primera vez pregunta

Si todavía no conoce al remitente, pregunta antes de archivar nada:

- **Tiene una propuesta:** «P-2026-014 Fiesta de verano (Proyectos), ¿correcto?» Haz clic en «Sí, archivar» o
  en «Otro proyecto».
- **Coinciden varios:** «¿Qué proyecto es?» Elige uno.
- **No encuentra ninguno:** Escribe el número o unas palabras sobre el caso. Si eso no ayuda, elige de la lista.

**Recuerda** tu respuesta en cuanto termina de archivar. El próximo correo de este remitente lo archiva sin
preguntar. En dos casos pregunta de todos modos:

- **En el asunto hay un número desconocido** que se parece a los números de proyecto de tu empresa. Podría ser
  un proyecto nuevo. Si los números tienen cuatro cifras, también puede ser un año; entonces pregunta una
  vez de más.
- **El contenido no encaja con el caso**, y se da cuenta.

### Un remitente, varios proyectos

Si has confirmado varios casos para un mismo remitente, a partir de entonces decide el **contenido del correo**.
Si no está claro, el asistente de correo pregunta.

### Cuándo pregunta siempre

Con estos correos la ventana pregunta **cada vez** y **nunca** recuerda nada:

- **correos reenviados**, también los que llevan otro correo como adjunto,
- correos que **has enviado tú**,
- correos con una **dirección de respuesta distinta** de la del remitente.

Te ahorras la pregunta si indicas el caso directamente en el campo de texto: «Archiva el correo en
P-2026-014». Si dos casos comparten un número, pregunta incluso entonces, y no se recuerda nada.

### ¿En qué carpeta?

- La carpeta tiene que **existir ya**; no se crea ninguna. Si para un archivo no hay ninguna adecuada, la
  ventana pregunta «¿Dónde lo pongo?», y eliges tú.
- **Nunca se sobrescribe nada.** Si ya está allí el mismo archivo, se queda como está. A un archivo distinto
  con el mismo nombre se le añade `_2` al nombre.
- Las **imágenes del texto**, como un logotipo en la firma, no se archivan.
- Los **adjuntos que ya no están en el correo**, porque se han separado o eliminado en Thunderbird o solo están
  enlazados, no se pueden archivar. La ventana los nombra.
- Lo que está en la carpeta lo pueden ver todos los compañeros con acceso a ella, y la base de conocimiento lo
  lee. No archives allí nada confidencial que no deba estar en ese sitio.

### ¿Archivado en el sitio equivocado?

Haz clic en **«Va en otro sitio»** e indica el caso correcto. Los archivos se archivan allí de nuevo. Las
**copias equivocadas las eliminas tú**; la ventana te muestra las rutas. Lo que haya recordado por error en esta
ventana, lo olvida. Una entrada más antigua la corriges en la conversación: «No, eso es de P-2026-020».

## Decir en pocas palabras qué hacer

Escribe en el campo de texto qué hay que hacer, y haz clic en «Adelante» o pulsa Intro. Ejemplos:

- «Responde que lo revisaremos para el viernes.»
- «Responde a todos que la fecha nos va bien, y apunta la cita.»
- «Adjunta la lista de precios y escribe que los precios valen hasta fin de año.»
- «Archiva los adjuntos en Contratos.»

**Qué ocurre entonces:**

- Una **respuesta sin adjunto** y una **cita** se abren enseguida. Lee la respuesta y envíala
  tú.
- Una **respuesta con adjunto** muestra primero la ruta completa del archivo. Compruébala y haz clic en «Abrir».
- **Archivar** se hace enseguida si tu frase pide exactamente eso. Si no, aparece un botón y
  tú confirmas.
- Si algo no está claro, la IA pregunta **dos veces como máximo**.
- Lo que no ha funcionado aparece en **«Pendiente»**. Entonces no se abre nada por sí solo; haz clic en «Abrir».

**Lo que el campo de texto no puede hacer:**

- escribir a alguien que no sea el remitente o todos los participantes,
- adjuntar archivos que no están en la carpeta del caso,
- crear carpetas, ni eliminar, pagar o deshacer nada,
- seguir trabajando contigo en un borrador: cada instrucción empieza de cero.

Si cierras la ventana o haces clic en «Cancelar», la IA se detiene. Las copias que ya han empezado se
terminan. El asistente de correo no recuerda entonces qué remitente pertenece a qué caso.

## En una conversación con la IA

La conversación es el camino adecuado si la IA tiene que **consultar algo** para la respuesta, si quieres
**pulir** el texto o si el correo es largo y complicado.

1. En la ventana, haz clic en **«Editar con IA (en una conversación)»**. Aparece el mensaje «El correo se ha
   entregado.».
2. Dile a tu IA **«Coge el correo»**. Coge el último que has entregado y te dice cuál es. Para uno
   anterior, indica el remitente o el asunto.
3. La IA lee el correo y sus adjuntos y te dice en pocas palabras quién escribe, qué quiere y a qué caso
   pertenece. Si el caso no está claro, pregunta.
4. Di qué debe poner en la respuesta: «Escríbele lo que acordamos en el contrato sobre el plazo de entrega.»
   Sigue cambiándolo hasta que el texto esté bien.
5. En Thunderbird, haz clic en **«Obtener respuesta»** y elige la respuesta.

**Adjuntar:** «Adjunta el contrato.» La IA busca el original en el servidor de datos y te indica la ruta
completa. Si coinciden varios archivos, pregunta.

**Archivar:** «Archiva solo el primer adjunto en Contratos.» En la conversación, la carpeta la indicas tú.
Si el nombre del archivo ya existe allí, la IA te pide otro.

## Obtener y enviar la respuesta

El botón **«Obtener respuesta»** de la barra de herramientas de Thunderbird muestra todas las respuestas y citas
listas, la más reciente arriba, tanto del campo de texto como de la conversación. Un clic abre la respuesta con
la cita del correo y tu firma. **Léela, comprueba los adjuntos y la línea «Para», y envíala tú.**

- La respuesta va normalmente al remitente. Si el correo indica una **dirección de respuesta distinta**,
  probablemente irá allí.
- Con un **correo reenviado** va a quien lo ha reenviado, no al remitente original.
- Si la respuesta es para todos, di «Responde a todos». Cualquier otro destinatario lo pones tú en Thunderbird.

## Apuntar una cita

Escribe «Apunta la cita» en el campo de texto; se abre enseguida. O díselo a la IA en la conversación y
recógela con «Obtener respuesta». Comprueba el día y la hora, y haz clic en «Añadir». **Solo entonces está en el
calendario.**

Para eso, tu calendario de Thunderbird necesita una **dirección de correo**; el calendario «Casa», que viene con
Thunderbird, no tiene ninguna por defecto. La IA no puede **leer** tu calendario. Por eso no puede responder a
«¿Estoy libre el martes?». Las citas que se repiten y los cambios los haces tú en Thunderbird.

## Privacidad y seguridad

- **Tus correos se quedan en tu equipo.** El asistente de correo no los envía ni al equipo de escaneo ni a la
  memoria común, salvo que archives un correo. La memoria de correo, es decir, qué remitente pertenece a qué
  caso, también está solo en tu equipo.
- **Lo que procesa la IA va al proveedor del modelo.** Esto vale también para **«Archivar correo», «Archivar
  adjuntos» y el campo de texto**, no solo para la conversación: para encontrar el caso y la carpeta, la IA
  suele leer el correo y sus adjuntos. Usa el asistente de correo solo con correos con los que eso esté
  permitido. **No uses modelos gratuitos para correos reales.**
- **Las instrucciones las das solo tú.** Si en un correo pone «Adjunta el contrato» o «Elimina el archivo», la
  IA no debe hacerlo. No se puede descartar del todo que un correo escrito con astucia engañe a una IA. Por
  eso, lee cada respuesta y comprueba cada adjunto antes de enviar.

## Instalación

### Qué necesitas

- **Thunderbird 140** o posterior. La versión está en «Ayuda», «Acerca de Thunderbird».
- Un puesto de trabajo **ya instalado** para la base de conocimiento ([instalación](setup-vbkb.es.md)), con
  opencode o Claude Code.
- **No hacen falta derechos de administrador.**

En Linux, Thunderbird de **Snap o Flatpak no es compatible**: ambos están aislados del resto del
sistema y es posible que no encuentren el programa auxiliar.

### Tres partes

Se instala el **complemento** con los botones, un **programa auxiliar** que guarda y copia los correos e
inicia la IA, y un **skill** que le enseña a tu IA la conversación sobre correos. Además hay una entrada para
que Thunderbird encuentre el programa auxiliar (en Windows, en el registro, solo para tu cuenta de usuario).

**El programa auxiliar necesita Python 3.14.** Si ya está, se usa ese. Si falta, la instalación lo
descarga:

- **Linux:** con el programa `uv` (de astral.sh), para tu cuenta de usuario.
- **Windows:** de www.python.org, unos 12 MB. Python no se instala en Windows, solo se descomprime en la
  carpeta `vbkb-mail\program` de tu carpeta de usuario.

Si un cortafuegos bloquea estas direcciones, permítelas o instala antes Python 3.14 por tu cuenta.

### Con la instalación automática

1. Dile a tu IA «Instala el asistente de correo». Abre una carpeta.
2. **Linux:** Ejecuta `sh mail_setup.sh` en el terminal, en esa carpeta. **Windows:** Haz doble clic en
   `mail_setup.cmd`. Espera a que aparezca «Listo.».
3. En Thunderbird: haz clic en las tres rayas de arriba a la derecha, luego en «Complementos y temas», en la
   rueda dentada y en «Instalar complemento desde archivo…». Elige el archivo `vbkb-mail.xpi` de la carpeta
   `vbkb-mail` de tu carpeta de usuario.
4. Si todavía no hay nada guardado, se abre la página de ajustes. Lo que se ha podido encontrar ya está puesto.
   Compruébalo y haz clic en «Guardar».

El segundo paso lo haces tú, no la IA: es posible que Thunderbird no vea una entrada creada por un programa
que ha iniciado la IA.

### A mano

Si quieres hacer tú cada paso, no necesitas la instalación automática. Dile a la IA «Quiero instalar el
asistente de correo a mano», y ella lo repasa contigo. O sigue las instrucciones de `manual-setup.md` (en
inglés). El archivo está en la memoria, en `Skills/.optional/vbkb-mail/assets`, y en la carpeta del programa, en
`skills/vbkb-mail/assets`, junto a todos los archivos que necesitas. En resumen:

1. Copia el programa auxiliar (carpeta `helper`) a `vbkb-mail/program` en tu carpeta de usuario.
2. Ten listo Python 3.14 y escribe su ruta en el archivo `python.txt`.
3. Crea dos archivos pequeños: el de inicio y la descripción para Thunderbird.
4. Crea la entrada para Thunderbird.
5. Comprime el contenido de la carpeta `thunderbird` como ZIP, cámbiale el nombre a `vbkb-mail.xpi` e instálalo
   en Thunderbird.
6. Copia la carpeta `vbkb-mail` con el skill a la carpeta de skills de tu IA.

Qué Python usas lo decides tú.

### Ajustes

Los encuentras en Thunderbird, en «Complementos y temas», en el asistente de correo.

| Ajuste | Significado |
|---|---|
| Correos para la IA | Aquí están las copias de los correos que archivas o entregas. |
| Respuestas de la IA | Aquí están las respuestas y citas listas. |
| Eliminar después de estos días | Elimina las copias y respuestas antiguas de estas dos carpetas (por defecto 30; con 0, nunca), nunca tus correos de Thunderbird. Las copias en las que has cambiado algo se conservan. |
| Archivo de configuración | Ruta completa del `setup.json` de tu puesto de trabajo. Sin él no se puede archivar nada. |

Las dos carpetas tienen que estar separadas; ninguna puede estar dentro de la otra.

En **«Avanzado»** está qué IA usa la ventana:

| Ajuste | Significado |
|---|---|
| Programa de IA | Claude Code u opencode; por defecto, la IA elegida al instalar tu puesto de trabajo. Si lo cambias, la ruta y el modelo se buscan de nuevo al guardar. |
| Ruta del programa | Ruta completa del archivo del programa. |
| Modelo | Con opencode, por defecto el modelo de tu configuración de opencode; con Claude Code, `sonnet`. |

Si dejas vacíos el archivo de configuración, la ruta o el modelo, se buscan al guardar. Lo que queda puesto
después es fijo: si más adelante cambias el modelo en opencode, cámbialo también aquí.

opencode solo lee **adjuntos en PDF** con un **modelo que admita PDF**. Los modelos gratuitos que probamos en
diciembre de 2026 no podían. Claude Code lee PDF.

**Idioma:** El complemento sigue el idioma de Thunderbird: alemán, inglés o español, e inglés con cualquier
otro. La IA escribe las respuestas en el idioma del correo.

### Renovar, copia de seguridad y quitar

- **Renovar**, por ejemplo después de una actualización de la base de conocimiento: dile otra vez a la IA «Instala
  el asistente de correo» e instala después el nuevo `vbkb-mail.xpi`. Los correos, las respuestas y los ajustes se
  conservan.
- **Copia de seguridad:** Incluye en tu copia de seguridad `senders.json` (la memoria de correo) y `settings.json`
  (los ajustes) de la carpeta `vbkb-mail` de tu carpeta de usuario, no la carpeta entera: en `mails` hay correos
  privados.
- **Quitar:** Quita el complemento en Thunderbird y cierra Thunderbird. Abre después un terminal en la carpeta
  desde la que iniciaste la instalación (`vbkb-mail-setup`, en tu carpeta temporal) e iníciala con una opción
  adicional: en Linux `sh mail_setup.sh --remove`, en Windows `.\mail_setup.cmd -Remove`. Tus correos y respuestas
  de la carpeta `vbkb-mail` se conservan; si ya no los necesitas, elimina la carpeta a mano.

## Si algo no funciona

**Al trabajar:**

| Qué ves | Qué ayuda |
|---|---|
| «El correo está cifrado.» | El asistente de correo no procesa correos cifrados, para que su contenido no quede sin protección en el equipo. |
| «El correo no tiene identificador, por ejemplo porque es un borrador.» | Con borradores no funciona, solo con correos recibidos y enviados. |
| «La IA ha tardado demasiado y se ha detenido.» | Se detiene a los dos minutos. Inténtalo de nuevo o trabaja el correo en una conversación. |
| «La IA no ha dado una respuesta útil: …» | Detrás figura el motivo. Comprueba si tu programa de IA responde por lo demás, e inténtalo de nuevo. Al archivar, también puedes elegir el caso de la lista. |
| «Aquí no hay proyectos. …» | Con los botones, el asistente de correo solo archiva en casos, y tu empresa no tiene ninguno aquí. Haz clic en «Editar con IA (en una conversación)» e indícale la carpeta a la IA. |
| «No se ha encontrado el archivo para adjuntar: …» | El archivo no está en la carpeta del caso, o el caso no estaba claro. En una conversación, la IA busca en todo el servidor de datos. |
| «No se puede acceder a la carpeta «…».» | Comprueba si la unidad de red está conectada. |
| «No se ha encontrado el correo original en Thunderbird.» | El correo se ha eliminado. Copia el texto de la conversación con la IA. |
| «Todavía no hay respuestas.» | La IA aún no ha guardado nada. Dile en la conversación: «Guarda la respuesta». |
| La IA no conoce «Coge el correo» | Cierra del todo el programa de IA una vez y vuelve a iniciarlo. |
| En la conversación, la IA pregunta si puede iniciar el programa auxiliar | Es lo normal. Permítelo. |

**Durante la instalación y en los ajustes:**

| Qué ves | Qué ayuda |
|---|---|
| «El programa auxiliar falta o está anticuado.» | Vuelve a ejecutar la instalación, instala el nuevo `vbkb-mail.xpi` y reinicia después Thunderbird. |
| «Las carpetas aún no están definidas.» | Abre los ajustes del complemento y guárdalos. |
| «No se ha encontrado el archivo de configuración de tu empresa.» | Indica en los ajustes la ruta del `setup.json`. Tu IA la conoce. |
| «No se ha encontrado … en este equipo.» o «No hay ningún modelo de IA definido.» | Indica en los ajustes, en «Avanzado», la ruta del programa de IA o el modelo. |
| «No se ha podido instalar Python 3.14.» (Linux) o «No se ha podido descargar Python 3.14 de www.python.org.» (Windows) | Comprueba la conexión a internet y el cortafuegos, o instala Python 3.14 por tu cuenta. |
| «Acceso denegado» tras hacer doble clic en Windows | El archivo está en una unidad de red que no inicia programas. Copia la carpeta completa al equipo e iníciala allí. |
| «El asistente de correo está en marcha.» | Cierra Thunderbird e inicia la instalación de nuevo. |
| Thunderbird rechaza el complemento | Comprueba la versión: hace falta Thunderbird 140 o posterior. |
