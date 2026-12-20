#!/usr/bin/env bash
# Setup path of the scan machine under Linux, in one place: systemd user units (service, AI
# process, nightly reconcile), the command vbkb as a link, waiting for the memory, start log, docs
# into the memory, check of the locations and reset of the config folder. Asks vbkb ai-agent and
# vbkb ai-quota first.
#
# The program itself does not know systemd: it is started and ends. Everything that starts it
# from outside is here. Switches and exit codes: vbkb_setup.sh --help. The script contains only
# ASCII characters, like its Windows sibling vbkb_setup.ps1.

set -u

SELF=$(readlink -f "$0")
CODE=$(dirname "$SELF")
STARTER=$CODE/vbkb.sh
UNIT_DIR=${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user
LINK_DIR=$HOME/.local/bin
LINK=$LINK_DIR/vbkb
DEFAULT_LOG_DIR=$HOME/vbkb-logs
TICK_MINUTES=15
NETWORK_TYPES=" cifs smb3 nfs nfs4 "

KINDS=(service ai reconcile)
TIMERS=(vbkb-service.timer vbkb-ai.timer vbkb-reconcile.timer)
UNIT_FILES=(vbkb-service.service vbkb-service.timer vbkb-ai.service vbkb-ai.timer
    vbkb-reconcile.service vbkb-reconcile.timer)
declare -A COMMANDS=([service]=service [ai]=ai-run [reconcile]=reconcile)
declare -A START_LOGS=([service]=_service_start.log [ai]=_ai_start.log
    [reconcile]=_reconcile.log)
declare -A TITLES=([service]="service" [ai]="AI process" [reconcile]="nightly reconcile")

usage() {
    cat <<'EOF'
vbkb_setup.sh - setup path of the scan machine under Linux (systemd user units).

Without a switch the script shows the units it would set up and checks the locations; it
changes nothing. Before anything else, without a switch and with --setup, it calls vbkb ai-agent
and then vbkb ai-quota (with --setup they ask, otherwise they only show); if one fails, nothing is
set up.

  --setup               checks the locations, creates the log folder if it is missing, writes
                        the three units (service and timer each), links the command vbkb in
                        ~/.local/bin, enables the timers and puts the docs into the memory
                        (vbkb docs). Ends with an error while linger is off. On a package update
                        run it again: the units are replaced, the docs renewed completely; a
                        running service or AI process is not restarted (docs/setup-vbkb.md,
                        Updating).
  --setup --dry-run     like --setup, but the units only as text; none is written, no link.
  --remove [--dry-run]  switches the timers off; unit files and link are renamed to
                        *.removed-YYYY-MM-DD, never deleted.
  --reconcile-at HH:MM  time of the reconcile, default 04:30.
  --config FILE         config at this location instead of in the config folder next to the
                        program; the units pass it on.
  --reset config --config-folder PLACE [--machine-type scan]
                        brings back the delivered state of the config folder from
                        PLACE.delivered next to it; the previous one is renamed
                        (PLACE.YYYY-MM-DD, then -2, -3), never deleted.
  --run service|ai|reconcile
                        this is how the units start the program; not needed by hand.
  --wait-seconds N      how long the start of service and ai waits for the memory,
                        default 600.

Exit code: 0 fine; 1 message or abort (when starting: the exit code of the program);
2 wrong call.
EOF
}


# --- General -------------------------------------------------------------------------------------

finish() {
    # finish TEXT... CODE: the words of the text in one line, then the exit code.
    local code=${*: -1}
    local -a words=("${@:1:$#-1}")
    printf '%s\n' "${words[*]}"
    exit "$code"
}

wrong_call() {
    finish "Wrong call: $1 See vbkb_setup.sh --help." 2
}

trim() {
    local text=$1
    text=${text#"${text%%[![:space:]]*}"}
    text=${text%"${text##*[![:space:]]}"}
    printf '%s' "$text"
}

indent() {
    local line
    while IFS= read -r line || [[ -n $line ]]; do
        printf '    %s\n' "$line"
    done
}

free_name() {
    # The name itself if nothing lies there, otherwise NAME-2, NAME-3 ...
    local name=$1 counter=1
    while [[ -e $name || -L $name ]]; do
        counter=$((counter + 1))
        name=$1-$counter
    done
    printf '%s' "$name"
}

json_unescape() {
    local rest=$1 out="" char bs=\\
    while [[ $rest == *"$bs"* ]]; do
        out+=${rest%%"$bs"*}
        rest=${rest#*"$bs"}
        char=${rest:0:1}
        rest=${rest:1}
        case $char in
            n) out+=$'\n' ;;
            t) out+=$'\t' ;;
            *) out+=$char ;;
        esac
    done
    printf '%s' "$out$rest"
}

json_field() {
    # The text value of a key in a JSON text (first hit), unescaped; empty if there is none.
    local pattern='"'"$2"'"[[:space:]]*:[[:space:]]*"(([^"\]|\\.)*)"'
    if [[ $1 =~ $pattern ]]; then
        json_unescape "${BASH_REMATCH[1]}"
    fi
}

vbkb_value() {
    # One value of the config via vbkb value: VALUE_CODE, VALUE (text) and VALUE_ERROR (the last
    # line of the message).
    local line
    VALUE_CODE=0
    VALUE=$("$STARTER" value "$1" "${CONFIG_ARGS[@]}" 2>"$TMP/error") || VALUE_CODE=$?
    VALUE=$(trim "$VALUE")
    VALUE_ERROR=""
    while IFS= read -r line || [[ -n $line ]]; do
        line=$(trim "$line")
        if [[ -n $line ]]; then
            VALUE_ERROR=$line
        fi
    done <"$TMP/error"
}

log_line() {
    printf '%s INFO setup: %s\n' "$(date '+%Y-%m-%d %H:%M:%S,%3N')" "$2" >>"$1"
}


# --- Check of the locations ----------------------------------------------------------------------

is_under() {
    local path root
    if [[ -z $2 ]]; then
        return 1
    fi
    path=$(realpath -m -- "$1")
    root=$(realpath -m -- "$2")
    [[ $root == / || $path == "$root" || $path == "$root"/* ]]
}

filesystem_type() {
    # File system type of the mount that holds the path (of the nearest existing folder above).
    local path=$1 type
    while [[ ! -e $path && $path == */* && $path != / ]]; do
        path=$(dirname -- "$path")
    done
    type=$(findmnt -n -o FSTYPE -T "$path" 2>/dev/null)
    trim "${type%%$'\n'*}"
}

check_locations() {
    # Memory and log folder never under a volume of the file store (otherwise the scan machine
    # reads itself in); work and log folder on this machine, not on the network (locks,
    # ledger). A value that is not set reports nothing. The messages land in MESSAGES.
    local key location kind type rest object i
    local object_pattern='\{([^{}]*)\}'
    local -A values=()
    local -a kinds=() roots=()
    MESSAGES=()
    for key in memory log_folder work_dir volumes; do
        vbkb_value "machine.$key"
        if [[ $VALUE_CODE -ne 0 ]]; then
            MESSAGES=("Config not readable (vbkb value machine.$key, exit code $VALUE_CODE): $VALUE_ERROR")
            return
        fi
        values[$key]=$VALUE
    done
    rest=${values[volumes]}
    while [[ $rest =~ $object_pattern ]]; do
        object=${BASH_REMATCH[1]}
        rest=${rest#*"${BASH_REMATCH[0]}"}
        kinds+=("$(json_field "$object" type)")
        roots+=("$(json_field "$object" path)")
    done
    for key in memory log_folder; do
        location=${values[$key]}
        if [[ -z $location ]]; then
            continue
        fi
        for i in "${!roots[@]}"; do
            if is_under "$location" "${roots[$i]}"; then
                kind=${kinds[$i]}
                MESSAGES+=("machine.$key lies under the volume $kind (${roots[$i]}): $location -\
 memory and log folder belong next to the file store, never below it, otherwise the scan\
 machine reads itself in.")
            fi
        done
    done
    for key in work_dir log_folder; do
        location=${values[$key]}
        if [[ -z $location ]]; then
            continue
        fi
        type=$(filesystem_type "$location")
        if [[ -n $type && $NETWORK_TYPES == *" $type "* ]]; then
            MESSAGES+=("machine.$key lies on the network ($type): $location - work and log\
 folder belong on this machine (locks and ledger).")
        fi
    done
}


# --- Units ---------------------------------------------------------------------------------------

unit_word() {
    # One word of a command line in a unit, in double quotes; % and $ are taken literally.
    local text=$1 bs=\\
    text=${text//"$bs"/"$bs$bs"}
    text=${text//'"'/'\"'}
    text=${text//'%'/'%%'}
    text=${text//'$'/'$$'}
    printf '"%s"' "$text"
}

unit_text() {
    # A free text in a unit (path, description); % is taken literally.
    printf '%s' "${1//'%'/'%%'}"
}

service_unit() {
    local kind=$1 type=simple start
    if [[ $kind == reconcile ]]; then
        type=oneshot
    fi
    # No systemd-inhibit: without a session (linger, after a reboot) logind refuses it and the
    # unit would end before the program starts. Linux is not kept awake (processes.awake_held).
    start="$(unit_word "$SELF") --run $kind"
    if [[ -n $CONFIG ]]; then
        start+=" --config $(unit_word "$CONFIG")"
    fi
    printf '%s\n' \
        "[Unit]" \
        "Description=Knowledge base: ${TITLES[$kind]} ($(unit_text "$STARTER") ${COMMANDS[$kind]})" \
        "" \
        "[Service]" \
        "Type=$type" \
        "WorkingDirectory=$(unit_text "$CODE")" \
        "ExecStart=$start"
}

timer_unit() {
    local kind=$1
    printf '%s\n' \
        "[Unit]" \
        "Description=Knowledge base: start of the ${TITLES[$kind]}" \
        "" \
        "[Timer]"
    if [[ $kind == reconcile ]]; then
        printf '%s\n' "OnCalendar=*-*-* $RECONCILE_AT" "Persistent=true"
    else
        printf '%s\n' "OnBootSec=1min" "OnUnitActiveSec=${TICK_MINUTES}min"
    fi
    printf '%s\n' "" "[Install]" "WantedBy=timers.target"
}

show_units() {
    local kind trigger rules
    for kind in "${KINDS[@]}"; do
        if [[ $kind == reconcile ]]; then
            trigger="daily at $RECONCILE_AT"
            rules="no time limit; a missed time is made up"
        else
            trigger="1 minute after boot, then every $TICK_MINUTES minutes"
            rules="while it runs, the timer starts no second one; no time limit"
        fi
        echo "Unit vbkb-$kind (${TITLES[$kind]})"
        echo "  Trigger:  $trigger"
        echo "  Calls:    $STARTER ${COMMANDS[$kind]} (in the folder $CODE)"
        echo "  Rules:    $rules"
        echo "  $UNIT_DIR/vbkb-$kind.service:"
        service_unit "$kind" | indent
        echo "  $UNIT_DIR/vbkb-$kind.timer:"
        timer_unit "$kind" | indent
    done
}

write_units() {
    local kind
    mkdir -p -- "$UNIT_DIR" || return 1
    for kind in "${KINDS[@]}"; do
        service_unit "$kind" >"$UNIT_DIR/vbkb-$kind.service" || return 1
        timer_unit "$kind" >"$UNIT_DIR/vbkb-$kind.timer" || return 1
        echo "Unit written: $UNIT_DIR/vbkb-$kind.service, vbkb-$kind.timer"
    done
}

own_link() {
    [[ -L $LINK && $(readlink -f -- "$LINK") == "$STARTER" ]]
}

link_command() {
    # The command vbkb: a link to vbkb.sh of this code folder. Something else lying there stays.
    if own_link; then
        echo "Command vbkb: $LINK already links to $STARTER."
    elif [[ -e $LINK || -L $LINK ]]; then
        echo "$LINK exists and is not a link to $STARTER: left as it is. The command vbkb is" \
            "then the other one; call $STARTER directly or clear the place by hand."
    elif mkdir -p -- "$LINK_DIR" && ln -s -- "$STARTER" "$LINK"; then
        echo "Command vbkb: link $LINK -> $STARTER."
    else
        echo "Command vbkb: link $LINK not created; call $STARTER directly."
    fi
    case ":$PATH:" in
        *":$LINK_DIR:"* | *":$LINK_DIR/:"*) ;;
        *)
            echo "Note: $LINK_DIR is not on PATH; on Ubuntu ~/.profile adds it at the next" \
                "login. Until then call $STARTER."
            ;;
    esac
}

check_linger() {
    # Sets LINGER_MESSAGE when linger is off; the setup then ends with an error, not "Done.".
    local user linger
    user=${USER:-$(id -un)}
    linger=$(loginctl show-user "$user" -p Linger 2>/dev/null)
    linger=$(trim "${linger#Linger=}")
    LINGER_MESSAGE=""
    if [[ $linger != yes ]]; then
        LINGER_MESSAGE="Linger is off for $user: the units run only while $user is logged in.\
 Switch it on once with: sudo loginctl enable-linger $user - then vbkb check."
    fi
}

create_log_folder() {
    # The only place that creates the log folder: once in the setup path, never at a start
    # (no self-healing). A present folder stays untouched; an empty value creates nothing;
    # a trial only reports what would be created.
    vbkb_value machine.log_folder
    if [[ $VALUE_CODE -ne 0 || -z $VALUE || -d $VALUE ]]; then
        return
    fi
    if [[ $DRY_RUN -eq 1 ]]; then
        echo "Log folder would be created: $VALUE"
        return
    fi
    mkdir -p -- "$VALUE" || finish "Log folder $VALUE cannot be created." 1
    echo "Log folder created: $VALUE"
}

check_executable() {
    local file
    for file in "$SELF" "$STARTER"; do
        if [[ ! -x $file ]]; then
            echo "Note: $file is not executable; the units cannot start it. Once: chmod +x $file"
        fi
    done
}


# --- Actions -------------------------------------------------------------------------------------

ask_quota() {
    # vbkb ai-quota (only with an AI connector) with the console: it may ask. Only --setup without
    # --dry-run lets it ask; otherwise it only shows (--show).
    # Without an AI connector (ai.connector empty) there is no ai-quota: the AI is off, nothing is
    # used up. A connector that cannot be read stops the setup. The command comes from the quota
    # calculator (ai.quota); without one it does not exist, the call fails and the setup stops.
    local -a quota_args=(ai-quota)
    local code=0
    vbkb_value ai.connector
    if [[ $VALUE_CODE -ne 0 ]]; then
        finish "Nothing set up: config not readable (vbkb value ai.connector, exit code" \
            "$VALUE_CODE): $VALUE_ERROR First vbkb check, then run the setup again." 1
    fi
    if [[ -z $VALUE ]]; then
        return 0
    fi
    if [[ $SETUP -ne 1 || $DRY_RUN -eq 1 ]]; then
        quota_args+=(--show)
    fi
    "$STARTER" "${quota_args[@]}" "${CONFIG_ARGS[@]}" || code=$?
    if [[ $code -ne 0 ]]; then
        finish "Nothing set up: vbkb ai-quota ended with exit code $code. First vbkb check," \
            "then finish vbkb ai-quota and run the setup again." 1
    fi
}

ask_agent() {
    # vbkb ai-agent before ai-quota, with the console: it may ask which AI agent fills the
    # dossiers. Only --setup without --dry-run lets it ask; otherwise it only shows (--show).
    # It writes ai.connector (and ai.quota), so it runs before the connector is read.
    local -a agent_args=(ai-agent)
    local code=0
    if [[ $SETUP -ne 1 || $DRY_RUN -eq 1 ]]; then
        agent_args+=(--show)
    fi
    "$STARTER" "${agent_args[@]}" "${CONFIG_ARGS[@]}" || code=$?
    if [[ $code -ne 0 ]]; then
        finish "Nothing set up: vbkb ai-agent ended with exit code $code. First vbkb check," \
            "then finish vbkb ai-agent and run the setup again." 1
    fi
}

do_setup() {
    local message code=0
    ask_agent
    ask_quota
    show_units
    check_locations
    for message in "${MESSAGES[@]}"; do
        echo "$message"
    done
    if [[ ${#MESSAGES[@]} -gt 0 ]]; then
        if [[ $SETUP -eq 1 ]]; then
            finish "Nothing set up. Correct the config first, then vbkb check." 1
        fi
        finish "Without --setup: nothing changed." 1
    fi
    echo "Locations fine."
    if [[ $SETUP -ne 1 ]]; then
        finish "Without --setup: nothing changed. Set up with --setup, as a trial with --setup --dry-run." 0
    fi
    check_executable
    create_log_folder
    if [[ $DRY_RUN -eq 1 ]]; then
        echo "Trial: no unit written, no link created."
    else
        write_units || finish "Units not written to $UNIT_DIR; nothing enabled." 1
        link_command
        systemctl --user daemon-reload ||
            finish "systemctl --user daemon-reload failed (exit code $?); nothing enabled." 1
        systemctl --user enable --now "${TIMERS[@]}" ||
            finish "systemctl --user enable --now failed (exit code $?): ${TIMERS[*]}." 1
        echo "Timers enabled: ${TIMERS[*]}"
    fi
    check_linger
    "$STARTER" docs "${CONFIG_ARGS[@]}" 2>&1 || code=$?
    if [[ $code -ne 0 ]]; then
        finish "Docs not stored (vbkb docs, exit code $code)." 1
    fi
    if [[ -n $LINGER_MESSAGE ]]; then
        finish "$LINGER_MESSAGE" 1
    fi
    finish "Done. Then vbkb check." 0
}

do_remove() {
    local name timer target today renamed=0
    local -a present=()
    if [[ $DRY_RUN -eq 1 ]]; then
        for name in "${UNIT_FILES[@]}"; do
            echo "would take out: $UNIT_DIR/$name"
        done
        if own_link; then
            echo "would take out: $LINK"
        fi
        finish "Trial: nothing taken out." 0
    fi
    for timer in "${TIMERS[@]}"; do
        if [[ -e $UNIT_DIR/$timer ]]; then
            present+=("$timer")
        else
            echo "not set up: $timer"
        fi
    done
    if [[ ${#present[@]} -gt 0 ]]; then
        systemctl --user disable --now "${present[@]}" ||
            finish "systemctl --user disable --now failed (exit code $?); nothing renamed." 1
        echo "Timers switched off: ${present[*]}"
    fi
    today=$(date +%F)
    for name in "${UNIT_FILES[@]}"; do
        if [[ ! -e $UNIT_DIR/$name ]]; then
            continue
        fi
        target=$(free_name "$UNIT_DIR/$name.removed-$today")
        mv -- "$UNIT_DIR/$name" "$target" || finish "$UNIT_DIR/$name not renamed." 1
        echo "Unit taken out: $UNIT_DIR/$name (now $target)"
        renamed=1
    done
    if [[ $renamed -eq 1 ]]; then
        systemctl --user daemon-reload ||
            finish "systemctl --user daemon-reload failed (exit code $?)." 1
    fi
    if own_link; then
        target=$(free_name "$LINK.removed-$today")
        mv -- "$LINK" "$target" || finish "$LINK not renamed." 1
        echo "Command vbkb taken out: $LINK (now $target)"
    elif [[ -e $LINK || -L $LINK ]]; then
        echo "$LINK is not a link to $STARTER: left as it is."
    fi
    finish "A running service or AI process does not end through this; stop it with:" \
        "systemctl --user stop vbkb-service.service vbkb-ai.service. Set up again with --setup." 0
}

wait_for_memory() {
    # Before the start, wait up to WAIT_SECONDS for the memory (not for the volumes of the
    # store); if it does not come, the program starts anyway.
    local file=$1 target waited=0
    vbkb_value machine.memory
    if [[ $VALUE_CODE -ne 0 || -z $VALUE ]]; then
        log_line "$file" "memory not set or config not readable - no waiting"
        return
    fi
    target=$VALUE
    if [[ -d $target ]]; then
        return
    fi
    log_line "$file" "waiting for the memory $target (at most $WAIT_SECONDS s)"
    while [[ ! -d $target ]]; do
        if [[ $waited -ge $WAIT_SECONDS ]]; then
            log_line "$file" "memory $target not reachable after $WAIT_SECONDS s, starting anyway"
            return
        fi
        sleep 1
        waited=$((waited + 1))
    done
    log_line "$file" "memory $target reachable"
}

do_run() {
    # What happens before the program, and what it says before it has its own log, goes into
    # the start log in the log folder (without a readable config: in the default folder).
    local command=${COMMANDS[$RUN]} log_dir file note line code
    local -a notes=()
    # A missing log folder is never created here (no self-healing): the start log goes to
    # the default folder and the start check of the program reports the missing folder.
    vbkb_value machine.log_folder
    log_dir=$DEFAULT_LOG_DIR
    if [[ $VALUE_CODE -ne 0 || -z $VALUE ]]; then
        notes+=("Log folder not readable (vbkb value machine.log_folder, exit code $VALUE_CODE):\
 $VALUE_ERROR - $log_dir applies")
    elif [[ ! -d $VALUE ]]; then
        notes+=("Log folder missing: $VALUE - not created here, $log_dir applies")
    else
        log_dir=$VALUE
    fi
    if [[ $log_dir == "$DEFAULT_LOG_DIR" ]]; then
        mkdir -p -- "$log_dir" || finish "Default log folder $log_dir cannot be created." 1
    fi
    file=$log_dir/${START_LOGS[$RUN]}
    log_line "$file" "Start by the unit: $STARTER $command"
    for note in "${notes[@]}"; do
        log_line "$file" "$note"
    done
    if [[ $RUN != reconcile ]]; then
        wait_for_memory "$file"
    fi
    export VBKB_LOG_FILE=$file
    "$STARTER" "$command" "${CONFIG_ARGS[@]}" 2>&1 | while IFS= read -r line || [[ -n $line ]]; do
        log_line "$file" "$line"
    done
    code=${PIPESTATUS[0]}
    log_line "$file" "$STARTER $command ended with $code"
    exit "$code"
}

do_reset() {
    local config_dir work_dir setup_file setup_text="" kind delivered backup=""
    local text
    config_dir=$CONFIG_FOLDER
    if [[ $config_dir != /* ]]; then
        config_dir=$PWD/$config_dir
    fi
    while [[ $config_dir == */ && $config_dir != / ]]; do
        config_dir=${config_dir%/}
    done
    work_dir=$(dirname -- "$config_dir")
    if [[ ! -d $work_dir ]]; then
        finish "Reset aborted: the work directory $work_dir is missing. Connect the drive or" \
            "correct the location; nothing changed." 1
    fi
    setup_file=$config_dir/workplace/setup.json
    if [[ -f $setup_file ]]; then
        setup_text=$(<"$setup_file")
    fi
    kind=$(json_field "$setup_text" computer_kind)
    if [[ -z $kind ]]; then
        kind=$MACHINE_TYPE
    fi
    if [[ -z $kind ]]; then
        finish "Reset aborted: machine type unknown: neither in $setup_file nor as" \
            "--machine-type. Repeat with --machine-type scan; nothing changed." 1
    fi
    if [[ $kind != scan ]]; then
        finish "Reset aborted: machine type $kind - this script resets only the scan machine;" \
            "nothing changed." 1
    fi
    # The delivered state lies locally next to the config folder, never in the memory.
    delivered=$config_dir.delivered
    if [[ ! -d $delivered ]]; then
        finish "Reset aborted: the delivered state is missing: $delivered. Nothing changed." 1
    fi
    if [[ ! -d $delivered/pipeline ]]; then
        finish "Reset aborted: in the delivered state $delivered, pipeline/ is missing; without" \
            "it the knowledge base would stand still. Nothing changed." 1
    fi
    if [[ -e $config_dir || -L $config_dir ]]; then
        backup=$(free_name "$config_dir.$(date +%F)")
        mv -- "$config_dir" "$backup" ||
            finish "Reset aborted: $config_dir cannot be renamed - is a file in it open? Close" \
                "it and repeat; nothing changed." 1
    fi
    if ! cp -R -- "$delivered" "$config_dir"; then
        text="Reset aborted: installing the delivered state failed; $config_dir may be incomplete."
        if [[ -n $backup ]]; then
            text+=" The previous version is in $backup."
        fi
        finish "$text" 1
    fi
    text="The config folder $config_dir is reset to the delivered state (scan)."
    if [[ -n $backup ]]; then
        text+=" The previous version is in $backup."
    fi
    text+=" Then vbkb check; then run the setup again, it can take over the values from the"
    text+=" previous version. Stop the units vbkb-service.service and vbkb-ai.service"
    text+=" (systemctl --user stop vbkb-service.service vbkb-ai.service); their timers start them"
    text+=" again within $TICK_MINUTES minutes."
    finish "$text" 0
}


# --- Choice of the action ------------------------------------------------------------------------

SETUP=0
REMOVE=0
DRY_RUN=0
RESET=""
RUN=""
RECONCILE_AT=04:30
CONFIG=""
CONFIG_FOLDER=""
MACHINE_TYPE=""
WAIT_SECONDS=600

while [[ $# -gt 0 ]]; do
    option=$1
    case $option in
        --setup) SETUP=1 ;;
        --remove) REMOVE=1 ;;
        --dry-run) DRY_RUN=1 ;;
        -h | --help)
            usage
            exit 0
            ;;
        --reset | --run | --reconcile-at | --config | --config-folder | --machine-type | \
            --wait-seconds)
            if [[ $# -lt 2 || -z $2 || $2 == --* ]]; then
                wrong_call "$option needs a value."
            fi
            value=$2
            shift
            case $option in
                --reset)
                    RESET=${value,,}
                    [[ $RESET == config ]] || wrong_call "--reset knows only config, not $value."
                    ;;
                --run)
                    RUN=${value,,}
                    case $RUN in
                        service | ai | reconcile) ;;
                        *) wrong_call "--run knows service, ai and reconcile, not $value." ;;
                    esac
                    ;;
                --reconcile-at)
                    [[ $value =~ ^([01][0-9]|2[0-3]):[0-5][0-9]$ ]] ||
                        wrong_call "--reconcile-at needs HH:MM (00:00 to 23:59), not $value."
                    RECONCILE_AT=$value
                    ;;
                --config) CONFIG=$value ;;
                --config-folder) CONFIG_FOLDER=$value ;;
                --machine-type)
                    MACHINE_TYPE=${value,,}
                    case $MACHINE_TYPE in
                        scan | arbeitsplatz) ;;
                        *) wrong_call "--machine-type knows scan and arbeitsplatz, not $value." ;;
                    esac
                    ;;
                --wait-seconds)
                    if [[ ! $value =~ ^[0-9]{1,5}$ ]] || ((10#$value > 86400)); then
                        wrong_call "--wait-seconds needs a number from 0 to 86400, not $value."
                    fi
                    WAIT_SECONDS=$((10#$value))
                    ;;
            esac
            ;;
        *) wrong_call "unknown argument $option." ;;
    esac
    shift
done

actions=$((SETUP + REMOVE))
if [[ -n $RESET ]]; then
    actions=$((actions + 1))
fi
if [[ -n $RUN ]]; then
    actions=$((actions + 1))
fi
if [[ $actions -gt 1 ]]; then
    wrong_call "only one action at a time (--setup, --remove, --reset, --run)."
fi
if [[ $DRY_RUN -eq 1 && $SETUP -eq 0 && $REMOVE -eq 0 ]]; then
    wrong_call "--dry-run goes only with --setup or --remove."
fi
if [[ -n $RESET && -z $CONFIG_FOLDER ]]; then
    wrong_call "--reset config needs --config-folder PLACE (the message \"config missing\" names it)."
fi

if [[ -n $CONFIG && $CONFIG != /* ]]; then
    CONFIG=$PWD/$CONFIG
fi
CONFIG_ARGS=()
if [[ -n $CONFIG ]]; then
    CONFIG_ARGS=(--config "$CONFIG")
fi

TMP=$(mktemp -d) || finish "No temporary folder." 1
trap 'rm -rf -- "$TMP"' EXIT
trap 'exit 143' TERM
trap 'exit 130' INT

if [[ -n $RUN ]]; then
    do_run
elif [[ -n $RESET ]]; then
    do_reset
elif [[ $REMOVE -eq 1 ]]; then
    do_remove
else
    do_setup
fi
