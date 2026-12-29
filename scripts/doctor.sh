#!/usr/bin/env bash
# `openupscale.sh doctor`: say what is missing and how to fix it. Sourced by openupscale.sh, after
# scripts/checks.sh. Changes nothing and prints no secrets.

# The secret files are there, private, and readable by the containers. Their content is not looked at.
check_secrets() {
    local folder user
    folder=$(secrets_dir)
    if [[ ! -s $folder/db_password ]]; then
        bad "the web app has no database password in $folder" "scripts/make_secrets.sh"
        return 0
    fi
    user=$(env_value PUID)
    if [[ $(stat -c %u:%a "$folder/db_password") == "${user:-1000}:600" ]]; then
        ok "secret files are private to user ${user:-1000}"
    else
        bad "secret files must be mode 600 and belong to user ${user:-1000} (PUID in .env)" \
            "set PUID to the owner of $folder, then scripts/make_secrets.sh"
    fi
    ! grep -qE '^(POSTGRES_PASSWORD|PLEX_TOKEN)=.' "$ROOT/.env" \
        || warn "a secret is still in .env, where it is not used" "scripts/make_secrets.sh"
    if [[ -s $folder/household_passphrase_argon2 ]]; then
        ok "web app asks for the household passphrase"
    elif open_without_signin; then
        warn "web app is open to your network without sign-in, also for uploads" "scripts/set_passphrase.sh"
    fi
}

# The container that brings the database up to date stops when it is done; the api waits for it to succeed.
check_migration() {
    local code
    code=$(cd "$ROOT" && docker compose ps --all --format '{{.ExitCode}}' migrate 2> /dev/null) || return 0
    [[ -z $code || $code == 0 ]] \
        || bad "the web app's database could not be brought up to date" "./openupscale.sh logs migrate"
}

check_app() {
    if ! web_is_set_up; then
        ok "web app is not set up (optional: ./setup-openupscale.sh --web)"
        return 0
    fi
    local name folder image port bind running service services stopped=()
    for name in MEDIA_TV MEDIA_MOVIES MEDIA_HOME MEDIA_PICTURES OUTPUT_DIR WORK_DIR MODEL_STORE_DIR; do
        folder=$(env_value "$name")
        # An unused media folder is empty.
        [[ -n $folder || $name != MEDIA_* ]] || continue
        folder=$(from_root "$folder")
        [[ -d $folder ]] \
            || bad "web app: the $name folder does not exist: $folder" "./setup-openupscale.sh --web (see --help)"
    done
    # In a subshell, because it stops at what it finds.
    (check_upload_dir) 2> /dev/null \
        || bad "web app: UPLOAD_DIR is inside a media folder or shares a folder with OUTPUT_DIR: ${upload_dir:?}" \
            "choose another folder in .env"
    [[ -d $upload_dir ]] || warn "web app: the folder for uploads does not exist: $upload_dir" "./openupscale.sh start"
    command -v docker > /dev/null && docker compose version > /dev/null 2>&1 || return 0
    check_secrets
    check_migration
    ! database_not_copied \
        || bad "the web app's database is still in PostgreSQL 17" "scripts/migrate_pg17_to_18.sh"
    for name in api worker frontend; do
        image=$(web_image "$name")
        has_image "$image" || bad "web app image is missing: $image" "./setup-openupscale.sh --web"
    done
    # Compose's own messages can quote settings, so they are dropped.
    running=$(cd "$ROOT" && docker compose ps --status running --services 2> /dev/null) || running=""
    if [[ -z $running ]]; then
        warn "web app is not running" "./openupscale.sh start"
        return 0
    fi
    services=(postgres redis api worker downloader frontend)
    [[ -z $(env_value WORKER_GPU_2) ]] || services+=(worker-2)
    [[ -z $(env_value WORKER_GPU_3) ]] || services+=(worker-3)
    for service in "${services[@]}"; do
        grep -qx "$service" <<< "$running" || stopped+=("$service")
    done
    ((${#stopped[@]} == 0)) \
        || bad "web app services are not running: ${stopped[*]}" "./openupscale.sh logs ${stopped[0]}"
    port=$(env_value APP_PORT)
    bind=$(env_value APP_BIND)
    [[ -n $bind && $bind != 0.0.0.0 ]] || bind=127.0.0.1
    if curl -fsS --max-time 5 -o /dev/null "http://$bind:${port:-5480}/health" 2> /dev/null; then
        ok "web app answers at http://$bind:${port:-5480}"
    else
        bad "web app does not answer at http://$bind:${port:-5480}" "./openupscale.sh logs api"
    fi
}

cmd_doctor() {
    # Set by scripts/checks.sh.
    : "${model_store:?}" "${problems:?}" "${warnings:?}"
    check_tools
    check_docker "$(web_is_set_up && echo web)"
    # The web app has its own cards, saved in .env; check those unless another was asked for.
    local card=${gpu:?} saved
    saved=$(app_cards)
    [[ -n ${gpu_given:-} || -n ${OPENUPSCALE_GPU:-} || -z $saved ]] || card=$saved
    CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES=${card%%,*} check_nvenc
    list_gpus
    check_gpus "$card"
    check_images
    check_photo_tools
    check_weights
    check_disk "the output folder" "${out_dir:?}"
    check_disk "the model store" "$model_store"
    local docker_root
    docker_root=$(docker info --format '{{.DockerRootDir}}' 2> /dev/null) && [[ -d $docker_root ]] \
        && check_disk "Docker's storage" "$docker_root"
    check_app
    echo
    if ((problems)); then
        echo "$problems problem(s), $warnings warning(s). Fix the FAIL lines, then run doctor again."
        return 1
    fi
    echo "Ready. $warnings warning(s)."
}
