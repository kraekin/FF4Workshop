; New things that events and maps can do. Only in ROMs that use one of them.
; Assemble with: uv run python tools/assemble_patches.py
;
; The original has no event command $FC. Here it is followed by the number of a new command and
; its values. codecs/extras.py has their names and lengths, and services/extras.py writes
; the tables: what each map has, the pictures of the weather and those above someone's head.
;
; The routines of the game that are called here are named as in the everything8215/ff4
; disassembly (GPL-3.0). Their addresses are those of the US version 1.1.

lorom

!MapExtras = $139500            ; one for each map: weather, 8 if fog cannot be there, and 16 times
                                ; the screen change
!Marks = $139200                ; pictures for above a head, 4 pieces each
!EventPointers = $248000
!EventText = $248400
!MoreEvents = $360000

!WaitLong = $8F0F               ; WaitVblankLong
!WaitShort = $8F1E              ; WaitVblankShort
!ResetSprites = $8F59
!MovePlayer = $A653
!MoveNPCs = $BD54
!DrawNPCs = $B8B0
!DrawWorldSprites = $92A2
!UpdateScroll = $F4D7           ; UpdateScrollSub
!UpdateLocalTiles = $9D4E
!Rand = $C170
!FadeIn = $8B92
!FadeOut = $8BB3
!WipeOut = $9021
!WipeIn = $904B
!RemoveFloat = $85DB
!RunSteps = $DF7E               ; the loop of ExecEvent
!Cutscene = $C17C               ; EventCmd_fd
!ItemWindowIRQ = $AEB1
!DrawPlayer = $15B1E0           ; DrawPlayerSub
!Mult16 = $15C395
!FarReturn = $FFBE              ; an rtl in bank 0, less one

!SpriteMoves = $40E080           ; of the project's own sprites, as in graphics.asm
!SpriteBank = $54
!FirstSprite = 128

!Buffer = $7FB400               ; $800 bytes
!Vars = $7FBC00
!Depth = !Vars+$00              ; how many events are waiting for another one
!Weather = !Vars+$01            ; 1 rain, 2 snow, 3 fog
!Shown = !Vars+$02              ; whether the screen is set up for it
!Paused = !Vars+$03
!Title = !Vars+$04              ; the title of the map is on the screen
!Change = !Vars+$05             ; how the screen changes: 1 fades, 2 pixelates, 3 cuts
!Next = !Vars+$06               ; the same for the next step that goes elsewhere, plus 1
!CamMoves = !Vars+$07
!OffX = !Vars+$08               ; from the middle of the screen to the party
!OffY = !Vars+$0A
!LastX = !Vars+$0C
!LastY = !Vars+$0D
!Tiles = !Vars+$0E              ; what the party stands on, 2 bytes
!DriftX = !Vars+$10
!DriftY = !Vars+$12
!Clock = !Vars+$14
!Level = !Vars+$15              ; how strong the fog is
!GoalX = !Vars+$16
!GoalY = !Vars+$17
!Speed = !Vars+$18
!Tries = !Vars+$19
!Blank = !Vars+$1A              ; the picture is off, so there is time for everything
!Rise = !Vars+$1D
!FogGoal = !Vars+$44
!Row = !Vars+$45
!NoFog = !Vars+$46              ; layer 2 is a mist of its own
!ScrollX = !Vars+$1E
!ScrollY = !Vars+$20
!Colours = !Vars+$22            ; 3 words
!Kept = !Vars+$28               ; where 8 waiting events go on
!Own = !Vars+$38                ; other looks of the 12 characters, plus 1

!Counters = $14A0               ; 64 bytes that the original never uses, inside the saved game
!CounterCount = 64
!FogLevels = 7

; The game's variables on its direct page are written as !G+$5A here. This code has a direct page
; of its own, in bytes that the original never uses, because the interrupt changes some of the others.
!G = $0600
!D = $16C0
!Kind = $00                     ; the values of the command that runs
!One = $01
!Two = $02
!Far = $04
!From = $06                     ; what to send: its address, its bank,
!Bank = $08
!To = $0A                       ; the place in the picture memory, how much is left,
!Size = $0C
!Part = $0E                     ; and how much goes now
!OldSpeed = $10
!Frames = $12
!X = $14
!Y = $16
!Count = $18
!Bytes = $1A
!Fog = $1C                      ; only while the screen is dark

macro enter()
        phd
        pea !D
        pld
endmacro

macro clean()                   ; the game counts on the upper half of A being 0
        xba
        lda #$00
        xba
endmacro

macro field(routine)            ; calls a routine of bank 0
        %clean()
        pea !G
        pld
        phk
        pea ?back-1
        pea !FarReturn
        jml $000000+<routine>
?back:
        pea !D
        pld
endmacro

macro far(routine)
        %clean()
        pea !G
        pld
        jsl <routine>
        pea !D
        pld
endmacro

; Where the game comes here

org $0082EF
        jsl NewGame
        nop
org $0083A7
        jsr LoadHook
org $00831B
        jsr InHook
org $008328
        jsr InHook
org $008335
        jsr InHook
org $008348
        jsr InHook
org $00EF1A
        jsr InHook
org $008197
        jsr OutBack
org $009A99
        jsr OutRoom
org $009AA8
        jsr OutWorld
org $009C12
        jsr OutRoom
org $00EEE4
        jsr OutEvent
org $00915E
        jsl NmiExtra
org $00928D
        jsr IrqHook
        nop #4
org $00AEF6
        jsl WindowEnds
        nop
org $00B4AB
        jsl WindowEnds
        nop
org $00C0C9
        jsl SpriteOf
org $00DF7A
        jsl EventBegins
org $00DFA9
        jsl EventEnds
org $00E33E                     ; the table of the event commands, at $FC and $FD
        dw EventExtra, CutsceneHook
org $00EDB1
        jsl MapStep
        nop
org $15B1E0
        jml Draw
org $15C8E5
        jsl ScreenSetup
        nop

org $00FE60
EventExtra:
        jsl Extra
        bcs .run
        rts
.run
        jsr !RunSteps
        jsl EventBack
        rts

CutsceneHook:
        jsl BeforeCutscene
        jsr !Cutscene
        jsl AfterCutscene
        rts

LoadHook:
        jsr !RemoveFloat
        jsl MapLoads
        rts

IrqHook:
        lda $DA
        beq .other
        lda $7F
        bmi .above
        jmp !ItemWindowIRQ
.above
        jsl ItemsBegin
        rts
.other
        jsl TitleEnds
        rts

OutBack:
        jsl TargetBack
        bra Out
OutEvent:
        lda $03,s               ; the kind of map, which the step has put aside
        cmp #$03
        bne OutWorld
OutRoom:
        jsl TargetRoom
        bra Out
OutWorld:
        lda #$00
Out:
        jsl ChangeOut
        bcs .done
        jmp !WipeOut
.done
        rts

InHook:
        jsl ChangeIn
        bcs .done
        jmp !WipeIn
.done
        rts

; ----------------------------------------------------------------------------

org $138000

; The new commands

Extra:
        %enter()
        lda $09D6
        dec
        cmp #$0D
        bcs .nothing
        asl
        jsr Wide
        jsr (.table,x)          ; returns carry if another event has to run
        %clean()
        pld
        rtl
.nothing
        clc
        pld
        rtl
.table
        dw If, Otherwise, Nothing, Stop, RunEvent, Counter, CameraTo, CameraBack
        dw Look, Mark, SetWeather, SetChange, ShowCounter

macro done()                    ; ends a command
        clc
        rts
endmacro

Nothing:
        %done()

; Reads the next value of the command.
Read:
        ldx $09D3
        cpx.w #$8000
        bcs .more
        lda.l !EventText,x
        bra .read
.more
        lda.l !MoreEvents,x
.read
        inx
        stx $09D3
        rts

; Reads a distance, which has 7 bits in each byte so that it never has $FF. Returns it in !Far.
ReadLength:
        jsr Read
        sta !Far
        jsr Read
        lsr
        sta !Far+1
        bcc .done
        lda !Far
        ora #$80
        sta !Far
.done
        rts

Skip:
        rep #$20
        lda $09D3
        clc
        adc !Far
        sta $09D3
        sep #$20
        rts

If:
        jsr Read
        sta !Kind                 ; the kind of test. $80 turns it around
        jsr Read
        sta !One
        jsr Read
        sta !Two
        jsr ReadLength
        jsr Test
        lda !Kind
        bpl .asked
        bcs .no
        bra .yes
.asked
        bcs .yes
.no
        jsr Skip
.yes
        %done()

Otherwise:
        jsr ReadLength
        jsr Skip
        %done()

Stop:
        ldx.w #$FFFF            ; the end of the bank, which always has $FF
        stx $09D3
        %done()

; Returns carry if the test is right.
Test:
        lda !Kind
        and #$7F
        asl
        rep #$20
        and.w #$00FF
        tax
        lda.l .table,x
        dec
        pha
        sep #$20
        rts
.table
        dw .switch, .item, .gp, .member, .chance, .least, .same

.switch
        lda !One
        pha
        lsr #3
        rep #$20
        and.w #$001F
        tax
        sep #$20
        pla
        and #$07
        tay
        lda.w $1280,x
        iny
.bit
        lsr
        dey
        bne .bit
        rts

.item
        ldx.w #$0000
.nextitem
        lda.w $1440,x
        cmp !One
        beq .right
        inx
        inx
        cpx.w #$0060
        bne .nextitem
        clc
        rts

.gp
        lda !Two                 ; 7 bits each, in hundreds
        lsr
        sta.w !G+$19
        lda !One
        bcc .low
        ora #$80
.low
        sta.w !G+$18
        lda #$64
        sta.w !G+$1A
        stz.w !G+$1B
        %far(!Mult16)
        lda $16A0
        cmp.w !G+$30
        lda $16A1
        sbc.w !G+$31
        lda $16A2
        sbc.w !G+$32
        rts

.member
        ldx.w #$0000
.nextmember
        phx
        lda.w $1000,x
        and #$1F
        jsr Wide
        lda.l .people,x
        plx
        cmp !One
        beq .right
        rep #$20
        txa
        clc
        adc.w #$0040
        tax
        sep #$20
        cpx.w #$0140
        bne .nextmember
        clc
        rts
.right
        sec
        rts
.people                         ; the first number of those who join several times
        db 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 4, 1, 4, 7, 14, 2, 6, 3, 18, 19, 2, 21
        db 0, 0, 0, 0, 0, 0, 0, 0, 0, 0

.chance
        %field(!Rand)
        cmp #200
        bcs .chance
        lsr
        cmp !One                 ; right if it is less
        bcs .wrong
        sec
        rts
.wrong
        clc
        rts

.least
        jsr CounterPlace
        lda.w !Counters,x
        cmp !Two
        rts
.same
        jsr CounterPlace
        lda.w !Counters,x
        cmp !Two
        bne .wrong
        rts

; Returns the place of the counter in !One in X.
CounterPlace:
        lda !One
        and.b #!CounterCount-1
        rep #$20
        and.w #$00FF
        tax
        sep #$20
        rts

Counter:
        jsr Read
        sta !Kind
        jsr Read
        sta !One
        jsr Read
        sta !Two
        jsr CounterPlace
        lda !Kind
        beq .set
        dec
        beq .add
        lda.w !Counters,x
        sec
        sbc !Two
        bcs .keep
        lda #$00
        bra .keep
.add
        lda.w !Counters,x
        clc
        adc !Two
        bcs .most
        cmp #$FF
        bcc .keep
.most
        lda #$FE
        bra .keep
.set
        lda !Two
.keep
        sta.w !Counters,x
        %done()

; Puts a counter where the code {gp} of a text looks.
ShowCounter:
        jsr Read
        sta !One
        jsr CounterPlace
        lda.w !Counters,x
        sta $08F8
        stz $08F9
        stz $08FA
        %done()

NewGame:
        ldx.w #!CounterCount-1
.next
        stz.w !Counters,x
        dex
        bpl .next
        lda #$FE
        sta $149C
        rtl

; Events that run others

RunEvent:
        jsr Read
        sta !Far
        jsr Read
        sta !Far+1
        lda.l !Depth
        cmp #$08
        bcs .toodeep
        rep #$20
        and.w #$00FF
        asl
        tax
        lda $09D3
        sta.l !Kept,x
        lda !Far
        asl
        tax
        lda.l !EventPointers,x
        sta $09D3
        sep #$20
        lda.l !Depth
        inc
        sta.l !Depth
        sec
        rts
.toodeep
        %done()

EventBack:
        lda.l !Depth
        dec
        sta.l !Depth
        rep #$20
        and.w #$00FF
        asl
        tax
        lda.l !Kept,x
        sta $09D3
        sep #$20
        lda #$01
        sta $0A15               ; the step that ran it is over
        %clean()
        rtl

EventBegins:
        lda #$0F
        sta $80
        lda #$00
        sta.l !Depth
        sta.l !Next
        rtl

EventEnds:
        lda.l !Depth
        bne .inside
        jsr IsAway
        beq .done
        %enter()
        lda #$01
        jsr ToParty
        pld
.done
        lda #$00
        sta.l !Next             ; a door after the event is none of its steps
        lda #$01
        sta $E0                 ; tells the main loop that an event is over
.inside
        %clean()
        rtl

; The camera. The party is where the camera is as far as the game knows, and !OffX and !OffY say how
; far away from there it is drawn.

; Returns whether the camera is away. Some cutscenes and flights leave the room without loading
; another one. The camera stays behind there.
IsAway:
        jsr InRoom
        beq .room
        jsr ForgetCamera
        lda #$00
        rts
.room
        rep #$20
        lda.l !OffX
        ora.l !OffY
        sep #$20
        rts

CameraTo:
        jsr Read
        sta.l !GoalX
        jsr Read
        sta.l !GoalY
        jsr Read
        sta.l !Speed
        jsr InRoom
        bne .done
        jsr IsAway
        bne .away
        lda.w !G+$A1
        sta.l !Tiles
        lda.w !G+$A2
        sta.l !Tiles+1
.away
        jsr CameraBegins
        jsr Sideways
        jsr UpAndDown
        jsr CameraStops
.done
        %done()

CameraBack:
        jsr Read
        sta !Kind
        jsr IsAway
        beq .done
        lda !Kind
        jsr ToParty
.done
        %done()

; Returns whether the party is on a map with rooms. On world maps there are no characters.
InRoom:
        lda $1700
        cmp #$03
        rts

; Goes back at the speed in A, the way it came.
ToParty:
        sta.l !Speed
        jsr PartyPlace
        sta.l !GoalX
        xba
        sta.l !GoalY
        jsr CameraBegins
        jsr UpAndDown
        jsr Sideways
        jsr CameraStops
        rts

; Returns the tile of the party: X in A, and Y in its upper half.
PartyPlace:
        rep #$20
        lda.l !OffY
        lsr #4
        sep #$20
        clc
        adc $1707
        and #$3F
        sta.l !Row
        rep #$20
        lda.l !OffX
        lsr #4
        sep #$20
        clc
        adc $1706
        and #$3F
        xba
        lda.l !Row
        xba
        rts

CameraBegins:
        lda.w !G+$AC
        sta !OldSpeed
        lda.l !Speed
        and #$03
        sta.w !G+$AC
        stz.w !G+$D5
        stz.w !G+$C1
        lda.w !G+$5A
        sta.l !LastX
        lda.w !G+$5C
        sta.l !LastY
        lda #$01
        sta.l !CamMoves
        lda.w !G+$EA                 ; the title of the map goes away
        bne .hidden
        inc.w !G+$EA
.hidden
        rts

CameraStops:
        lda #$00
        sta.l !CamMoves
        lda !OldSpeed
        sta.w !G+$AC
        lda #$01
        sta.w !G+$D5
        rts

Sideways:
        lda $1706
        cmp.l !GoalX
        beq .there
        lda #$02
        bcc .go
        lda #$04
.go
        jsr OneTile
        bra Sideways
.there
        rts

UpAndDown:
        lda $1707
        cmp.l !GoalY
        beq .there
        lda #$03
        bcc .go
        lda #$01
.go
        jsr OneTile
        bra UpAndDown
.there
        rts

; Moves the camera one tile. A has the direction as in $AB.
OneTile:
        sta.w !G+$AB
        stz.w !G+$7B
        %field(!UpdateScroll)
.frame
        %field(!WaitLong)
        %field(!ResetSprites)
        %field(!MovePlayer)
        %field(!MoveNPCs)
        %far(!DrawPlayer)
        %field(!DrawNPCs)
        lda.w !G+$AC
        rep #$20
        and.w #$0003
        tax
        sep #$20
        lda.w !G+$7B
        and.l .steps,x
        beq .moved
        jmp .frame
.moved
        stz.w !G+$AB
        rts
.steps
        db $0F,$07,$03,$01

; Takes the place of DrawPlayerSub.
Draw:
        lda $D3
        beq .seen
        jsr Follow              ; also if nobody can be seen
        %clean()
        rtl
.seen
        lda.l !CamMoves
        bne .moves
        jsr IsAway
        bne .away
        %clean()
        jml $15B1E5
.moves
        jsr Follow
.away
        lda $AB
        pha
        lda $A1
        pha
        lda $A2
        pha
        lda.l !CamMoves
        beq .walks
        stz $AB                 ; the party stands still
.walks
        lda.l !Tiles
        sta $A1
        lda.l !Tiles+1
        sta $A2
        %clean()
        jsl $15B1E5
        pla
        sta $A2
        pla
        sta $A1
        pla
        sta $AB
        ldx.w #$0000
        jsr .part
        ldx.w #$0004
        jsr .part
        ldx.w #$0080
        jsr .part
        ldx.w #$0084
        jsr .part
        %clean()
        rtl
.part
        lda.w $0471,x
        cmp #$F0
        bcs .hidden             ; it is under a bridge
        rep #$20
        and.w #$00FF
        clc
        adc.l !OffY
        bmi .outside
        cmp.w #$00E8
        bcs .outside
        sep #$20
        sta.w $0471,x
        rep #$20
        lda.w $0470,x
        and.w #$00FF
        clc
        adc.l !OffX
        cmp.w #$0100
        bcs .outside
        sep #$20
        sta.w $0470,x
.hidden
        rts
.outside
        sep #$20
        lda #$F0
        sta.w $0471,x
        rts

; Remembers how far the camera has moved since the last picture.
Follow:
        lda.l !CamMoves
        beq .done
        lda.l !LastX
        sec
        sbc.w !G+$5A
        jsr .wide
        clc
        adc.l !OffX
        sta.l !OffX
        sep #$20
        lda.l !LastY
        sec
        sbc.w !G+$5C
        jsr .wide
        clc
        adc.l !OffY
        sta.l !OffY
        sep #$20
        lda.w !G+$5A
        sta.l !LastX
        lda.w !G+$5C
        sta.l !LastY
.done
        rts
.wide                           ; A as a number with a sign, in 16 bits
        rep #$20
        and.w #$00FF
        bit.w #$0080
        beq .plus
        ora.w #$FF00
.plus
        rts

; Before a step goes to another map. The party is where it is seen, not where the camera is.
MapStep:
        phx
        jsr IsAway
        beq .done
        jsr PartyPlace
        sta $1706
        xba
        sta $1707
        jsr ForgetCamera
.done
        plx
        %clean()
        lda $09D6,x
        cmp #$FB
        rtl

ForgetCamera:
        rep #$20
        lda.w #$0000
        sta.l !OffX
        sta.l !OffY
        sep #$20
        sta.l !CamMoves
        rts

; Another look for a character

Look:
        jsr Read
        sta !Kind
        jsr Read
        sta !One
        jsr Read
        sta !Two
        jsr InRoom
        bne .done
        lda !Kind
        cmp $08FE
        bcs .done
        jsr Wide
        lda !One
        inc
        sta.l !Own,x
        jsr UnpackSprite
        lda !Kind               ; its pieces are at $4200, and 512 further for each one
        asl
        clc
        adc #$42
        sta !To+1
        stz !To
        ldx.w #!Buffer
        stx !From
        lda.b #!Buffer>>16
        sta !Bank
        ldy.w #$0400
        jsr Send
        lda !Kind
        jsr Record
        lda !Two
        sta $090D,x
        ldy.w #$0000            ; how the game arranges it, from LoadNPCs
        lda !One
        bpl .original
        phx                     ; the project's own ones have a list, see graphics.asm
        jsr Wide
        lda.l !SpriteMoves-!FirstSprite,x
        plx
        sta !Far
        bra .arranged
.original
        cmp #$2E
        bcc .kind
        ldy.w #$0003
        cmp #$30
        bcc .kind
        dey
        cmp #$46
        bcc .kind
        dey
.kind
        sty !Far
.arranged
        lda $0901,x
        and #$FC
        ora !Far
        sta $0901,x
        jsr DrawAll
.done
        %done()

; The place of the record of the character in A, in X. Each has 15 bytes.
Record:
        sta !Far
        asl #4
        sec
        sbc !Far
; A as a number in X.
Wide:
        rep #$20
        and.w #$00FF
        tax
        sep #$20
        rts

DrawAll:
        %far(!DrawPlayer)
        %field(!DrawNPCs)
        rts

; Unpacks the 32 pieces of the sprite !One to !Buffer. The address is worked out as in
; LoadSpriteGfx: 768 bytes each at first, then 384, 192 and 96. Own ones have 768.
UnpackSprite:
        lda.b #$1B
        sta !Bank
        lda !One
        bpl .original
        and #$7F
        lsr #5
        clc
        adc.b #!SpriteBank
        sta !Bank
        lda !One
        and #$1F
        asl #3                  ; the same as for the first ones from here on
        ldy.w #$8000
        bra .found
.original
        ldy.w #$8000
        cmp #$11
        bcs .second
        asl #3
        bra .found
.second
        cmp #$30
        bcs .third
        sec
        sbc #$11
        asl #2
        ldy.w #$B300
        bra .found
.third
        cmp #$46
        bcs .last
        sec
        sbc #$30
        asl
        ldy.w #$E180
        bra .found
.last
        sec
        sbc #$46
        ldy.w #$F200
.found
        sty !X
        rep #$20
        and.w #$00FF
        xba
        lsr #2
        sta !Y
        lsr
        clc
        adc !Y
        adc !X
        sta !From
        ldy.w #$0000
        ldx.w #$0000
        lda.w #$0020
        sta !Count
.piece
        lda.w #$0008
        sta !Bytes
.pair
        lda [!From],y
        sta.l !Buffer,x
        inx #2
        iny #2
        dec !Bytes
        bne .pair
        lda.w #$0008
        sta !Bytes
.single
        lda [!From],y
        and.w #$00FF
        sta.l !Buffer,x
        iny
        inx #2
        dec !Bytes
        bne .single
        dec !Count
        bne .piece
        sep #$20
        rts

; Takes the place of reading the sprite of a character, in LoadNPCGfx.
SpriteOf:
        lda.l $12F000,x
        pha
        phx
        lda.w !G+$AE
        cmp #$0C
        bcs .game
        jsr Wide
        lda.l !Own,x
        beq .game
        dec
        plx
        sta $01,s
.game2
        pla
        %clean()
        rtl
.game
        plx
        bra .game2

; Sends Y bytes from !From in !Bank to !To in the picture memory. While the picture is on, that is
; done in parts below the picture.
Send:
        sty !Size
.next
        ldy !Size
        lda.l !Blank
        bne .now
        cpy.w #$0201
        bcc .small
        ldy.w #$0200
.small
        sty !Part
        jsr WaitForRoom
.now
        sty !Part
        lda #$80
        sta $2115
        ldx !To
        stx $2116
        lda #$01
        sta $4300
        lda #$18
        sta $4301
        ldx !From
        stx $4302
        lda !Bank
        sta $4304
        ldx !Part
        stx $4305
        lda #$01
        sta $420B
        stz $420B
        lda.l !Blank
        bne .stay
        lda.l !Tries
        bne .stay
        lda.w !G+$80            ; it had to turn the picture off
        sta $2100
.stay
        rep #$20
        lda !From
        clc
        adc !Part
        sta !From
        lda !Part
        lsr
        clc
        adc !To
        sta !To
        lda !Size
        sec
        sbc !Part
        sta !Size
        sep #$20
        bne .next
        rts

; Waits until there is time for 512 bytes, which take 4 of the 262 lines.
WaitForRoom:
        lda #$0A
        sta.l !Tries
.wait
        %field(!WaitLong)
        lda $213F
        lda $2137
        lda $213D
        xba
        lda $213D
        lsr
        xba
        bcs .last
        cmp #$E1                ; the first line below the picture
        bcs .good
.late
        lda.l !Tries
        dec
        sta.l !Tries
        bne .wait
        lda #$80
        sta $2100
.good
        ldy !Part
        rts
.last
        cmp #$02
        bcc .good
        bra .late

; Something above a head

Mark:
        jsr Read
        sta !Kind                 ; who, 12 is the party
        jsr Read
        sta !One                 ; which, from 0
        jsr Read
        sta !Two                 ; how long, in 8 pictures each
        jsr InRoom
        beq .room
        %done()
.room
        rep #$20
        lda.l MarkColours
        sta $0DEB
        lda.l MarkColours+2
        sta $0DED
        lda.l MarkColours+4
        sta $0DEF
        lda !One
        and.w #$00FF
        xba
        lsr
        clc
        adc.w #!Marks
        sta !From
        lda.w #$5F00            ; piece $1F0
        sta !To
        sep #$20
        lda.b #!Marks>>16
        sta !Bank
        ldy.w #$0080
        jsr Send
        lda #$00
        sta.l !Rise
        rep #$20
        lda !Two
        and.w #$00FF
        asl #3
        sta !Frames
        sep #$20
.frame
        %field(!WaitLong)
        jsr DrawAll
        jsr .draw
        lda.l !Rise
        cmp #$07
        beq .high
        inc
        sta.l !Rise
.high
        rep #$20
        dec !Frames
        sep #$20
        bne .frame
        lda #$F0
        sta $0301
        sta $0305
        sta $0309
        sta $030D
        %field(!WaitLong)
        %done()

.draw
        lda !Kind
        cmp #$0C
        bcs .party
        jsr Record
        rep #$20
        lda $0904,x             ; the tile, and how far it is away from there
        and.w #$00FF
        asl #4
        sta !X
        lda $0903,x
        jsr .signed
        clc
        adc !X
        sec
        sbc.w !G+$5A
        and.w #$07FF
        sta !X
        lda $0906,x
        and.w #$00FF
        asl #4
        sta !Y
        lda $0905,x
        jsr .signed
        clc
        adc !Y
        sec
        sbc.w !G+$5C
        and.w #$07FF
        bra .place
.party
        rep #$20
        lda.l !OffX
        clc
        adc.w #$0070
        and.w #$07FF
        sta !X
        lda.l !OffY
        clc
        adc.w #$0070
        and.w #$07FF
.place
        sec
        sbc.w #$0014
        sta !Y
        lda.l !Rise
        and.w #$00FF
        tax
        lda.l .rising,x
        jsr .signed
        clc
        adc !Y
        sta !Y
        sep #$20
        ldx.w #$0000
        ldy.w #$0000
.piece
        rep #$20
        lda.l .places,x
        and.w #$00FF
        clc
        adc !X
        cmp.w #$0100
        bcs .out
        sta !Part
        lda.l .places+1,x
        and.w #$00FF
        clc
        adc !Y
        cmp.w #$00E0
        bcs .out
        sep #$20
        sta $0301,y
        lda !Part
        sta $0300,y
        bra .rest
.out
        sep #$20
        lda #$F0
        sta $0301,y
.rest
        lda.l .places+2,x
        sta $0302,y
        lda #$31                ; in front of everything, with the colours of the party
        sta $0303,y
        inx #3
        iny #4
        cpy.w #$0010
        bne .piece
        rts
.signed
        and.w #$00FF
        bit.w #$0080
        beq .positive
        ora.w #$FF00
.positive
        rts
.places
        db $00,$00,$F0, $08,$00,$F1, $00,$08,$F2, $08,$08,$F3
.rising
        db $06,$03,$00,$FE,$FD,$FD,$FE,$00
MarkColours:
        dw $7FFF, $1445, $18DF  ; white, nearly black, red

; Changes of the screen

SetChange:
        jsr Read
        inc
        sta.l !Next
        %done()

; Both return in A how the screen changes for the next map.
TargetBack:                     ; X has the place of the last map in the list
        lda $172E,x
        cmp #$FB
        bcs .world
        bra ChangeOf
.world
        lda #$00
        rtl
TargetRoom:
        lda $1702
ChangeOf:
        phx
        xba
        lda $1701
        beq .low
        lda #$01
.low
        xba
        rep #$10
        tax
        lda.l !MapExtras,x
        lsr #4
        plx
        pha
        lda #$00
        xba
        pla
        rtl

; Leaves the screen dark. Returns no carry if the original should do it.
ChangeOut:
        phx
        phy
        phd
        pea !D
        pld
        pha
        lda.l !Next
        beq .map
        dec
        sta $01,s
        lda #$00
        sta.l !Next
.map
        pla
        cmp #$04
        bcc .known
        lda #$00
.known
        sta.l !Change
        lda.w !G+$B1
        beq .seen
        lda.w !G+$80
        bne .seen
        lda #$00                ; it is dark already, and an event decides when that ends
        sta.l !Change
.seen
        lda.l !Change
        beq .game
        dec
        beq .fade
        dec
        beq .pixels
        %field(!WaitShort)
        lda #$80
        sta $2100
        bra .done
.fade
        lda #$01
        %field(!FadeOut)
        bra .done
.pixels
        lda #$00
.next
        pha
        jsr Pixelate
        pla
        inc
        cmp #$10
        bne .next
        lda #$80
        sta $2100
.done
        sec
        bra .back
.game
        clc
.back
        %clean()
        pld
        ply
        plx
        rtl

; A is 0 for the whole picture, and 15 for the darkest one.
Pixelate:
        pha
        %field(!WaitShort)
        lda $01,s
        asl #4
        ora #$03
        sta.w !G+$77
        sta $2106
        lda $01,s
        eor #$0F
        sta $2100
        %field(!WaitShort)
        pla
        rts

ChangeIn:
        %enter()
        lda.l !Change
        bne .own
        clc
        pld
        rtl
.own
        pha
        lda #$00
        sta.l !Change
        lda #$80
        sta $2100
        lda #$81
        sta $4200
        cli
        stz.w !G+$D9
        lda $1700
        cmp #$03
        bne .world
        %field(!UpdateLocalTiles)
        jsr DrawAll
        bra .drawn
.world
        %field(!DrawWorldSprites)
.drawn
        %field(!WaitShort)
        pla
        dec
        beq .fade
        dec
        beq .pixels
        bra .done
.fade
        lda #$01
        %field(!FadeIn)
        bra .done
.pixels
        lda #$0F
.next
        pha
        jsr Pixelate
        pla
        dec
        bpl .next
.done
        lda #$0F
        sta.w !G+$80
        sta $2100
        sec
        %clean()
        pld
        rtl

; Weather. It is on layer 3, which the game only needs for windows. Its pieces are at $6000 in the
; picture memory and its map at $6800, where the game has nothing.

; When a map with rooms is loaded, with the picture off.
MapLoads:
        %enter()
        lda #$01
        sta.l !Blank
        jsr ForgetCamera
        lda.l !Shown
        beq .nothing
        jsr ClearWeather        ; that of the map before
.nothing
        ldx.w #$000B
        lda #$00
.next
        sta.l !Own,x
        dex
        bpl .next
        sta.l !Weather
        sta.l !Shown
        sta.l !Title
        lda $1701
        beq .low
        lda #$01
.low
        xba
        lda $1702
        tax
        lda #$00
        xba
        lda.l !MapExtras,x
        and #$08
        sta.l !NoFog
        lda.l !MapExtras,x
        and #$07
        pha
        lda #!FogLevels
        sta.l !Level
        pla
        jsr StartWeather
        lda #$00
        sta.l !Blank
        %clean()
        pld
        rtl

SetWeather:
        jsr Read
        cmp.l !Weather
        beq .done
        pha
        lda.l !Weather
        cmp #$03
        bne .start
        lda #$00                ; fog goes away slowly
        sta.l !FogGoal
        lda #8*!FogLevels+16
        sta !Frames
.thinner
        %field(!WaitLong)
        jsr DrawAll
        dec !Frames
        beq .start
        lda.l !Level
        bne .thinner
.start
        lda #$00
        sta.l !Weather
        sta.l !Level
        lda $1700
        cmp #$03
        bne .world
        %field(!WaitLong)
        pla
        jsr StartWeather
.done
        %done()
.world
        pla
        %done()

; A is the kind.
StartWeather:
        cmp #$04
        bcs .none
        cmp #$00
        beq .none
        pha
        jsr LoadWeather
        lda #!FogLevels
        sta.l !FogGoal
        lda #$00
        sta.l !Paused
        lda #$07                ; fog works out its colours in every 8th picture: let that be the next
        sta.l !Clock
        rep #$20
        lda.w #$0000            ; and nothing is seen before with the colours of other weather
        sta.l !Colours
        sta.l !Colours+2
        sta.l !Colours+4
        sta.l $7E0CF5
        sta.l $7E0CF7
        sta.l $7E0CF9
        sep #$20
        pla
        sta.l !Weather
.none
        rts

; Loads the pieces of the kind in A, and a map of 16 by 16 pieces that repeats.
LoadWeather:
        pha
        rep #$20
        ldx.w #$0000
.piece
        txa                     ; twice the place in 32 by 32
        lsr
        and.w #$000F
        sta !X
        txa
        lsr #2
        and.w #$00F0
        ora !X
        ora.w #$2C00            ; in front, with the last colours of the window
        sta.l !Buffer,x
        inx #2
        cpx.w #$0800
        bne .piece
        lda.w #!Buffer
        sta !From
        lda.w #$6800
        sta !To
        sep #$20
        lda.b #!Buffer>>16
        sta !Bank
        ldy.w #$0800
        jsr Send
        pla
        dec
        sta !X
        asl
        adc !X
        jsr Wide
        lda.l .pictures,x
        sta !From
        lda.l .pictures+1,x
        sta !From+1
        lda.l .pictures+2,x
        sta !Bank
        ldx.w #$6000
        stx !To
        ldy.w #$1000
        jsr Send
        rts
.pictures
        dl $158000, $0EE900, $0EA700

; Takes the place of the start of InitHWRegs, after which the picture memory may have other things.
ScreenSetup:
        lda #$80
        sta $2100
        php
        rep #$10
        pha
        lda.l !Weather
        beq .done
        lda $001700
        cmp #$03
        bne .done
        stz $4200
        phd
        phx
        phy
        pea !D
        pld
        lda #$01
        sta.l !Blank
        lda.l !Weather
        jsr LoadWeather
        lda #$00
        sta.l !Blank
        sta.l !Shown
        sta.l !Title
        ply
        plx
        pld
.done
        pla
        %clean()
        plp
        rtl

BeforeCutscene:
        %enter()
        lda.l !Weather
        beq .done
        lda #$01
        sta.l !Paused
        %field(!WaitLong)
.done
        %clean()
        pld
        rtl

AfterCutscene:
        %enter()
        lda.l !Weather
        beq .done
        lda $1700
        cmp #$03
        bne .done
        jsr DrawAll             ; some hide the party, and the rest takes a while
        lda.l !Weather
        jsr LoadWeather
        lda #$00
        sta.l !Paused
.done
        %clean()
        pld
        rtl

; In every picture, while the screen is dark. Takes the place of a look at $CA.
NmiExtra:
        lda.l !Weather
        bne .weather
        lda.l !Shown
        beq .done
        jsr ClearWeather
.done
        %clean()
        lda $CA
        cmp #$02
        rtl
.weather
        lda $1700
        cmp #$03
        bne .world
        lda.l !Paused
        beq .shown
        lda.l !Shown
        beq .done
        jsr ClearWeather
        bra .done
.world                          ; the rest is set when it is loaded
        lda.l !Shown
        beq .none
        lda #$29
        sta $2109
        lda #$02
        sta $210C
        lda $81
        bne .none
        lda #$01
        sta $212D
.none
        lda #$00
        sta.l !Weather
        sta.l !Shown
        bra .done
.shown
        lda $E9                 ; the title is about to appear
        beq .notitle
        sta.l !Title
.notitle
        jsr MoveWeather
        lda #$01
        sta.l !Shown
        lda $DF
        bne .window
        lda $DA
        bne .items
        lda $D9
        bne .free
        lda.l !Title
        beq .free
        lda $EA
        cmp #$02
        bcs .free
        stz $2111
        stz $2111
        stz $2112
        stz $2112
        lda #$30                ; the title ends above this line
        sta $4209
        stz $420A
        lda #$A1
        sta $4200
.window
        jsr ShowWindow
        jmp .done
.items                          ; this window is far down, so one more interrupt comes above it
        lda #$86
        sta $4209
        lda #$FF
        sta $7F
.free
        jsr ShowWeather
        jmp .done

; Layer 3 as the game needs it for windows.
ShowWindow:
        lda #$29
        sta $2109
        lda #$02
        sta $210C
        lda #$17
        sta $212C
        rts

; Above the window for items: what $AE8E has set for the whole picture.
ItemsBegin:
        lda #$13
        sta $212C
        stz $2111
        stz $2111
        lda #$88
        sta $2112
        stz $2112
        jsr ShowWindow
        lda #$8F
        sta $4209
        rtl

; Where the last 8 lines of a window begin, which are its lower edge. Takes the place of what turns
; the interrupt off. With weather it comes once more, below the edge.
WindowEnds:
        lda.l !Weather
        beq .done
        lda.l !Paused
        bne .done
        lda.l !Shown
        beq .done
        lda $7F                 ; how many interrupts there were before, for this picture
        cmp #$02
        bcs .below
        lda $DF                 ; the lines are those of $B466 and $AEB1
        beq .items
        asl #3
        clc
        adc #$1C
        bra .again
.items
        lda $DA
        asl #3
        clc
        adc #$98
.again
        sta $4209
        stz $420A
        rtl
.below
        jsr ShowWeather
.done
        lda #$81
        sta $4200
        rtl

TitleEnds:
        lda.l !Weather
        beq .done
        lda #$81
        sta $4200
        lda.l !Paused
        bne .done
        jsr ShowWeather
.done
        rtl

; The picture may be on, so layer 3 is hidden until everything is set.
ShowWeather:
        lda #$13
        sta $212C
        lda.l !ScrollX
        sta $2111
        lda.l !ScrollX+1
        sta $2111
        lda.l !ScrollY
        sta $2112
        lda.l !ScrollY+1
        sta $2112
        lda #$68
        sta $2109
        lda #$06
        sta $210C
        lda.l !Weather
        cmp #$03
        beq .fog
        lda #$17
        sta $212C
.done
        rts
.fog
        lda.l !NoFog
        bne .done               ; it needs the same part of the screen
        lda $81
        bne .done               ; so does a tint
        lda #$02
        sta $2130
        lda #$33
        sta $2131
        lda #$04
        sta $212D
        rts

ClearWeather:
        lda #$00
        sta.l !Shown
        lda #$29
        sta $2109
        lda #$02
        sta $210C
        stz $2111
        stz $2111
        stz $2112
        stz $2112
        lda #$17
        sta $212C
        lda $81
        bne .done
        lda #$11
        sta $212D
        lda $0FE4
        lsr
        bcs .through
        stz $2130
        stz $2131
        rts
.through
        lda #$02
        sta $2130
        lda #$43
        sta $2131
.done
        rts

MoveWeather:
        lda.l !Clock
        inc
        sta.l !Clock
        lda.l !Weather
        dec
        beq .rain
        dec
        bne .fog
        jmp .snow
.fog
        lda.l !Clock
        and #$07
        beq .slowly
        jmp .place
.slowly
        lda.l !Level
        cmp.l !FogGoal
        beq .drift
        dec
        bcs .fades
        inc #2
.fades
        sta.l !Level
.drift
        rep #$20
        lda.l !DriftX
        inc
        sta.l !DriftX
        lda.l !Level
        and.w #$00FF
        asl
        sta.w !D+!Fog
        asl
        clc
        adc.w !D+!Fog
        tax
        lda.l .fogcolours,x
        sta.l !Colours
        lda.l .fogcolours+2,x
        sta.l !Colours+2
        lda.l .fogcolours+4,x
        sta.l !Colours+4
        bra .place16
.rain
        rep #$20
        lda.l !DriftX
        clc
        adc.w #$0003
        sta.l !DriftX
        lda.l !DriftY
        clc
        adc.w #$0009
        sta.l !DriftY
        lda.w #$7B18
        sta.l !Colours
        lda.w #$6A70
        sta.l !Colours+2
        lda.w #$51CB
        sta.l !Colours+4
        bra .place16
.snow
        rep #$20
        lda.l !DriftY
        inc
        sta.l !DriftY
        lda.w #$7FFF
        sta.l !Colours
        lda.w #$739C
        sta.l !Colours+2
        lda.w #$6739
        sta.l !Colours+4
        lda.l !Clock
        bit.w #$0003
        bne .place16
        bit.w #$0040
        beq .left
        lda.l !DriftX
        inc
        bra .swayed
.left
        lda.l !DriftX
        dec
.swayed
        sta.l !DriftX
        bra .place16
.place
        rep #$20
.place16
        lda.l !Colours
        sta $0CF5               ; colours 13 to 15
        lda.l !Colours+2
        sta $0CF7
        lda.l !Colours+4
        sta $0CF9
        lda $5A
        clc
        adc.l !DriftX
        and.w #$00FF
        sta.l !ScrollX
        lda $5C
        sec
        sbc.l !DriftY
        and.w #$00FF
        sta.l !ScrollY
        sep #$20
        rts
.fogcolours
        dw $0000,$0000,$0000, $0000,$0421,$0421, $0421,$0842,$0842, $0421,$0842,$0C63
        dw $0842,$0C63,$1084, $0842,$1084,$14A5, $0842,$1084,$18C6, $0C63,$14A5,$1CE7
assert pc() <= !Marks
