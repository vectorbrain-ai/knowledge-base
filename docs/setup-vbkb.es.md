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
vbkb la llena. No pongas nunca la memoria ni la carpeta de logs debajo de una carpeta del servidor
de archivos: el equipo de escaneo se leería a sí mismo. La carpeta de trabajo y la de logs van en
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
("Montar un recurso compartido de Windows en Linux").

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
opencode.ai/docs, sección "CLI", y haz clic en **x64** en la línea "Windows"
(`opencode-windows-x64.zip`; "ARM64" para procesadores ARM, "x64 (baseline)" para procesadores
antiguos sin AVX2). Descomprímelo en una carpeta propia (por ejemplo `C:\vbkb\opencode`) y añade
esa carpeta al `PATH` (menú Inicio: "Editar las variables de entorno de esta cuenta" → `Path` →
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
dólares si no pones otros durante la instalación. Cuenta lo que opencode comunica después de cada
ejecución, así que una ejecución puede pasarse, y un modelo de pago cuyo precio opencode no conoce
cuenta como 0. **Con una clave de API de pago, pon además un saldo prepagado o un límite mensual
en tu proveedor.** Detalles: [presupuesto de IA](tinkerers-guide.md#ai-budget).

### Claude Code con suscripción de Claude

Instala Claude Code e inicia sesión con tu suscripción en el equipo de escaneo. Durante la
instalación elige "Claude Code — with a Claude subscription"; el freno mantiene el trabajo pesado
dentro de las ventanas de tu suscripción ([cupo de IA](tinkerers-guide.md#ai-quota-the-brake)).

## Instalación con tu agente de IA

Arranca tu agente de IA y dile dónde está el skill de instalación:

> **"Ejecuta el skill de la carpeta `~/vbkb/code/skills/vbkb-setup`."**
> (Windows: `C:\vbkb\code\skills\vbkb-setup`)

No copias nada: el agente de IA lee el skill allí y, al final de la instalación, lo pone él mismo
en su carpeta de skills. Repasa contigo:

- las **fuentes de datos** (tantas unidades y carpetas como quieras) y qué carpetas de ellas no se
  deben leer nunca (expedientes de personal, nóminas, asuntos privados);
- la **memoria**, la carpeta de trabajo y la de logs;
- las **funciones** y los complementos que quieras;
- el **agente de IA**, el modelo y el presupuesto. Para ello te pide que ejecutes tú mismo dos
  comandos en el terminal (`vbkb ai-agent`, `vbkb ai-quota`), porque allí hacen sus propias
  preguntas.

Después escribe los ajustes, hace la primera ejecución y pone en la memoria (carpeta `Skills`) los
skills para los puestos de trabajo y una plantilla para su instalación. Pregúntale sin problema por
el camino qué significa un ajuste o qué te recomienda.

**Los recursos compartidos de red reciben una letra de unidad (Windows).** Claude Code pregunta
antes de cada lectura de una ruta `\\servidor\recurso`, y las sesiones de IA del equipo de escaneo
no pueden responder a esa pregunta. Por eso la instalación da una letra de unidad a cada lugar con
el que trabaja el agente de IA: una que ya apunte allí; si no, conecta el recurso (solo con tu sí)
y pone un acceso directo `vbkb - connect X` en la carpeta de inicio, que vuelve a conectar la
unidad en cada inicio de sesión. Si la letra ya la ocupa otro recurso compartido, la instalación
se detiene.

## Funcionamiento continuo

Al final, el agente de IA te pide que arranques tú mismo el funcionamiento continuo en la carpeta
del código. Las preguntas sobre el agente de IA y el presupuesto vuelven a salir; Intro conserva
cada valor.

### Linux

```sh
./vbkb_setup.sh --setup
```

Esto escribe y arranca las unidades de usuario de systemd (servicio y proceso de IA cada
15 minutos, conciliación cada noche a las 04:30) y enlaza el comando `vbkb` en `~/.local/bin`.
Termina con un error mientras linger esté desactivado. Estado:
`systemctl --user list-timers 'vbkb-*'`; para quitarlo otra vez, `--remove`.

### Windows

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\vbkb_setup.ps1 -Setup
```

Esto configura en el Programador de tareas el servicio, el proceso de IA y la conciliación
nocturna. Las tareas solo funcionan mientras haya iniciado sesión el usuario que las configuró
(sin contraseña guardada, sin derechos de administrador). Deja ese usuario con la sesión iniciada
en el equipo de escaneo (bloquea la pantalla, no cierres la sesión) y vuelve a iniciar sesión
después de cada reinicio; hasta entonces no funciona nada.

# Parte 2 – Cada puesto de trabajo

## Qué necesitas

- El **agente de IA**, instalado como en el equipo de escaneo ("Instalar el agente de IA"). En un
  puesto de trabajo no hay `vbkb`: con opencode, eliges el modelo en el propio opencode
  (`/models`).
- **Acceso a la memoria** y a cada fuente de datos. Las letras de unidad pueden ser distintas de
  las del equipo de escaneo; los recursos compartidos de red también reciben aquí una letra de
  unidad.
- Un **equipo de escaneo ya instalado**: ha puesto en la memoria el skill de instalación para los
  puestos de trabajo.

## Instalación con tu agente de IA

El equipo de escaneo ha puesto el skill de instalación en la memoria. Arranca tu agente de IA y
dile, con la ruta de la memoria en este ordenador:

> **"Ejecuta el skill de la carpeta `<memoria>/Skills/vbkb-setup` e instala este puesto de trabajo."**

Te pregunta dónde están en este ordenador la memoria y cada fuente de datos y si ya tienes una
memoria propia, y crea las carpetas `Input`, `Output`, `Scripts` y `Temp`.

A partir de ahí, los skills llegan solos desde la memoria: opencode los lee directamente de allí
en cada arranque, Claude Code los recoge mediante la sincronización en cada arranque, incluido el
propio skill de instalación.

## Equipo de escaneo y puesto de trabajo en un solo ordenador

Se puede: instala primero el equipo de escaneo y después el puesto de trabajo en el mismo
ordenador. Si el ordenador debe dormir por la noche, lee en la Parte 3 "Funcionamiento continuo,
modo de ahorro de energía".

# Parte 3 – En funcionamiento

## Añadir una fuente de datos

Díselo al agente de IA del equipo de escaneo, por ejemplo "incluye también la carpeta de ofertas".
Registra la fuente y vuelve a publicar los skills. Después di otra vez "instala este puesto de
trabajo" en cada puesto de trabajo; solo pregunta por la ruta de la nueva fuente.

## Excluir carpetas

Los expedientes de personal, las nóminas y otras carpetas privadas no deberían leerse nunca. Dile
al agente de IA del equipo de escaneo qué carpetas se quedan fuera, por ejemplo "no leas nunca la
carpeta Personal". Las reglas que hay detrás están en el anexo ("Excluir carpetas: las reglas").

## Funcionamiento continuo, modo de ahorro de energía

vbkb arranca en **funcionamiento continuo**. Al principio lee todo tu fondo existente, y la IA
llena cada expediente por primera vez. vbkb deja este trabajo pesado para la ventana de reposo:
por la noche de 22:00 a 04:00, y todo el día los sábados y domingos. Deja el ordenador encendido
durante ese tiempo.

Cuando el fondo esté procesado, vbkb asume de paso lo que llega cada día. Entonces puedes pasar al
**modo de ahorro de energía**: cada día cuenta como día de reposo, vbkb lo procesa todo enseguida
y el ordenador puede dormir por la noche. Si la primera lectura ha terminado te lo muestra

```sh
vbkb ai-run --quota-report
```

en la línea "Fondo existente": pone "nada abierto". Para cambiar:

```sh
vbkb set times.rest_days '[0,1,2,3,4,5,6]' --reason "modo de ahorro de energía"
```

En Windows, `.\vbkb.cmd` en lugar de `vbkb`, con las mismas comillas simples. Para volver al
funcionamiento continuo, `'[5,6]'`. Entonces el único freno que queda es el presupuesto. Con una
suscripción de Claude, ten en cuenta que el equipo de escaneo y tú compartís las ventanas de la
suscripción, y el trabajo del equipo de escaneo cae entonces en tu horario de trabajo. Con un
fondo muy grande y muchísimo material nuevo cada día, quédate en el funcionamiento continuo.

**Linux:** vbkb no mantiene despierto el ordenador; mandan los ajustes de energía de tu sistema.
Cuando el ordenador duerme, vbkb descansa y sigue al despertar; recupera la conciliación nocturna.
Si una fuente de datos está en un recurso compartido de red, la conexión necesita uno o dos minutos
después de despertar; la primera ronda avisa entonces de una avería de la comprobación inicial,
que se resuelve con la ronda siguiente. Los correos de avería solo llegan si la avería dura una
hora.

**Windows, carencia conocida:** mientras funcionen el servicio y el proceso de IA, vbkb mantiene
despierto el ordenador; la suspensión automática por inactividad no funciona. Suspende el
ordenador a mano (Inicio → Inicio/Apagado → Suspender); al despertar, vbkb sigue y recupera la
conciliación nocturna. Se corregirá en una de las próximas versiones.

## Cambiar el agente de IA

Solo con `vbkb ai-agent`. El comando cambia a la vez el control de costes que corresponde;
`vbkb set ai.connector …` solo cambia el agente de IA y deja el control de costes equivocado.

## Actualizar

En la carpeta del código del equipo de escaneo:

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

**Renovar los skills.** Dile al agente de IA del equipo de escaneo **"publish the skills"**
(publica los skills). El skill de instalación se compara primero con el código, se renueva si
hace falta y después pone todos los skills en la memoria. Los puestos de trabajo recogen los
skills nuevos en su siguiente arranque.

Python y todas las bibliotecas están fijados (`.python-version`, `uv.lock`); solo cambian con una
versión nueva.

## Comandos del día a día

| Comando | Qué hace |
|---|---|
| `vbkb check` | Comprueba la configuración, los complementos, el conector de IA, los programas y los lugares; no cambia nada |
| `vbkb run --case <n.º>` / `--sweep` / `--poll` | Leer a mano: un caso, todos, o solo lo nuevo y lo cambiado |
| `vbkb ai-run --once` / `--quota-report` | Una ronda de IA / mostrar el presupuesto o el cupo |
| `vbkb ai-agent` | Elegir el agente de IA y, con opencode, el modelo (`--show`: solo mostrar) |
| `vbkb ai-quota` | Mostrar el aviso y fijar el presupuesto; con Claude Code, el freno (`--show`: solo mostrar los valores) |
| `vbkb value <clave>` | Mostrar un valor de la configuración |
| `vbkb set <clave> <valor> --reason "…"` | Cambiar un valor de la configuración y comprobar; listas y objetos como JSON en un archivo: `--value-file <archivo>` en lugar de `<valor>` |
| `vbkb test-mail` | Enviar el correo de avería de prueba a todos los destinatarios |
| `vbkb docs` | Poner la documentación en la memoria (lo hace la instalación) |

En Linux, la instalación enlaza `vbkb` en `~/.local/bin`; en Windows, `vbkb` es el archivo
`vbkb.cmd` de la carpeta del código (`.\vbkb.cmd check`). `vbkb` sin comando muestra todos los
comandos, también los de los complementos. Qué significa un ajuste y qué más se puede ajustar:
pregúntale a tu agente de IA; con el skill `vbkb-setup` tiene toda la documentación y todos los
ajustes.

# Anexo – Para técnicos

## Instalar a mano, con los datos de demostración

Si prefieres escribir tú mismo cada ajuste o quieres probar vbkb primero, instala un ordenador a
mano, en unos 15 minutos. Los datos de demostración están en `demo/`: un proveedor inventado de
equipamiento de hostelería reforma la cocina de un hotel; una carpeta de proyecto con 45 archivos
(correos, ofertas, pedidos escaneados, planos, albaranes, partes de obra, facturas, fotos). Hay
algunas contradicciones puestas a propósito (código postal, número de la calle, importe del
pedido, un número de proyecto equivocado, un nombre mal escrito); el expediente debería
encontrarlas. Todas las empresas, personas, números y direcciones son inventados.

> **Los datos nuevos cuestan dinero.** La carga inicial de cada caso nuevo pasa por el presupuesto
> como el fondo existente (franja horaria y límites), pero va primero. Las preguntas del personal
> y las actualizaciones siempre funcionan, hasta el presupuesto completo. Para los datos de
> demostración basta un modelo gratuito.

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
conserva 2 y 20) y las horas en que funciona el trabajo pesado. El modelo a mano:
`vbkb set ai_opencode.model proveedor/modelo --reason "…"`; para dar a un solo tipo de tarea su
propio modelo: [elección del modelo](tinkerers-guide.md#test-the-model-choice-on-your-own-cases).

**4. Comprueba y ejecuta una vez:**

```sh
vbkb check
vbkb run --sweep
vbkb ai-run --once
```

`check` no cambia nada y nombra cada problema. Después de la ejecución, la memoria contiene la
página de inicio, la página del proyecto y el índice de documentos; después de la ronda de IA, el
expediente.

**5. Funcionamiento continuo** como en la Parte 1. Sin `--setup` o `-Setup`, el script solo muestra
lo que haría.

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
sigue bloqueada aunque se le cambie el nombre.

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
