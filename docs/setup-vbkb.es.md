# Instalar vbkb

[English](setup-vbkb.md) · [Deutsch](setup-vbkb.de.md) · **Español**

*Traducido del [setup-vbkb.md](setup-vbkb.md) en inglés; la versión inglesa es la que vale.*

vbkb consta de un **equipo de escaneo** y de tantos **puestos de trabajo** como quieras. El equipo
de escaneo lee los documentos de la empresa y escribe la memoria; en los puestos de trabajo, las
personas trabajan en ella con su agente de IA. Primero se instala el equipo de escaneo y después
cada puesto de trabajo. Las dos veces tu agente de IA repasa contigo los ajustes en una
conversación; esta guía te lleva hasta esa conversación y te cuenta qué te espera en ella.

Qué es vbkb: [README](../README.es.md). Cómo se trabaja con él: [guía de usuario](user-guide.es.md).

---

## Requisitos

| | Linux | Windows |
|---|---|---|
| Sistema | Ubuntu LTS (probado); otras distribuciones deberían funcionar, se agradecen comentarios | Windows 10/11 o Windows Server |
| Python | 3.14, instalado por `uv` | 3.14, instalado por `uv` |
| OCR | `tesseract-ocr` + paquete de idioma | Tesseract 5 + datos de idioma |
| Texto de PDF | `poppler-utils` | `pdftotext` (Poppler) |
| Archivos comprimidos | `libarchive-tools` (`bsdtar`) | `tar.exe` (parte de Windows) |
| Archivos antiguos de Word | `libreoffice-writer-nogui` (opcional) | LibreOffice (opcional, ruta en `machine.soffice`) |
| Servidor de archivos | cualquier carpeta montada: disco local, recurso compartido SMB (`cifs-utils`), NFS, … | cualquier carpeta que el equipo de escaneo alcance como ruta: disco local, unidad de red, ruta UNC, incluso una unidad en la nube como Google Drive |
| Agente de IA | opencode con un modelo, o Claude Code con una suscripción de Claude | lo mismo |

macOS no está soportado. La ronda de IA necesita un agente de IA: por defecto opencode con el
modelo que elijas, o Claude Code si tienes una suscripción de Claude. Sin él, vbkb lee, indexa y
construye las páginas igualmente; solo quedan vacías las partes del expediente que escribe la IA.

El equipo de escaneo necesita **permiso de lectura** en el servidor de archivos y **permiso de
escritura** en la memoria. La memoria es una carpeta nueva y vacía que tú eliges, por ejemplo
`C:\vbkb\memory` o una carpeta en un recurso compartido al que lleguen los puestos de trabajo;
vbkb la llena. No pongas nunca la memoria ni la carpeta de registros debajo de una carpeta del servidor
de archivos: el equipo de escaneo se leería a sí mismo. La carpeta de trabajo y la de registros van en
el propio equipo de escaneo, no en la red.

# Parte 1 – El equipo de escaneo

## Instalar los programas

### Linux

Una vez, con sudo. `kb` representa aquí y en todas las rutas al usuario con el que funciona vbkb:

```sh
sudo apt install tesseract-ocr tesseract-ocr-eng poppler-utils libarchive-tools \
    libreoffice-writer-nogui cifs-utils
sudo loginctl enable-linger kb
```

`enable-linger` hace que los servicios funcionen sin que nadie haya iniciado sesión, también
después de reiniciar. Indica el usuario del servicio, no tu cuenta de administrador. Todo lo demás
funciona **sin root**: el equipo de escaneo lee documentos de terceros, así que su usuario no
recibe sudo. Después, como ese usuario:

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh     # o: wget -qO- … | sh
git clone https://github.com/vectorbrain-ai/knowledge-base.git ~/vbkb/code
cd ~/vbkb/code
uv sync --frozen
```

Si los datos están en un recurso compartido de Windows, móntalo como se describe en el anexo
(«Montar un recurso compartido de Windows en Linux»).

### Windows

En PowerShell:

```powershell
winget install astral-sh.uv
winget install UB-Mannheim.TesseractOCR
winget install oschwartz10612.Poppler
git clone https://github.com/vectorbrain-ai/knowledge-base.git C:\vbkb\code
cd C:\vbkb\code
uv sync --frozen
```

Después `tesseract` y `pdftotext` tienen que estar en el `PATH`; si no, escribe sus rutas
completas (`machine.tesseract`, `machine.pdftotext`).

## Instalar el agente de IA

El agente de IA es el programa que lee los documentos de un caso y escribe el expediente; vbkb lo
arranca. Hay dos integrados:

| Agente de IA | Modelo | Control de costes |
|---|---|---|
| **opencode** (por defecto) | cualquiera: tu clave de API, un modelo local o uno gratuito | un presupuesto en dólares por día y por mes |
| **Claude Code, con suscripción de Claude** | Claude, a través de tu suscripción | el freno sobre las ventanas de tu suscripción |

### opencode

**Linux:**

```sh
curl -fsSL https://opencode.ai/v2/install | bash
```

Si falta `curl`: `sudo apt install curl`. Después abre un terminal nuevo para que `opencode` esté
en el `PATH`.

**Windows:** necesitas la versión de terminal, no la aplicación de escritorio; la página de
descarga de opencode.ai solo ofrece la aplicación de escritorio para Windows. Abre
opencode.ai/docs, sección «CLI», y haz clic en **x64** en la línea «Windows»
(`opencode-windows-x64.zip`; «ARM64» para procesadores ARM, «x64 (baseline)» para procesadores
antiguos sin AVX2). Descomprímelo en una carpeta propia (por ejemplo `C:\vbkb\opencode`) y añade
esa carpeta al `PATH` (menú Inicio: «Editar las variables de entorno de esta cuenta» → `Path` →
Editar → Nuevo). Después abre un terminal nuevo.

**Iniciar sesión** (no hace falta con un modelo local o gratuito):

```sh
opencode auth login
```

opencode te pregunta el proveedor y la clave de API y los guarda para este usuario. El modelo lo
eliges durante la instalación. Si `vbkb check` no encuentra opencode en el equipo de escaneo,
escribe la ruta completa del programa en `ai_opencode.program`.

> **Los modelos gratuitos envían tus documentos a un servidor ajeno.** opencode ofrece algunos
> modelos gratis (sus nombres terminan en `-free`). No necesitan clave, pero funcionan en el
> proveedor, que puede guardar y usar lo que recibe. Úsalos solo para datos de demostración y de
> prueba, nunca para archivos reales.

**Costes.** El presupuesto detiene la IA cuando se agotan los dólares del día o del mes: 2 y 20
dólares si no pones otros durante la instalación. `-1` significa sin límite; `0` significa no gastar
nada: la IA está parada. Cuenta lo que opencode comunica después de cada ejecución, así que una
ejecución puede pasarse, y un modelo de pago cuyo precio opencode no conoce cuenta como 0. **Con una
clave de API de pago, pon además un saldo prepagado o un límite mensual en tu proveedor.** Si la
última sesión de IA no comunica ningún coste, los casos archivados (casos sin archivos nuevos en los
últimos siete días) quedan en pausa y `vbkb check` avisa de una avería. Por eso, si tu modelo no
cuesta nada, pon los dos límites en `-1`. Detalles:
[presupuesto de IA](tinkerers-guide.md#ai-budget).

### Claude Code con suscripción de Claude

Instala Claude Code e inicia sesión con tu suscripción en el equipo de escaneo. Durante la
instalación elige «Claude Code – con suscripción de Claude». El freno retiene los casos archivados
para que solo gasten una parte de tu suscripción; las peticiones y los casos activos pueden agotarla
del todo ([cuota de IA](tinkerers-guide.md#ai-quota-the-brake)).

## Instalación con tu agente de IA

Arranca tu agente de IA y dile dónde está el skill de instalación:

> **«Ejecuta el skill de la carpeta `~/vbkb/code/skills/vbkb-setup`.»**
> (Windows: `C:\vbkb\code\skills\vbkb-setup`)

No copias nada: el agente de IA lee el skill allí y, al final de la instalación, lo pone él mismo
en su carpeta de skills.

**¿Prefieres verlo antes?** Al principio te pregunta si quieres empezar con tus propias carpetas o con
una empresa de ejemplo. Puedes elegir entre tres empresas españolas inventadas: una constructora, un
proveedor de equipamiento de laboratorio y un despacho de abogados, cada una con sus documentos y sus
expedientes ya terminados. No cuesta nada y solo necesita internet para la descarga. Allí haces preguntas
y pruebas ajustes; tus propios archivos no se tocan. Después di: «Quiero empezar con mis propios datos».
El agente de IA se lleva lo que te guste y te pregunta lo demás de nuevo. Cuando ya no necesites el
ejemplo, borra su carpeta.

Con tus propias carpetas, repasa contigo:

- si quieres **expedientes o solo la búsqueda** (mira
  [Con o sin expedientes](#con-o-sin-expedientes));
- la **memoria**, la carpeta de trabajo y la de registros;
- las **fuentes de datos** (tantas unidades y carpetas como quieras). Antes te pregunta si puede ver los
  nombres de tus carpetas y archivos. Si dices que no, le describes cómo archivas y ejecutas tú mismo los
  comandos que muestran nombres;
- qué **carpetas no se deben leer nunca** (expedientes de personal, nóminas, asuntos privados);
- la **prueba de estructura**: ¿encaja tu forma de archivar con estos ajustes? (mira
  [La prueba de estructura](#la-prueba-de-estructura));
- las **funciones** y los complementos que quieras;
- el **agente de IA**, el modelo y el presupuesto. Para ello te pide que ejecutes tú mismo dos
  comandos en el terminal (`vbkb ai-agent`, `vbkb ai-quota`), porque allí hacen sus propias
  preguntas;
- qué contiene el **expediente** y si hay una **fecha límite**: los casos cuyo archivo más reciente es
  anterior no reciben un expediente por sí solos (mira
  [Fase 2: Casos antiguos](#fase-2-casos-antiguos)). Cuenta la fecha de modificación del archivo, no el
  año en el nombre de la carpeta. Comprueba antes que esas fechas sean correctas: al copiar a otro
  servidor pueden haber cambiado.

Los ajustes los escribe él mismo. Después hace contigo la primera ejecución:

- **Un caso como prueba:** hace una lista de todas las carpetas y lee un caso. Revisas el resultado
  con él. En los escaneos, el reconocimiento de texto lee como máximo 30 páginas por archivo. Si no
  basta, sube el límite (`read.ocr_pages`, en la administración «Páginas por escaneo», en la página
  «Lectura»; `0` = sin límite). También puedes hacerlo más tarde: entonces solo se vuelven a leer los
  archivos que quedaron cortados.
- **Arrancar el funcionamiento continuo:** esto lo haces tú justo después en el terminal (siguiente
  sección). vbkb lee entonces todo lo demás por sí solo, primero lo más nuevo. Con un servidor de
  archivos grande tarda varios días, con uno muy grande aún más; no tienes que esperar a que termine. Ya
  puedes buscar en lo que se ha leído, hacer que algunos casos pasen delante y seguir probando. Instala
  los puestos de trabajo del personal cuando estés satisfecho.
- **Skills para los puestos de trabajo:** los pone en la memoria (carpeta `Skills`), con una plantilla
  para la instalación de los puestos. Con IA lo hace mientras vbkb todavía lee; sin IA, al final.
- **Cantidad de trabajo de la IA** (solo con IA): la IA está desactivada hasta que digas que sí, y los
  expedientes pedidos también esperan hasta entonces. No ejecutes antes `vbkb ai-agent`, porque la activa.
  Vuelve cuando `vbkb ai-run --quota-report`, ejecutado dos veces con una hora de diferencia más o menos,
  muestre el mismo número en «En curso, aún sin preparar» y entretanto haya subido el número de «Casos
  archivados» abiertos o, con una fecha límite, el de «solo con texto completo». También es el momento si
  ninguno de los dos cambia durante medio día y la página de inicio no muestra ninguna avería. Dile
  entonces al agente de IA «sigue con la instalación»: te dice cuántos casos activos prepara primero la IA
  y cuánto texto es. Tú decides si se empieza con todos esos, primero con menos o con ninguno.
- **Un expediente de prueba:** eliges con él un caso pequeño que la IA prepara enseguida. Así ves si
  funciona antes de que le toque a todo lo demás.
- **¿El equipo duerme?** Si está siempre encendido, todo queda como está. Si duerme a ratos, el agente
  de IA configura contigo el modo de ahorro de energía y te pregunta si vbkb puede despertar el equipo
  (Parte 3, [Funcionamiento continuo, modo de ahorro de energía](#funcionamiento-continuo-modo-de-ahorro-de-energía)).

Pregúntale sin problema por el camino qué significa un ajuste o qué te recomienda.

**Los recursos compartidos de red reciben una letra de unidad (Windows).** Claude Code pregunta
antes de cada lectura de una ruta `\\servidor\recurso`, y las sesiones de IA del equipo de escaneo
no pueden responder a esa pregunta. Por eso la instalación da una letra de unidad a cada lugar con
el que trabaja el agente de IA: una que ya apunte allí; si no, conecta el recurso (solo con tu sí)
y pone un acceso directo `vbkb - connect X` en la carpeta de inicio, que vuelve a conectar la
unidad en cada inicio de sesión. Si la letra ya la ocupa otro recurso compartido, la instalación
se detiene.

### Con o sin expedientes

Los expedientes merecen la pena si tienes de verdad muchos casos y tus carpetas están bien ordenadas. Si
no, quédate solo con la búsqueda: entonces cada carpeta del primer nivel es una **carpeta libre**. Se puede
buscar en su texto, pero no recibe un expediente. Para eso el equipo de escaneo no necesita IA ni
presupuesto. También puedes usar las dos cosas a la vez, una por unidad.

Si no lo tienes claro, empieza con la búsqueda. Los expedientes los puedes añadir más tarde; dile entonces
al agente de IA del equipo de escaneo para qué unidad los quieres. vbkb vuelve a leer esa unidad.

**Carpetas antiguas sin número:** si vbkb reconoce tus casos por el número en el nombre de la carpeta, por
defecto **no** lee las carpetas sin número; solo avisa de ellas la conciliación nocturna. Si quieres poder
buscar en ellas, díselo al agente de IA durante la instalación. Él pone «Carpetas sin número» en `general` y
crea una fuente de datos para carpetas libres («Solo texto, sin expediente»). Hacen falta las dos cosas
juntas.

### La prueba de estructura

La prueba de estructura muestra, **antes** de leer nada, qué faltaría o se leería mal: por ejemplo, archivos
sueltos junto a los casos o una carpeta de archivo que contaría como un único caso. Solo lee los nombres de
las carpetas y los archivos y no cambia nada en ellos.

Durante la instalación, el agente de IA la hace contigo. Más tarde, por ejemplo si reorganizas tus carpetas,
dile en el equipo de escaneo: «Haz la prueba de estructura». A mano, el comando es `vbkb structure`. Repasa
los avisos con él: algunos se resuelven con un ajuste; las carpetas mal archivadas las mueves tú mismo. Una
sospecha también puede ser falsa. Repite la prueba hasta que ponga «Todo está explicado» o sepas que el
resto está así a propósito.

> **La prueba de estructura no reconoce las carpetas confidenciales.** Lo que no se debe leer nunca lo tienes que indicar tú mismo, y antes de la primera lectura.

Si quieres, la prueba se repite sola: en la administración, en la página «Fuentes de datos», en «Prueba de
estructura». Cada vez recorre todos los nombres; con un servidor de archivos grande, elige un intervalo largo.

### La comprobación de permisos

Quien puede abrir la memoria puede leer todo lo que contiene. La comprobación de permisos muestra dónde alguien
puede abrir la memoria, pero no la carpeta de la que procede el contenido: por ejemplo, una subcarpeta que solo
puede leer contabilidad. El comando es `vbkb permissions`. No cambia nada y escribe su informe en la carpeta de
registros. Antes de ejecutarlo, crea la carpeta vacía para la memoria con sus permisos; si no, no hay con qué
comparar.

- **Infracción:** resuélvela antes de que se lea nada. Si es una subcarpeta con permisos más estrechos, tienes
  cuatro opciones: bloquear la carpeta; quitarle allí al usuario de escaneo el permiso de lectura; compartir la
  memoria solo con quienes pueden leerlo todo; o llevar el contenido a una carpeta principal propia y crear para
  ella un [área protegida](#crear-un-área-protegida).
- **No comprobable:** al lado pone el motivo. Comprueba tú mismo ese lugar en el servidor de archivos o el NAS.
- **Nada encontrado:** buena señal, pero no una prueba. La comprobación no ve quién es miembro de un grupo ni qué
  permisos tiene cada archivo.

Las preguntas sobre el informe las responde el agente de IA. La comprobación se hace periódicamente si la activas
en la administración, en la página «Equipo y carpetas». No recibes entonces ningún aviso; mira el informe. Si en
ese momento no se puede acceder a una unidad o a una memoria, no hay informe; la comprobación lo vuelve a intentar
al día siguiente.

## Funcionamiento continuo

Durante la primera ejecución, el agente de IA te pide que arranques tú mismo el funcionamiento
continuo en la carpeta del código. El script solo muestra el agente de IA y el presupuesto y no
pregunta nada; mientras la IA espera tu sí, no muestra ningún agente de IA configurado. Después puedes
cambiar ambos en cualquier momento con `vbkb ai-agent` y `vbkb ai-quota`.

### Linux

```sh
./vbkb_setup.sh --setup
```

Esto escribe y arranca los servicios de usuario de systemd y enlaza el comando `vbkb` en
`~/.local/bin`. El servicio y el proceso de IA funcionan sin parar; cada 15 minutos systemd los vuelve
a arrancar si ya no están funcionando. La conciliación se hace cada noche a las 04:30. El script
termina con un error mientras linger esté desactivado. Estado:
`systemctl --user list-timers 'vbkb-*'`; para quitarlo otra vez, `--remove`.

En Linux, vbkb solo mantiene despierto el equipo mientras trabaja y un poco después. Para el
funcionamiento continuo, desactiva la suspensión automática del sistema. Si el equipo debe dormir a
ratos, déjala activada y cambia al modo de ahorro de energía (Parte 3,
[Funcionamiento continuo, modo de ahorro de energía](#funcionamiento-continuo-modo-de-ahorro-de-energía)).

### Windows

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\vbkb_setup.ps1 -Setup
```

Esto configura en el Programador de tareas el servicio, el proceso de IA y la conciliación nocturna.
Hasta que el servicio y el proceso de IA funcionen pueden pasar hasta 15 minutos. En funcionamiento
continuo, vbkb mantiene el equipo siempre despierto. Las tareas solo funcionan mientras haya iniciado
sesión el usuario que las configuró (sin contraseña guardada, sin derechos de administrador). Deja ese
usuario con la sesión iniciada en el equipo de escaneo (bloquea la pantalla, no cierres la sesión) y
vuelve a iniciar sesión después de cada reinicio; hasta entonces no funciona nada.

# Parte 2 – Cada puesto de trabajo

## Qué necesitas

- El **agente de IA**, instalado como en el equipo de escaneo («Instalar el agente de IA»). En un
  puesto de trabajo no hay `vbkb`: con opencode, eliges el modelo en el propio opencode
  (`/models`).
- **Acceso a la memoria** y a cada fuente de datos. Las letras de unidad pueden ser distintas de
  las del equipo de escaneo; los recursos compartidos de red también reciben aquí una letra de
  unidad.
- Un **equipo de escaneo ya instalado**: ha puesto en la memoria el skill de instalación para los
  puestos de trabajo.

## Instalación con tu agente de IA

El equipo de escaneo ha puesto el skill de instalación en la memoria. Arranca tu agente de IA y
dile, con la ruta de la memoria en este equipo:

> **«Ejecuta el skill de la carpeta `<memoria>/Skills/vbkb-setup` e instala este puesto de trabajo.»**

Te pregunta dónde están en este equipo la memoria y cada fuente de datos y si ya tienes una
memoria propia, y crea las carpetas `Input`, `Output`, `Scripts` y `Temp`.

A partir de ahí, los skills llegan solos desde la memoria: opencode los lee directamente de allí
en cada arranque, Claude Code los recoge mediante la sincronización en cada arranque, incluido el
propio skill de instalación.

**Con Claude Code recomendamos el modo automático.** Claude Code comprueba entonces él mismo la mayoría de
los pasos, en lugar de preguntar antes de cada uno, y casi siempre registra las notas y las contradicciones sin
interrumpirte. Para el trabajo normal de oficina es lo adecuado; si tienes que aprobar tú cada paso, deja que
siga preguntando. Recibes menos preguntas, pero no es una garantía. La instalación no lo activa, eso lo haces
tú:

- **Aplicación de escritorio:** con el selector de modo debajo del campo de texto.
- **Terminal:** con Mayús+Tab.

Si no aparece, puede que lo haya desactivado quien administra tu cuenta de Claude.

## Asistente de correo para Thunderbird, si lo quieres

Con el asistente de correo, la IA trabaja con los correos de Thunderbird. Un botón en el correo abre una
ventana pequeña: allí archivas el correo o sus adjuntos en el caso correcto con un clic, o escribes una
instrucción corta en el campo de texto, por ejemplo «Responde que lo revisaremos para el viernes». Para algo
más grande, entregas el correo a tu agente de IA y lo trabajas con él en una conversación. El correo lo
envías siempre tú.

La instalación del puesto de trabajo no lo instala ni pregunta por él. Cuando el puesto de trabajo esté
listo, dile a tu agente de IA:

> **«Instala el asistente de correo.»**

Él te guía: inicias tú mismo un pequeño programa de instalación, instalas un complemento en Thunderbird y
compruebas sus ajustes. No hacen falta derechos de administrador.

- **Python 3.14** lo necesita el programa auxiliar que conecta Thunderbird con la IA. Si falta, la
  instalación lo descarga: en Linux con `uv` de astral.sh, para tu cuenta de usuario; en Windows de
  www.python.org (unos 12 MB), solo en la carpeta `vbkb-mail\program` de tu carpeta de usuario. Si un
  cortafuegos bloquea estas direcciones, permítelas o instala antes Python 3.14 por tu cuenta.
- **A mano:** si quieres hacer tú cada paso, díselo al agente de IA o sigue las instrucciones de
  `manual-setup.md` (en inglés), en la carpeta `skills/vbkb-mail/assets` del programa.
- **Después de una actualización de vbkb**, el asistente de correo no se renueva solo. Di la frase otra vez e
  instala después el complemento nuevo.

Uso, privacidad, renovar y quitar:
[Asistente de correo para Thunderbird](user-guide-mail-assistant.es.md).

## Equipo de escaneo y puesto de trabajo en un solo equipo

Se puede: instala primero el equipo de escaneo y después el puesto de trabajo en el mismo
equipo. Si el equipo debe dormir por la noche, lee en la Parte 3 «Funcionamiento continuo,
modo de ahorro de energía».

# Parte 3 – En funcionamiento

## La puesta en marcha en tres fases

Cada caso pasa por dos pasos: primero el equipo de escaneo **lee** sus documentos; después la **IA** escribe
el expediente a partir de lo leído. El equipo suele terminar de leer en varios días; si tienes muchos
documentos, la IA necesita meses para los expedientes. Por eso puedes buscar en el texto completo de un caso mucho antes de
que tenga un expediente.

| Fase | Qué ocurre | Cuánto dura |
|---|---|---|
| **1. Lectura** | El equipo de escaneo lee todos los documentos, primero lo más nuevo. La IA ya prepara los casos activos. | varios días con un servidor de archivos grande, aún más con uno muy grande |
| **2. Casos antiguos** | Todo está leído y el personal trabaja con ello. La IA escribe poco a poco los expedientes de los casos inactivos. | de semanas a muchos meses, según la cantidad y la cuota de IA |
| **3. Día a día** | Los casos antiguos están terminados. Solo se añade lo que cambia cada día. | de forma permanente |

Si solo tienes carpetas libres y ningún caso, la fase 2 no existe: después de la lectura empieza el día a día.

**El expediente y el texto completo** tienen tareas distintas. El expediente te da la visión general de un
caso, y la IA responde a las preguntas sobre todos los casos a partir de los expedientes. El texto completo
sirve para trabajar en un caso que ya conoces; en los textos de todos los casos, la IA solo busca si estás de
acuerdo. Si alguien necesita antes el expediente de un caso inactivo, se lo dice a su IA: «Crea un
expediente para el 1234».

### Fase 1: Lectura

Deja que el equipo trabaje día y noche. La lectura funciona de todos modos las 24 horas. La IA, en cambio,
espera por defecto a la noche y al fin de semana. Mientras nadie trabaje todavía con la memoria, no hace
falta que espere: cambia al modo de ahorro de energía
([Cambiar al modo de ahorro de energía](#cambiar-al-modo-de-ahorro-de-energía)) y la IA trabajará también de
día. Mientras haya algo que hacer, el equipo sigue despierto. En esta fase, eso vale también si tienes
muchísimos documentos; si lo dejas así después, lo decides en la fase 2.

La fase está **terminada** cuando, en el informe de la conciliación nocturna, la línea «Servidor» dice «aún
sin importar 0 carpetas». Si durante varias noches aparece allí el mismo número pequeño, esas carpetas no se
pueden leer. Pregunta al agente de IA del equipo de escaneo: «¿Está todo leído, y qué pasa con el resto?»

### Fase 2: Casos antiguos

Ahora el personal trabaja con la memoria y, al mismo tiempo, la IA va preparando los casos inactivos. El
programa los llama «casos archivados». La rapidez depende de la cuota de IA.

**Nuestra recomendación para empresas con Claude: una suscripción propia solo para el equipo de escaneo.**
Así el personal y el equipo de escaneo no se quitan nada, y este puede aprovechar casi toda su cuota.

**Si los dos comparten una suscripción,** da a los casos archivados un horario propio en el que nadie
trabaje, y partes pequeñas:

| Qué | En la administración | Ajuste |
|---|---|---|
| Horario para los casos archivados | página «Horarios de funcionamiento» | `times.legacy_window_start`, `times.legacy_window_end` |
| Días en los que funcionan las 24 horas; solo tiene efecto junto con un horario propio | página «Horarios de funcionamiento» | `times.legacy_rest_days` |
| Límites con una suscripción de Claude | página «Freno» | `quota_brake.legacy_share_5h`, `quota_brake.legacy_share_day`, `quota_brake.legacy_week_limit` |
| Límites con un presupuesto en dólares | página «Límite de costes» | `quota_budget.legacy_share_day`, `quota_budget.legacy_month_limit` |

No hay un ajuste perfecto de antemano. Un ejemplo: los casos archivados empiezan a las 19:00, alguien trabaja
por una vez hasta las 22:00 y a las 21:00 se le ha agotado la ventana de 5 horas. Si ha sido el equipo de
escaneo, lo muestra `vbkb ai-run --quota-report`. En ese caso, haz que los casos archivados empiecen más
tarde o baja su parte de la ventana de 5 horas.

**No todos los casos antiguos necesitan un expediente.** Con una fecha límite (`ai.legacy_prepare_from`), la
IA no prepara por sí sola los casos inactivos cuyo archivo más reciente es anterior. Se puede seguir buscando
en su texto completo, pero no aparecen en la búsqueda en todos los casos. Aun así reciben un expediente si un
archivo se modifica en la fecha límite o después, o si alguien lo pide.

La fase está **terminada** cuando `vbkb ai-run --quota-report` muestra «nada abierto» en la línea «Casos
archivados». Hasta entonces, la línea dice cuántos quedan abiertos y cuándo estarán terminados más o menos.

### Fase 3: Día a día

El equipo de escaneo ya solo lee lo que es nuevo o ha cambiado, y la IA mantiene al día los expedientes. Para
eso normalmente ya no necesita una suscripción propia. Si vuelve a compartir una con el personal, pon otra
vez los límites de los casos archivados en partes pequeñas. El modo de ahorro de energía puede quedarse: el
equipo duerme cuando no hay nada que hacer.

## La administración en el navegador

En la página de administración ves si el equipo de escaneo funciona, y allí cambias tú mismo casi todos
los ajustes, cada uno con una breve explicación. No tienes que usar la página: tu agente de IA puede
ajustar lo mismo por ti.

**Abrir:** en el equipo de escaneo, arranca `vbkb_admin.sh` en la carpeta del código (Linux) o haz
doble clic en `vbkb_admin.cmd` (Windows). Solo se puede acceder a la página desde ese equipo. Se cierra
con «Cerrar la administración» o tras 30 minutos sin uso (valor por defecto); el equipo de escaneo
sigue trabajando. Si no tiene pantalla, te ayuda el anexo («Administración sin pantalla en el equipo de
escaneo»).

**Cambiar y guardar:** cambia lo que necesites y pulsa «Revisar y guardar». Ves cada valor antiguo y
nuevo, escribes un motivo y pulsas «Guardar». El cambio vale a partir de la siguiente ronda del equipo
de escaneo. Las contraseñas se guardan una a una con «Establecer»; nunca se muestran. Los ajustes poco
frecuentes aparecen cuando activas «Avanzado».

**Estructura del expediente:** en la página «Expediente» decides qué contienen los expedientes y qué busca la
IA. A la izquierda ves la estructura en forma de árbol; a la derecha cambias el lugar que has elegido. Un
«fragmento» es una parte del expediente sobre un tema, que la IA escribe siguiendo una instrucción propia.

- **Empezar con una plantilla:** en «Plantillas» puedes usar una estructura completa o fragmentos sueltos. Una
  estructura completa sustituye tus secciones, campos de cabecera y listas de valores; la lista de partes se
  conserva. También trae palabras clave, que se añaden a las tuyas, y un texto para «Qué contradicciones se
  muestran». La página solo usa ese texto si tu campo está vacío.
- **Añadir algo propio:** «Fragmento nuevo» te lleva en cinco pasos desde la pregunta que debe responder el
  expediente hasta el lugar en la página del caso.
- **Comprobar los patrones de búsqueda:** para la fecha, el código postal y la dirección de correo, «Probarlo
  con un texto» te muestra enseguida qué encuentra el patrón.

«Deshacer» anula el último paso; hasta que guardes, nada tiene efecto. Antes de guardar, lee en «Qué significa
esto para los expedientes terminados» qué vuelve a escribir la IA y qué se queda como está. Un campo nuevo, por
ejemplo, hace que vuelva a escribir esa parte en todos los expedientes terminados; eso consume cuota de IA.

Si solo cambias la instrucción para la IA, los expedientes terminados se quedan como están. Si quieres que
también sigan la instrucción nueva, pulsa «Volver a rellenar en todos los expedientes terminados» en esa parte
y guarda. Eso también consume cuota de IA, y mucha si tienes muchos expedientes.

Hasta que la IA haya vuelto a escribir un expediente, allí se queda el texto anterior. Solo si ya no encaja en
la estructura cambiada, en ese lugar pone «aún sin registrar».

**Lo que importa en tu empresa:** así se llama un apartado de la página «Expediente», en el árbol, debajo de
«Cómo lee la IA los documentos». Aquí le dices a la IA qué es lo importante en tus documentos:

| Campo | Qué escribes | Qué provoca un cambio |
|---|---|---|
| «Palabras clave» | palabras sueltas que caracterizan un caso, por ejemplo «plazo» o «rescisión». La IA recibe los pasajes de los documentos largos en los que aparecen | La IA vuelve a leer los documentos clave largos y completa los datos clave. Los textos terminados de los expedientes se quedan hasta que vuelvas a rellenar la parte |
| «Qué contradicciones se muestran» | con tus propias frases, qué contradicciones entre documentos cuentan y cuáles no, por ejemplo «importes solo a partir de 100 euros de diferencia». Vacío significa que se muestran todas | La IA vuelve a clasificar las contradicciones abiertas, sin leer documentos. Hasta entonces se ven todas las abiertas |
| «Indicaciones para leer los documentos» | particularidades de tu empresa, por ejemplo qué significa una abreviatura | **La IA vuelve a leer todos los documentos. Eso consume mucha cuota de IA** |
| «Indicaciones para escribir el expediente» | cómo debe redactar la IA y en qué debe fijarse | vale para los expedientes que se escriban después |

En un caso grande, no todos los documentos clave caben en una sesión de IA. Entonces la IA necesita varias y,
hasta que termina, en la página del caso pone «Documentos desde … aún no importados».

**Copias de seguridad:** en la página «Copias de seguridad», «Crear copia de seguridad» conserva el
estado actual de los ajustes y «Restaurar» lo recupera; antes ves qué va a cambiar. No incluyen
contraseñas, expedientes ni documentos. Al guardar no se crea ninguna copia por sí sola; antes de
restaurar, sí.

Solo se recuperan los ajustes, no el contenido de los expedientes. Si así vuelve un campo que habías quitado,
puede quedarse vacío en los expedientes terminados; la página no lo avisa. En ese caso, pulsa «Volver a
rellenar en todos los expedientes terminados» en esa parte.

**Despertar y dormir:** si el equipo puede dormir lo eliges en la página «Horarios de funcionamiento»,
en «Modo de funcionamiento»; las horas de despertar, en la página «Despertar y dormir». Las dos muestran
cómo queda entonces la semana. Si después de guardar la página te pide la instalación, vuelve a
ejecutarla; si no, el equipo se sigue despertando según el plan antiguo. Cómo se hace está en
[Cambiar al modo de ahorro de energía](#cambiar-al-modo-de-ahorro-de-energía).

## Añadir una fuente de datos

Díselo al agente de IA del equipo de escaneo, por ejemplo «incluye también la carpeta de ofertas».
Registra la fuente y vuelve a publicar los skills. Después di otra vez «instala este puesto de
trabajo» en cada puesto de trabajo; solo pregunta por la ruta de la nueva fuente.

También aquí el agente de IA hace primero la [prueba de estructura](#la-prueba-de-estructura). Dile antes qué
carpetas no se deben leer nunca.

## Excluir carpetas

Los expedientes de personal, las nóminas y otras carpetas privadas no deberían leerse nunca. Dile
al agente de IA del equipo de escaneo qué carpetas se quedan fuera, por ejemplo «no leas nunca la
carpeta Personal». Los archivos de esas carpetas tampoco se envían por correo ni por Telegram.

**El bloqueo vale para el equipo de escaneo, no para la IA del puesto de trabajo.** Esa IA puede abrir
cualquier archivo que pueda abrir en el servidor la persona que ha iniciado sesión. Por eso, protege siempre
las carpetas confidenciales también con los permisos de acceso del servidor.

Excluye esas carpetas antes de que el equipo de escaneo las lea. Un bloqueo solo afecta a lo que se lea
después, también si lo pones en la administración, en «Carpetas excluidas»: lo que la IA ya ha escrito en un
expediente se queda. Si bloqueas un caso entero más tarde, su expediente, las notas y las partes se quedan en
la memoria.

**Atención:** un bloqueo no vale para una carpeta que esté debajo y que hayas registrado como fuente
de datos propia. Esa carpeta necesita su propio bloqueo. Las reglas que hay detrás están en el anexo
(«Excluir carpetas: las reglas»).

## Crear un área protegida

Si un departamento debe tener una memoria que los demás no vean, por ejemplo contabilidad, crea para él un área
propia. Funciona en el mismo equipo de escaneo, pero tiene su propia configuración, su propia memoria y sus
propios procesos. También la estructura del expediente puede ser distinta. Hasta unas cuatro áreas se manejan
bien.

**Condición:** cada área necesita una carpeta principal propia. vbkb no puede convertir en área una
carpeta de acceso restringido dentro de una unidad común, ni traslada los permisos de archivos o notas sueltos.

> **Quien es administrador en el equipo de escaneo o inicia sesión como usuario de escaneo ve todas las áreas.**

Lo más fácil es decirle al agente de IA del equipo de escaneo «crea un área protegida». Los permisos los pones
siempre tú.

Para todos los comandos de aquí, inicia sesión como **usuario de escaneo**, también para la instalación, y abre la
carpeta del código. Si no, la comprobación de permisos vale para la cuenta equivocada y las tareas se ejecutan con
ella. En Windows, en PowerShell, es siempre `.\vbkb.cmd` en lugar de `vbkb`.

### 1. Limpiar la memoria de todos

Solo hace falta si ya existe una memoria para todos. Esta no debe leer la carpeta protegida, y lo que ya ha leído
de ella tiene que desaparecer. **Ni bloquear ni mover borra los expedientes, y la comprobación de permisos no los
ve.** Por eso, mueve los documentos solo después de este paso.

1. **Bloquear:** en la configuración de esa memoria, pon en «Carpetas bloqueadas» la carpeta en la que están hoy los
   documentos. Si la nueva carpeta principal va a estar en una unidad que se lee allí, bloquéala también, antes de
   crearla. Si ya has movido los documentos, bloquea también el lugar antiguo. Si la carpeta es allí una unidad por
   sí misma, vale el párrafo que hay debajo de esta lista.
2. **Esperar una pasada completa:** se hace de noche; enseguida, con `vbkb run --sweep`, y además
   `--config <ruta del config.json>` si la configuración de esa memoria no está en el lugar habitual (mira el
   paso 3). No está terminada hasta que pone «Barrido terminado». Borra los textos de los documentos y las carpetas
   en las que solo se puede buscar.
3. **Borrar expedientes:** el expediente de cada caso bloqueado se queda, con todo lo que ha escrito la IA y con las
   notas. Los encuentras buscando `excluded:` en la memoria (cabecera de `_Project.md`). Guarda en un lugar
   protegido las notas que aún necesites y borra la carpeta entera del expediente.
   **Si solo estaba protegida una subcarpeta de un caso,** su expediente no lleva ninguna marca y aun así puede
   tener contenido de ella. Bórralo también; la siguiente pasada completa lo vuelve a crear sin la subcarpeta. Borra
   además sus archivos en `_Requests/findings` y `_Requests/findings/_done`, que contienen valores de los
   documentos. Su nombre empieza por el identificador del expediente (`dossier_id` en `_Parts/key.json`; míralo
   antes de borrar).
4. **Comprobar:** busca en toda la carpeta de la memoria, en los nombres de archivo **y en el contenido de los
   archivos**, el nombre de uno de esos casos y una palabra sin tildes ni diéresis que solo aparezca en un documento
   del área. El contenido de los archivos, en Linux: `grep -rIl "<palabra>" <memoria>`; en Windows, en PowerShell:

   ```powershell
   Get-ChildItem -LiteralPath "\\?\<memoria>" -Recurse -File -Force | Select-String -SimpleMatch "<palabra>" -List | ForEach-Object Path
   ```

   El `\\?\` es necesario; si no, pueden faltar archivos con rutas largas. Si la memoria está en un recurso
   compartido, escribe aquí `\\?\UNC\servidor\recurso\…` en lugar de `\\servidor\recurso\…`.

   La palabra ya no debe aparecer en ningún sitio. El nombre aún puede aparecer: hasta 30 días en
   `Web/Activity.html`, y además en `Web/Reconcile`, en `_Requests` y como referencia en otro expediente. Si el
   propio nombre es confidencial, quítalo también de ahí.

**El buzón está fuera de la memoria** (ajuste «Buzón», `machine.exchange`): entonces esa carpeta ocupa el lugar de
`_Requests`. En los puntos 3 y 4, borra y busca también allí.

**La carpeta es allí una unidad por sí misma:** no la quites enseguida; si no, la pasada no limpia nada. Si su fuente
de datos tiene **solo esa unidad**, pon en ella `**` en «Carpetas excluidas». Si tiene varias, `**` vaciaría también
las otras: bloquea entonces una a una todas las carpetas del nivel superior de esa unidad (las carpetas con el mismo
nombre en las otras unidades de la fuente quedan bloqueadas también). Sigue con los puntos 2 y 3. Solo después quita
la unidad. Si bloqueaste las carpetas una a una, borra por último también su carpeta «… (archivos sueltos)» en la
memoria.

Piensa también en la papelera, las versiones anteriores y las copias de seguridad del servidor: quien llegue a ellas
aún encuentra los expedientes antiguos. También en el equipo de escaneo quedan textos y nombres: en la carpeta de
trabajo, en la carpeta de registros, en la carpeta de «Registros antiguos», si has puesto una, y en los registros de
sesiones del agente de IA (con Claude Code, `~/.claude/projects`). Solo el usuario de escaneo debe poder abrir esas
carpetas; lo comprueba la [comprobación de permisos](#la-comprobación-de-permisos). Con opencode, mira tú mismo los
registros: la comprobación no sabe dónde están.

### 2. Carpetas y permisos

Crea en el servidor de archivos una carpeta principal, y en ella una carpeta para los documentos y, al lado, otra
para la memoria:

```
Contabilidad/
  Documentos/     se lee
  Memoria/        aquí escribe vbkb
```

La memoria no puede estar **dentro** de la carpeta que se lee; la instalación lo rechaza.

- **Carpeta principal:** acceso solo para el grupo del departamento y el usuario de escaneo. El usuario de escaneo es
  el mismo para todas las áreas; necesita permiso de lectura en los documentos y de escritura en la memoria.
- **Quien puede ver varias áreas**, por ejemplo la dirección, recibe permiso de lectura en cada una de esas memorias y
  en los documentos correspondientes.
- **Carpeta de trabajo, carpeta de registros, carpeta de la configuración y archivo de contraseñas:** propios de cada
  área, en el disco del equipo de escaneo, solo para el usuario de escaneo. En la carpeta de trabajo están los textos
  de todos los documentos. La comprobación de permisos no mira la configuración ni el archivo de contraseñas. Linux:
  `chmod 700 <carpeta>`; Windows: desactiva la herencia y quita a los demás usuarios. Si has puesto una carpeta propia
  para «Registros antiguos», vale para ella lo mismo que para la carpeta de registros.
- **Buzón**, si lo has sacado de la memoria: una carpeta propia por área, que solo pueda abrir quien también puede
  abrir la memoria. Contiene valores de los documentos. La comprobación de permisos compara las dos.
- **Equipo de escaneo con Linux:** la memoria necesita un montaje propio con permiso de escritura. Para que otros
  usuarios del equipo no puedan leerla, añade a los dos montajes `file_mode=0600,dir_mode=0700`
  ([anexo](#montar-un-recurso-compartido-de-windows-en-linux)).

Pon primero los permisos y mueve después los documentos. Mira luego una subcarpeta: las carpetas movidas pueden
conservar sus permisos antiguos, más abiertos.

### 3. Configuración

Cada área tiene su propio `config.json` en una carpeta propia, por ejemplo `_Config/contabilidad/config.json`. Crea
primero esa carpeta. El primer comando crea entonces el archivo, el segundo abre su administración:

```sh
vbkb set machine.memory "<ruta de la memoria nueva>" --reason "área nueva" --config <ruta del config.json>
vbkb admin --config <ruta del config.json>
```

No copies la configuración de otra área: vendrían con ella su lista de autorizados, su archivo de contraseñas y su
buzón de correo. Cada comando a mano necesita `--config`; si no, vale para la configuración del lugar habitual
(`_Config/pipeline/config.json`, junto a la carpeta del código).

Indica la carpeta de trabajo, la carpeta de registros y las fuentes de datos del área, un archivo propio para las
contraseñas (`machine.secrets_file`) y, si no debe ser inglés, el idioma.

**IA:** los documentos van al proveedor de IA que elijas en esta configuración. Cada área cuenta su presupuesto por
separado; juntas pueden gastar, por tanto, más de lo que pone en un área. El inicio de sesión en la IA vale para todo
el usuario de escaneo, es decir, para todas las áreas.

#### Ajustes comunes

Lo que debe ser igual en todas las áreas no tienes que mantenerlo varias veces. Está una sola vez en un archivo común,
`_Config/shared.json`, y cada `config.json` remite a él con esta línea:

```json
"base": "../shared.json"
```

Un valor que esté en el `config.json` de un área tiene prioridad sobre el común. Las listas se sustituyen enteras, no
se completan.

| | Ajustes |
|---|---|
| **Comunes** | funcionamiento continuo o modo de ahorro de energía, ventana de reposo, días de reposo y festivos, horas de despertar; rutas de los programas; idioma, nombre de la empresa, servidor de correo para los avisos de avería; límites de la lectura, comprobaciones periódicas |
| **Tú decides** | estructura del expediente (solo entera), reglas de lectura, proveedor de IA y modelo, presupuesto de IA (vale por área) |
| **Siempre separados** | memoria, carpetas de trabajo y de registros, buzón, archivo de contraseñas, fuentes de datos, carpetas bloqueadas, complementos, correo y Telegram con sus listas de autorizados, destinatarios de los avisos de avería, título de la página, términos aprendidos |

Deja que lo haga el agente de IA del equipo de escaneo: crea el archivo y traslada los valores. Después basta con
«cambia esto en todas las áreas», «solo en contabilidad» o «compara las configuraciones».

A mano, un valor común se cambia con `vbkb set … --config <ruta del shared.json>`. Que la comprobación eche en falta
después la memoria y las carpetas de trabajo y de registros es correcto en este archivo. Ten en cuenta:

- **La administración** (`vbkb admin`) guarda siempre en la configuración del área. Un valor cambiado allí ya no sigue
  al común.
- **Estructura del expediente:** si en el `config.json` de un área hay un `dossier.refill` propio, sus expedientes
  terminados no se vuelven a rellenar después de un cambio común. Traslada esa entrada junto con la estructura.
- **Modo de ahorro de energía, ventana de reposo y horas de despertar:** después de un cambio, vuelve a ejecutar la
  instalación en cada área.
- **Copia de seguridad:** las copias de seguridad de la administración no incluyen el archivo común. Cópialo antes de
  cambiarlo.

### 4. Comprobar antes de leer nada

```sh
vbkb permissions --config <ruta del primero> --config <ruta del segundo>
vbkb check <ruta del config.json>
vbkb structure --config <ruta del config.json>
```

Indica siempre **todas** las áreas a la [comprobación de permisos](#la-comprobación-de-permisos): también compara si un
área lee carpetas de otra. Resuelve ahora cada infracción y, donde ponga «no comprobable», míralo primero tú mismo. La
comprobación no detiene nada, y lo que se ha leído una vez se queda en la memoria.

### 5. Instalación

**Linux:**

```sh
./vbkb_setup.sh --setup --area Contabilidad --config <ruta del config.json>
```

**Windows:**

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\vbkb_setup.ps1 -Setup -Area Contabilidad -Config <ruta del config.json>
```

Después empieza la lectura. El nombre puede contener letras sin tildes ni diéresis (tampoco la ñ), cifras, `_` y `-`.
Aparece al final de los servicios y las tareas (`vbkb-service-Contabilidad`). La primera área no necesita nombre.
Indica otra vez el nombre y la configuración en cada instalación posterior; si no, vale para el área sin nombre.
Si la configuración ya pertenece a otra área, el script no instala nada y te dice cuál es.

### 6. Prueba final

Solo esta prueba demuestra que el área está cerrada:

- Una persona de la empresa que no pertenece al área inicia sesión en su equipo. No debe poder abrir ni los documentos
  ni la memoria.
- Busca en la memoria de todos un caso de esta área y pregunta por él al agente de IA de allí. Ninguno de los dos debe
  encontrar contenido. Si lo encuentran, el paso 1 no está terminado.
- Con correo o Telegram: alguien que no está en la lista de autorizados pregunta y no recibe información.

### Correo y Telegram

En un área nueva, los dos están desactivados. Desde fuera no valen los permisos del servidor de archivos; allí solo
decide la lista de autorizados. Por eso, cada área necesita **un bot, un buzón de correo, un archivo de contraseñas y una
lista de autorizados propios** (`telegram.whitelist`, `mail.whitelist`). Si alguien cambia de departamento, quítalo
también de ahí.

Si el personal puede guardar archivos desde fuera, desactiva en la memoria de todos «Guardar en carpetas bloqueadas»
(`mobile_upload.blocked_folders`). Si no, también se podrá hacer en un área que esté bloqueada allí.

### En funcionamiento

- **Actualizar** vale para todas las áreas a la vez. Si un área no se puede instalar, por ejemplo porque su
  configuración no se puede leer, todas se quedan en el estado anterior.
- **Quitar un área:** en Linux, `./vbkb_setup.sh --remove --area Contabilidad`; en Windows, el script con
  `-Remove -Area Contabilidad`. Sus programas se detienen; la configuración, la memoria y las carpetas de trabajo y de
  registros se quedan. Al final, el script te indica las opciones con las que puedes volver a instalarla.
- **Bloqueado o borrado más tarde:** también entonces el expediente se queda en la memoria. Si el contenido tiene que
  desaparecer, procede como en el paso 1.
- **Nombres confidenciales:** una carpeta que el usuario de escaneo no puede abrir puede aparecer aun así con su nombre
  en el directorio de carpetas. Si el propio nombre es confidencial, bloquea la carpeta.
- **Varias memorias en un puesto de trabajo:** por ahora, los skills y el asistente de correo trabajan con una sola
  memoria.

## Funcionamiento continuo, modo de ahorro de energía

vbkb tiene dos modos de funcionamiento. Puedes cambiar en cualquier momento; lo más fácil es decirle al
agente de IA del equipo de escaneo «cambia al modo de ahorro de energía» o «cambia al funcionamiento
continuo».

| | Funcionamiento continuo (por defecto) | Modo de ahorro de energía |
|---|---|---|
| El equipo | está siempre encendido | puede dormir, vbkb lo despierta a horas fijas |
| Leer documentos nuevos y modificados | en cualquier momento; en los casos y las carpetas libres que llevan más de siete días sin cambios, una parte solo en la pasada completa diaria | en cuanto el equipo está despierto; en las carpetas sin cambios recientes, una parte solo en la pasada completa diaria |
| Trabajo pesado: llenar y actualizar expedientes, pasada completa diaria | en la ventana de reposo: de noche de 22:00 a 06:00, y todo el día los sábados y domingos | enseguida, en cuanto el equipo está despierto |
| Peticiones y preguntas desde fuera | en cualquier momento | en cuanto el equipo está despierto |

En el modo de ahorro de energía, a la IA ya solo la frenan el presupuesto o la suscripción y, si lo has
puesto, un horario propio de los casos archivados. Con una suscripción de Claude, ten en cuenta que las
ventanas de la suscripción se reparten entre el equipo de escaneo y tú, y su trabajo cae entonces en tu
horario de trabajo. En cuanto el personal trabaje con la memoria, el funcionamiento continuo es la mejor
opción si tienes muchísimos documentos y cada día llega muchísimo material nuevo. Cuánto queda abierto lo
muestra `vbkb ai-run --quota-report`:

| Línea | Qué cuenta |
|---|---|
| «En curso, aún sin preparar» | casos con cambios en los últimos siete días que la IA no ha llenado nunca, y cuánto texto es; van primero |
| «Por completar» | expedientes a los que, después de llenarlos por primera vez, aún les faltan partes o en los que hay partes que se deben volver a escribir |
| «Casos archivados» | casos sin cambios en los últimos siete días: cargados, abiertos y cuándo estarán terminados más o menos; «nada abierto» significa que todos se han llenado una vez. Con una fecha límite, también dice cuántos están «solo con texto completo» |

### Cambiar al modo de ahorro de energía

El modo de ahorro de energía es un único ajuste: los siete días de la semana cuentan como día de reposo.
Ejecuta los comandos en la carpeta del código, en Windows con PowerShell y con `.\vbkb.cmd` en lugar de
`vbkb`; las comillas simples se quedan:

```sh
vbkb set times.rest_days '[0,1,2,3,4,5,6]' --reason "modo de ahorro de energía"
vbkb wake-times
```

`vbkb wake-times` muestra las horas de despertar de cada día de la semana o dice por qué no hay ninguna.
**Después vuelve a ejecutar la instalación**, porque solo ella pasa las horas de despertar al sistema
operativo. Lo mismo vale después de cada cambio posterior de las horas de despertar; si no, el equipo se
sigue despertando según el plan antiguo. Si al instalar indicaste un lugar propio para la configuración
o una hora propia para la conciliación, vuelve a indicar ambos (Linux `--config`, `--reconcile-at`;
Windows `-Config`, `-ReconcileAt`).

**Linux:**

```sh
./vbkb_setup.sh --setup
```

**Windows:**

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\vbkb_setup.ps1 -Setup
```

**Activa la suspensión automática en el sistema** si está desactivada, por ejemplo porque la quitaste
para el funcionamiento continuo. vbkb nunca pone a dormir el equipo, eso lo hace tu sistema: ajusta allí
que se duerma tras un tiempo sin uso. Sin ese ajuste se queda encendido.

- **Linux:** en los ajustes de energía del escritorio o, sin escritorio, con `IdleAction` en
  `logind.conf`.
- **Windows:** en las opciones de energía.

### Horas de despertar

Tres intervalos en horas determinan cada cuánto despierta vbkb el equipo. `0` significa no despertarlo
nunca en ese caso.

| Ajuste | Por defecto | Cuándo |
|---|---|---|
| `times.wake_every_h` | 2 | los días laborables, desde `times.wake_window_start` (8:00) hasta antes de `times.wake_window_end` (20:00) |
| `times.wake_free_day_every_h` | 2 | los días libres `times.legacy_rest_days` (sábado y domingo), a esas mismas horas |
| `times.wake_night_every_h` | 6 | cada noche en la ventana de reposo, desde las 22:00; si los casos archivados tienen un horario propio (`times.legacy_window_start`, `times.legacy_window_end`), entonces en ese |

Un intervalo se cambia, por ejemplo, con `vbkb set times.wake_every_h 4 --reason "horas de despertar"`.
Si vbkb no debe despertar nunca el equipo, pon los tres en `0`. Después vuelve a ejecutar la
instalación.

Con los valores por defecto, vbkb despierta el equipo cada día a las 4:00, 8:00, 10:00, 12:00, 14:00,
16:00, 18:00 y 22:00. El plan no tiene en cuenta los festivos. Mientras el equipo duerme, las peticiones
y las preguntas por correo o Telegram esperan; si usas las preguntas desde fuera, conviene que se
despierte de vez en cuando.

De despertarlo se encarga el sistema operativo:

- **Linux:** `vbkb-wake.timer` y `vbkb-wake.service` en `~/.config/systemd/user/`. Si la instalación
  muestra «This computer cannot be woken by vbkb», falta el derecho a despertar el equipo o un reloj
  adecuado. Todo lo demás funciona; vbkb sigue en cuanto el equipo está despierto.
- **Windows:** la tarea `vbkb-wake` en el Programador de tareas. La instalación comprueba si Windows
  puede despertar el equipo («Check of the wake timers») y no cambia nada en ello. Si muestra «off» o
  «important wake timers only», cámbialo tú: Panel de control → Opciones de energía → Cambiar la
  configuración del plan → Cambiar la configuración avanzada de energía → Suspender → Permitir
  temporizadores de reactivación → **Habilitar**, en un portátil tanto con corriente como con batería.
  Si no puede leer el ajuste («not readable»), míralo en el mismo sitio. Si muestra «Modern Standby
  (S0)», no es seguro que el equipo se despierte; la página de inicio muestra si ha funcionado.

### Seguir despierto y dormirse

En el modo de ahorro de energía, vbkb mantiene despierto el equipo mientras trabaja, tanto en Linux como
en Windows, y otros 15 minutos después de responder a una pregunta (`times.afterglow_min`), para que una
pregunta de seguimiento no tenga que esperar hasta el próximo despertar. Cuándo se duerme después lo
deciden los ajustes de energía de tu sistema.

Al despertar, vbkb sigue y recupera la conciliación nocturna. Si una fuente de datos está en un recurso
compartido de red, la conexión necesita uno o dos minutos después de despertar; la primera ronda avisa
entonces de una avería de la comprobación inicial, que se resuelve con la ronda siguiente. Los avisos de
avería por correo solo llegan si la avería dura una hora.

### Volver al funcionamiento continuo

Indica solo tus días de reposo (0 = lunes a 6 = domingo), aquí sábado y domingo:

```sh
vbkb set times.rest_days '[5,6]' --reason "funcionamiento continuo"
```

Después vuelve a ejecutar la instalación como arriba; ella quita el despertar. En Linux, desactiva la
suspensión automática del sistema. En Windows, vbkb vuelve a mantener el equipo siempre despierto.

## Cambiar el agente de IA

Lo mejor es usar `vbkb ai-agent`. El comando cambia a la vez el control de costes que corresponde;
`vbkb set ai.connector …` solo cambia el agente de IA y deja el control de costes equivocado. En la
administración, usa la página «Conector de IA»: si te propone otro cálculo, cámbialo también.

## Actualizar

Dile al agente de IA del equipo de escaneo «actualiza vbkb»: primero te muestra en una ejecución de
prueba qué cambiaría y espera tu sí. O arráncalo tú mismo en la carpeta del código, primero como prueba
y después de verdad:

**Linux:**

```sh
./vbkb_setup.sh --update --dry-run
./vbkb_setup.sh --update
```

**Windows:**

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\vbkb_setup.ps1 -Update -DryRun
powershell -NoProfile -ExecutionPolicy Bypass -File .\vbkb_setup.ps1 -Update
```

El script descarga la última versión publicada. Detiene vbkb, espera hasta que no quede nada suyo
funcionando (diez minutos como máximo; si entonces aún funciona algo, se interrumpe y deja el código
como está), cambia el código y las bibliotecas, vuelve a configurar los servicios o las tareas, renueva
la documentación en la memoria y arranca vbkb de nuevo. En Linux, systemd termina lo que siga
funcionando 90 segundos después de la parada. Los extras instalados, como el reconocimiento de voz, se
quedan; lo que estaba desactivado sigue desactivado, salvo las tareas de la prueba de estructura y de la
comprobación de permisos: en ellas decide el ajuste. Tarda unos minutos. No lo interrumpas.

**Vuelta atrás:** antes del primer paso, el script lo comprueba todo; si algo no encaja, por ejemplo
porque se han cambiado archivos en la carpeta del código, no cambia nada. Si después falla un paso o
pulsas Ctrl+C, recupera por sí solo el estado anterior y dice el motivo. Si tampoco eso sale bien,
muestra los pasos para hacerlo a mano. Si la actualización se corta del todo, por ejemplo por un
reinicio, vbkb queda parado hasta que vuelvas a ejecutar la instalación (`--setup` o `-Setup`); si
tienes varias áreas, una vez por cada una, con `--area` o `-Area`. Antes, ejecuta `uv sync --frozen` en la
carpeta del código, con `--extra` para cada extra. Si tienes un lugar propio para la configuración o
una hora propia para la conciliación, vuelve a indicar ambos en la instalación (Linux `--config`, `--reconcile-at`; Windows `-Config`, `-ReconcileAt`).

**Renovar los skills.** Después dile al agente de IA del equipo de escaneo **«publish the skills»**
(publica los skills). El skill de instalación se compara primero con el código, se renueva si
hace falta y después pone todos los skills en la memoria. Los puestos de trabajo recogen los
skills nuevos en su siguiente arranque.

Python y todas las bibliotecas están fijados (`.python-version`, `uv.lock`); solo cambian con una
versión nueva.

### A mano, si el script no conoce `--update`

Si el script de instalación de tu versión no conoce `--update` o `-Update`, actualiza una vez a mano, en
la carpeta del código:

**Linux:**

```sh
git pull
uv sync --frozen
./vbkb_setup.sh --setup
```

**Windows:**

```powershell
git pull
uv sync --frozen
powershell -NoProfile -ExecutionPolicy Bypass -File .\vbkb_setup.ps1 -Setup
```

Si instalaste extras, como el reconocimiento de voz con `--extra telegram`, vuelve a nombrarlos:
`uv sync --frozen --extra telegram`. Si no, `uv sync --frozen` los quita.

La instalación sustituye los servicios o las tareas programadas y renueva la documentación en la
memoria. **No** reinicia lo que ya está funcionando; eso sigue con el código antiguo hasta que lo
reinicies:

**Linux:** `systemctl --user restart vbkb-service.service vbkb-ai.service` (la conciliación arranca
de nuevo cada noche).

**Windows** (PowerShell, como el usuario que configuró las tareas):

```powershell
Stop-ScheduledTask -TaskName 'vbkb-service'
Stop-ScheduledTask -TaskName 'vbkb-ai'
Start-ScheduledTask -TaskName 'vbkb-service'
Start-ScheduledTask -TaskName 'vbkb-ai'
```

Entre las líneas de parar y las de arrancar, comprueba en el Administrador de tareas que no quede
ningún `python.exe` de vbkb funcionando, y termínalo allí si queda alguno.

**Actualizar desde 0.8.0:** hasta 0.8.0 las tareas se llamaban `Wissensdatenbank Dauerbetrieb`,
`Wissensdatenbank KI` y `Wissensdatenbank Abgleich`. La instalación las quita y configura en su
lugar `vbkb-service`, `vbkb-ai` y `vbkb-reconcile`. Lo que arrancaron las tareas antiguas sigue
funcionando: sáltate las dos líneas de parar, termina el `python.exe` de vbkb en el
Administrador de tareas y luego ejecuta las dos líneas de arrancar.

Al final, renueva los skills como arriba.

## Trasladar el equipo de escaneo

**La carpeta de registros tiene que ir también.** Solo allí consta qué ha leído la IA de cada documento. Si
falta en el equipo nuevo, la instalación crea una vacía sin avisarte, y la IA vuelve a leer los documentos de
todos los expedientes terminados. Eso consume cuota de IA.

1. **Detén primero el equipo antiguo** y no vuelvas a arrancar vbkb en él; dos equipos de escaneo no se dan
   cuenta el uno del otro. Quita el funcionamiento continuo en la carpeta del código (Linux
   `./vbkb_setup.sh --remove`, Windows el script de la Parte 1 con `-Remove` en lugar de `-Setup`); con
   varias áreas, para cada una. Eso detiene también los programas en marcha. Si en Windows el script nombra
   algo que sigue funcionando, termínalo en el Administrador de tareas.
2. **Copia al equipo nuevo**, antes de instalar nada allí: la carpeta de registros, la carpeta de
   configuración `_Config` y el archivo con las contraseñas. Llévate también la carpeta de trabajo; si no, el
   equipo de escaneo vuelve a leer todos los casos. Copia la memoria solo si está en el equipo antiguo.
3. **Instala el equipo nuevo** como en la Parte 1. Dile enseguida al agente de IA que el equipo de escaneo se
   ha trasladado y dónde están las carpetas copiadas. Estas rutas tienen que estar en la configuración antes
   de que arranques el funcionamiento continuo.

Si después la memoria está en otro lugar, di otra vez «instala este puesto de trabajo» en cada puesto de
trabajo e indica la ruta nueva.

## Trasladar el servidor de archivos

Si tus documentos pasan a otro servidor, planifica el traslado a mano. **Conserva el servidor antiguo hasta
que todo funcione con el nuevo.**

1. **Pon al día la lista de bloqueos** (página «Fuentes de datos», «Carpetas bloqueadas»). Las carpetas que
   han cambiado de nombre o de lugar desde que las bloqueaste, o que solo están registradas con su
   identificador, el equipo de escaneo no las reconoce en el lugar nuevo y las leería.
2. **Copia con las fechas de modificación de las carpetas**, mientras nadie trabaje en ellas: en Linux con
   `rsync -a`, en Windows con `robocopy <antiguo> <nuevo> /E /DCOPY:DAT`, no con `xcopy`. Los permisos de
   acceso los configuras tú mismo en el servidor nuevo.
3. **Cambia la ruta**: página «Fuentes de datos», «Unidades en este equipo». Los nombres y la organización de
   las carpetas que hay debajo se quedan igual.
4. **Espera una noche antes de que alguien vuelva a trabajar en las carpetas.** Durante esa noche, el equipo
   de escaneo memoriza las carpetas en el lugar nuevo.

Si no copias las fechas o se vuelve a trabajar demasiado pronto, puede que algunos casos reciban un
expediente nuevo y vacío. Tus notas siguen entonces en el antiguo.

Si la ruta también ha cambiado en los puestos de trabajo, di allí otra vez «instala este puesto de trabajo».

## Comandos del día a día

| Comando | Qué hace |
|---|---|
| `vbkb admin` | Abrir la administración en el navegador |
| `vbkb check` | Comprueba la configuración, los complementos, el conector de IA, los programas y los lugares; no cambia nada |
| `vbkb structure` | La prueba de estructura: antes de la primera lectura o después de reorganizar tus carpetas, muestra qué faltaría o se leería mal. Solo lee nombres; el informe completo está en la carpeta de trabajo (`--report <archivo>`: en otro lugar) |
| `vbkb permissions` | La comprobación de permisos: muestra quién puede abrir la memoria, pero no el original. Con varias áreas, indica cada una con `--config <archivo>`; el informe está en la carpeta de registros de la primera |
| `vbkb run --case <n.º>` / `--sweep` / `--poll` | Leer a mano: un caso, todos, o solo lo nuevo y lo cambiado |
| `vbkb ai-run --once` / `--quota-report` | Una ronda de IA / mostrar el presupuesto o la cuota |
| `vbkb ai-agent` | Elegir el agente de IA y, con opencode, el modelo (`--show`: solo mostrar) |
| `vbkb ai-quota` | Mostrar el aviso y fijar el presupuesto; con Claude Code, el freno (`--show`: solo mostrar los valores) |
| `vbkb wake-times` | Mostrar las horas de despertar del modo de ahorro de energía para cada día de la semana |
| `vbkb value <clave>` | Mostrar un valor de la configuración |
| `vbkb set <clave> <valor> --reason "…"` | Cambiar un valor de la configuración y comprobar; listas cortas de números entre comillas simples, otras listas y objetos como JSON en un archivo: `--value-file <archivo>` en lugar de `<valor>` |
| `vbkb set <clave> <valor> --preview` | Mostrar solo qué supone el cambio para los expedientes terminados, por ejemplo con una estructura nueva del expediente; no escribe nada, no hace falta un motivo |
| `vbkb test-mail` | Enviar el correo de avería de prueba a todos los destinatarios |
| `vbkb docs` | Poner la documentación en la memoria (lo hace la instalación) |

En Linux, la instalación enlaza `vbkb` en `~/.local/bin`; en Windows, `vbkb` es el archivo
`vbkb.cmd` de la carpeta del código (`.\vbkb.cmd check`). `vbkb` sin comando muestra todos los
comandos, también los de los complementos. Con varias áreas, añade `--config <archivo>` (con `vbkb check`,
solo `<archivo>`). Qué significa un ajuste y qué más se puede ajustar:
pregúntale a tu agente de IA; con el skill `vbkb-setup` tiene toda la documentación y todos los
ajustes.

# Anexo – Para técnicos

## Instalar a mano, con los datos de demostración

Si prefieres escribir tú mismo cada ajuste o quieres probar vbkb primero, instala un equipo a
mano, en unos 15 minutos. Los datos de demostración están en `demo/`: un proveedor inventado de
equipamiento de hostelería reforma la cocina de un hotel; una carpeta de proyecto con 45 archivos
(correos, ofertas, pedidos escaneados, planos, albaranes, partes de obra, facturas, fotos). Hay
algunas contradicciones puestas a propósito (código postal, número de la calle, importe del
pedido, un número de proyecto equivocado, un nombre mal escrito); el expediente debería
encontrarlas. Todas las empresas, personas, números y direcciones son inventados.

> **Los datos nuevos cuestan dinero.** La IA llena los casos con cambios en los últimos siete días en la ventana de reposo, hasta agotar el presupuesto o la suscripción. Solo los casos archivados, los que llevan más tiempo sin cambios, tienen límites propios y más estrechos. Para los datos de demostración basta un modelo gratuito.

**1. Instala los programas y el agente de IA** como en la Parte 1.

**2. Escribe la configuración.** Solo entra lo que difiere del valor por defecto. La carpeta de
configuración `_Config` está junto a la carpeta del código.

Linux, `~/vbkb/_Config/pipeline/config.json`:

```json
{
  "language": "en_gb",
  "company": { "name": "Example Engineering Ltd", "tag": "ex" },
  "machine": {
    "memory": "/home/kb/vbkb/memory",
    "work_dir": "/home/kb/vbkb/work",
    "log_folder": "/home/kb/vbkb/logs",
    "volumes": [{ "type": "Project", "path": "/home/kb/vbkb/code/demo/projects" }]
  },
  "storage": {
    "sources": [
      { "type": "Project", "number_pattern": "^(?P<number>P-\\d{4}-\\d{3})\\s+(?P<name>.*)$" }
    ]
  }
}
```

Windows, `C:\vbkb\_Config\pipeline\config.json`: lo mismo con rutas de Windows, en JSON con doble
barra invertida (`"C:\\vbkb\\memory"`, `"C:\\vbkb\\work"`, `"C:\\vbkb\\logs"`,
`"C:\\vbkb\\code\\demo\\projects"`).

Cada ajuste, con su valor por defecto y una explicación, está en
`vbkb/config/config_reference_linux.json` (Windows: `config_reference.json`).

Los comandos de abajo se ejecutan en la carpeta del código. Mientras la instalación no haya creado
el comando `vbkb`, se llama `./vbkb.sh` en Linux y `.\vbkb.cmd` en Windows.

**3. Elige el agente de IA y fija el presupuesto:**

```sh
vbkb ai-agent
vbkb ai-quota
```

`ai-agent` pregunta qué agente de IA llena los expedientes (Intro conserva opencode) y después el
modelo. `ai-quota` muestra un aviso y pregunta el presupuesto por día y por mes en dólares (Intro
conserva 2 y 20; con un modelo gratuito, escribe `-1` las dos veces) y las horas en que funciona el
trabajo pesado. El modelo a mano: `vbkb set ai_opencode.model proveedor/modelo --reason "…"`; para dar a
un solo tipo de tarea su propio modelo:
[elección del modelo](tinkerers-guide.md#test-the-model-choice-on-your-own-cases).

**4. Comprueba y ejecuta una vez:**

```sh
vbkb check
vbkb run --sweep
vbkb ai-run --once
```

`check` no cambia nada y nombra cada problema. Después de la ejecución, la memoria contiene la
página de inicio, la página del caso y el índice de documentos; después de la ronda de IA, el
expediente.

Sin una petición, la IA solo llena expedientes en la ventana de reposo, es decir, de noche de 22:00 a
06:00 y el fin de semana. Si quieres probar de día en un día laborable, convierte todos los días en días
de reposo antes de `vbkb ai-run --once` y vuelve después a `'[5,6]'`:

```sh
vbkb set times.rest_days '[0,1,2,3,4,5,6]' --reason "prueba"
```

**5. Funcionamiento continuo** como en la Parte 1. Sin `--setup` o `-Setup`, el script solo muestra
lo que haría.

## Administración sin pantalla en el equipo de escaneo

Si el equipo de escaneo no tiene pantalla o navegador, abre la administración por SSH en tu propio
equipo. Inicia sesión desde allí con un reenvío de puerto:

```sh
ssh -L 8765:127.0.0.1:8765 <usuario>@<equipo-de-escaneo>
```

En esa sesión, arranca la administración, en Windows en la carpeta del código y con `.\vbkb.cmd` en
lugar de `vbkb`:

```sh
vbkb admin --no-browser --port 8765
```

El comando muestra una dirección. Ábrela completa en el navegador de tu propio equipo; contiene una
clave que solo vale hasta que cierres la administración.

## Excluir carpetas: las reglas

Por fuente, en la configuración:

```json
"sources": [
  { "type": "Project", "number_pattern": "…",
    "exclude": ["Admin/Payroll", "*/Private", "**/Personnel", "Archive/**/Old"] }
]
```

Las rutas parten de la raíz de la unidad; `*` representa exactamente un nombre de carpeta, `**`
cualquier número de niveles; da igual mayúsculas o minúsculas; todo lo que hay debajo de una
carpeta excluida queda excluido también. `vbkb check` avisa de una entrada que no coincide con
ninguna carpeta. Para carpetas sueltas existe además `storage.blocklist`; una carpeta que esté ahí
sigue bloqueada aunque se le cambie el nombre. En la administración, ambas cosas están en la página
«Fuentes de datos» («Carpetas excluidas» y «Carpetas bloqueadas»).

Las dos valen para la lectura y para el envío de originales. Quien pregunta por un archivo bloqueado
recibe la misma respuesta que si no existiera. Si una carpeta que está debajo de un bloqueo está
registrada como fuente propia, el bloqueo no vale allí; vuelve a indicarlo en esa fuente.

## Montar un recurso compartido de Windows en Linux

Monta el recurso compartido solo para lectura, con un usuario propio:

```sh
sudo mkdir -p /mnt/projects
sudo install -m 600 /dev/null /etc/vbkb-smb.cred      # username=…, password=…, domain=…
```

Línea en `/etc/fstab` (`x-systemd.automount` monta el recurso compartido en el primer acceso y de
nuevo si se perdió):

```
//fileserver/projects  /mnt/projects  cifs  credentials=/etc/vbkb-smb.cred,ro,vers=3.1.1,sec=ntlmssp,uid=kb,gid=kb,iocharset=utf8,nofail,_netdev,x-systemd.automount  0  0
```

Después `sudo systemctl daemon-reload` y `sudo systemctl restart remote-fs.target` (o un
reinicio); la ruta de la fuente de datos es entonces `/mnt/projects`.

- **Inicio de sesión:** un usuario del dominio solo con permiso de lectura, mediante NTLMv2
  (`sec=ntlmssp`). La firma SMB, por defecto desde Windows 11 24H2 / Server 2025, funciona con el
  cliente de Linux.
- **NTLM bloqueado:** Windows Server 2025 puede bloquear NTLM para SMB. Entonces el equipo de
  escaneo necesita Kerberos (`sec=krb5`) y una entrada en Active Directory; configúralo con quien
  lleve tu dominio.
- `iocharset=utf8` mantiene intactas las diéresis y otros caracteres especiales en los nombres de
  archivo.
- **Memoria en el servidor:** una línea propia solo para esa carpeta, sin `ro` y con un punto de montaje
  propio. Allí el usuario necesita permiso de escritura.
- **Comprobación de permisos:** necesita el programa `getcifsacl` (paquete `cifs-utils`).
