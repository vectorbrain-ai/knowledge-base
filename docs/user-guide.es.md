# Cómo trabajar con vbkb

Para todos los que trabajan con la base de conocimiento en su puesto de trabajo. Cómo se instala
está en la guía de instalación (`setup-vbkb.es.md`).

Esta guía habla de tu **empresa**, tus **compañeros** y tu **administrador**. Si usas vbkb por tu
cuenta, por ejemplo en casa, todo vale igual: el almacén de archivos es entonces tu propia carpeta,
y el administrador eres tú mismo.

**El consejo más importante, por delante: pregunta a tu IA.** Echa un vistazo a esta guía y deja
que tu IA te explique el resto, por ejemplo con «¿Cómo era eso?» o «¿Por qué falta el caso 1234?».
La descripción de todo el sistema está en la memoria (carpeta `Knowledge-Base-Docs`). Tu IA puede
consultarla.

---

<!-- ZEICHNUNG gedaechtnisse.es -->

## De un vistazo

Tu almacén de archivos en el servidor se queda como está. El **equipo de escaneo** lo va leyendo
continuamente y escribe lo que ha leído en la **memoria**: una carpeta compartida que todos pueden
leer. El equipo de escaneo puede ser un ordenador propio o tu propio servidor. También puede
funcionar todo en un solo ordenador, por ejemplo el tuyo: almacén de archivos, equipo de escaneo y
memoria. Eso lo decide tu administrador al instalar. Para tu trabajo no hace ninguna diferencia.

Trabajas con la IA en tu puesto de trabajo: tú preguntas, la IA busca en la memoria y encuentra lo
que buscas. No tienes que importar ni mantener nada.

Además, en tu puesto de trabajo hay dos memorias que no forman parte de vbkb: la **memoria interna
de la IA**, en la que tu IA guarda sus instrucciones, sus recuerdos y los skills instalados, y tu
**memoria personal**, por ejemplo una carpeta de notas propia. Ambas están solo en tu ordenador; el
equipo de escaneo no las ve.

---

## Tus carpetas

El equipo de escaneo conoce dos tipos de carpetas. Qué carpetas son de qué tipo se decide al
instalar.

### Carpetas libres

Así están hechos la mayoría de los almacenes de archivos: una carpeta **Facturas**, otra
**Contratos**, otra **Seguros**, otra **Impuestos** — ordenadas por tema, sin número. Para cada
carpeta libre el equipo de escaneo crea en la memoria:

- una **lista de todos los documentos**, por subcarpetas,
- una **página para el navegador** con todos los archivos para hacer clic,
- el **texto completo** de cada documento; se va importando poco a poco por la noche.

Así tu IA encuentra un documento también por una palabra que solo aparece en el texto: «¿Cuál fue
la factura más alta de la compañía de suministros municipales?» o «¿Dónde pone el plazo de
preaviso de mi contrato de alquiler?»

Al instalar, cada fuente de datos recibe una frase que dice para qué sirve, y tu IA sabe dónde
está cada una en tu ordenador. **Qué hay en cada subcarpeta se lo dices tú una vez a tu IA**, por
ejemplo: «En la carpeta Facturas están todas las facturas recibidas, una subcarpeta por año.» Haz
que lo recuerde. El programa no lo sabe; tu IA buscará entonces de forma dirigida en la carpeta
correcta.

Para las carpetas libres no hay expediente, resumen, notas ni palabras clave.

### Casos

Un **caso** es todo lo que llevas con un **número**: un pedido, un presupuesto, un proyecto, un
cliente. Hay una carpeta por caso en el almacén de archivos. Aquí el equipo de escaneo hace más:
crea un **expediente**. Dice de qué trata el caso, quién participa, qué fechas e importes hay, y se
mantiene actualizado por sí solo. Además hay notas para todos y la posibilidad de corregir datos.
Las secciones siguientes lo describen.

Muchos tienen ambas cosas: carpetas libres para lo general y unos cuantos casos para clientes o
proyectos.

## Qué le dices a tu IA

| Quiero … | Digo, por ejemplo … | Qué ocurre |
|---|---|---|
| buscar en una carpeta libre | «¿Qué facturas de la compañía de suministros municipales recibí en 2026?» | La IA busca en la carpeta Facturas, también en el texto completo |
| encontrar algo en cualquier documento | «¿Dónde pone el plazo de preaviso de mi contrato de alquiler?» | La IA busca en todas las carpetas |
| trabajar en un caso | «Abre el caso 1234» · «El caso de la calle del Jardín» | La IA lee el expediente y te dice cómo está |
| encontrar un documento | «¿Dónde está el informe pericial del 1234?» | La IA indica la carpeta y el nombre del archivo |
| preguntar sobre todos los casos | «¿Qué casos tuvimos con la empresa X?» | La IA busca en todos los expedientes |
| el texto completo de un caso | «Solicita un escaneo profundo para el 1234» · más tarde «¿Ya está?» | El equipo de escaneo lee el caso por completo; la IA lo comprueba cuando se lo preguntas |
| dejar algo anotado para el equipo | «Anota en el 1234: …» | Una entrada con la fecha y tu nombre, todos los compañeros la ven |
| corregir un dato del expediente | «En el 1234 pone cliente X, lo correcto es Y» | El resumen lo recoge en la próxima pasada |
| saber cómo funciona algo | «¿Cómo era eso?» · «¿Por qué falta el caso 1234?» | La IA lo consulta en la descripción del sistema |

En lugar de «caso» puedes usar la palabra que use tu empresa, por ejemplo «presupuesto 1234» o
«pedido 1234». Las frases completas funcionan igual.

---

## Skills

¿Cómo sabe tu IA cómo está montada la base de conocimiento? Por los **skills**: instrucciones
breves que le dicen dónde está cada cosa en la memoria y qué puede leer o escribir allí. No tienes
que invocarlos. Tú dices lo que quieres, como en la tabla de arriba, y la IA elige por sí sola el
skill adecuado. Los skills se suministran para opencode y Claude Code.

| Skill | Para qué | ¿Cambia algo? |
|---|---|---|
| `vbkb-navigation` | encontrar casos, documentos y carpetas, leer el expediente | No, solo lee. |
| `vbkb-case-notes` | notas para el equipo, correcciones del expediente | Solo escribe en el `_Notes.md` del caso. |
| `vbkb-deep-scan` | solicitar un escaneo profundo; mirar, cuando se lo preguntas, si ya está | Solo tras tu sí deja una solicitud en el buzón. Si ya hay una, te dice que sigue esperando. |
| `vbkb-docs` | responder preguntas sobre la base de conocimiento; decir si el equipo de escaneo está funcionando o tiene una avería | No, solo lee. |

### De dónde vienen los skills

Los skills están en la memoria, en la carpeta `Skills`. Cada vez que empiezas una sesión nueva con
tu IA, tu ordenador los compara y deja las versiones nuevas en tu memoria interna de la IA. No
tienes que instalar ni actualizar nada: tras una actualización de la base de conocimiento las
versiones nuevas llegan solas.

- **Versión propia:** Si cambias un skill en tu ordenador, o haces que tu IA lo cambie, tu versión
  se queda como está. La comparación no la sobrescribe. Si hay una versión suministrada más
  reciente, tu IA te lo dice una vez.
- **Volver al estándar:** Borra la carpeta del skill (a la papelera). En la próxima sesión vuelve
  la versión suministrada. Tu IA te dice dónde está la carpeta.
- **Mismo nombre:** Si tienes un skill propio con el nombre de uno suministrado, el tuyo se queda
  y el suministrado no se instala.
- **Skills de tu empresa:** Si tu empresa deja skills propios en la carpeta `Skills` de la
  memoria, todos los puestos de trabajo los reciben igual.
- **No se pierde nada:** Los skills sustituidos y los que ya no se suministran van a una copia de
  seguridad; no se borra nada.

---

## Qué hay en el expediente

Arriba del todo están los **datos clave** del caso de un vistazo: de qué trata, quién participa,
fechas, importes. La IA lee cada documento para ello. Después un programa comprueba si cada
empresa, cada fecha y cada importe figura realmente en un documento. La IA no puede inventarse una
fecha.

Lo que no es seguro aparece de forma visible en recuadros propios:

| Recuadro | Significa |
|---|---|
| **Falta** | Este dato no figura en ningún documento. |
| **Incierto** | Los documentos dicen cosas distintas, o el dato no es concluyente. |
| **Tomado de las notas** | Un compañero ha corregido o añadido el dato. |
| **No incorporado** | Leído, pero no confirmado en la comprobación. |

Debajo van la lista de todos los documentos, los participantes y las notas del equipo. Si un
documento se ha leído en texto completo, en su fila de la lista aparecen **palabras clave**. Así
tu IA encuentra también un documento cuyo nombre no dice nada de su contenido.

- **Varias coincidencias:** Si un número o un nombre encaja con varios casos, la IA debe mostrar
  la lista y preguntar en vez de elegir por sí sola.
- **Lo que vale es el original.** El expediente sirve para encontrar y clasificar. Los importes
  figuran ahí como orientación, con una referencia al documento.

---

## Qué tan actualizado está el expediente

Lo que lleva ya un tiempo en el almacén de archivos está registrado. Cuando llega algo nuevo, la
base de conocimiento se pone al día en tres etapas:

| Etapa | Qué se sabe | Cuándo está |
|---|---|---|
| **Directorio** | cada documento con nombre, carpeta y fecha | unos minutos después de archivarlo |
| **Resumen** | los datos clave, véase arriba | en un caso nuevo, tras unos minutos; si llega un documento importante, como un contrato o un pedido, se completa más tarde |
| **Texto completo** | cada documento palabra por palabra, más palabras clave | en los casos en los que se está trabajando ahora, a la mañana siguiente; en los más antiguos, bajo solicitud |

### Solicitar un escaneo profundo

Para una visión rápida bastan el directorio y el resumen. Si quieres consultar contenidos o crear
documentos a partir del caso, la IA debería conocer **cada documento en texto completo**. Entonces
solicitas un escaneo profundo. La solicitud tiene prioridad sobre todo lo demás que hace el equipo
de escaneo. También los casos antiguos, que nunca se importan por sí solos, se pueden solicitar
así.

La IA hace la solicitud dejando un archivo pequeño en el buzón de la memoria. Cómo se hace está en
la descripción del sistema.

**Si ya está, se lo preguntas a tu IA**, por ejemplo «¿Ya está el escaneo profundo del 1234?». Nadie
avisa por sí mismo; la IA lo mira en cuanto se lo preguntas. Responde, por ejemplo:

- **Sigue esperando:** El equipo de escaneo aún no ha llegado a él o está leyendo ahora mismo. Lo
  normal es que empiece en pocos minutos.
- **Listo:** Todos los documentos del caso están leídos en texto completo.
- **No ha funcionado:** La IA te dice por qué, en la medida en que el equipo de escaneo lo
  comunique, por ejemplo porque el número no existe. Comprueba el número y solicítalo de nuevo. Si
  eso no ayuda, díselo a quien se ocupa de la base de conocimiento en tu empresa.

---

## Notas para todos — y correcciones

Para cada caso hay en el expediente un archivo `_Notes.md` para el equipo. Lo que hay en él lo ven
todos los compañeros. El equipo de escaneo solo lo lee y nunca escribe en él.

### Notas

Llamadas, acuerdos, citas sueltas: todo lo que no quieres olvidar y que los compañeros deberían
saber. Por ejemplo: «Anota en el 1234: La persona de contacto del cliente es desde ahora la señora
Y.» La IA lo escribe en las notas bajo la fecha del día.

**La pregunta que hay detrás: ¿Necesitan los compañeros esto para este caso?** Si no, no va en las
notas.

### Corregir un dato

Si en el resumen hay algo falso o falta algo, dilo sin más: «En el 1234 pone cliente X, lo
correcto es Y.» La corrección va a las notas, en una sección propia con fecha, hora y tu nombre. En
la próxima pasada aparece en el resumen, en el recuadro «Tomado de las notas», con tu nombre como
fuente. Ninguna pasada posterior la sobrescribe. Si retiras una corrección, tampoco vuelve el dato
antiguo.

### A mano, sin IA

También puedes abrir `_Notes.md` tú mismo en cualquier editor de texto. Así es el archivo:

```markdown
## 2026-12-17
El cliente ha llamado, la entrega debe pasar a marzo.

## Cambios en el expediente
- 2026-12-17 09:40 mmeier: La persona de contacto del cliente es ahora A. Schmidt
<!-- Fin de los cambios -->
```

- **Nota:** un encabezado con la fecha (`## AAAA-MM-DD`), debajo el texto.
- **Corrección:** en la sección `## Cambios en el expediente` una línea
  `- AAAA-MM-DD HH:MM <nombre>: <texto>`.
- Los encabezados tienen que estar escritos exactamente así. Si no, la corrección no se reconoce.
- Tras la incorporación, el encabezado pasa a ser `## Cambios en el expediente — incorporados`.

Las palabras dependen del idioma configurado. En alemán la sección se llama
`## Änderungen an der Akte`.

---

## Sin IA: mirar en el navegador

La base de conocimiento tiene también páginas para abrir en el navegador. Están en la memoria, en
la carpeta `Web`. La página de inicio es `index.html`.

Desde ahí puedes recorrer todas las carpetas de la memoria:

- **Listas de casos:** todos los casos como lista con campo de búsqueda, filtrable y ordenable por
  cualquier columna.
- **Carpetas libres:** La página «General» enumera todas las carpetas libres, con el estado del
  texto completo.
- **Abrir:** Cada caso y cada carpeta libre tiene una página propia, en los casos con las palabras
  clave de cada documento. Desde ahí, un clic lleva al original en el servidor.
- **Página de inicio:** También muestra si el equipo de escaneo está funcionando y si hay una
  avería.

---

## Bueno saber

- **El expediente sigue a la carpeta.** Si alguien renombra o mueve una carpeta, el expediente se
  va con ella.
- **No todo es texto.** Los planos y las imágenes figuran con su nombre en el directorio. Lo que se
  ve en ellos no se lee.
- **Datos masivos**, es decir, muchos archivos del mismo tipo como partes diarios, hojas de horas o
  formularios, figuran como una sola línea con el número y el período.
- **Los archivos dentro de ZIP y otros archivos comprimidos** también se registran. Nadie tiene
  que descomprimirlos.
- **Lo que nadie debe ver**, tu empresa puede excluirlo. Esas carpetas no entran en la base de
  conocimiento.
- **Los años antiguos** no se importan por sí solos. Bajo solicitud, sí.
- **El almacén de archivos queda intacto.** El equipo de escaneo solo lee y no cambia nada en el
  servidor.

---

## Si algo no funciona

Pregunta primero a tu IA qué pasa: «¿Por qué falta el caso 1234?» o «¿Qué significa esta
entrada?». Ella consulta la descripción del sistema y puede comprobar por sí misma qué está
funcionando ahora. Casi siempre la respuesta es sencilla:

- El caso aún no se ha importado.
- Una carpeta está excluida a propósito.
- Una solicitud sigue esperando.

Si eso no ayuda, díselo a quien se ocupa de la base de conocimiento en tu empresa.

---

## Preguntas desde fuera

Desde fuera puedes hacer preguntas a la memoria por **correo** o por **Telegram**, hacerte enviar
**originales** y, si tu empresa lo ha activado, **archivar documentos**. Esto solo funciona si tu
empresa ha activado el módulo adicional del canal; tu administrador lo configura. Cómo funciona en
detalle está en la guía del canal:

- **Por correo:** [user-guide-mail.es.md](user-guide-mail.es.md)
- **Por Telegram:** [user-guide-telegram.es.md](user-guide-telegram.es.md)

Para ambos vale: desde fuera envías **mensajes sueltos**. No hay una conversación como en el puesto
de trabajo: cada mensaje va por sí solo. **Por eso indica cada vez todo el contexto**, sobre todo
el caso:

- «¿Cuál es el número de teléfono de la persona de contacto del cliente del pedido P-2026-014?»
- «Ponme al día sobre el pedido P-2026-014.»
- «¿Quién es la persona de contacto del pedido P-2026-014?» — no solo «¿Y quién es allí la persona de
  contacto?»

- **Solo lectura y encargos breves.** Desde fuera la IA solo lee: escribir notas, crear documentos
  o trabajar más tiempo en algo no es posible desde fuera.
- **Pregunta de forma acotada.** Si una pregunta es demasiado amplia («todos los casos con …»),
  recibes un aviso para plantearla de forma más acotada.
- **Nada privado.** Tu mensaje se queda en el buzón o en el chat de la empresa y va al servicio de
  IA.

<!-- ZEICHNUNG unterwegs.es -->

---

## Términos

| Término | Significado |
|---|---|
| **Almacén de archivos** | Tus carpetas en el servidor, tal como las conoces. La base de conocimiento solo las lee y no cambia nada en ellas. |
| **Expediente** | La carpeta de un caso en la memoria: resumen, lista de todos los documentos, participantes, notas. Se crea sola y sigue a la carpeta del servidor. |
| **Solicitud** | Un encargo al equipo de escaneo, por ejemplo un escaneo profundo. |
| **Corrección** | Un dato del expediente que corriges o añades. Tras la próxima pasada figura en el resumen, con tu nombre como fuente. |
| **Participantes** | Empresas y personas que aparecen en los documentos de un caso, por ejemplo clientes, asesores, proveedores. |
| **Carpeta libre** | Una carpeta sin número, ordenada por tema, por ejemplo Facturas o Contratos. Recibe una lista de documentos, una página para el navegador y el texto completo, pero no un expediente. |
| **Memoria** | La carpeta compartida con todos los expedientes, notas y páginas. Es de todos. |
| **Datos clave** | Lo que figura arriba en el expediente: de qué trata, participantes, fechas, importes. |
| **Memoria interna de la IA** | Lo que tu IA guarda por sí misma en tu puesto de trabajo: instrucciones, recuerdos, skills instalados. Cada IA tiene para ello su propio lugar en tu ordenador; tu IA te puede decir dónde. No forma parte de vbkb. |
| **Capacidad de la IA** | La IA que lee los documentos no está disponible sin límite. Si está saturada, una solicitud espera y después sigue sola. |
| **Datos masivos** | Muchos archivos del mismo tipo como partes diarios, hojas de horas o formularios. Figuran en el expediente como una sola línea con el número y el período. |
| **Nota** | Una entrada sobre un caso en `_Notes.md` que ven todos los compañeros. |
| **Equipo de escaneo** | El ordenador que lee tu almacén de archivos las 24 horas y crea y mantiene los expedientes — un ordenador propio o tu propio servidor. Tú nunca trabajas directamente en él. |
| **Skill** | Una instrucción breve para tu IA sobre cómo tratar la base de conocimiento. Viene de la memoria y se compara en cada sesión nueva. |
| **Palabras clave** | Unas pocas palabras por documento que dicen de qué trata. La IA las escribe en cuanto el documento se ha leído en texto completo. Solo en casos, no en carpetas libres. |
| **Escaneo profundo** | Un caso se importa por completo, cada documento palabra por palabra. Se ejecuta bajo solicitud, con prioridad sobre todo lo demás. |
| **Resumen** | Los datos clave de un caso, segunda de las tres etapas. También: las páginas del navegador. |
| **Directorio** | Cada documento con nombre, carpeta y fecha, primera de las tres etapas. |
| **Texto completo** | Cada documento palabra por palabra, tercera de las tres etapas; en los casos, además palabras clave. |
| **Caso** | Todo lo que llevas con un número: un pedido, un presupuesto, un proyecto, un cliente. Hay una carpeta por caso en el almacén de archivos y un expediente. |
