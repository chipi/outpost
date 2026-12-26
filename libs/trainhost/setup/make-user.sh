#!/bin/sh
# Make (or, with --undo, remove) the user a local trainer runs recipes as (RFC-0057 step 5; docs/guides/train-as-another-user.md).
#
#     sudo sh libs/trainhost/setup/make-user.sh            make it
#     sudo sh libs/trainhost/setup/make-user.sh --dry-run  print the commands, change nothing
#     sudo sh libs/trainhost/setup/make-user.sh --undo     remove it (asks; stops if the user has processes)
#
# Run it from your own login with sudo: the operator is $SUDO_USER, and the script stops when that is empty or root. It is safe to run twice, it checks each step after it, and it
# stops at the first thing that fails. It makes the user `outpost-train` (home /var/lib/outpost-train), the work folder /var/lib/outpost-train (owner you, group outpost-train, mode
# 3770), the folder /var/lib/outpost-python (owner you, group outpost-train, mode 2750) and /etc/sudoers.d/outpost-train, which lets you run commands as that user and as no one else.
set -eu

USER_NAME=outpost-train
WORK=/var/lib/outpost-train
PYDIR=/var/lib/outpost-python
SUDOERS=/etc/sudoers.d/outpost-train
DRAFT=/root/outpost-train.sudoers
DRY=0
UNDO=0

for arg in "$@"; do
    case "$arg" in
        --dry-run) DRY=1 ;;
        --undo) UNDO=1 ;;
        *) echo "make-user.sh: unknown option $arg (use --dry-run, --undo)" >&2; exit 2 ;;
    esac
done

OP="${SUDO_USER:-}"
if [ -z "$OP" ] || [ "$OP" = root ]; then
    echo "make-user.sh: SUDO_USER is empty or root. Run it from your own login: sudo sh libs/trainhost/setup/make-user.sh" >&2
    exit 1
fi
if [ "$DRY" = 0 ] && [ "$(id -u)" != 0 ]; then
    echo "make-user.sh: run it with sudo (it makes a user and writes /etc/sudoers.d)" >&2
    exit 1
fi

run() {
    echo "+ $*"
    if [ "$DRY" = 0 ]; then "$@"; fi
}

verify() {     # verify WHAT EXPECTED ACTUAL
    if [ "$2" != "$3" ]; then
        echo "make-user.sh: $1 does not verify: expected '$2', found '$3'. Nothing after this step was done." >&2
        exit 1
    fi
    echo "  ok: $1 is $3"
}

if [ "$UNDO" = 1 ]; then
    if [ "$DRY" = 0 ] && [ -n "$(ps -u "$USER_NAME" -o pid= 2>/dev/null || true)" ]; then
        echo "make-user.sh: $USER_NAME has running processes (a job is live). Cancel it (outpost-train cancel JOB), stop outpost-train serve, then run this again." >&2
        ps -u "$USER_NAME" -o pid=,args= >&2 || true
        exit 1
    fi
    echo "This will delete, where it exists:"
    echo "  the sudoers rule  $SUDOERS and the draft $DRAFT"
    echo "  the user and group  $USER_NAME"
    echo "  the work folder  $WORK  (every job in it, and every result you did not fetch)"
    echo "  the python folder  $PYDIR"
    echo "It leaves your keys and the installation file."
    if [ "$DRY" = 0 ]; then
        printf 'Type yes to delete them: '
        read -r answer || answer=no
        if [ "$answer" != yes ]; then echo "nothing deleted"; exit 1; fi
    fi
    if [ -e "$SUDOERS" ]; then run rm -f "$SUDOERS"; fi
    if [ -e "$DRAFT" ]; then run rm -f "$DRAFT"; fi
    if getent passwd "$USER_NAME" >/dev/null 2>&1; then run userdel "$USER_NAME"; fi
    if getent group "$USER_NAME" >/dev/null 2>&1; then run groupdel "$USER_NAME"; fi
    if [ -e "$WORK" ]; then run rm -r "$WORK"; fi
    if [ -e "$PYDIR" ]; then run rm -r "$PYDIR"; fi
    echo "removed what existed. Left: your keys and the installation file; take the trainer entry's run_as, python and work out of the installation file."
    exit 0
fi

# 1. the user and its group
if getent passwd "$USER_NAME" >/dev/null 2>&1; then
    echo "the user $USER_NAME exists already: kept"
else
    run useradd --system -U --no-create-home --home-dir "$WORK" --shell /usr/bin/nologin "$USER_NAME"
fi
if [ "$DRY" = 0 ]; then
    getent passwd "$USER_NAME" >/dev/null || { echo "make-user.sh: the user $USER_NAME does not exist after useradd" >&2; exit 1; }
    getent group "$USER_NAME" >/dev/null || { echo "make-user.sh: the group $USER_NAME does not exist after useradd" >&2; exit 1; }
    echo "  ok: the user and the group $USER_NAME exist"
fi

# 2. the work folder: yours, group-writable, sticky and setgid (install -d does not change a folder that exists, so chown and chmod follow)
run install -d -o "$OP" -g "$USER_NAME" -m 3770 "$WORK"
run chown "$OP:$USER_NAME" "$WORK"
run chmod 3770 "$WORK"
if [ "$DRY" = 0 ]; then verify "the work folder $WORK (mode owner:group)" "3770 $OP:$USER_NAME" "$(stat -c '%a %U:%G' "$WORK")"; fi

# 3. the folder for its python: yours, readable by the group, not writable by it
run install -d -o "$OP" -g "$USER_NAME" -m 2750 "$PYDIR"
run chown "$OP:$USER_NAME" "$PYDIR"
run chmod 2750 "$PYDIR"
if [ "$DRY" = 0 ]; then verify "the python folder $PYDIR (mode owner:group)" "2750 $OP:$USER_NAME" "$(stat -c '%a %U:%G' "$PYDIR")"; fi

# 4. the sudoers rule: a draft, checked on its own line (a failure stops the script here, before anything reaches /etc/sudoers.d), then put in place
if [ "$DRY" = 0 ]; then
    printf '%s ALL=(%s) NOPASSWD: ALL\n' "$OP" "$USER_NAME" > "$DRAFT"
else
    echo "+ printf '%s ALL=(%s) NOPASSWD: ALL\\n' $OP $USER_NAME > $DRAFT"
fi
run visudo -cf "$DRAFT"
run install -m 0440 "$DRAFT" "$SUDOERS"
if [ "$DRY" = 0 ]; then
    verify "the sudoers file $SUDOERS (mode)" "440" "$(stat -c '%a' "$SUDOERS")"
    visudo -cf "$SUDOERS" >/dev/null
    echo "  ok: $SUDOERS passes visudo"
    rm -f "$DRAFT"
fi

echo
echo "made: the user $USER_NAME, $WORK (3770 $OP:$USER_NAME), $PYDIR (2750 $OP:$USER_NAME), $SUDOERS (0440: $OP may run commands as $USER_NAME, nobody else)"
echo "left for you: the python in $PYDIR (guide, section 3), the keys, the installation entry, the approver token. Undo: sudo sh $0 --undo"
