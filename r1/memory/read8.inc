.org 0x7f4
.word 0
/* Based on the LPDDR4 branch of stock +0x506c. R6=CH, R7=CS.
 * MRR only, bit 0 is always 1 on launch. Wait for idle before touching
 * the selector. Never restore a command with a set trigger bit.
 * A nonzero result cancels ALL remaining queries, with no retry or reset.
 * Return r0=status, r1=decoded byte, r2=raw controller result.
 */
.Lread8:                         /* 0x7f8 */
    push {r4,r5,r6,lr}
    movw r4,#0x0080
    movt r4,#0x0a11
    add.w r4,r4,r6,lsl #22
    movs r0,#1                   /* pre-command wait */
    bl .Lidle
    cbnz r0,.Lread_exit
    ldr r5,[r4,#0]               /* MRCTRL0 */
    cmp r5,#0
    bmi .Lbusy
    ldr r3,[r4,#4]               /* MRCTRL1 */
    push {r3,r5}
    movs r1,#0x10
    lsls r1,r1,r7
    orr r1,r1,#1
    str r1,[r4,#0]
    mov.w r2,#0x800              /* MR8 address in bits [15:8] */
    str r2,[r4,#4]
    dsb sy
    orr r1,r1,#0x80000000
    str r1,[r4,#0]
    dsb sy
    movs r0,#2                   /* completion wait */
    bl .Lidle
    pop {r3,r5}
    cbnz r0,.Lread_exit
    dsb sy
    movw r2,#0x002c
    movt r2,#0x0a02
    cmp r6,#0
    ite eq
    ldreq r2,[r2]
    ldrne r2,[r2,#0x14]
    ite eq
    ubfxeq r1,r2,#8,#8
    uxtbne r1,r2
    dsb sy
    str r3,[r4,#4]
    str r5,[r4,#0]               /* saved GO=0; no new command */
    dsb sy
.Lread_exit:
    pop {r4,r5,r6,pc}
.Lbusy:
    movs r0,#1
    b .Lread_exit

.org 0x874
.word 0
.Lidle:                          /* 0x878 */
    mov.w r2,#0x10000
.Lpoll:
    ldr r1,[r4,#0]
    cmp r1,#0
    bmi .Lwait
    ldr r1,[r4,#0x10]            /* MRSTAT */
    tst r1,#1
    beq .Lready
.Lwait:
    subs r2,#1
    bne .Lpoll
    bx lr
.Lready:
    movs r0,#0
    bx lr
.balign 4
