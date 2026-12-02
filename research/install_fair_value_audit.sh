#!/usr/bin/env bash
# Install read-only recorders on the existing pm-recorder research machine.
set -euo pipefail
umask 077

if [[ "$(id -u)" != 0 ]]; then
    printf '%s\n' 'Run as root in the research droplet console.' >&2
    exit 1
fi

# A DigitalOcean droplet name can differ from the Linux hostname. Verify
# the known research recorder installation before changing anything.
research_unit_matches() {
    local unit="$1" directory="$2"
    [[ "$(systemctl show --property=LoadState --value "$unit")" == loaded &&
       "$(systemctl show --property=User --value "$unit")" == pmbot &&
       "$(systemctl show --property=WorkingDirectory --value "$unit")" == "$directory" ]]
}
if ! id pmbot >/dev/null 2>&1 ||
    ! research_unit_matches pm-recorder.service /opt/pm-recorder/app ||
    ! research_unit_matches nba-collector.service /opt/pm-recorder/sports; then
    printf '%s\n' \
        'This console does not match the research droplet.' \
        'Open the droplet with pm-recorder.service and nba-collector.service installed under pmbot.' >&2
    exit 1
fi
revision="${1:-}"
if [[ ! "$revision" =~ ^[0-9a-f]{40}$ ]]; then
    printf '%s\n' 'Pass the full sports-market-maker commit SHA to install.' >&2
    exit 1
fi

root=/opt/pm-fair-value-audit
cfg=/etc/pm-fair-value-audit
app="$root/releases/$revision"
install -d -m 0755 "$root" "$root/releases"
install -d -m 0700 "$cfg"

if [[ ! -e "$cfg/odds.env" && -t 0 ]]; then
    read -rsp 'Odds API key for NCAA (Enter to start NBA only): ' odds_key
    printf '\n'
    if [[ -n "$odds_key" ]]; then
        if [[ ! "$odds_key" =~ ^[[:alnum:]_-]+$ ]]; then
            printf '%s\n' 'Unexpected Odds API key format.' >&2
            exit 1
        fi
        printf 'ODDS_API_KEY=%s\n' "$odds_key" > "$cfg/odds.env"
    fi
    unset odds_key
fi

if [[ ! -e "$app/.installed" ]]; then
    stage=$(mktemp -d "$root/releases/.install-XXXXXXXX")
    trap 'rm -rf -- "$stage"' EXIT
    git -C "$stage" init -q checkout
    git -C "$stage/checkout" remote add origin https://github.com/akilatrades/sports-market-maker.git
    git -C "$stage/checkout" sparse-checkout set research kalshi markets live
    git -C "$stage/checkout" fetch --depth=1 --filter=blob:none origin "$revision"
    git -C "$stage/checkout" checkout --detach "$revision"
    python3 -m venv "$stage/venv"
    "$stage/venv/bin/python" -m pip install -q -r "$stage/checkout/requirements.txt"
    (cd "$stage/checkout" && "$stage/venv/bin/python" -m research.fair_value_recorder --help >/dev/null)
    touch "$stage/.installed"
    # The release contains public code and dependencies. The service user
    # needs to read them while the separate state directory stays private.
    chmod -R a+rX "$stage/checkout" "$stage/venv"
    chmod 0755 "$stage"
    mv -T "$stage" "$app"
    trap - EXIT
fi

cat > "$root/run" <<'RUN'
#!/usr/bin/env bash
set -euo pipefail
umask 077
action="$1"
family="$2"
case "$action:$family" in
    record:ncaa-winners|settle:ncaa-winners|settle:nba-props)
        exec ../venv/bin/python -m research.fair_value_recorder "$action" --family "$family" --out "$STATE_DIRECTORY/$family"
        ;;
    record:nba-props)
        # Use the existing public, timestamped NBA data feed.
        inputs="$STATE_DIRECTORY/nba-inputs"
        mkdir -p "$inputs"
        staged=$(mktemp -d "$inputs/.refresh-XXXXXXXX")
        trap 'rm -rf -- "$staged"' EXIT
        base=https://raw.githubusercontent.com/akilatrades/sports-market-maker/main/outputs
        curl -fsS --max-time 20 "$base/projections/latest.csv" -o "$staged/projections.csv"
        curl -fsS --max-time 20 "$base/books/nba_latest.csv" -o "$staged/books.csv"
        ../venv/bin/python -m research.fair_value_recorder record --family nba-props \
            --out "$STATE_DIRECTORY/$family" --projections "$staged/projections.csv" \
            --nba-books "$staged/books.csv"
        ;;
    *) exit 2 ;;
esac
RUN
chmod 0755 "$root/run"

for action in record settle; do
    if [[ "$action" == record ]]; then
        when='*-*-* *:00/5:00'
        time_limit=4min45s
    else
        when='*-*-* *:02:00'
        time_limit=15min
    fi
    cat > "/etc/systemd/system/pm-fair-value-$action@.service" <<EOF_SERVICE
[Unit]
Description=Kalshi fair-value audit $action (%i)
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
User=pmbot
WorkingDirectory=$app/checkout
StateDirectory=pm-fair-value-audit
StateDirectoryMode=0700
EnvironmentFile=-$cfg/odds.env
Environment=OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
ExecStart=$root/run $action %i
TimeoutStartSec=$time_limit
UMask=0077
Nice=10
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
EOF_SERVICE
    cat > "/etc/systemd/system/pm-fair-value-$action@.timer" <<EOF_TIMER
[Unit]
Description=Schedule Kalshi fair-value audit $action (%i)

[Timer]
OnCalendar=$when
AccuracySec=1s
Persistent=true

[Install]
WantedBy=timers.target
EOF_TIMER
done

systemctl daemon-reload
systemctl enable --now pm-fair-value-record@nba-props.timer pm-fair-value-settle@nba-props.timer
systemctl start pm-fair-value-record@nba-props.service
if [[ -s "$cfg/odds.env" ]]; then
    systemctl enable --now pm-fair-value-record@ncaa-winners.timer pm-fair-value-settle@ncaa-winners.timer
    systemctl start pm-fair-value-record@ncaa-winners.service
else
    printf '%s\n' 'NBA started. NCAA still needs the Odds API key on this machine.'
fi
systemctl list-timers 'pm-fair-value-*' --no-pager
