# Zero 3W v5. Isolate the temporary mounts from the running desktop.
__zero3w_install_tf() {
    local helper=/usr/lib/rsetup/zero3w/install.py
    if ! /usr/bin/unshare --mount --propagation private /usr/bin/python3 -I -B "$helper" --menu; then
        msgbox "The Zero 3W installer exited abnormally. Keep the TF card inserted and check the console."
    fi
    return 0
}

__system_bootloader_menu() {
    menu_init
    menu_add __zero3w_install_tf "Install current TF system to eMMC"
    menu_add_separator
