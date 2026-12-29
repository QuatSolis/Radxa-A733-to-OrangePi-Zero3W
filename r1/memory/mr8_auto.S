/* A733 Zero 3W BOOT0 V0.6035, P1 plus v6-compatible 1 GiB diagnostics.
 * Only the selected 1866 MHz para7, 0x310a/0x1001 ambiguity is examined.
 * No LPDDR mode writes.  Original 32-word profiles remain intact.
 * Caller has a 24-byte aligned frame while inside init_DRAM.
 */
.syntax unified
.cpu cortex-a7
.thumb
.text
.org 0x38
.Lselected:
.org 0x674
.Lpara7:

.org 0x6f4
.word 0
.global collect
.thumb_func
collect:
    /* r0=active ranks. Returns the single unanimous byte or a value >255. */
    push.w {r4-r10,lr}
    sub sp,sp,#16
    mov r8,r0
    movs r4,#0
    movs r5,#0
    movs r6,#0
    movs r7,#0
.Lnext:
    bl .Lread8
    cbnz r0,.Lread_error
    mov r9,r1
    mov r10,r2
    bl .Lread8
    cbnz r0,.Lread_error
    orrs.w r3,r6,r7
    it eq
    moveq r4,r9
    cmp r4,r9
    it ne
    movne r5,#1
    cmp r4,r1
    it ne
    movne r5,#1
    str r1,[sp,#0]
    str.w r10,[sp,#4]
    str r2,[sp,#8]
    mov r3,r9
    mov r2,r7
    mov r1,r6
    adr.w r0,.Lpair
    bl .Lprint
    adds r7,#1
    cmp r7,r8
    blo .Lnext
    movs r7,#0
    adds r6,#1
    cmp r6,#2
    blo .Lnext
    orr.w r0,r4,r5,lsl #8
.Lout:
    add sp,sp,#16
    pop.w {r4-r10,pc}
.Lread_error:
    mov r3,r0
    mov r2,r7
    mov r1,r6
    adr.w r0,.Ltimeout
    bl .Lprint
    mov.w r0,#0x200
    b .Lout

.org 0x774
.word 0
.global cache_filter
.thumb_func
cache_filter:
    /* Re-enter the vendor RAM-only reset path only after validating all SID
       words and only when the selected template is exactly LP4 para7. */
    cmp r5,#16
    bne.w .Lsid_loop
    adr.w r0,.Lselected
    adr.w r1,.Lpara7
    movs r2,#32
.Lcmp:
    ldr r3,[r0],#4
    ldr r12,[r1],#4
    cmp r3,r12
    bne.w .Lcache_accept
    subs r2,#1
    bne .Lcmp
    adr.w r0,.Lfresh
    bl .Lprint
    b.w .Lcache_reset
.balign 4
.Lfresh:
    .asciz "boot param - Z3P1 rescan para7\n"
.Ltimeout:
    .asciz "Z3P1 CH%d CS%d timeout=%d\n"

/* MRR sequence shared by the 1 GiB diagnostic and dual-rank candidate. */
.include "read8.inc"
.org 0x894
.Lpair:
    .asciz "Z3P1 MR8 CH%d CS%d val=%x/%x raw=%x/%x\n"
.Lpre:
    .asciz "Z3P1 PRE p1=%x p2=%x t13=%x\n"
.Lpost:
    .asciz "Z3P1 POST size=%d\n"

.org 0x8f4
.word 0
.global pre_gate
.thumb_func
pre_gate:
    cmp r0,#0
    beq.w .Lfailure
    push.w {r0-r3,r6-r12,lr}
    bl .Lshape
    cbz r0,.Lskip
    ldr r1,[r4,#0x18]
    ldr r2,[r4,#0x1c]
    ldr r3,[r4,#0x78]
    movw r0,#0x1001
    cmp r2,r0
    bne .Lskip
    movw r0,#0x6067
    cmp r3,r0
    bne .Lskip
    adr.w r0,.Lpre
    bl .Lprint
    movs r0,#2
    bl collect
    mov r1,r0
    ldr r2,[r4,#0x78]
    cmp r1,#0x10
    beq .Lselected_size
    cmp r1,#0x0c
    bne.w .Lreject
    orr.w r2,r2,#0x10000
    str r2,[r4,#0x78]
.Lselected_size:
    adr.w r0,.Lpick
    bl .Lprint
.Lskip:
    pop.w {r0-r3,r6-r12,lr}
    b.w .Lfinal

.org 0x974
.word 0
.global post_gate
.thumb_func
post_gate:
    push.w {r0-r3,r6-r12,lr}
    bl .Lshape
    cbz r0,.Lother
    mov r1,r5
    adr.w r0,.Lpost
    bl .Lprint
    movs r0,#2
    bl collect
    mov r1,r0
    ldr r2,[r4,#0x78]
    movw r3,#0x6067
    cmp r1,#0x0c
    beq .Lcheck3
    cmp r1,#0x10
    bne .Lreject
    cmp.w r5,#4096
    bne .Lreject
    b .Lcheckflag
.Lcheck3:
    cmp.w r5,#3072
    bne .Lreject
    orr.w r3,r3,#0x10000
.Lcheckflag:
    cmp r2,r3
    bne .Lreject
    mov r2,r5
    adr.w r0,.Lok
    bl .Lprint
.Ldone:
    pop.w {r0-r3,r6-r12,lr}
    cmp r0,#0
    mov r0,r5
    b.w .Lreturn
.Lreject:
    adr.w r0,.Lbad
    bl .Lprint
    pop.w {r0-r3,r6-r12,lr}
    b.w .Lfailure
.Lother:
    /* Only the 1 GiB, post-test, diagnostic-only path is added to P1. */
    cmp.w r5,#1024
    bne .Ldone
    ldr r1,[r4,#4]
    cmp r1,#8
    bne .Ldone
    b .Lone

.org 0x9f4
.word 0
.Lshape:
    movs r0,#0
    ldr r1,[r4,#4]
    cmp r1,#8
    bne .Lret
    ldr r1,[r4,#0]
    movw r2,#1866
    cmp r1,r2
    bne .Lret
    ldr r1,[r4,#0x18]
    movw r2,#0x310a
    cmp r1,r2
    bne .Lret
    ldrh r1,[r4,#0x1c]
    movw r2,#0x1001
    cmp r1,r2
    bne .Lret
    ldr r1,[r4,#0x78]
    bic.w r1,r1,#0x10000
    movw r2,#0x6067
    cmp r1,r2
    bne .Lret
    movs r0,#1
.Lret:
    bx lr
.balign 4
.Lpick:
    .asciz "Z3P1 SELECT mr8=%x t13=%x\n"
.Lok:
    .asciz "Z3P1 PASS mr8=%x size=%dMiB\n"

.org 0xa74
.word 0
.Lbad:
    .asciz "Z3P1 STOP code=%x\n"
.balign 4
.Lone:
    ldr r1,[r4]
    movw r2,#1866
    cmp r1,r2
    bne .Ldone
    ldr r1,[r4,#0x78]
    tst r1,#0x40
    beq .Ldone
    ldrh r1,[r4,#0x1c]
    movs r6,#1
    cmp r1,#1
    beq .Lone_read
    movw r2,#0x1001
    cmp r1,r2
    bne .Ldone
    movs r6,#2
.Lone_read:
    mov r1,r5
    mov r2,r6
    adr.w r0,.Lone_msg
    bl .Lprint
    mov r0,r6
    bl collect
    b .Ldone
.Lone_msg:
    .asciz "Z3P1 MR8 size=%dMiB ranks=%d\n"
.balign 4
.global probe_end
probe_end:
.org 0x29f0
.Lprint:
.org 0x2c18
.Lcache_reset:
.org 0x2c6c
.Lsid_loop:
.org 0x2c9c
    b.w cache_filter
.org 0x2ca0
.Lcache_accept:
.org 0x2d62
.Lfailure:
.org 0x2d64
.Lreturn:
.org 0x2d6e
.Lfinal:
.org 0x2d94
    b.w pre_gate
.org 0x2de8
    b.w post_gate
