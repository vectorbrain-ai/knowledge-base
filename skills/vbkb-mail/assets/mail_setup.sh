#!/bin/sh
# Sets up the mail assistant for Thunderbird under Linux, without root; the sibling of
# mail_setup.ps1. Starting it again renews the program. Exit code 0: done, 1: failed, with the
# reason, 2: wrong call.
#
#   --target FOLDER   instead of ~/vbkb-mail, for tests; then nothing is entered for Thunderbird
#   --python FILE     Python 3.14 to use instead of searching for one
#   --no-register     no entry for Thunderbird
#   --remove          removes program, add-on file and entry; mails, answers, settings and the
#                     mail memory stay
#
# Nothing is written next to this script: it lies in a skill folder that gets synced.

set -u

assets=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd) || exit 1
name=de.vectorbrain.vbkb_mail
entry=$HOME/.mozilla/native-messaging-hosts/$name.json
target=$HOME/vbkb-mail
given_python=
register=yes
remove=

while [ $# -gt 0 ]; do
    case $1 in
        --target)
            case ${2:-} in
                '' | -*) echo "--target needs a folder" >&2; exit 2 ;;
                /*) target=$2 ;;
                *) target=$PWD/$2 ;;
            esac
            register=
            shift
            ;;
        --python)
            given_python=${2:-}
            [ -n "$given_python" ] || { echo "--python needs a file" >&2; exit 2; }
            shift
            ;;
        --no-register) register= ;;
        --remove) remove=yes ;;
        *) echo "unknown switch: $1" >&2; exit 2 ;;
    esac
    shift
done

program=$target/program
helper=$program/helper
add_on=$target/vbkb-mail.xpi

case ${LC_ALL:-${LC_MESSAGES:-${LANG:-}}} in
    de*)
        DONE='Fertig. So geht es in Thunderbird weiter:
  1. Rechts oben auf die drei Striche klicken, dann auf „Add-ons und Themes“.
  2. Auf das Zahnrad klicken und „Add-on aus Datei installieren…“ wählen.
  3. Diese Datei auswählen:'
        NOT_REGISTERED='In Thunderbird nicht eingetragen (Testlauf).'
        REMOVED='Fertig. Der Mailassistent ist ausgetragen.
Das Add-on entfernen Sie in Thunderbird unter „Add-ons und Themes“.
Mails, Antworten, Einstellungen und Mail-Gedächtnis sind noch da:'
        FAILED='Das hat nicht geklappt:'
        FILE_MISSING='Bitte den Ordner vollständig kopieren. Es fehlt'
        NOT_WRITTEN='Nicht geschrieben:'
        GETTING_PYTHON='Der Mailassistent braucht Python 3.14. Es wird jetzt mit uv (astral.sh) für Ihr Konto installiert.
Das kann ein paar Minuten dauern.'
        WRONG_PYTHON='Das ist kein Python 3.14:'
        NO_PYTHON='Python 3.14 ließ sich nicht installieren.
Bitte die Internetverbindung prüfen und die Einrichtung noch einmal starten.'
        NOT_OWN='Es wurde nichts geändert. Das gehört nicht zum Mailassistenten:'
        NOT_STARTED='Das Hilfsprogramm startet nicht.'
        ;;
    es*)
        DONE='Listo. Continúa en Thunderbird:
  1. Haz clic en las tres rayas de arriba a la derecha y luego en «Complementos y temas».
  2. Haz clic en la rueda dentada y elige «Instalar complemento desde archivo…».
  3. Selecciona este archivo:'
        NOT_REGISTERED='No registrado en Thunderbird (prueba).'
        REMOVED='Listo. El asistente de correo se ha quitado.
Quita el complemento en Thunderbird, en «Complementos y temas».
Los correos, las respuestas, los ajustes y la memoria de correo siguen ahí:'
        FAILED='No ha funcionado:'
        FILE_MISSING='Copia la carpeta completa. Falta'
        NOT_WRITTEN='No se ha escrito:'
        GETTING_PYTHON='El asistente de correo necesita Python 3.14. Se instala ahora para tu cuenta con uv (astral.sh).
Puede tardar unos minutos.'
        WRONG_PYTHON='Esto no es Python 3.14:'
        NO_PYTHON='No se ha podido instalar Python 3.14.
Comprueba la conexión a internet e inicia la instalación de nuevo.'
        NOT_OWN='No se ha cambiado nada. Esto no pertenece al asistente de correo:'
        NOT_STARTED='El programa auxiliar no se inicia.'
        ;;
    *)
        DONE='Done. Continue in Thunderbird:
  1. Click the three lines at the top right, then “Add-ons and Themes”.
  2. Click the gear and choose “Install Add-on From File…”.
  3. Select this file:'
        NOT_REGISTERED='Not registered in Thunderbird (test run).'
        REMOVED='Done. The mail assistant is removed.
Remove the add-on in Thunderbird under “Add-ons and Themes”.
Mails, answers, settings and the mail memory are still there:'
        FAILED='That did not work:'
        FILE_MISSING='Please copy the complete folder. Missing:'
        NOT_WRITTEN='Not written:'
        GETTING_PYTHON='The mail assistant needs Python 3.14. It is now installed for your account with uv (astral.sh).
This can take a few minutes.'
        WRONG_PYTHON='This is not Python 3.14:'
        NO_PYTHON='Python 3.14 could not be installed.
Please check the internet connection and start the setup again.'
        NOT_OWN='Nothing was changed. This does not belong to the mail assistant:'
        NOT_STARTED='The helper does not start.'
        ;;
esac

fail() {
    rm -rf "$helper.new" "$add_on.new"
    printf '%s %s\n' "$FAILED" "$1"
    exit 1
}

resolve_python() {
    # Full path of the interpreter if it is Python 3.14; of the base one, not of a venv.
    "$1" -I -X utf8 -c 'import sys
sys.version_info[:2] == (3, 14) or sys.exit(1)
sys.stdout.write(sys._base_executable)' 2>/dev/null
}

uv_python() {
    found=$("$1" python find --no-project --system 3.14 2>/dev/null) && resolve_python "$found"
}

find_uv() {
    # The installer of uv puts it there; a running shell does not have that on its PATH yet.
    command -v uv || { [ -x "$HOME/.local/bin/uv" ] && echo "$HOME/.local/bin/uv"; }
}

get_python() {
    # Sets `python`.
    if [ -n "$given_python" ]; then
        python=$(resolve_python "$given_python") || fail "$WRONG_PYTHON $given_python"
        return
    fi
    for candidate in python3.14 python3; do
        python=$(resolve_python "$candidate") && return
    done
    uv=$(find_uv) && python=$(uv_python "$uv") && return
    echo "$GETTING_PYTHON"
    if [ -z "$uv" ]; then
        if command -v curl >/dev/null; then
            curl -LsSf https://astral.sh/uv/install.sh | sh
        else
            wget -qO- https://astral.sh/uv/install.sh | sh
        fi
        uv=$(find_uv) || fail "$NO_PYTHON"
    fi
    "$uv" python install 3.14
    python=$(uv_python "$uv") || fail "$NO_PYTHON"
}

write_swapped() {
    # Standard input to the file $1, never half written.
    { cat > "$1.new" && mv -f "$1.new" "$1"; } || fail "$NOT_WRITTEN $1"
}

set_up() {
    # A run broken off in the middle of the swap: the old copy is the only good one.
    if [ -d "$helper.old" ] && [ ! -d "$helper" ]; then
        mv "$helper.old" "$helper" || fail "$NOT_WRITTEN $helper"
    fi
    for file in helper/__main__.py thunderbird/manifest.json; do
        [ -f "$assets/$file" ] || fail "$FILE_MISSING $assets/$file"
    done
    get_python
    mkdir -p "$program" || fail "$NOT_WRITTEN $program"
    rm -rf "$helper.new" "$helper.old"

    # Until the swap the old state stays; if something fails after it, the next run completes it.
    reason=$(cp -R "$assets/helper" "$helper.new" 2>&1) || fail "$reason"
    reason=$(VBKB_MAIL_HOME=$target "$python" -I -B -X utf8 "$helper.new" check 2>&1) ||
        fail "$NOT_STARTED
$reason"
    reason=$("$python" -I -c 'import os, sys, zipfile
source, target = sys.argv[1:]
with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as add_on:
    for folder, _, names in os.walk(source):
        for name in names:
            path = os.path.join(folder, name)
            add_on.write(path, os.path.relpath(path, source))' \
        "$assets/thunderbird" "$add_on.new" 2>&1) || fail "$reason"
    # Python writes the JSON: the path must be absolute and may contain any character.
    manifest=$("$python" -I -c 'import json, sys
name, path = sys.argv[1:]
print(json.dumps({"name": name, "description": "Mail assistant", "path": path, "type": "stdio",
                  "allowed_extensions": ["vbkb-mail@vectorbrain.de"]}, indent=2))' \
        "$name" "$program/start.sh" 2>&1) || fail "$manifest"

    if [ -d "$helper" ]; then
        mv "$helper" "$helper.old" || fail "$NOT_WRITTEN $helper"
    fi
    if ! mv "$helper.new" "$helper"; then
        [ -d "$helper.old" ] && mv "$helper.old" "$helper"
        fail "$NOT_WRITTEN $helper"
    fi
    echo "$python" | write_swapped "$program/python.txt" || exit 1
    write_swapped "$program/start.sh" << 'END'
#!/bin/sh
here=$(dirname -- "$0")
exec "$(cat "$here/python.txt")" -I -X utf8 "$here/helper"
END
    chmod +x "$program/start.sh" || fail "$NOT_WRITTEN $program/start.sh"
    printf '%s\n' "$manifest" | write_swapped "$program/$name.json" || exit 1
    mv -f "$add_on.new" "$add_on" || fail "$NOT_WRITTEN $add_on"
    if [ -n "$register" ]; then
        mkdir -p "$(dirname -- "$entry")" || fail "$NOT_WRITTEN $entry"
        write_swapped "$entry" < "$program/$name.json"
    fi
    rm -rf "$helper.old"

    printf '%s\n     %s\n' "$DONE" "$add_on"
    [ -n "$register" ] || echo "$NOT_REGISTERED"
}

own_program() {
    # Empty or without a finished helper: a first run that was broken off.
    [ -z "$(ls -A "$program")" ] || [ -e "$program/$name.json" ] ||
        [ -d "$helper/vbkb_mail" ] || [ -d "$helper.new" ] ||
        [ -d "$helper.old/vbkb_mail" ]
}

take_out() {
    if [ -n "$register" ]; then
        rm -f "$entry" || fail "$NOT_WRITTEN $entry"
    fi
    rm -rf "$program" "$add_on" || fail "$NOT_WRITTEN $target"
    printf '%s\n  %s\n' "$REMOVED" "$target"
}

# Not `fail`: that deletes leftovers of the setup, and here they could be someone else's files.
if [ -e "$program" ] && ! own_program; then
    printf '%s %s\n' "$FAILED" "$NOT_OWN $program"
    exit 1
fi
if [ -n "$remove" ]; then
    take_out
else
    set_up
fi
