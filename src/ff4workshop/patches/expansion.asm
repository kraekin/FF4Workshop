; Moves the tables that are full into the second megabyte.
; Assemble with: uv run python tools/assemble_patches.py
;
; Bank  Holds                               Pointers  Data
; $20   Code below, and at $9000 the entrances to remember
; $21   Chests, doors and triggers          $8000     $8300
; $22   NPC placement                       $8000     $8300
; $23   NPC scripts                         $8000     $8400
; $24   Event scripts 0-255                 $8000     $8400
; $25   Event dialogue 0-255                $8000     $8200
; $26   Event dialogue 256-511              $8000     $8200
; $27   More event dialogue                 $8000     $8200
; $28   Map dialogue, maps 0-255            $8000     $8200
; $29   Map dialogue, maps 256 and up       $8000     $8100
; $2A   Battle dialogue                     $8000     $8174
; $2B   Entrances and events of the worlds  $8000     $8006
; $2C   Map layouts 0-127, two banks        $8000     $8300
; $2E   Map layouts 128-255, two banks      $2C:8100  $8000
; $30   Map layouts 256 and up, two banks   $2C:8200  $8000
; $32   Overworld                           $8000     $8200
; $33   Underground                         $8000     $8200
; $34   Moon                                $8000     $8080
; $35   Map names                           none      $8000
; $36   Event scripts 256 and up            $24:8200  $8000
; $37   Event trigger scripts               $8000     $8200
; $38   What monsters do                    none      $8000, conditions first
; $39   Battle animations: scripts            $8000     $8900
;       their pictures                      $8100     after the scripts
; $3A   Songs, four banks                   $8000     $8340
;       settings of instruments             $8100     $8200, $8300
; $3E   Monsters                            $8000     $8200
;       their names, GP and experience      none      $A000, $A800, $AA00
;       what they leave, and their speed    none      $AC00, $AE00
; $18   Monsters' own pictures, also in $19 and at $3E:B000
; $3F   Kept free for the test start
;
; The same places are listed in rom/space.py. The tests compare them.

lorom

!MapTextLow = $288000
!MapTextHigh = $298000
!EventText = $248400
!MoreEvents = $360000            ; plus the place in the bank, which begins at $8000
!Choices = $238400              ; what characters run
!TriggerChoices = $378200
!WaysBack = $209000             ; world + $FB, X, Y, map. Ends with $FF.

; Triggers. Only the bank changes.
org $0096C3 : lda.l $218300,x
org $0096CB : lda.l $218301,x
org $009736 : lda.l $218303,x
org $00973C : lda.l $218304,x
org $009953 : lda.l $218000,x
org $009959 : lda.l $218001,x
org $009981 : lda.l $218300,x
org $009987 : lda.l $218301,x
org $009A34 : lda.l $218000,x
org $009A3A : lda.l $218001,x
org $009A42 : lda.l $218300,x
org $009A4B : lda.l $218301,x
org $009A5C : lda.l $218302,x
org $009A64 : lda.l $218303,x
org $009A6F : lda.l $218302,x
org $009A7A : lda.l $218303,x
org $009A83 : lda.l $218303,x
org $009A92 : lda.l $218304,x

; A door to a world map leads to one fixed place. LeaveRoom reads it, but takes the party
; back to where it came in if that entrance is in the list at WaysBack.
org $009AC4
AfterLeaving:
org $009AAC
        jsl     LeaveRoom
        bra     AfterLeaving

; Triggers on the world maps.
org $009B7E : lda.l $2B8000,x
org $009B84 : lda.l $2B8001,x
org $009B8C : lda.l $2B8006,x
org $009B95 : lda.l $2B8007,x
org $009BA6 : lda.l $2B8008,x
org $009BAE : lda.l $2B8009,x
org $009BE9 : lda.l $2B8008,x
org $009BF0 : lda.l $2B8009,x
org $009BF9 : lda.l $2B800A,x
org $009C00 : lda.l $2B8009,x

; World maps, which the game unpacks row by row.
org $00FAEC : lda.l $328000,x
org $00FAF2 : lda.l $328001,x
org $00FAFA : lda.l $328200,x
org $00FB03 : lda.l $328201,x
org $00FB7A : lda.l $338000,x
org $00FB80 : lda.l $338001,x
org $00FB88 : lda.l $338200,x
org $00FB91 : lda.l $338201,x
org $00FBC7 : lda.l $348000,x
org $00FBCD : lda.l $348001,x
org $00FBD5 : lda.l $348080,x
org $00FBDE : lda.l $348081,x

; Map names, which the game finds by counting.
org $00B630 : lda.l $358000,x
org $00B640 : lda.l $358000,x
org $00B66B : lda.l $358000,x

; NPC placement. Only the bank changes.
org $00BE6F : lda.l $228300,x
org $00BEA9 : lda.l $228000,x
org $00BEAF : lda.l $228001,x
org $00BEC3 : lda.l $228300,x
org $00BEE3 : lda.l $228300,x
org $00BF10 : lda.l $228303,x
org $00BF38 : lda.l $228303,x
org $00BF49 : lda.l $228300,x
org $00BF50 : lda.l $228301,x
org $00BF5B : lda.l $228301,x
org $00BF66 : lda.l $228302,x

; NPC scripts.
org $00F056 : lda.l $238002,x
org $00F05C : lda.l $238003,x
org $00F065 : lda.l $238400,x
org $00F07D : lda.l $238400,x
org $00F08B : lda.l $238000,x
org $00F091 : lda.l $238001,x
org $00F099 : lda.l $238400,x
org $00F0AD : lda.l $238400,x
org $00F0F3 : lda.l $238400,x

; Event trigger scripts.
org $00EFAE : lda.l $378002,x
org $00EFB4 : lda.l $378003,x
org $00EFBD : lda.l $378200,x
org $00EFCF : lda.l $378000,x
org $00EFD5 : lda.l $378001,x
org $00EFDD : lda.l $378200,x
org $00EFF1 : lda.l $378200,x
org $00F011 : lda.l $378200,x

; More than 256 events. An event in a script is one byte, so events 256 and up have
; "switch 253 is off" twice in front of them. That is always true, because nothing uses that
; switch. These two places start the event that was found. The routines return its place in
; the list of pointers, and the game's own routine carries on after working that out.
org $00F033
        jsl     TriggerEvent
        beq     $03
        jsr     $DF6A
org $00F0E4
        jsl     CharacterEvent
        beq     $03
        jsr     $DF6A

; Event scripts. Those from 256 on have a bank of their own.
org $00DF6C : lda.l $248000,x
org $00DF73 : lda.l $248001,x
org $00DF89 : jsl ReadEvent
org $00DFB3 : jsl ReadEvent
org $00DFBB : jsl ReadEvent
org $00DFC2 : jsl ReadEvent
org $00DFE3 : jsl ReadEvent
org $00DFEC : jsl ReadEvent
org $00DFF5 : jsl ReadEvent
org $00DFFE : jsl ReadEvent
org $00E2D6 : jsl ReadEvent

; Dialogue. $DD says which text is being read. The original uses
;   0 map, 1 event, 2 more event
; and here the halves are told apart as well:
;   0 map low, 1 event low, 2 more event, 3 event high, 4 map high
org $00B17F                     ; find map dialogue $B2 of the current map
        jsl     FindMapText
        rts

org $00B1CB : lda.l $258000,x
org $00B1D1 : lda.l $258001,x

org $00B1E4 : lda.l $268000,x
org $00B1EA : lda.l $268001,x
org $00B1F5 : lda.b #$03

org $00B1FD : lda.l $278000,x
org $00B203 : lda.l $278001,x

org $00B2BE                     ; read the next byte of text
        ldx     $0772
        jsl     ReadText
        rts

; Battle dialogue.
org $02C907 : lda.l $2A8000,x
org $02C90D : lda.l $2A8001,x
org $02C913 : lda.w #$002A

; Battle animations: the script of an attack, and the pictures it shows.
org $02F6CA : lda.l $398000,x
org $02F6D0 : lda.l $398001,x
org $02F6D6 : lda.b #$39
org $02FD7A : lda.l $398100,x
org $02FD80 : lda.l $398101,x
org $02FD86 : lda.b #$39

; Songs and instruments. The game finds them by their distance from $04:C000, which it could
; only turn into an address for the first megabyte.
org $04864E
        jsl     FindSound
        rts

; Map layouts. The number is in A. The original finds a layout's length from the next
; pointer, which only works while all of them lie back to back. Unpacking stops by itself
; after 32 rows, and a packed layout is never longer than its 1,024 tiles, so always copy
; that many bytes.
org $00FC98
CopyLayout:
org $00FC34
        jsl     FindLayout
        bra     CopyLayout

; Monsters. The original has 224, and here there can be 255. The new ones, from !NewMonster on,
; count from the end of the original's lists for scripts, steps, items and speed, because
; those are nearly full.
!NewMonster = $E0
!Conditions = $8000             ; the list in bank $38 that all monsters share

org $02A7E2 : lda.l $3EA000,x   ; name
org $038863 : lda.l $3EA800,x   ; GP
org $03886A : lda.l $3EA801,x
org $03ECC7 : lda.l $3EA800,x
org $03ECD1 : lda.l $3EA801,x
org $03EC9B : lda.l $3EAA00,x   ; experience
org $03ECA5 : lda.l $3EAA01,x
org $038FEA : lda.l $3E8000,x   ; values. The pointers count from $8000.
org $038FEE : sbc.w #$0000
org $038FF7 : lda.l $3E8000,x

org $039062                     ; speed
        jsl     FindSpeed
        nop #3
org $039069 : lda.l $3EAE01,x
org $03906F : lda.l $3EAE00,x

org $03E24D                     ; what can be stolen
        jsl     FindStolen
        nop #5
org $03E256 : lda.l $3EAC00,x
org $03ED0A                     ; what a monster leaves
        jsl     FindLeft
        nop #3
org $03ED15 : lda.l $3EAC00,x

org $038443                     ; find a script, or a list of steps or conditions
        jsl     FindScript
        rts

org $029016                     ; the bank of a monster's picture
        jsl     PictureBank
        nop #3

org $208000

; Leaves the text's position in $0772, as the original routine does.
FindMapText:
        lda     $1702
        stz     $3E
        asl
        rol     $3E
        sta     $3D
        ldx     $3D
        lda     $1701
        bne     .high

        lda.l   !MapTextLow,x
        sta     $3D
        lda.l   !MapTextLow+1,x
        sta     $3E
        ldx     $3D
        lda     $B2
        beq     .foundLow
        tay
.nextLow
        inx
        lda.l   !MapTextLow+$200,x
        bne     .nextLow
        lda.l   !MapTextLow+$1FF,x      ; a zero after code 3 or 4 is its number
        cmp     #$03
        beq     .nextLow
        lda.l   !MapTextLow+$1FF,x
        cmp     #$04
        beq     .nextLow
        dey
        bne     .nextLow
        inx
.foundLow
        stx     $0772
        stz     $DD
        rtl

.high
        lda.l   !MapTextHigh,x
        sta     $3D
        lda.l   !MapTextHigh+1,x
        sta     $3E
        ldx     $3D
        lda     $B2
        beq     .foundHigh
        tay
.nextHigh
        inx
        lda.l   !MapTextHigh+$100,x
        bne     .nextHigh
        lda.l   !MapTextHigh+$FF,x
        cmp     #$03
        beq     .nextHigh
        lda.l   !MapTextHigh+$FF,x
        cmp     #$04
        beq     .nextHigh
        dey
        bne     .nextHigh
        inx
.foundHigh
        stx     $0772
        lda     #$04
        sta     $DD
        rtl

; Returns the byte at X in A.
ReadText:
        lda     $DD
        beq     .mapLow
        cmp     #$01
        beq     .eventLow
        cmp     #$02
        beq     .more
        cmp     #$03
        beq     .eventHigh
        lda.l   !MapTextHigh+$100,x
        rtl
.mapLow
        lda.l   !MapTextLow+$200,x
        rtl
.eventLow
        lda.l   $258200,x
        rtl
.eventHigh
        lda.l   $268200,x
        rtl
.more
        lda.l   $278200,x
        rtl

; Takes a layout number in $3D. Returns its bank in $06, its place in the bank in $3D and
; the number of bytes to copy in $40. Each 128 layouts have two banks of their own.
FindLayout:
        stz     $3E
        lda     $0FE5
        and     #$01
        bne     .second
        lda     $1701
        beq     .first
.second
        inc     $3E
.first
        asl     $3D
        rol     $3E
        ldx     $3D
        lda     $3E
        asl
        adc     #$2C
        sta     $06
        lda.l   $2C8000,x
        sta     $3D
        lda.l   $2C8001,x
        bpl     .firstBank
        inc     $06
        and     #$7F
.firstBank
        sta     $3E
        ldx.w   #$0400
        stx     $40
        rtl

; Takes the place of a door's record in X. The first three bytes of the way back, at $172E,
; are where the party last left a world map, and $1702 is the room it is leaving now.
LeaveRoom:
        lda.l   $218302,x
        sec
        sbc     #$FB
        sta     $1700
        lda.l   $218303,x
        sta     $1706
        lda.l   $218304,x
        sta     $1707
        ldx.w   #$0000
.next
        lda.l   !WaysBack,x
        cmp     #$FF
        beq     .done
        cmp     $172E
        bne     .skip
        lda.l   !WaysBack+1,x
        cmp     $172F
        bne     .skip
        lda.l   !WaysBack+2,x
        cmp     $1730
        bne     .skip
        lda.l   !WaysBack+3,x
        cmp     $1702
        beq     .found
.skip
        inx
        inx
        inx
        inx
        bra     .next
.found
        lda     $172E
        sec
        sbc     #$FB
        sta     $1700
        lda     $172F
        sta     $1706
        lda     $1730
        sta     $1707
.done
        rtl

; Turns a distance from $04:C000 in $20 into an address there.
FindSound:
        php
        rep     #$20
        lda     $20
        clc
        adc.w   #$4000
        sta     $20
        sep     #$20
        lda     $22
        adc     #$02
        asl
        sta     $22
        lda     $21
        bpl     .first
        inc     $22
.first
        ora     #$80
        sta     $21
        plp
        rtl

; Returns the byte of an event at X in A.
ReadEvent:
        cpx.w   #$8000
        bcs     .more
        lda.l   !EventText,x
        rtl
.more
        lda.l   !MoreEvents,x
        rtl

; Take the place of the mark in front of an event in X. Return twice the event's number in
; $3D, and zero in A if it is event 0, which means nothing happens.
TriggerEvent:
        stz     $3E
        lda.l   !TriggerChoices-1,x
        cmp     #$FD
        bne     .low
        lda.l   !TriggerChoices-2,x
        cmp     #$FD
        bne     .low
        lda.l   !TriggerChoices+1,x
        asl
        sta     $3D
        lda     #$01
        rol
        sta     $3E
        rtl
.low
        lda.l   !TriggerChoices+1,x
        beq     .nothing
        asl
        sta     $3D
        rol     $3E
        lda     #$01
.nothing
        rtl

CharacterEvent:
        stz     $3E
        lda.l   !Choices-1,x
        cmp     #$FD
        bne     .low
        lda.l   !Choices-2,x
        cmp     #$FD
        bne     .low
        lda.l   !Choices+1,x
        asl
        sta     $3D
        lda     #$01
        rol
        sta     $3E
        rtl
.low
        lda.l   !Choices+1,x
        beq     .nothing
        asl
        sta     $3D
        rol     $3E
        lda     #$01
.nothing
        rtl

; Takes the kind of a record in $28A2, and the monster in $BB. Returns the place in X.
FindSpeed:
        lda     $BB
        cmp     #!NewMonster
        lda     $28A2
        and     #$3F
        bcc     .old
        ora     #$40
.old
        asl
        tax
        rtl

; The same for the items of the target, whose place among all fighters is in $CF.
FindStolen:
        lda     $CF
        sec
        sbc     #$05
        tax
        lda     $29B5,x
        tax
        lda     $29AD,x
        cmp     #!NewMonster
        lda     $2773
        bra     ItemPlace

; The same for a monster that was defeated. $B7 says which of the three kinds it is.
FindLeft:
        ldx     $B7
        lda     $358B,x
        cmp     #!NewMonster
        lda     $B3

; Takes the number of a set of items, with carry for a new monster.
ItemPlace:
        and     #$3F
        bcc     .old
        ora     #$40
.old
        rep     #$20
        and.w   #$007F
        asl
        asl
        tax
        tdc
        sep     #$20
        rtl

; Takes a list in A (bank) and Y, and a number in $E5. Returns the place in Y, as the original
; routine does. While a battle is loaded, the monster is in $BB. A new monster's scripts and
; steps come after the 255 that the original can have.
FindScript:
        sta     $82
        sty     $80
        cmp     #$38
        bne     .old
        cpy.w   #!Conditions
        beq     .old
        lda     $BB
        cmp     #!NewMonster
        bcc     .old
        lda     $E5
        pha
        lda     #$FF
        sta     $E5
        tdc
        tay
        jsr     SkipLists
        pla
        sta     $E5
        jsr     SkipLists
        rtl
.old
        tdc
        tay
        jsr     SkipLists
        rtl

SkipLists:
        lda     $E5
        beq     .done
.next
        lda     [$80],y
        iny
        cmp     #$FF
        bne     .next
        dec     $E5
        bne     .next
.done
        rts

; Takes the last byte of a monster's record in A, without its lower half.
PictureBank:
        lsr
        lsr
        lsr
        lsr
        cmp     #$07
        beq     .last
        cmp     #$05
        bcs     .own
        adc     #$09
        rtl
.own
        clc
        adc     #$13
        rtl
.last
        lda     #$3E
        rtl
