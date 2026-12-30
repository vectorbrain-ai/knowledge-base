# Preguntas desde fuera por Telegram

Lo que vale para todas las vías de preguntar desde fuera — mensajes sueltos, nombrar siempre el caso, qué funciona fuera y qué no — está en la sección «Preguntas desde fuera» de la [guía general](user-guide.es.md). Aquí está lo que añade Telegram — sobre todo: puedes **decir** tu pregunta en voz alta. Basta con un mensaje de voz; el equipo de escaneo lo convierte en texto por sí mismo.

### Activar

El complemento **«Telegram»** ya viene instalado con vbkb; solo tienes que activarlo. **Pídeselo a tu IA**, por ejemplo «activa las preguntas por Telegram»: te guía paso a paso, desde crear el bot hasta autorizar las cuentas, y de paso configura el **reconocimiento de voz** para los mensajes de voz. Lo mismo para el **envío desde el móvil**: «activa el envío desde el móvil». Todos los detalles están en la guía [setup-telegram.md](setup-telegram.md) de la carpeta `docs`.

### Página de administración

Gestionas las cuentas autorizadas, las nuevas autorizaciones y la clave del bot en la **página de administración** del navegador: se inicia con `vbkb_admin.sh` (Linux) o con doble clic en `vbkb_admin.cmd` (Windows). Solo es accesible en el equipo de escaneo y se cierra tras 30 minutos sin uso (por defecto). Todo lo de Telegram está allí en «Desde fuera», en la página **«Telegram»**; ahí también activas y desactivas el complemento. Los cambios los guardas con «Revisar y guardar»; la clave del bot, aparte, con «Establecer». «Comprobar conexión» muestra si el bot responde.

---

## De un vistazo

Por Telegram llegas a la memoria desde cualquier sitio, desde el móvil, a través de tu bot — también **con la voz**, sin teclear. Puedes:

| Envías … | … y recibes |
|---|---|
| un **mensaje de voz** con tu pregunta | «Entendido: …» con el texto reconocido, y después la respuesta |
| una **pregunta** por texto: «¿Quién es la persona de contacto del pedido P-2026-014?» | la respuesta en el mismo chat, a partir de expedientes, páginas de los casos y notas |
| la petición de un **archivo**: «Envíame el albarán del pedido P-2026-014.» | el archivo en el chat; si coinciden varios, una lista para elegir |
| un **documento o una foto** con el pie de foto «Guarda esto como contrato en el pedido P-2026-014.» | el archivo en la carpeta adecuada del servidor de datos; después el equipo de escaneo lo lee como cualquier otro |

Guardar archivos solo funciona si además está activado el complemento **«Envío desde el móvil»**; también eso se lo pides a tu IA.
Nunca se crea una carpeta y nunca se sobrescribe nada.

Solo reciben respuesta las cuentas que has **autorizado**, una vez y en el chat individual con el bot. Todos
los demás no reciben nada, ni siquiera un mensaje de error. Si se pierde un móvil, bloqueas el acceso y
retiras lo guardado (última sección).

## Que te autoricen una vez

El bot solo responde a las cuentas de Telegram que has **autorizado**, también a la tuya. Así se hace:

1. Desde el móvil, abre el **bot de Telegram** y envíale un **mensaje de texto**, por ejemplo el «Iniciar» que Telegram ofrece al abrirlo por primera vez. Una imagen o un mensaje de voz no bastan para esto: solo se detectan los mensajes de texto de remitentes desconocidos.
2. Abre la **página de administración**, página «Telegram», y pulsa «Consultar en Telegram». La cuenta aparece en «Remitentes desconocidos», con el **nombre en Telegram** (el @nombre de usuario si lo hay; si no, nombre y apellido) y el **identificador de Telegram** (un número).
3. Pulsa «Autorizar» en esa fila. Antes puedes cambiar el nombre. Que falte el @nombre de usuario no es ningún obstáculo; entonces reconoces la entrada por el nombre tal como aparece en Telegram.
4. Hasta entonces, el **bot no responde**, ni siquiera con un mensaje de error. Es a propósito.

Haz lo mismo con cada persona más que vaya a usar el bot. La autorización vale para el **chat individual** con el bot. Si cambia un acceso a Telegram (cuenta nueva), hay que autorizarlo de nuevo.

---

## Preguntar por texto

Escribe al bot como en cualquier chat, con una **pregunta completa que incluya el caso**:

- «¿Cuál es el teléfono de la persona de contacto del cliente del pedido P-2026-014?»
- «Ponme al día sobre el pedido P-2026-014.»

Cada mensaje vale por sí solo; el bot no recuerda el anterior.

### ¿Cuándo llega la respuesta?

**No de inmediato.** El sistema solo busca mensajes nuevos a ciertos intervalos (por defecto, más o menos cada minuto), y después la IA aún necesita tiempo. Cuenta con unos minutos. No vuelvas a enviar la pregunta: se responderá en cuanto le toque.

**Si el equipo de escaneo está dormido** (modo de ahorro de energía), no recoge tu mensaje hasta la próxima vez que se despierte; ese tiempo tarda también la respuesta. Telegram guarda los mensajes para un bot 24 horas como máximo; si el equipo duerme más tiempo, o está apagado todo ese tiempo, los más antiguos se pierden. Después de recogerlos sigue despierto un rato (por defecto, 15 minutos) para que puedas volver a preguntar enseguida. Cuándo se despierta lo fijas en la [instalación](setup-vbkb.es.md#horas-de-despertar).

- Las **respuestas largas** llegan en **varios mensajes**, uno detrás de otro (Telegram permite como máximo 4096 caracteres por mensaje).
- **Editar no cuenta.** Si te has equivocado al escribir y has cambiado el mensaje enviado después, el bot no se entera. Envía la pregunta de nuevo.
- **Solo en el chat individual**, no en un grupo. Los mensajes en grupos se ignoran. Tampoco son preguntas los stickers ni una ubicación enviada.
- **Mensaje de Telegram reenviado:** el bot lo trata como cualquier otro mensaje, sin regla especial. Un archivo reenviado cuenta como un archivo enviado (consulta «Guardar archivos»).

---

## Mensajes de voz

También puedes enviar al bot **un mensaje de voz**. El equipo de escaneo lo convierte en texto por sí mismo.

- La respuesta empieza con **«Entendido: …»** y el texto reconocido. Así ves qué ha llegado.
- **¿Mal entendido?** Entonces la respuesta tampoco encajará. Sobre todo con los **números** (pedido, caso), ante la duda **escríbelos** en vez de decirlos.
- **Demasiado largo:** hay una duración máxima ajustable (por defecto, 40 segundos). Si tu mensaje de voz es más largo, no se procesa y el bot te pide que seas más breve — una pregunta por mensaje.
- **No se ha entendido nada:** si en la grabación no se ha reconocido nada, el bot te pide que la grabes de nuevo, a ser posible sin ruido de fondo.
- **No recuperable:** si el mensaje no se puede obtener de Telegram, el bot te pide que lo envíes de nuevo.
- La voz se reconoce en **un idioma fijo**, que fijas tú; no hay reconocimiento automático del idioma.

---

## Qué puedes recibir como respuesta

Además de la respuesta propiamente dicha, hay avisos fijos:

| Aviso | Cuándo |
|---|---|
| Tu mensaje de voz era **demasiado largo** y no se ha procesado | Más largo que la duración máxima fijada |
| **No se ha entendido nada** en tu mensaje de voz | Silencio, ruido, nada reconocido |
| Tu mensaje **no se ha podido recuperar** | Telegram no entrega el archivo; envíalo de nuevo |
| Tu pregunta **ha tardado demasiado**; por favor, concrétala, por ejemplo a un solo caso | La IA ha superado el tiempo de cálculo permitido (por defecto, tres minutos). No hay un segundo intento automático: concreta la pregunta y envíala de nuevo |
| Tu pregunta **no se ha podido responder**, al cabo de unos minutos | La IA no ha estado disponible durante ese tiempo (por defecto, cinco minutos), o su presupuesto o su cuota se han agotado. La pregunta no se retoma después: vuelve a preguntar más tarde. Si lo que no se ha podido recoger o reconocer es el propio mensaje, el aviso no llega hasta pasada una hora |
| Tu pregunta **no se ha podido responder**, enseguida | La IA ha fallado con esta misma pregunta. No hay un segundo intento: haz una pregunta más corta o plantéala de otra forma |
| La **unidad no está disponible** en este momento, por favor vuelve a preguntar más tarde | No se pudo acceder al servidor de datos para el archivo |
| «**No se ha guardado nada:** una unidad del servidor de datos no está disponible en este momento. Por favor, vuelve a enviar tu mensaje con los archivos más tarde.» | Al guardar: la unidad ha faltado durante unos minutos (por defecto, cinco) |
| «**No se ha guardado nada:** la IA no ha podido procesar tu mensaje. Por favor, vuelve a enviarlo con los archivos más tarde.» | Al guardar: no se ha podido acceder a la IA durante unos minutos, o ha fallado con tu propio mensaje |

Las frases exactas se pueden cambiar.

---

## Que te envíen originales

Pide el archivo en sí: «Envíame el albarán del pedido P-2026-014.» Llega como adjunto en el mismo chat, después del texto de la respuesta.

- **Una coincidencia segura:** el archivo se adjunta, junto con el aviso «Adjunto: (nombre) del (fecha)» con la carpeta.
- **Varias coincidencias:** recibes una **lista numerada** y no se adjunta nada. Responde solo con el **número**, por ejemplo «2», y se te envía ese archivo. La lista vale durante un tiempo limitado (por defecto, **30 minutos**, ajustable). Pasado ese tiempo, vuelve a preguntar.
- **Ninguna coincidencia:** la respuesta dice dónde se ha buscado. También pone «no existe» con los archivos de carpetas que has excluido de la importación: no se envían.
- **Solo una parte:** si no llegan todos los archivos pedidos, debajo del adjunto o de la lista aparece «No se puede enviar:», con la ruta y el motivo de cada archivo.
- **Envío desactivado:** entonces solo llega texto. Si pides un archivo, debajo de la respuesta aparece: «Por esta vía no se envían archivos.»
- **Límites:** los archivos que superan el tamaño permitido no se envían (por defecto, 50 MB; Telegram no acepta más de los bots de todos modos), y cada día solo salen hacia un identificador tantos archivos como estén fijados (por defecto, 20). Cuando se alcanza el límite, la respuesta lo dice y no adjunta nada.

Solo se envía a **tu chat autorizado**, nunca a otros.

---

## Guardar archivos

Solo si está activado el complemento **«Envío desde el móvil»**. Si está desactivado, un adjunto se ignora y el mensaje cuenta como una pregunta normal.

Envía el archivo **como documento o como foto** y escribe **en el pie de foto** dónde va: «Guarda esto como contrato en el pedido P-2026-014.» El pie de foto es el texto; sin él, la IA no sabe dónde ponerlo.

- Las **fotos** llegan en la versión más grande y se llaman `photo_…jpg`. Enviados como **documento**, los archivos conservan su nombre.
- El archivo va a una **carpeta existente** del servidor de datos; nunca se crea una carpeta nueva. Si el destino no está claro, no se guarda nada.
- **Si la carpeta existe varias veces**, por ejemplo en dos unidades, añade el lugar en el pie de foto: el nombre de la unidad, una carpeta superior que solo tenga uno de los lugares o la ruta completa. Si falta el lugar o no está claro, **no se guarda nada**, tampoco por suposición. La respuesta indica los lugares; vuelve a enviar entonces el archivo, con el lugar en el pie de foto.
- La respuesta indica para cada archivo la **ruta completa**: **«Guardado: …»** — o **«No guardado: nombre — motivo»**.
- **No se sobrescribe nada.** Si ya hay un archivo con ese nombre, no se guarda.

**Motivos de «No guardado»**, en palabras sencillas:

| Motivo en la respuesta | Significa |
|---|---|
| documento de Office con macros | Nunca se acepta |
| archivo ejecutable | Los programas nunca se aceptan |
| el tipo de archivo no está permitido / archivo sin extensión | Este tipo de archivo no está admitido |
| no es un documento de Office legible | El archivo solo lo parece, pero está dañado o es otra cosa |
| mayor de … MB | Demasiado grande; el límite es ajustable (por defecto, 50 MB) |
| alcanzado el límite de … archivos al día | Hoy ya no pasa nada más (por defecto, 50 al día); mañana, otra vez |
| la IA no ha indicado ningún destino / no ha encontrado ningún destino | El destino no estaba claro o la pregunta era demasiado amplia; escribe el pie de foto con más precisión |
| el destino no es válido / la carpeta no existe | La carpeta indicada no existe; no se crea ninguna |
| la carpeta existe varias veces | En la respuesta están los lugares; vuelve a enviar el archivo y escribe uno de ellos en el pie de foto |
| en el destino ya hay un archivo con este nombre | Nunca se sobrescribe; cambia el nombre del archivo y envíalo de nuevo |
| sin permiso de escritura en el servidor de datos | Error de la instalación; revisa los permisos del equipo de escaneo en el servidor de datos |

Los **archivos ZIP** se guardan, pero **nunca se descomprimen**.

Si tu identificador está bloqueado para guardar, la respuesta lo dice y no se guarda nada.

---

## ¿Has perdido el móvil?

Actúa **de inmediato**. Cómo se hace está en [setup-telegram.md](setup-telegram.md); tu agente de IA te guía. Bloquea el identificador para el envío desde el móvil y retira lo guardado desde un momento determinado: los archivos sin cambios van a una carpeta de cuarentena; los archivos que se han editado desde entonces se quedan donde están y solo se te comunican, para que los revises a mano. Si el identificador ya no debe usar el bot en absoluto, bórralo de la lista de autorizados.
