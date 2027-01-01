#!/usr/bin/env bash
# Setup path of the scan machine under Linux, in one place: systemd user units (service, AI
# process, nightly reconcile, structure and permission check, waking the computer; for several areas
# a set each), the command vbkb as a link, waiting for the memory, start log, docs into the memory,
# check of the locations, reset of the config folder and update. Shows vbkb ai-agent and vbkb
# ai-quota first (set before with those commands).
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
SETUP_HINT="Name --area, --config and --reconcile-at again if they were set."
# This one counts without --config (config_default in vbkb/config/locations.py).
USUAL_CONFIG=$(dirname "$CODE")/_Config/pipeline/config.json

KINDS=()
declare -A COMMANDS=() START_LOGS=() DAILY_AT=() SCOPES=() AFTER_UPDATE=() TITLES=()
add_kind() {
    # add_kind KIND COMMAND START_LOG TIME SCOPE AFTER_UPDATE TITLE. TIME: daily at this time;
    # empty: continuous operation. SCOPE: a unit per area, or one per code folder (code).
    # AFTER_UPDATE: a timer that was off stays off (kept), or is always switched on (on): for the
    # checks the config says whether they do anything (check_enabled), not the timer.
    KINDS+=("$1")
    COMMANDS[$1]=$2
    START_LOGS[$1]=$3
    DAILY_AT[$1]=$4
    SCOPES[$1]=$5
    AFTER_UPDATE[$1]=$6
    TITLES[$1]=$7
}
# The only list of the kinds of units.
add_kind service "service" _service_start.log "" area kept "service"
add_kind ai "ai-run" _ai_start.log "" area kept "AI process"
add_kind reconcile "reconcile" _reconcile.log 04:30 area kept "nightly reconcile"
add_kind structure "structure --when-due" _structure.log 05:45 area on "structure check"
add_kind permissions "permissions --when-due" _permissions.log 05:30 code on "permission check"

usage() {
    cat <<'EOF'
vbkb_setup.sh - setup path of the scan machine under Linux (systemd user units).

Without a switch the script shows the units it would set up and checks the locations; it
changes nothing. Before anything else, without a switch and with --setup, it calls vbkb ai-agent
and then vbkb ai-quota; they only show, they never ask (set them before, or any time, with
vbkb ai-agent and vbkb ai-quota); if one fails, nothing is set up.

  --setup               checks the locations, creates the log folder if it is missing, writes
                        the units (service and timer each: service, ai, reconcile, structure,
                        permissions), links the command vbkb in ~/.local/bin, enables the timers and
                        puts the docs into the memory (vbkb docs). Ends with an error while linger
                        is off or if the units of this name use another config. On a package update
                        run it again: the units are replaced, the docs renewed completely; a
                        running service or AI process is not restarted (docs/setup-vbkb.md,
                        Updating). With a wake plan (vbkb wake-times, energy saving mode) it also
                        sets up vbkb-wake: a timer that wakes the computer at these times and
                        starts the service. Without a wake plan vbkb-wake is taken out; if the
                        plan cannot be read, a present one stays. After a change of the wake
                        times run --setup again.
  --setup --dry-run     like --setup, but the units only as text; none is written, no link.
  --remove [--dry-run]  stops the programs of this area, switches its timers off (also vbkb-wake)
                        and names the areas that stay; unit files are renamed to
                        *.removed-YYYY-MM-DD, never deleted. The link and vbkb-permissions go with
                        the last area.
  --area NAME           a further area with a config, a memory and programs of its own, for --setup,
                        --remove and --run: its units are called vbkb-service-NAME and so on.
                        Only A-Z a-z 0-9 _ -, at most 61 characters, the first a letter or digit.
                        Without --area: the area without a name. vbkb-permissions exists once, it
                        checks all areas. --update takes every area.
  --reconcile-at HH:MM  time of the reconcile, default 04:30.
  --config FILE         config at this location instead of in the config folder next to the
                        program; the units pass it on.
  --reset config --config-folder PLACE [--machine-type scan]
                        brings back the delivered state of the config folder from
                        PLACE.delivered next to it; the previous one is renamed
                        (PLACE.YYYY-MM-DD, then -2, -3), never deleted.
  --update [--commit SHA] [--extra NAME ...] [--dry-run]
                        brings the code folder (a git clone) to the newest release tag, or to
                        exactly this commit: stops the units of this installation, waits until
                        nothing of it runs any more, git checkout, uv sync --frozen, --setup with
                        the new script, starts the units. Changes in the clone or an unknown
                        target: nothing is changed. Already on this commit: only --setup between
                        stop and start (with --extra also uv sync), for changed add-ons. If a step fails, the old state comes back.
                        Without --extra the extras that are installed now stay; config and time
                        of the reconcile are taken from the present units, for each area its own
                        (with several areas --config and --reconcile-at are refused). Timers that
                        were off stay off. What has not ended 90 s after the stop is killed by
                        systemd (its default). Ctrl+C brings the old state back; if the update is killed,
                        the timers stay off until --setup switches them on. The timers of structure
                        and permissions are always switched on: the config says whether they check.
                        --dry-run only fetches from the remote and shows target, extras and steps.
  --run service|ai|reconcile|structure|permissions
                        this is how the units start the program; not needed by hand.
  --wait-seconds N      how long the start of service and ai waits for the memory, and --update
                        for the end of vbkb; default 600.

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

valid_area() {
    # In the C locale, otherwise the ranges take umlauts too.
    local LC_ALL=C
    [[ $1 =~ ^[A-Za-z0-9][A-Za-z0-9_-]{0,60}$ ]]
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
    # One value of the config via vbkb value; the result as in vbkb_read.
    vbkb_read value "$1"
}

vbkb_read() {
    # vbkb_read COMMAND...: what vbkb answers: VALUE_CODE, VALUE (text) and VALUE_ERROR (the last
    # line of the message).
    local line
    VALUE_CODE=0
    VALUE=$("$STARTER" "$@" "${CONFIG_ARGS[@]}" 2>"$TMP/error") || VALUE_CODE=$?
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
    # The memory may lie in the file store, the program leaves it out when reading in; but no volume
    # may be the memory or lie in it (otherwise the scan machine reads itself in). The log folder
    # never under a volume; work and log folder on this machine, not on the network (locks,
    # ledger). A value that is not set reports nothing. The messages land in MESSAGES.
    local key location memory logs type rest object i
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
    memory=${values[memory]}
    logs=${values[log_folder]}
    for i in "${!roots[@]}"; do
        if [[ -n $memory && -n ${roots[$i]} ]] && is_under "${roots[$i]}" "$memory"; then
            MESSAGES+=("The volume ${kinds[$i]} (${roots[$i]}) is machine.memory or lies in it:\
 $memory - the memory may lie in the file store, but not the other way round, otherwise the scan\
 machine reads itself in.")
        fi
        if [[ -n $logs ]] && is_under "$logs" "${roots[$i]}"; then
            MESSAGES+=("machine.log_folder lies under the volume ${kinds[$i]} (${roots[$i]}): $logs -\
 the log folder belongs on this machine, never in the file store.")
        fi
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


# --- Names and areas -----------------------------------------------------------------------------

unit_name() {
    # unit_name KIND [AREA]: the unit without its ending. wake is no kind of its own: only with a
    # wake plan.
    local area=${2:-}
    if [[ ${SCOPES[$1]:-area} == code ]]; then
        area=""
    fi
    printf '%s' "vbkb-$1${area:+-$area}"
}

add_units() {
    # add_units SCOPE [AREA]: the units of this scope, into UNIT_FILES and TIMERS (without the wake
    # timer: whether it may run shows only at its start), and into ON_TIMERS what an update always
    # switches on.
    local kind name
    for kind in "${KINDS[@]}"; do
        if [[ ${SCOPES[$kind]} == "$1" ]]; then
            name=$(unit_name "$kind" "${2:-}")
            TIMERS+=("$name.timer")
            if [[ ${AFTER_UPDATE[$kind]} == on ]]; then
                ON_TIMERS+=("$name.timer")
            fi
            UNIT_FILES+=("$name.service" "$name.timer")
        fi
    done
    if [[ $1 == area ]]; then
        name=$(unit_name wake "${2:-}")
        UNIT_FILES+=("$name.service" "$name.timer")
    fi
}

is_own() {
    # Whether this unit file starts this script. The wake units name no code folder; they belong to
    # the service they start.
    [[ -e $1 && $(<"$1") == *"ExecStart=$(unit_word "$SELF") --run "* ]]
}

own_units() {
    # OWN: the present units of this code folder, without their ending.
    local file name
    OWN=()
    for file in "$UNIT_DIR"/vbkb-*.service; do
        if is_own "$file"; then
            name=${file##*/}
            OWN+=("${name%.service}")
        fi
    done
}

own_areas() {
    # AREAS: the areas that have units of this code folder; first the one without a name (an empty
    # entry), then by the alphabet. A unit per code folder says nothing about an area.
    local kind name area
    AREAS=()
    own_units
    while IFS= read -r area; do
        AREAS+=("$area")
    done < <(
        for name in "${OWN[@]}"; do
            for kind in "${KINDS[@]}"; do
                area=${name#"vbkb-$kind-"}
                if [[ ${SCOPES[$kind]} != area ]]; then
                    continue
                elif [[ $name == "vbkb-$kind" ]]; then
                    echo
                elif [[ $area != "$name" ]] && valid_area "$area"; then
                    printf '%s\n' "$area"
                fi
            done
        done | LC_ALL=C sort -u | LC_ALL=C sort -f
    )
}

unit_config() {
    # The config a unit of this script names; empty: the usual one.
    local text config pattern=' --config "(([^"\]|\\.)*)"'
    text=$(<"$1")
    if [[ $text =~ $pattern ]]; then
        config=$(json_unescape "${BASH_REMATCH[1]}")
        config=${config//'%%'/%}
        printf '%s' "${config//'$$'/$}"
    fi
}

config_path() {
    # Which config is meant, to compare two of them: links resolved, without one the usual place.
    realpath -m -- "${1:-$USUAL_CONFIG}"
}

area_config() {
    # The config of an area, from the first of its present units; 1 if it has none.
    local kind file
    for kind in "${KINDS[@]}"; do
        file=$UNIT_DIR/$(unit_name "$kind" "$1").service
        if [[ ${SCOPES[$kind]} == area ]] && is_own "$file"; then
            unit_config "$file"
            return 0
        fi
    done
    return 1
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
    local kind=$1 type=simple area="" config="" start
    if [[ -n ${DAILY_AT[$kind]} ]]; then
        type=oneshot
    fi
    # One per code folder: it looks up the areas and their configs at every start.
    if [[ ${SCOPES[$kind]} == area ]]; then
        area=$AREA
        config=$CONFIG
    fi
    # No systemd-inhibit here: the program itself holds a lock of the kind idle while it works
    # (processes.awake_held). One of the kind sleep around the whole unit would be refused by logind
    # without a session (linger, after a reboot), and the unit would end before the program starts.
    start="$(unit_word "$SELF") --run $kind"
    if [[ -n $area ]]; then
        start+=" --area $area"
    fi
    if [[ -n $config ]]; then
        start+=" --config $(unit_word "$config")"
    fi
    printf '%s\n' \
        "[Unit]" \
        "Description=Knowledge base${area:+ $area}: ${TITLES[$kind]} ($(unit_text "$STARTER") ${COMMANDS[$kind]})" \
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
        "Description=Knowledge base: start of $(unit_name "$kind" "$AREA").service" \
        "" \
        "[Timer]"
    if [[ -n ${DAILY_AT[$kind]} ]]; then
        printf '%s\n' "OnCalendar=*-*-* ${DAILY_AT[$kind]}" "Persistent=true"
    else
        printf '%s\n' "OnBootSec=1min" "OnUnitActiveSec=${TICK_MINUTES}min"
    fi
    printf '%s\n' "" "[Install]" "WantedBy=timers.target"
}

read_wake_plan() {
    # WAKE_STATE from vbkb wake-times: plan (then WAKE_CALENDAR, one entry per time with its
    # weekdays), none (not to be woken) or unknown (a present timer stays); WAKE_REASON for the last
    # two.
    local time
    local -a words=() times=()
    local -A days_at=()
    WAKE_CALENDAR=()
    WAKE_STATE=unknown
    vbkb_read wake-times
    if [[ $VALUE_CODE -ne 0 ]]; then
        WAKE_REASON="exit code $VALUE_CODE: $VALUE_ERROR"
        return
    fi
    if [[ -z $VALUE ]]; then
        WAKE_STATE=none
        WAKE_REASON=$VALUE_ERROR
        return
    fi
    while read -r -a words; do
        WAKE_REASON="unexpected line: ${words[*]}"
        if [[ ${#words[@]} -lt 2 || ! ${words[0]} =~ ^(Mon|Tue|Wed|Thu|Fri|Sat|Sun)$ ]]; then
            return
        fi
        for time in "${words[@]:1}"; do
            if [[ ! $time =~ ^([01][0-9]|2[0-3]):[0-5][0-9]$ ]]; then
                return
            fi
            days_at[$time]+=",${words[0]}"
        done
    done <<<"$VALUE"
    mapfile -t times < <(printf '%s\n' "${!days_at[@]}" | sort)
    for time in "${times[@]}"; do
        WAKE_CALENDAR+=("${days_at[$time]#,} *-*-* $time")
    done
    WAKE_REASON=""
    WAKE_STATE=plan
}

wake_service_unit() {
    # Short on purpose: a timer is armed again only once its unit has ended, and the service runs
    # on.
    printf '%s\n' \
        "[Unit]" \
        "Description=Knowledge base${AREA:+ $AREA}: start of the service after waking the computer" \
        "" \
        "[Service]" \
        "Type=oneshot" \
        "ExecStart=systemctl --user start --no-block $(unit_name service "$AREA").service"
}

wake_timer_unit() {
    # Without Persistent: a missed time is not made up, the computer is awake by then.
    printf '%s\n' \
        "[Unit]" \
        "Description=Knowledge base${AREA:+ $AREA}: waking the computer" \
        "" \
        "[Timer]" \
        "${WAKE_CALENDAR[@]/#/OnCalendar=}" \
        "WakeSystem=true" \
        "" \
        "[Install]" \
        "WantedBy=timers.target"
}

show_wake() {
    local entry present=0 wake service
    wake=$(unit_name wake "$AREA")
    service=$(unit_name service "$AREA")
    if [[ -e $UNIT_DIR/$wake.timer ]]; then
        present=1
    fi
    case $WAKE_STATE in
        plan)
            echo "Unit $wake (waking the computer)"
            for entry in "${WAKE_CALENDAR[@]}"; do
                echo "  Trigger:  ${entry/ \*-\*-\*/}"
            done
            echo "  Calls:    systemctl --user start $service.service"
            echo "  Rules:    wakes the computer from sleep; a missed time is not made up"
            echo "  $UNIT_DIR/$wake.service:"
            wake_service_unit | indent
            echo "  $UNIT_DIR/$wake.timer:"
            wake_timer_unit | indent
            ;;
        none)
            echo "No wake timer $wake. $WAKE_REASON"
            if [[ $present -eq 1 && ($SETUP -eq 0 || $DRY_RUN -eq 1) ]]; then
                echo "  The present one would be taken out: $UNIT_DIR/$wake.timer"
            fi
            ;;
        *)
            echo "Wake plan unknown (vbkb wake-times, $WAKE_REASON)"
            if [[ $present -eq 1 ]]; then
                echo "  The present wake timer stays as it is: $UNIT_DIR/$wake.timer"
            else
                echo "  No wake timer $wake is set up."
            fi
            echo "  First vbkb check, then run the setup again."
            ;;
    esac
    echo "Sleep: vbkb never sends the computer to sleep. Without an idle setting of the system" \
        "(power settings of the desktop, or IdleAction in logind.conf) it stays awake. If it" \
        "sleeps in continuous operation all the same, the start page turns red after six ticks."
}

show_units() {
    local kind name trigger rules
    for kind in "${KINDS[@]}"; do
        name=$(unit_name "$kind" "$AREA")
        if [[ -n ${DAILY_AT[$kind]} ]]; then
            trigger="daily at ${DAILY_AT[$kind]}"
            rules="no time limit; a missed time is made up"
        else
            trigger="1 minute after boot, then every $TICK_MINUTES minutes"
            rules="while it runs, the timer starts no second one; no time limit"
        fi
        echo "Unit $name (${TITLES[$kind]})"
        echo "  Trigger:  $trigger"
        echo "  Calls:    $STARTER ${COMMANDS[$kind]} (in the folder $CODE)"
        echo "  Rules:    $rules"
        echo "  $UNIT_DIR/$name.service:"
        service_unit "$kind" | indent
        echo "  $UNIT_DIR/$name.timer:"
        timer_unit "$kind" | indent
    done
    show_wake
}

write_units() {
    local kind name
    mkdir -p -- "$UNIT_DIR" || return 1
    for kind in "${KINDS[@]}"; do
        name=$(unit_name "$kind" "$AREA")
        service_unit "$kind" >"$UNIT_DIR/$name.service" || return 1
        timer_unit "$kind" >"$UNIT_DIR/$name.timer" || return 1
        echo "Unit written: $UNIT_DIR/$name.service, $name.timer"
    done
    if [[ $WAKE_STATE == plan ]]; then
        name=$(unit_name wake "$AREA")
        wake_service_unit >"$UNIT_DIR/$name.service" || return 1
        wake_timer_unit >"$UNIT_DIR/$name.timer" || return 1
        echo "Unit written: $UNIT_DIR/$name.service, $name.timer"
    fi
}

take_out_wake() {
    # Without a wake plan: switched off and renamed, never deleted.
    local wake name target
    wake=$(unit_name wake "$AREA")
    if [[ -e $UNIT_DIR/$wake.timer ]]; then
        systemctl --user disable --now "$wake.timer" || return 1
    fi
    for name in "$wake.timer" "$wake.service"; do
        if [[ -e $UNIT_DIR/$name ]]; then
            target=$(free_name "$UNIT_DIR/$name.removed-$(date +%F)")
            mv -- "$UNIT_DIR/$name" "$target" || return 1
            echo "Unit taken out: $UNIT_DIR/$name (now $target)"
        fi
    done
}

switch_wake_on() {
    # switch_wake_on AREA. Whether this computer lets a user timer wake it shows only at the start:
    # without the right systemd refuses the timer. Then its files go aside (the program must not
    # count on waking) and everything else goes on. Return value 1 only if they cannot be put aside.
    local wake name
    wake=$(unit_name wake "$1")
    if systemctl --user enable --now "$wake.timer" &&
        systemctl --user is-active --quiet "$wake.timer"; then
        echo "Wake timer enabled: $wake.timer"
        return 0
    fi
    systemctl --user disable --now "$wake.timer" 2>/dev/null
    systemctl --user reset-failed "$wake.timer" 2>/dev/null
    for name in "$wake.timer" "$wake.service"; do
        # One fixed name: every setup would leave another copy otherwise.
        if [[ -e $UNIT_DIR/$name ]]; then
            mv -f -- "$UNIT_DIR/$name" "$UNIT_DIR/$name.refused" || return 1
        fi
    done
    systemctl --user daemon-reload || return 1
    echo "This computer cannot be woken by vbkb: systemd does not start $wake.timer. Usually the" \
        "right to wake is missing (CAP_WAKE_ALARM) or a clock that can wake. Reason:" \
        "journalctl --user -u $wake.timer. Everything else runs; the unit files are now" \
        "$UNIT_DIR/$wake.*.refused."
    # Not the status of echo: it fails if nobody reads the output any more.
    return 0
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

show_quota() {
    # vbkb ai-quota --show (only with an AI connector): it only shows, it never asks.
    # Without an AI connector (ai.connector empty) there is no ai-quota: the AI is off, nothing is
    # used up. A connector that cannot be read stops the setup. The command comes from the quota
    # calculator (ai.quota); without one it does not exist, the call fails and the setup stops.
    local -a quota_args=(ai-quota --show)
    local code=0
    vbkb_value ai.connector
    if [[ $VALUE_CODE -ne 0 ]]; then
        finish "Nothing set up: config not readable (vbkb value ai.connector, exit code" \
            "$VALUE_CODE): $VALUE_ERROR First vbkb check, then run the setup again." 1
    fi
    if [[ -z $VALUE ]]; then
        return 0
    fi
    "$STARTER" "${quota_args[@]}" "${CONFIG_ARGS[@]}" || code=$?
    if [[ $code -ne 0 ]]; then
        finish "Nothing set up: vbkb ai-quota ended with exit code $code. First vbkb check," \
            "then finish vbkb ai-quota and run the setup again." 1
    fi
}

show_agent() {
    # vbkb ai-agent --show before ai-quota, with the console: it only shows which AI agent fills the
    # dossiers, it never asks. It comes first, before ai.connector is read.
    local -a agent_args=(ai-agent --show)
    local code=0
    "$STARTER" "${agent_args[@]}" "${CONFIG_ARGS[@]}" || code=$?
    if [[ $code -ne 0 ]]; then
        finish "Nothing set up: vbkb ai-agent ended with exit code $code. First vbkb check," \
            "then finish vbkb ai-agent and run the setup again." 1
    fi
}

check_area() {
    # A forgotten --area would replace the units of another area without a word. Not when --update
    # calls: there another config is meant. And two areas on one config: the service of the second
    # would end at the lock of the first, the reconcile run twice.
    local area kind file old new other which="the area without a name"
    if [[ -n $AREA ]]; then
        which="the area $AREA"
    fi
    if [[ -n ${VBKB_SETUP_HOLD:-} ]]; then
        return
    fi
    own_areas
    for area in "${AREAS[@]}"; do
        if [[ $area != "$AREA" && ${area,,} == "${AREA,,}" ]]; then
            finish "Nothing set up: there is an area $area already, and $AREA differs from it only" \
                "in upper and lower case. Take --area $area or another name." 1
        fi
    done
    new=$(config_path "$CONFIG")
    for kind in "${KINDS[@]}"; do
        file=$UNIT_DIR/$(unit_name "$kind" "$AREA").service
        if [[ ${SCOPES[$kind]} != area ]] || ! is_own "$file"; then
            continue
        fi
        old=$(config_path "$(unit_config "$file")")
        if [[ $old != "$new" ]]; then
            finish "Nothing set up: ${file##*/} already runs with the config $old, this call names" \
                "$new. If this is to be a further area, give it a name of its own: --setup" \
                "--area NAME. If $which is to change its config, first" \
                "--remove${AREA:+ --area $AREA}, then this call again." 1
        fi
    done
    # Only the service unit counts, every area has one: a unit added by hand is no area.
    for area in "${AREAS[@]}"; do
        file=$UNIT_DIR/$(unit_name service "$area").service
        if [[ $area == "$AREA" ]] || ! is_own "$file"; then
            continue
        fi
        old=$(config_path "$(unit_config "$file")")
        if [[ $old == "$new" ]]; then
            other="the area ${area:-without a name}"
            finish "Nothing set up${AREA:+ (area $AREA)}: $other already uses the config $old." \
                "Every area needs a config of its own:" \
                "--setup${AREA:+ --area $AREA} --config FILE. To give the area another name, first" \
                "take the present one out: --remove${area:+ --area $area}." 1
        fi
    done
}

do_setup() {
    local message code=0 wake wake_before=0 service service_off=0
    wake=$(unit_name wake "$AREA")
    service=$(unit_name service "$AREA")
    add_units area "$AREA"
    add_units code
    if [[ $SETUP -eq 1 ]]; then
        check_area
    fi
    show_agent
    show_quota
    read_wake_plan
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
        if [[ -e $UNIT_DIR/$wake.timer ]]; then
            wake_before=1
        fi
        if [[ -e $UNIT_DIR/$service.timer ]] &&
            ! systemctl --user is-enabled --quiet "$service.timer" 2>/dev/null; then
            service_off=1
        fi
        write_units || finish "Units not written to $UNIT_DIR; nothing enabled." 1
        if [[ $WAKE_STATE == none ]]; then
            take_out_wake || finish "$wake.timer not taken out of $UNIT_DIR; nothing enabled." 1
        fi
        link_command
        systemctl --user daemon-reload ||
            finish "systemctl --user daemon-reload failed (exit code $?); nothing enabled." 1
        if [[ -n ${VBKB_SETUP_HOLD:-} ]]; then
            echo "Timers left as they are: --update starts them when everything is through."
            # A new wake timer is switched on here: the script that runs the update may be from
            # before it. Not if the service is switched off: waking would start it.
            if [[ $wake_before -eq 0 && -e $UNIT_DIR/$wake.timer ]]; then
                if [[ $service_off -eq 1 ]]; then
                    echo "$wake.timer stays off, like $service.timer."
                else
                    switch_wake_on "$AREA" ||
                        finish "$wake.timer does not start and cannot be put aside." 1
                fi
            fi
        else
            systemctl --user enable --now "${TIMERS[@]}" ||
                finish "systemctl --user enable --now failed (exit code $?): ${TIMERS[*]}." 1
            echo "Timers enabled: ${TIMERS[*]}"
            if [[ -e $UNIT_DIR/$wake.timer ]]; then
                switch_wake_on "$AREA" ||
                    finish "$wake.timer does not start and cannot be put aside." 1
            fi
        fi
    fi
    check_linger
    "$STARTER" docs "${CONFIG_ARGS[@]}" 2>&1 || code=$?
    if [[ $code -ne 0 ]]; then
        finish "Docs not stored (vbkb docs, exit code $code)." 1
    fi
    if [[ -n $LINGER_MESSAGE ]]; then
        finish "$LINGER_MESSAGE" 1
    fi
    # Like the wake timer: the script that runs the update may not know these kinds yet. Last, so
    # that an update that goes back finds them off.
    if [[ -n ${VBKB_SETUP_HOLD:-} && $DRY_RUN -eq 0 ]]; then
        systemctl --user enable --now "${ON_TIMERS[@]}" ||
            finish "systemctl --user enable --now failed (exit code $?): ${ON_TIMERS[*]}." 1
        echo "Timers enabled: ${ON_TIMERS[*]}"
    fi
    finish "Done${AREA:+ (area $AREA)}. Then vbkb check." 0
}

do_remove() {
    local area name service target today others="" renamed=0 config="" named reason="" list=""
    local again="--setup."
    local -a units=() present=()
    own_areas
    for area in "${AREAS[@]}"; do
        if [[ $area != "$AREA" ]]; then
            others+="${others:+, }${area:-the one without a name}"
        fi
    done
    if [[ -n $CONFIG && -n $others ]]; then
        # With --area forgotten the wrong area would stand still.
        named=$(config_path "$CONFIG")
        if ! config=$(area_config "$AREA"); then
            reason="is not set up"
        elif [[ $(config_path "$config") != "$named" ]]; then
            reason="does not run with the config $named"
        fi
        if [[ -n $reason ]]; then
            for area in "${AREAS[@]}"; do
                list+="  ${area:-(without a name)}: $(config_path "$(area_config "$area")")"$'\n'
            done
            echo "Nothing taken out: the area ${AREA:-without a name} $reason. Set up are:"
            printf '%s' "$list"
            finish "Name the area instead of the config: --remove --area NAME, for the one without" \
                "a name only --remove." 1
        fi
    fi
    # The whole call, read before the units are gone.
    if [[ -n $AREA || -n $others ]]; then
        config=$(area_config "$AREA")
        again="--setup${AREA:+ --area $AREA}"
        if [[ -n $config ]]; then
            again+=$(printf ' --config %q' "$config")
        fi
    fi
    add_units area "$AREA"
    # What the areas share goes with the last one.
    if [[ -z $others ]]; then
        add_units code
    fi
    for name in "${UNIT_FILES[@]}"; do
        service=${name%.*}.service
        if [[ $name == vbkb-wake* ]]; then
            service=$(unit_name service "$AREA").service
        fi
        if [[ -e $UNIT_DIR/$name && -e $UNIT_DIR/$service ]] && ! is_own "$UNIT_DIR/$service"; then
            echo "$UNIT_DIR/$name belongs to another code folder: left as it is."
        else
            units+=("$name")
        fi
    done
    UNIT_FILES=("${units[@]}")
    if [[ -n $others ]]; then
        echo "Other areas stay set up: $others; for them the command vbkb and vbkb-permissions" \
            "stay too. Take one out with --remove (--area NAME)."
    fi
    if [[ $DRY_RUN -eq 1 ]]; then
        for name in "${UNIT_FILES[@]}"; do
            echo "would take out: $UNIT_DIR/$name"
        done
        if [[ -z $others ]] && own_link; then
            echo "would take out: $LINK"
        fi
        finish "Trial: nothing taken out." 0
    fi
    for name in "${UNIT_FILES[@]}"; do
        if [[ $name != *.timer ]]; then
            continue
        elif [[ -e $UNIT_DIR/$name ]]; then
            present+=("$name")
        else
            echo "not set up: $name"
        fi
    done
    find_present
    if [[ ${#SERVICES[@]} -gt 0 ]]; then
        echo "Stopping: ${SERVICES[*]} ..."
    fi
    stop_units || finish "The units cannot be stopped (systemctl --user stop); nothing taken out." 1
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
            finish "systemctl --user daemon-reload failed (exit code $?). Set up again with $again" 1
    fi
    if [[ -n $others ]]; then
        finish "Set up again with $again" 0
    fi
    if own_link; then
        target=$(free_name "$LINK.removed-$today")
        mv -- "$LINK" "$target" || finish "$LINK not renamed. Set up again with $again" 1
        echo "Command vbkb taken out: $LINK (now $target)"
    elif [[ -e $LINK || -L $LINK ]]; then
        echo "$LINK is not a link to $STARTER: left as it is."
    fi
    finish "Set up again with $again" 0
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
    local log_dir file note line code area config
    local -a notes=() command=() configs=()
    read -r -a command <<<"${COMMANDS[$RUN]}"
    if [[ ${SCOPES[$RUN]} == code ]]; then
        own_areas
        for area in "${AREAS[@]}"; do
            config=$(area_config "$area")
            configs+=(--config "${config:-$USUAL_CONFIG}")
        done
        # The start log lies where the first area has its logs.
        CONFIG_ARGS=("${configs[@]:0:2}")
    else
        configs=("${CONFIG_ARGS[@]}")
    fi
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
    log_line "$file" "Start by the unit: $STARTER ${command[*]}${AREA:+ (area $AREA)}"
    for note in "${notes[@]}"; do
        log_line "$file" "$note"
    done
    if [[ -z ${DAILY_AT[$RUN]} ]]; then
        wait_for_memory "$file"
    fi
    export VBKB_LOG_FILE=$file
    "$STARTER" "${command[@]}" "${configs[@]}" 2>&1 | while IFS= read -r line || [[ -n $line ]]; do
        log_line "$file" "$line"
    done
    code=${PIPESTATUS[0]}
    log_line "$file" "$STARTER ${command[*]} ended with $code"
    exit "$code"
}

do_reset() {
    local config_dir work_dir setup_file setup_text="" kind delivered backup=""
    local text area config
    local -a units=()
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
    text+=" previous version. Stop the service and the AI process (systemctl --user stop"
    own_areas
    for area in "${AREAS[@]}"; do
        config=$(area_config "$area")
        if is_under "${config:-$USUAL_CONFIG}" "$config_dir"; then
            units+=("$(unit_name service "$area").service" "$(unit_name ai "$area").service")
        fi
    done
    if [[ ${#units[@]} -eq 0 ]]; then
        units=("$(unit_name service).service" "$(unit_name ai).service")
    fi
    text+=" ${units[*]}); their timers start them again within $TICK_MINUTES minutes."
    finish "$text" 0
}


# --- Update --------------------------------------------------------------------------------------

tool() {
    # git or uv in the code folder: output in OUT, exit code as the return value.
    OUT=$(cd -- "$CODE" && "$@" 2>&1)
}

tool_error() {
    # tool_error CALL CODE: the reason from the last lines of OUT.
    local text="$1 failed (exit code $2)" last
    last=$(tail -n 5 <<<"$OUT")
    if [[ -n $last ]]; then
        text+=": ${last//$'\n'/ / }"
    fi
    printf '%s' "$text"
}

not_updated() {
    finish "Update aborted, nothing changed: $*" 1
}

plain_name() {
    # The normal form of a package or extra name.
    local name=${1,,}
    name=${name//[-_.]/-}
    while [[ $name == *--* ]]; do
        name=${name//--/-}
    done
    printf '%s' "$name"
}

read_extras() {
    # read_extras TABLE: the extras of the pyproject.toml on standard input with the names of
    # their direct packages, into the associative array of this name.
    local -n table=$1
    local line text="" inside=0 rest name packages
    local section='^[[:space:]]*\[([^]["'"'"']+)\][[:space:]]*(#.*)?$'
    local comment='^(.*)[[:space:]]#[^"'"'"']*$'
    local entry='([A-Za-z0-9._-]+)["'"'"']?[[:space:]]*=[[:space:]]*\[(([^]"'"'"']|"[^"]*"|'"'"'[^'"'"']*'"'"')*)\]'
    local item='["'"'"'][[:space:]]*([A-Za-z0-9][A-Za-z0-9._-]*)[^"'"'"']*["'"'"']'
    while IFS= read -r line || [[ -n $line ]]; do
        line=$(trim "$line")
        if [[ $line =~ $section ]]; then
            inside=0
            if [[ $(trim "${BASH_REMATCH[1]}") == project.optional-dependencies ]]; then
                inside=1
            fi
        elif [[ $inside -eq 1 && $line != \#* ]]; then
            if [[ $line =~ $comment ]]; then
                line=${BASH_REMATCH[1]}
            fi
            text+=" $line"
        fi
    done
    while [[ $text =~ $entry ]]; do
        name=$(plain_name "${BASH_REMATCH[1]}")
        rest=${BASH_REMATCH[2]}
        text=${text#*"${BASH_REMATCH[0]}"}
        packages=""
        while [[ $rest =~ $item ]]; do
            packages+=" $(plain_name "${BASH_REMATCH[1]}")"
            rest=${rest#*"${BASH_REMATCH[0]}"}
        done
        # A name reference to an associative array of the caller: the key needs its $.
        # shellcheck disable=SC2034,SC2004
        table[$name]=${packages# }
    done
}

find_installed_extras() {
    # FOUND: the extras of OLD_TABLE whose direct packages are all installed.
    local folder name package complete
    local -A installed=()
    local -a packages=()
    for folder in "$CODE"/.venv/lib/*/site-packages/*.dist-info; do
        name=${folder##*/}
        installed[$(plain_name "${name%%-*}")]=1
    done
    FOUND=()
    while IFS= read -r name; do
        read -r -a packages <<<"${OLD_TABLE[$name]:-}"
        complete=${#packages[@]}
        for package in "${packages[@]}"; do
            if [[ -z ${installed[$package]:-} ]]; then
                complete=0
            fi
        done
        if [[ $complete -gt 0 ]]; then
            FOUND+=("$name")
        fi
    done < <(printf '%s\n' "${!OLD_TABLE[@]}" | sort)
}

choose_extras() {
    # EXTRAS for the target, GONE (no longer there in the target) and OLD_EXTRAS for the way back:
    # what is installed now, not the given ones: one of them may be what fails.
    local name
    local -a wanted=() unknown=()
    local -A OLD_TABLE=() NEW_TABLE=() taken=()
    read_extras OLD_TABLE <"$CODE/pyproject.toml"
    tool git show "$TARGET:pyproject.toml" ||
        not_updated "$(tool_error "git show pyproject.toml" $?)"
    read_extras NEW_TABLE <<<"$OUT"
    find_installed_extras
    OLD_EXTRAS=("${FOUND[@]}")
    wanted=("${FOUND[@]}")
    if [[ ${#EXTRA_NAMES[@]} -gt 0 ]]; then
        wanted=()
        for name in "${EXTRA_NAMES[@]}"; do
            name=$(plain_name "$name")
            if [[ -z ${OLD_TABLE[$name]+x} && -z ${NEW_TABLE[$name]+x} ]]; then
                unknown+=("$name")
            elif [[ -z ${taken[$name]:-} ]]; then
                wanted+=("$name")
                taken[$name]=1
            fi
        done
        if [[ ${#unknown[@]} -gt 0 ]]; then
            not_updated "unknown extra: ${unknown[*]}."
        fi
    fi
    EXTRAS=()
    GONE=()
    for name in "${wanted[@]}"; do
        if [[ -n ${NEW_TABLE[$name]+x} ]]; then
            EXTRAS+=("$name")
        else
            GONE+=("$name")
        fi
    done
}

sync_call() {
    # sync_call EXTRA...: SYNC, the call of uv.
    local name
    SYNC=(uv sync --frozen)
    for name in "$@"; do
        SYNC+=(--extra "$name")
    done
}

find_target() {
    # TARGET (the commit to switch to) and TARGET_NAME. Without --commit the newest release tag by
    # version order; pre-releases do not count. TARGET_TAG is empty with --commit.
    TARGET_TAG=""
    if [[ -n $COMMIT ]]; then
        TARGET=$(git -C "$CODE" rev-parse --verify --quiet "$COMMIT^{commit}")
        if [[ -z $TARGET || $TARGET != "${COMMIT,,}"* ]]; then
            not_updated "the commit $COMMIT is not there after git fetch --tags."
        fi
        TARGET_NAME="commit $TARGET"
        return
    fi
    TARGET_TAG=$(git -C "$CODE" tag --list | grep -E '^v[0-9]+(\.[0-9]+)*$' | sort -V | tail -n 1)
    if [[ -z $TARGET_TAG ]]; then
        not_updated "no release tag found (vX.Y.Z); name a commit with --commit."
    fi
    TARGET=$(git -C "$CODE" rev-parse --verify --quiet "refs/tags/$TARGET_TAG^{commit}")
    if [[ -z $TARGET ]]; then
        not_updated "the release $TARGET_TAG names no commit."
    fi
    TARGET_NAME="release $TARGET_TAG, commit $TARGET"
}

find_units() {
    # What is there before the update: PRESENT (unit files), ENABLED and ACTIVE (timers), RUNNING
    # (services) and of those RAN, the ones to start again: a service whose timer was switched off
    # while it ran is only stopped. Units of the same name that start another code folder: abort.
    # The setup writes the units anew: config and time (AREA_CONFIGS and AREA_TIMES, in the order of
    # AREAS) as in the present ones, unless given. OLD_CONFIGS: those of the present units, for the
    # way back by hand.
    local area file name state config at
    local -a foreign=()
    local time_pattern='OnCalendar=\*-\*-\* ([0-9]{2}:[0-9]{2})'
    PRESENT=()
    ENABLED=()
    ACTIVE=()
    RUNNING=()
    RAN=()
    AREA_CONFIGS=()
    OLD_CONFIGS=()
    AREA_TIMES=()
    for name in "${UNIT_FILES[@]}"; do
        file=$UNIT_DIR/$name
        if [[ ! -e $file ]]; then
            continue
        fi
        PRESENT+=("$name")
        if [[ $name == *.timer ]]; then
            if systemctl --user is-enabled --quiet "$name" 2>/dev/null; then
                ENABLED+=("$name")
            fi
            if systemctl --user is-active --quiet "$name" 2>/dev/null; then
                ACTIVE+=("$name")
            fi
        elif [[ $name != vbkb-wake* ]]; then
            if ! is_own "$file"; then
                foreign+=("$name")
            fi
            state=$(systemctl --user is-active "$name" 2>/dev/null)
            if [[ $state == active || $state == activating ]]; then
                RUNNING+=("$name")
                if systemctl --user is-enabled --quiet "${name%.service}.timer" 2>/dev/null; then
                    RAN+=("$name")
                fi
            fi
        fi
    done
    if [[ ${#foreign[@]} -gt 0 ]]; then
        not_updated "these units belong to another code folder and the setup would replace them:" \
            "${foreign[*]}. If this folder is to take over, first run --setup."
    fi
    for area in "${AREAS[@]}"; do
        config=$(area_config "$area") || config=$CONFIG
        OLD_CONFIGS+=("$config")
        AREA_CONFIGS+=("${CONFIG:-$config}")
        at=${DAILY_AT[reconcile]}
        file=$UNIT_DIR/$(unit_name reconcile "$area").timer
        if [[ $RECONCILE_GIVEN -eq 0 && -e $file && $(<"$file") =~ $time_pattern ]]; then
            at=${BASH_REMATCH[1]}
        fi
        AREA_TIMES+=("$at")
    done
}

check_area_locations() {
    # check_locations with this config; the calls below read CONFIG_ARGS.
    local -a CONFIG_ARGS=()
    if [[ -n $1 ]]; then
        CONFIG_ARGS=(--config "$1")
    fi
    check_locations
}

setup_call() {
    # SETUP_CALL for the area at this place of AREAS.
    local area=${AREAS[$1]} config=${AREA_CONFIGS[$1]}
    SETUP_CALL=(--setup)
    if [[ -n $area ]]; then
        SETUP_CALL+=(--area "$area")
    fi
    SETUP_CALL+=(--reconcile-at "${AREA_TIMES[$1]}")
    if [[ -n $config ]]; then
        SETUP_CALL+=(--config "$config")
    fi
}

find_present() {
    # The present ones of UNIT_FILES: STARTERS (the timers and what starts a service after waking)
    # and SERVICES.
    local name
    STARTERS=()
    SERVICES=()
    for name in "${UNIT_FILES[@]}"; do
        if [[ ! -e $UNIT_DIR/$name ]]; then
            continue
        fi
        case $name in
            *.timer | vbkb-wake*) STARTERS+=("$name") ;;
            *) SERVICES+=("$name") ;;
        esac
    done
}

stop_units() {
    # Only the present units; first what would start the services again.
    find_present
    if [[ ${#STARTERS[@]} -gt 0 ]]; then
        systemctl --user stop "${STARTERS[@]}" || return 1
    fi
    if [[ ${#SERVICES[@]} -gt 0 ]]; then
        systemctl --user stop "${SERVICES[@]}" || return 1
    fi
}

start_units() {
    # As before: what ran runs again (RAN, not what was switched off while it ran), what was off
    # stays off. Units that are new are switched on, and always those of ON_TIMERS.
    local timer area result=0
    local -a fresh=() off=() active=()
    for timer in "${TIMERS[@]}"; do
        if [[ ! -e $UNIT_DIR/$timer ]]; then
            continue
        fi
        if [[ " ${PRESENT[*]} " != *" $timer "* || " ${ON_TIMERS[*]} " == *" $timer "* ]]; then
            fresh+=("$timer")
        elif [[ " ${ENABLED[*]} " != *" $timer "* ]]; then
            off+=("$timer")
        fi
    done
    if [[ ${#off[@]} -gt 0 ]]; then
        # A target with an older setup has switched them on.
        systemctl --user disable --now "${off[@]}" || return 1
        echo "Timers stay off as before: ${off[*]}"
    fi
    if [[ ${#fresh[@]} -gt 0 ]]; then
        systemctl --user enable --now "${fresh[@]}" || return 1
    fi
    for timer in "${ACTIVE[@]}"; do
        # The wake timers of all areas have a way of their own, start_wake. One of off was disabled,
        # but still active: its start would start the service at once.
        if [[ $timer != vbkb-wake* && " ${fresh[*]} ${off[*]} " != *" $timer "* ]]; then
            active+=("$timer")
        fi
    done
    if [[ ${#active[@]} -gt 0 ]]; then
        systemctl --user start "${active[@]}" || return 1
    fi
    if [[ ${#RAN[@]} -gt 0 ]]; then
        systemctl --user start --no-block "${RAN[@]}" || return 1
    fi
    echo "Started: ${fresh[*]} ${active[*]} ${RAN[*]}"
    for area in "${AREAS[@]}"; do
        start_wake "$area" || result=1
    done
    return "$result"
}

start_wake() {
    # start_wake AREA: its wake timer as before the update. The setup may have taken it out (no wake
    # plan any more); a new one it has already switched on itself.
    local timer
    timer=$(unit_name wake "$1").timer
    if [[ ! -e $UNIT_DIR/$timer || " ${PRESENT[*]} " != *" $timer "* ]]; then
        return 0
    fi
    if [[ " ${ENABLED[*]} " != *" $timer "* ]]; then
        systemctl --user disable --now "$timer" || return 1
        echo "Timers stay off as before: $timer"
        # Not the status of echo: it fails if nobody reads the output any more.
        return 0
    elif [[ " ${ACTIVE[*]} " == *" $timer "* ]]; then
        # enable, not only start: a setup that took it out before the way back has disabled it.
        switch_wake_on "$1"
    else
        systemctl --user enable "$timer"
    fi
}

find_off_hint() {
    # OFF_HINT, for the end of an update: the areas whose service does not run. After a killed
    # update the next one takes its timer for switched off on purpose. Another area or a check that
    # runs says nothing about it. RAN: just started, perhaps not active yet.
    local area name still=""
    local -a AREAS=()
    OFF_HINT=""
    own_areas
    for area in "${AREAS[@]}"; do
        name=$(unit_name service "$area")
        if [[ " ${RAN[*]} " != *" $name.service "* ]] &&
            ! systemctl --user is-active --quiet "$name.timer" "$name.service" 2>/dev/null; then
            still+="${still:+, }the area ${area:-without a name} (--setup${area:+ --area $area})"
        fi
    done
    if [[ -n $still ]]; then
        OFF_HINT=$'\n'"vbkb stands still, its service does not run: $still."
        OFF_HINT+=" This call switches it on. $SETUP_HINT"
    fi
}

save_units() {
    # For restore_units, in the temporary folder of this run.
    local name
    mkdir -- "$TMP/units" || return 1
    for name in "${PRESENT[@]}"; do
        cp -- "$UNIT_DIR/$name" "$TMP/units/$name" || return 1
    done
}

restore_units() {
    # The unit files from before a failed setup; new ones are renamed, never deleted.
    local name
    for name in "${UNIT_FILES[@]}"; do
        if [[ -e $TMP/units/$name ]]; then
            cp -- "$TMP/units/$name" "$UNIT_DIR/$name" || return 1
        elif [[ -e $UNIT_DIR/$name ]]; then
            if [[ $name == *.timer ]]; then
                systemctl --user disable "$name" || return 1
            fi
            mv -- "$UNIT_DIR/$name" "$(free_name "$UNIT_DIR/$name.removed-$(date +%F)")" || return 1
        fi
    done
    systemctl --user daemon-reload
}

running_vbkb() {
    # LEFT: what still runs of this installation: the program from its .venv, or this script as
    # the starter of a unit (--run).
    local folder
    local -a words=()
    LEFT=()
    for folder in /proc/[0-9]*; do
        words=()
        { mapfile -d '' -t words <"$folder/cmdline"; } 2>/dev/null
        if [[ ${#words[@]} -eq 0 ]]; then
            continue
        fi
        if [[ ${words[0]} == "$CODE/.venv/"* || " ${words[*]} " == *" $SELF --run "* ||
            " ${words[*]} " == *" $STARTER "* ]]; then
            LEFT+=("process ${folder##*/}")
        fi
    done
}

wait_for_end() {
    # Waits until nothing of this installation runs any more; at the limit LEFT names the rest and
    # the return value is 1. Nothing is killed.
    local waited=0
    while true; do
        running_vbkb
        if [[ ${#LEFT[@]} -eq 0 ]]; then
            return 0
        fi
        if [[ $waited -ge $WAIT_SECONDS ]]; then
            return 1
        fi
        if [[ $waited -eq 5 ]]; then
            echo "Still running: ${LEFT[*]}. Waiting at most $WAIT_SECONDS s."
        fi
        sleep 1
        waited=$((waited + 1))
    done
}

go_back() {
    # The old state; the reason of a failure lands in BACK_ERROR.
    local -a options=(--quiet --force)
    if [[ $SETUP_BEGUN -eq 1 ]]; then
        if ! stop_units; then
            BACK_ERROR="the units cannot be stopped"
            return 1
        fi
        if ! wait_for_end; then
            BACK_ERROR="still running after $WAIT_SECONDS s: ${LEFT[*]}"
            return 1
        fi
    fi
    if [[ -z $BRANCH ]]; then
        options+=(--detach)
    fi
    # The clone was clean before the update, so --force overwrites nothing of anyone.
    if [[ $RENEW -eq 0 ]] && ! tool git checkout "${options[@]}" "$OLD" --; then
        BACK_ERROR="git checkout $OLD failed: $OUT"
        return 1
    fi
    sync_call "${OLD_EXTRAS[@]}"
    if [[ $DO_SYNC -eq 1 ]] && ! tool "${SYNC[@]}"; then
        BACK_ERROR="${SYNC[*]} failed: $OUT"
        return 1
    fi
    if [[ $SETUP_BEGUN -eq 1 ]] && ! restore_units; then
        BACK_ERROR="the unit files are not back in $UNIT_DIR"
        return 1
    fi
    if ! start_units; then
        BACK_ERROR="the units do not start"
        return 1
    fi
}

update_failed() {
    # The way back after a failed step, then the end with the reason.
    local reason="$*" i area words kind name step
    local -a calls=() off=() off_text=()
    trap '' INT TERM HUP
    echo "Update failed: $reason"
    if [[ $SWITCHED -eq 0 ]]; then
        OFF_HINT=""
        if start_units; then
            find_off_hint
        else
            echo "Not all units run again (systemctl --user list-timers): --setup switches the" \
                "timers on. $SETUP_HINT"
        fi
        finish "Update aborted, the code is unchanged: $reason$OFF_HINT" 1
    fi
    echo "Going back to the old state ..."
    if go_back; then
        if [[ $SETUP_BEGUN -eq 1 ]]; then
            echo "Docs the new setup has already put into the memory stay; vbkb docs brings back" \
                "those of the old state."
        fi
        find_off_hint
        finish "Update aborted, the old state is back ($OLD). Reason: $reason$OFF_HINT" 1
    fi
    sync_call "${OLD_EXTRAS[@]}"
    find_present
    for i in "${!AREAS[@]}"; do
        # With the config from before: the setup refuses another one than the units have. If the new
        # setup may have given them its config, they go first.
        area=${AREAS[$i]}
        if [[ $SETUP_BEGUN -eq 1 && ${AREA_CONFIGS[$i]} != "${OLD_CONFIGS[$i]}" ]]; then
            calls+=("     ./vbkb_setup.sh --remove${area:+ --area $area}")
        fi
        AREA_CONFIGS[i]=${OLD_CONFIGS[$i]}
        setup_call "$i"
        words=$(printf ' %q' "${SETUP_CALL[@]}")
        calls+=("     ./vbkb_setup.sh$words")
        # What was off before, right after the setup has started it. Not the checks, they are always
        # switched on.
        for kind in "${KINDS[@]}" wake; do
            name=$(unit_name "$kind" "$area").timer
            if [[ " ${PRESENT[*]} " != *" $name "* ||
                " ${ENABLED[*]} ${ON_TIMERS[*]} " == *" $name "* ]]; then
                continue
            fi
            off+=("$name")
            # Not &&: the wake timer may be gone after the setup.
            step="systemctl --user disable --now $name"
            if [[ $kind != wake ]]; then
                step+="; systemctl --user stop ${name%.timer}.service"
            fi
            calls+=("     $step")
        done
    done
    if [[ ${#off[@]} -gt 0 ]]; then
        off_text=("Off before the update: ${off[*]}; step 4 switches that off again after the setup.")
    fi
    printf '%s\n' \
        "The way back failed too: $BACK_ERROR" \
        "vbkb stands still, its timers may be off; --setup (step 4) switches them on." \
        "${off_text[@]}" \
        "By hand, once the reason is gone, in $CODE:" \
        "  1. systemctl --user stop ${STARTERS[*]} ${SERVICES[*]}" \
        "  2. git checkout --force $OLD" \
        "  3. ${SYNC[*]}" \
        "  4. ${calls[0]#     }" "${calls[@]:1}" \
        "  5. vbkb check"
    finish "Reason of the failed update: $reason" 1
}

pass_on() {
    # Standard input to the output, read to its end even if nobody reads the output any more: what
    # writes into this never meets a closed pipe.
    local line
    while IFS= read -r line || [[ -n $line ]]; do
        printf '%s\n' "$line" 2>/dev/null
    done
}

do_update() {
    local program head from step number=0 which="" code area i
    local -a steps=()
    for program in git uv; do
        if ! command -v "$program" >/dev/null; then
            not_updated "$program not found on PATH."
        fi
    done
    own_areas
    if [[ ${#AREAS[@]} -gt 1 && (-n $CONFIG || $RECONCILE_GIVEN -eq 1) ]]; then
        not_updated "several areas are set up, and --config and --reconcile-at would count for all" \
            "of them. Change a time with --setup --area NAME."
    fi
    if [[ ${#AREAS[@]} -eq 0 ]]; then
        AREAS=("")
    fi
    for area in "${AREAS[@]}"; do
        add_units area "$area"
    done
    add_units code
    # A question for a password would hang.
    export GIT_TERMINAL_PROMPT=0
    if ! tool git rev-parse --show-prefix || [[ -n $OUT ]]; then
        not_updated "$CODE is not a git clone of its own."
    fi
    tool git status --porcelain || not_updated "$(tool_error "git status" $?)"
    if [[ -n $OUT ]]; then
        not_updated "the code folder has changes of its own:"$'\n'"$OUT"
    fi
    tool git fetch --quiet --tags || not_updated "$(tool_error "git fetch --tags" $?)"
    find_target
    tool git rev-parse HEAD || not_updated "$(tool_error "git rev-parse HEAD" $?)"
    head=$OUT
    # On the named commit already: the setup is renewed all the same, add-ons outside the code
    # folder may have changed and running processes still use their old state.
    RENEW=0
    DO_SYNC=1
    if [[ -n $COMMIT && $head == "$TARGET" ]]; then
        RENEW=1
        if [[ ${#EXTRA_NAMES[@]} -eq 0 ]]; then
            DO_SYNC=0
        fi
    elif [[ $head == "$TARGET" ]]; then
        find_off_hint
        finish "Already on the target ($TARGET_NAME); nothing changed.$OFF_HINT" 0
    fi
    if [[ -n $TARGET_TAG ]] && tool git merge-base --is-ancestor "$TARGET" "$head"; then
        find_off_hint
        finish "Already newer than the newest release ($TARGET_NAME); nothing changed." \
            "An older state only with --commit.$OFF_HINT" 0
    fi
    BRANCH=$(git -C "$CODE" symbolic-ref --quiet --short HEAD)
    OLD=${BRANCH:-$head}
    from=$head
    if [[ -n $BRANCH ]]; then
        from+=" (branch $BRANCH)"
    fi
    tool git cat-file -e "$TARGET:vbkb_setup.sh" ||
        not_updated "the target ($TARGET_NAME) has no vbkb_setup.sh."
    choose_extras
    find_units
    # The setup would end with an error and the update go back again.
    check_linger
    if [[ -n $LINGER_MESSAGE ]]; then
        not_updated "$LINGER_MESSAGE"
    fi
    # Likewise. A config that is not readable stops nothing here: the update may be the repair.
    for i in "${!AREAS[@]}"; do
        check_area_locations "${AREA_CONFIGS[$i]}"
        if [[ $VALUE_CODE -eq 0 && ${#MESSAGES[@]} -gt 0 ]]; then
            not_updated "${AREAS[$i]:+area ${AREAS[$i]}: }${MESSAGES[*]}"
        fi
    done
    if [[ $RENEW -eq 1 && $DRY_RUN -eq 1 ]]; then
        echo "Already on the target ($TARGET_NAME): the code stays, setup would be renewed."
    elif [[ $RENEW -eq 1 ]]; then
        echo "Already on the target ($TARGET_NAME): the code stays, setup renewed."
    fi
    echo "From:   $from"
    echo "Target: $TARGET_NAME"
    if [[ ${#EXTRAS[@]} -gt 0 ]]; then
        echo "Extras: ${EXTRAS[*]}"
    else
        echo "Extras: none"
    fi
    if [[ ${#GONE[@]} -gt 0 ]]; then
        echo "Extra no longer there in the target, left out: ${GONE[*]}"
    fi
    sync_call "${EXTRAS[@]}"
    if [[ $DRY_RUN -eq 1 ]]; then
        steps=("stop the units (${ACTIVE[*]} ${RUNNING[*]}) and wait until vbkb has ended")
        if [[ $RENEW -eq 0 ]]; then
            steps+=("git checkout --detach $TARGET")
            which=" (the new script)"
        fi
        if [[ $DO_SYNC -eq 1 ]]; then
            steps+=("${SYNC[*]}")
        fi
        for i in "${!AREAS[@]}"; do
            setup_call "$i"
            steps+=("vbkb_setup.sh ${SETUP_CALL[*]}$which")
        done
        steps+=("start the units")
        echo "Steps:"
        for step in "${steps[@]}"; do
            number=$((number + 1))
            echo "  $number. $step"
        done
        finish "Trial: nothing changed." 0
    fi

    SWITCHED=0
    SETUP_BEGUN=0
    save_units || not_updated "the unit files cannot be copied to $TMP."
    trap 'update_failed "interrupted"' INT TERM HUP
    # A closed output (| tee with Ctrl+C, a lost ssh) must not end the update halfway, with the
    # units stopped. An echo then only fails; from here on no step may depend on its status.
    trap '' PIPE
    echo "Stopping the units ..."
    stop_units || update_failed "the units cannot be stopped."
    wait_for_end ||
        update_failed "vbkb still runs after $WAIT_SECONDS s: ${LEFT[*]}. End it, then repeat."
    SWITCHED=1
    if [[ $RENEW -eq 0 ]]; then
        tool git checkout --quiet --detach "$TARGET" -- ||
            update_failed "$(tool_error "git checkout" $?)"
    fi
    if [[ $DO_SYNC -eq 1 ]]; then
        echo "${SYNC[*]} ..."
        tool "${SYNC[@]}" || update_failed "$(tool_error "${SYNC[*]}" $?)"
    fi
    # A process of its own: this one still runs the old script. The new one leaves the timers
    # alone (VBKB_SETUP_HOLD), they start at the end. Through pass_on: the programs it calls would
    # fail at a closed output, and the setup with them.
    SETUP_BEGUN=1
    for i in "${!AREAS[@]}"; do
        setup_call "$i"
        VBKB_SETUP_HOLD=1 bash "$SELF" "${SETUP_CALL[@]}" 2>&1 | pass_on
        code=${PIPESTATUS[0]}
        if [[ $code -ne 0 ]]; then
            area=${AREAS[$i]}
            update_failed "the setup of the new state${area:+ for the area $area} ended with exit" \
                "code $code (see above)."
        fi
    done
    start_units || update_failed "the units do not start."
    trap - INT TERM HUP
    find_off_hint
    if [[ $RENEW -eq 1 ]]; then
        finish "Setup renewed, the code was already at $TARGET_NAME. Then vbkb check.$OFF_HINT" 0
    fi
    finish "Updated to $TARGET_NAME. Then vbkb check.$OFF_HINT" 0
}


# --- Choice of the action ------------------------------------------------------------------------

SETUP=0
REMOVE=0
UPDATE=0
DRY_RUN=0
RESET=""
RUN=""
AREA=""
RECONCILE_GIVEN=0
COMMIT=""
EXTRA_NAMES=()
CONFIG=""
CONFIG_FOLDER=""
TIMERS=()
ON_TIMERS=()
UNIT_FILES=()
RAN=()
MACHINE_TYPE=""
WAIT_SECONDS=600

while [[ $# -gt 0 ]]; do
    option=$1
    case $option in
        --setup) SETUP=1 ;;
        --remove) REMOVE=1 ;;
        --update) UPDATE=1 ;;
        --dry-run) DRY_RUN=1 ;;
        -h | --help)
            usage
            exit 0
            ;;
        --area | --reset | --run | --reconcile-at | --config | --config-folder | --machine-type | \
            --wait-seconds | --commit | --extra)
            if [[ $# -lt 2 || -z $2 || $2 == --* ]]; then
                wrong_call "$option needs a value."
            fi
            value=$2
            shift
            case $option in
                --area)
                    valid_area "$value" ||
                        wrong_call "--area needs a name of A-Z a-z 0-9 _ - (at most 61, no _ or - first), not $value."
                    AREA=$value
                    ;;
                --reset)
                    RESET=${value,,}
                    [[ $RESET == config ]] || wrong_call "--reset knows only config, not $value."
                    ;;
                --run)
                    RUN=${value,,}
                    [[ $RUN =~ ^[a-z]+$ && " ${KINDS[*]} " == *" $RUN "* ]] ||
                        wrong_call "--run knows ${KINDS[*]}, not $value."
                    ;;
                --reconcile-at)
                    [[ $value =~ ^([01][0-9]|2[0-3]):[0-5][0-9]$ ]] ||
                        wrong_call "--reconcile-at needs HH:MM (00:00 to 23:59), not $value."
                    DAILY_AT[reconcile]=$value
                    RECONCILE_GIVEN=1
                    ;;
                --commit)
                    [[ $value =~ ^[0-9a-fA-F]{7,64}$ ]] ||
                        wrong_call "--commit needs the number of a commit (at least 7 digits), not $value."
                    COMMIT=$value
                    ;;
                --extra)
                    # Several names may follow.
                    while true; do
                        [[ $value =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] ||
                            wrong_call "--extra needs the name of an extra, not $value."
                        EXTRA_NAMES+=("$value")
                        if [[ $# -lt 2 || $2 == -* ]]; then
                            break
                        fi
                        value=$2
                        shift
                    done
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

actions=$((SETUP + REMOVE + UPDATE))
if [[ -n $RESET ]]; then
    actions=$((actions + 1))
fi
if [[ -n $RUN ]]; then
    actions=$((actions + 1))
fi
if [[ $actions -gt 1 ]]; then
    wrong_call "only one action at a time (--setup, --remove, --reset, --run, --update)."
fi
if [[ $DRY_RUN -eq 1 && $SETUP -eq 0 && $REMOVE -eq 0 && $UPDATE -eq 0 ]]; then
    wrong_call "--dry-run goes only with --setup, --remove or --update."
fi
if [[ -n $AREA && ($UPDATE -eq 1 || -n $RESET) ]]; then
    wrong_call "--area goes only with --setup, --remove and --run; --update takes every area."
fi
if [[ -n $RUN && ${SCOPES[$RUN]} == code && (-n $AREA || -n $CONFIG) ]]; then
    wrong_call "--run $RUN takes every area with its config; --area and --config do not go with it."
fi
if [[ $UPDATE -eq 0 && (-n $COMMIT || ${#EXTRA_NAMES[@]} -gt 0) ]]; then
    wrong_call "--commit and --extra go only with --update."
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

# In braces: bash reads the whole block, exit included, before it starts. The update exchanges this
# file while it runs, and bash reads a script piece by piece; the functions are in memory already.
{
    if [[ -n $RUN ]]; then
        do_run
    elif [[ -n $RESET ]]; then
        do_reset
    elif [[ $REMOVE -eq 1 ]]; then
        do_remove
    elif [[ $UPDATE -eq 1 ]]; then
        do_update
    else
        do_setup
    fi
    # Every action ends by itself; this only keeps bash from reading on in an exchanged file.
    # shellcheck disable=SC2317
    exit
}
