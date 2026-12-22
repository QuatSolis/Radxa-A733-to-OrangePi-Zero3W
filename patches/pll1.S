// Orange Pi Zero 3W, 6.6.98-sun60iw2, combo0_configure_usb_dp.isra.0.
// Equivalent of Orange Pi PR 139 at the shared tail for both cable orientations.
.text
    ldr     x1, [x0, #16]
    add     x1, x1, #0x1c, lsl #12
    dmb     oshst
    mov     w2, #3
    strh    w2, [x1, #6]
    dmb     oshst
    mov     w2, #11
    strh    w2, [x1, #10]
    add     x1, x1, #12
    dmb     oshst
    mov     w2, #0x2224
    strh    w2, [x1]
