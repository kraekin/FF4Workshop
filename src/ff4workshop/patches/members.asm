; Lets anybody join with the level and stats of somebody else who has left. Only in ROMs where
; the lists of who joins with what, and who is kept where, are changed.
; Assemble with: uv run python tools/assemble_patches.py
;
; The original only knows characters who come back as themselves, and an empty place gives a
; character without HP. Here everyone gets their own class, number and hands afterwards, and the
; starting stats count if nobody is there, or if the level there is too low for the joining one.
; services/data/joining.py writes the lists.
;
; The routines of the game that are called here are named as in the everything8215/ff4
; disassembly (GPL-3.0). Their addresses are those of the US version 1.1.

lorom

!Who = $09D5                    ; the number after the command in the event, from 1
!Event = $B3
!Slot = $3D                     ; where the new one goes in the party
!CharAddTbl = $E69A             ; CharRemoveTbl in the source
!RestoreChar = $E5E4
!LoadCharProp = $E60D
!FullOfHP = $E5B5               ; the rest of the command: Rydia's class, HP, MP and gear

org $00E597
        jmp Join

org $00FD60                     ; $FD40 and $FD50 belong to settings of cutscenes
Join:
        ldx !Event
        lda.w !Who,x
        dec
        tay
        phy
        lda.w !CharAddTbl,y
        bpl Fresh
        jsr !RestoreChar
        plx
        phx
        ldy !Slot
        lda.w $1000,y
        and #$1F
        beq Fresh               ; nobody was there
        lda.w $1002,y
        cmp.w Lowest,x
        bcs Own
Fresh:
        ldx !Slot               ; the gear of the last one here, for Tellah, who gets no new gear
        stz.w $1030,x
        stz.w $1031,x
        stz.w $1032,x
        stz.w $1033,x
        stz.w $1034,x
        stz.w $1035,x
        stz.w $1036,x
        plx
        phx
        ldy !Slot
        phy
        lda.w Records,x
        jsr !LoadCharProp       ; this divides the slot by 2
        ply
        sty !Slot
        plx
        phx
Own:
        lda.w $1001,y
        and #$1F
        cmp.w Classes,x
        beq +
        lda.w $1001,y           ; another class: only keep the row
        and #$80
        ora.w Classes,x
        sta.w $1001,y
+       lda.w Numbers,x
        sta.w $1000,y
        plx
        jmp !FullOfHP

org $00FE00                     ; 21 bytes each
Records:
        skip 21
Lowest:
        skip 21
Numbers:
        skip 21
Classes:
