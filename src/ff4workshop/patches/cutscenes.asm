; Plays cutscenes that are lists of data. Only in ROMs that have such cutscenes.
; Assemble with: uv run python tools/assemble_patches.py
;
; Bank $20, from $A000 on, holds 256 pointers and their banks, tables for the zoom, the pictures
; of the objects, and cutscenes. Others are in other banks. The modules compiling.py, commands.py and
; object_commands.py in services/cutscenes write them, and the names of the commands are there.
; An event plays one with $FD and its number. The original cutscenes are 0 to 64. They play as
; before if their pointer is $FFFF.
;
; The routines of the game that are called here are named as in the everything8215/ff4
; disassembly (GPL-3.0). Their addresses are those of the US version 1.1.

lorom

!Wait = $8F0F                   ; WaitVblankLong
!Finish = $00E0D3               ; WaitVblankEvent, the end of an event command
!FarReturn = $FFBE              ; an rtl in bank 0, less one
!ResetSprites = $8F59
!FadeOut = $8BB3
!FadeIn = $8B92
!ScreenOff = $85EF
!LoadOverworld = $8502
!LoadUnderground = $853C
!LoadMoon = $8574
!ReloadSubMap = $8452
!ReloadNPCs = $BE67
!DrawNPCs = $B8B0
!DrawPlayer = $15B1E0
!InitHardware = $15C8E5
!DecodeRow = $FA98              ; DecodeWorldTilemap
!LoadLine = $F3AB               ; UpdateScrollWorld
!MoveWater = $8C29              ; UpdateWaterLavaAnim
!DrawVehicles = $92A2           ; DrawWorldSprites
!StartExplosions = $DDED
!Explosions = $DE2F             ; UpdateExplosions
!PlaySound = $8B7B
!PlaySong = $E562
!FadeSong = $8B35
!PlayMapSong = $8B3F
!ZoomColours = $15C50B          ; UpdateZoomPal
!FlashColours = $15C6DB         ; InvertPal
!Battle = $86F8                 ; BattleSub
!StopTint = $E7A6               ; the end of _00ea14
!Quake = $EB6E                  ; _00edf6
!PartyColours = $15C82D         ; LoadPlayerPal
!Leader = $15C881               ; GetTopCharPtr
!LeaderColours = $15B2FA        ; PlayerPalTbl
!Sound = $048004                ; ExecSound_ext

!Pointers = $20A000
!Zooms = $A300                  ; for airships, and $540 later for the Lunar Whale
!Colours = $0D8000              ; 16 bytes for each set of colours of sprites

; Work RAM that nothing else uses while a map is on the screen
!KeptPage = $7FA000             ; the game's own variables, $0600 to $06FF
!KeptTiles = $7FA100            ; what the map's tiles do
!KeptTileset = $7FA200          ; how the map's tiles are put together
!KeptPlace = $7FA600            ; $1700 to $1707
!Bank = $7FA610                 ; of the cutscene
!Header = $7FA611               ; its first 20 bytes
!Here = $7FA626                 ; 1 if the map on the screen stays
!Repaint = $7FA627              ; 1 if the colours of the party come back when it is next drawn
!OffX = $7FA628                 ; how far from the usual place the party was, in pixels
!OffY = $7FA62A
!OwnColours = $7FAC00           ; of the characters, as the map of the cutscene has them
!KeptColours = $7FA700          ; of the characters, $0DDB to $0EDA
!Sizes = $A800                  ; in $7F: how large the map is on each line, twice $200 bytes
!Rainbow = $00CC8B              ; 16 colours
!Objects = $7FB000              ; 32 objects of 16 bytes
; Object: +0 X as fraction, low, high. +3 Y. +6 speed of X, +8 of Y in 1/256 of a pixel.
;         +10 picture, 0 if hidden. +12 set of colours, already in its place.
!At = $7FB200                   ; the next command
!Left = $7FB202                 ; screens until then
!CamX = $7FB203                 ; as in an object
!CamY = $7FB206
!CamSpeedX = $7FB209
!CamSpeedY = $7FB20B
!Zoom = $7FB20D                 ; 0 to 16, as the game counts
!Exploding = $7FB20E
!Turning = $7FB20F              ; which set of colours turns, plus 1
!TurnFrom = $7FB210             ; where its colours are
!Phase = $7FB212
!Time = $7FB214
!World = $7FB216
!View = $7FB217                 ; 0 airship, 1 Lunar Whale, 2 straight from above
!Flags = $7FB218                ; see below
!Over = $7FB219
!Used = $7FB21A                 ; the end of the objects that were ever shown
!ZoomTo = $7FB21C               ; 0 to 256, for the list that was worked out last
!ZoomPart = $7FB21E             ; 1 if half of that list is still to do
!ZoomPage = $7FB21F             ; which of the two lists of sizes is on the screen
!ZoomNow = $7FB220              ; as in an object: where it is on the way
!ZoomSpeed = $7FB223
!Shining = $7FB225              ; which set of colours has all colours one after another, plus 1
!Quaking = $7FB226              ; 1 if the map jumps up and down, or $80 and the screens left
!Tiles = $7FB227                ; the change of the map for the next screen, or 0
!Groups = $7FB240               ; 4 groups of lights, of 32 bytes
; Group: +0 how many lights, +2 their first object, +4 how far from the middle and +6 its speed,
;        +8 the angle across, +12 the angle down, +16 how much further each light has turned than
;        the one before, each with its speed. +20 the middle, +24 two angles for each light.
!MiddleX = $7FB2C0
!MiddleY = $7FB2C2
!Tint = $7FB2C4                 ; 1 if the colour of the map changes with the next screen
!Layers = $7FB2C5               ; which layers are seen from the next screen on, or 0
!AimX = $7FB2C6                 ; where new explosions are, which can be far beside the screen
!AimY = $7FB2C8
!Blasts = $7FB2CA               ; for each explosion, 4 bytes: the high bytes of its X and Y
!Last = $7FB309

; Flags
!HasVehicles = $01              ; those of the map can be seen
!Dark = $02                     ; the screen stays dark, and the next map gets brighter by itself
!Song = $04                     ; the music of the map again
!FromHere = $08                 ; the map on the screen stays, if it is the right one
!AtOnce = $10                   ; no fade before it
!Stay = $20                     ; the map stays afterwards
!Black = $40                    ; the screen stays dark, and so does the next map
!SongFirst = $80                ; the music of the map after the battle
!Room = $03                     ; the "world" of all other maps

macro near(address)
        phk
        pea.w   ?back-1
        pea.w   !FarReturn
        jml     $000000|<address>
?back:
endmacro

; The number of the cutscene is in A.
org $00C17F
        jml     Choose|$800000  ; The same place, but it can be read faster from there.
        nop
Original:

; Where the game draws the party on a world map
org $15B311
        jsl     DrawParty

org $208300
Choose:
        pha
        stz     $3E
        asl
        rol     $3E
        sta     $3D
        ldx     $3D
        rep     #$20
        lda.l   !Pointers,x
        cmp     #$FFFF
        bne     .new
        lda     #$0000
        sep     #$20
        pla
        cmp     #$41
        bcs     .nothing
        jsr     BeforeOriginal
        stz     $3E
        asl
        rol     $3E
        jml     $00C184
.nothing
        jml     !Finish
.new
        tay                     ; the address, and its bank from the list after the addresses
        txa
        lsr
        tax
        lda     #$0000
        sep     #$20
        lda.l   !Pointers+$200,x
        sta.l   !Bank
        pla
        tyx
        phx
        jsr     BeforeAny
        jsr     ReadHeader
        jsr     Fight
        lda     $CA
        cmp     #$02            ; The map may still be getting brighter by itself.
        bne     .steady
        stz     $CA
        lda.l   !Here
        beq     .steady
        lda.l   !Header+9
        cmp     #$0F
        bne     .steady
        jsr     Keep
        lda     #$02            ; It goes on with that if the cutscene is bright anyway.
        sta     $CA
        bra     .kept
.steady
        jsr     Keep
        stz     $CA
.kept
        jsr     Leave
        plx
        jsr     Begin
.frame
        %near(!Wait)
        lda     $80
        sta     $2100
        jsr     ChangeTiles
        jsr     Tint
        jsr     Shake
        jsr     Move
        jsr     Lights
        jsr     Camera
        lda.l   !Left
        dec
        sta.l   !Left
        bne     .no_command
        jsr     Commands
.no_command
        lda.l   !Over
        bne     .over
        jsr     Show
        bra     .frame
.over
        jmp     End

; Keep what a world map in memory would replace, to come back later.
Keep:
        ldx     #$0000
.page
        lda     $0600,x
        sta.l   !KeptPage,x
        lda     $0EDB,x
        sta.l   !KeptTiles,x
        lda     $0DDB,x         ; The game only loads these when it opens a map.
        sta.l   !KeptColours,x
        inx
        cpx     #$0100
        bne     .page
        ldx     #$0000
.tileset
        lda.l   $7F4800,x
        sta.l   !KeptTileset,x
        inx
        cpx     #$0400
        bne     .tileset
        ldx     #$0000
.place
        lda     $1700,x
        sta.l   !KeptPlace,x
        inx
        cpx     #$0008
        bne     .place
        rts

; X is where the cutscene is, after its header.
Begin:
        phx
        ldx     #$0000
        lda     #$00
.clear
        sta.l   !Objects,x
        inx
        cpx.w   #!Last-!Objects+1
        bne     .clear
        lda.l   !Header
        sta.l   !World
        lda.l   !Header+1
        sta.l   !View
        lda.l   !Header+2
        sta.l   !Flags
        lda     #$01
        sta.l   !Left
        lda     #$80            ; the middle of a pixel
        sta.l   !CamX
        sta.l   !CamY
        lda.l   !Here
        beq     .elsewhere
        jsr     StayHere
        bra     .there
.elsewhere
        jsr     GoThere
.there
        ldx     #$0000
.own
        lda     $0DDB,x
        sta.l   !OwnColours,x
        inx
        cpx     #$0100
        bne     .own
        lda.l   !World
        cmp     #!Room
        beq     .no_sizes
        rep     #$20
        lda.l   !Header+7
        sta.l   !ZoomNow+1
        lda     #$FFFF
        sta.l   !ZoomTo
        lda     #$0000
        sep     #$20
        lda     #$80
        sta.l   !ZoomNow
        sta.l   !Zoom           ; so that the colours change in any case
        jsr     Sizes
        jsr     Sizes
        jsr     Scroll
.no_sizes
        lda     $CA
        bne     .gets_brighter
        lda.l   !Header+9
        sta     $80
.gets_brighter
        ldx     #$0000
        ldy     #$0000
.colours
        phx
        phy
        lda.l   !Header+10,x
        cmp     #$FF
        beq     .leave
        sta     $20
        tya
        jsr     LoadColours
.leave
        ply
        plx
        inx
        iny
        cpy     #$0008
        bne     .colours
        rep     #$20
        pla
        sta.l   !At
        lda     #$0000
        sep     #$20
        stz     $C7
        lda.l   !Here
        bne     .ready
        stz     $E3
        %near(!ResetSprites)
        stz     $2100
.ready
        lda     #$FF            ; The game's clocks are 0 at the first screen.
        sta     $7A
        sta     $7C
        lda     #$01
        sta     $420D           ; This makes the console read this code faster.
        lda     #$81
        sta     $4200
        rts

; The Lunar Whale sees more of the world.
Vehicle:
        lda.l   !View
        cmp     #$01
        beq     .whale
        stz     $1704
        rts
.whale
        lda     #$06
        sta     $1704
        rts

LoadWorld:
        lda     $1700
        bne     .not_over
        %near(!LoadOverworld)
        rts
.not_over
        cmp     #$01
        bne     .moon
        %near(!LoadUnderground)
        rts
.moon
        %near(!LoadMoon)
        rts

; A set of colours from $20 to the place in A, of eight for the sprites
LoadColours:
        jsr     LeaderSet
        rep     #$20
        stz     $24
        and     #$0007
        asl
        asl
        asl
        asl
        asl
        tay
        lda     $20
        and     #$00FF
        cmp     #$00F0          ; This number stands for white.
        bne     .colours
        dec     $24
.colours
        asl
        asl
        asl
        asl
        tax
        lda     #$0008
        sta     $22
.next
        lda.l   !Colours,x
        ora     $24
        sta     $0DDB,y
        inx
        inx
        iny
        iny
        dec     $22
        bne     .next
        lda     #$0000
        sep     #$20
        rts

; How large the map is on each line, for a new zoom. The game only has 16 levels of it, which can
; be seen to jump. This does one half of the lines, and after the second one shows them. A size is
; $100 + slant * zoom / 64, for two lines at a time.
Sizes:
        lda.l   !ZoomPart
        bne     .work
        rep     #$20
        lda.l   !ZoomNow+1
        cmp.l   !ZoomTo
        sta.l   !ZoomTo
        bne     .new
        lda     #$0000
        sep     #$20
        rts
.new
        lda     #$0000
        sep     #$20
.work
        phb
        pea.w   $2020           ; the tables, the work RAM and the registers
        plb
        plb
        lda.l   !View
        cmp     #$02
        bne     .slanted
        jmp     Flat
.slanted
        rep     #$20
        lda.l   !ZoomTo
        asl
        asl
        pha
        and     #$00FF
        sta     $20
        pla
        xba
        and     #$00FF
        asl
        tax
        lda.l   !View
        and     #$00FF
        beq     .airship
        lda     #$0540
.airship
        clc
        adc     #!Zooms
        sta     $24
        clc
        adc.w   .quarters,x
        sta     $26
        ldx     #!Sizes
        lda.l   !ZoomPage
        and     #$00FF
        bne     .first_list
        ldx     #!Sizes+$200
.first_list
        stx     $28
        dex
        dex
        stx     $2B
        sep     #$20
        lda     #$7F
        sta     $2A
        sta     $2D
        ldy     #$0000
        ldx     #$00E0
        lda.l   !ZoomPart
        beq     .first_half
        ldy     #$00E0
        ldx     #$01C0
.first_half
        stx     $2E
        rep     #$20
.lines
        lda     ($24),y         ; the slant in the high byte
        ora     $20
        sta     $4202
        iny
        iny
        clc
        lda     $4217
        and     #$00FF
        adc     ($26),y
        sta     [$28],y
        sta     [$2B],y
        iny
        iny
        cpy     $2E
        bne     .lines
.all_lines
        lda     #$0000
        sep     #$20
        plb
        lda.l   !ZoomPart
        bne     .show
        inc
        sta.l   !ZoomPart
        rts
.show
        lda     #$00
        sta.l   !ZoomPart
        lda.l   !ZoomPage
        eor     #$01
        sta.l   !ZoomPage
        jsr     ShowSizes
        rep     #$20
        lda.l   !ZoomTo
        lsr
        lsr
        lsr
        lsr
        sep     #$20
        cmp.l   !Zoom
        beq     .same
        sta.l   !Zoom
        jsl     !ZoomColours
.same
        rts
.quarters                       ; the sizes at 0, 4, 8, 12 and 16 levels, less 2
        dw      $0000, $01BE, $01C0, $037E, $0380

; The game finds its list by $AD: at $7F0000 + $200 * ($AD - $10), or $2200 more for the Lunar
; Whale. So this finds the lists of the player.
ShowSizes:
        lda.l   !View
        cmp     #$01
        beq     .whale
        lda.l   !ZoomPage
        clc
        adc     #$64
        sta     $AD
        rts
.whale
        lda.l   !ZoomPage
        asl
        clc
        adc     #$96
        sta     $AD
        rts

; Move everything on by one screen.
Move:
        phb
        pea.w   $7F7F
        plb
        plb
        rep     #$20
        ldx     #$0000
.object
        txa
        cmp.w   !Used
        bcs     .moved
        lda.w   !Objects+10,x
        beq     .next
        ldy     #$0000
        lda.w   !Objects+6,x
        bpl     .right
        dey
.right
        clc
        adc.w   !Objects,x
        sta.w   !Objects,x
        sep     #$20
        tya
        adc.w   !Objects+2,x
        sta.w   !Objects+2,x
        rep     #$20
        ldy     #$0000
        lda.w   !Objects+8,x
        bpl     .down
        dey
.down
        clc
        adc.w   !Objects+3,x
        sta.w   !Objects+3,x
        sep     #$20
        tya
        adc.w   !Objects+5,x
        sta.w   !Objects+5,x
        rep     #$20
.next
        txa
        clc
        adc     #$0010
        tax
        bra     .object
.moved
        plb
        ldy     #$0000
        lda.l   !CamSpeedX
        bpl     .east
        dey
.east
        clc
        adc.l   !CamX
        sta.l   !CamX
        sep     #$20
        tya
        adc.l   !CamX+2
        sta.l   !CamX+2
        rep     #$20
        ldy     #$0000
        lda.l   !CamSpeedY
        bpl     .south
        dey
.south
        clc
        adc.l   !CamY
        sta.l   !CamY
        sep     #$20
        tya
        adc.l   !CamY+2
        sta.l   !CamY+2
        rep     #$20
        ldy     #$0000
        lda.l   !ZoomSpeed
        bpl     .away
        dey
.away
        clc
        adc.l   !ZoomNow
        sta.l   !ZoomNow
        sep     #$20
        tya
        adc.l   !ZoomNow+2
        sta.l   !ZoomNow+2
        lda     #$00
        xba
        lda     #$00
        rts

; The map's place on the screen, from the tile in the middle
Scroll:
        rep     #$20
        lda.l   !CamX+1
        sec
        sbc     #$0070
        and     #$07FF
        sta     $5A
        lda.l   !CamY+1
        sec
        sbc     #$0070
        and     #$07FF
        sta     $5C
        lda     #$0000
        sep     #$20
        rts

; Load one more row or column of the map if the camera has come to another tile.
Camera:
        lda.l   !World
        cmp     #!Room
        bne     .world
        rts
.world
        jsr     Scroll
        stz     $AB
        lda.l   !CamY+1
        sta     $20
        lda.l   !CamY+2
        jsr     Tile
        sec
        sbc     $1707
        jsr     Nearest
        beq     .across
        bmi     .up
        lda     #$03
        jsr     Line
        lda     $1707
        inc
        and     $22
        sta     $1707
        rts
.up
        lda     #$01
        jsr     Line
        lda     $1707
        dec
        and     $22
        sta     $1707
        rts
.across
        lda.l   !CamX+1
        sta     $20
        lda.l   !CamX+2
        jsr     Tile
        sec
        sbc     $1706
        jsr     Nearest
        beq     .done
        bmi     .left
        lda     #$02
        jsr     Line
        lda     $1706
        inc
        and     $22
        sta     $1706
        rts
.left
        lda     #$04
        jsr     Line
        lda     $1706
        dec
        and     $22
        sta     $1706
.done
        rts

; The tile of a place: low byte in $20, high byte in A
Tile:
        sta     $21
        rep     #$20
        lda     $20
        lsr
        lsr
        lsr
        lsr
        sep     #$20
        rts

; The shorter way around the world. The size of the world, less one, goes to $22.
Nearest:
        pha
        lda.l   !World
        cmp     #$02
        beq     .moon
        lda     #$FF
        sta     $22
        pla
        rts
.moon
        lda     #$3F
        sta     $22
        pla
        and     #$3F
        cmp     #$20
        bcc     .right
        ora     #$C0
.right
        cmp     #$00
        rts

; The routines of the game need the high byte of A to be 0.
ClearA:
        rep     #$20
        lda     #$0000
        sep     #$20
        rts

Line:
        sta     $AB
        lda     $22
        pha
        lda     $1707
        sta     $070A
        jsr     ClearA
        %near(!DecodeRow)
        jsr     ClearA
        %near(!LoadLine)
        pla
        sta     $22
        rts

; What is read by a short address comes from the bank of the cutscene, or else from bank 0. The
; game's variables are the same in both.
InScene:
        lda.l   !Bank
        pha
        plb
        rts

InGame:
        pha
        lda     #$00
        pha
        plb
        pla
        rts

Commands:
        jsr     InScene
        jsr     .do
        jmp     InGame
.do
        rep     #$20
        lda.l   !At
        tax
        lda     #$0000
        sep     #$20
.next
        lda.w   $0000,x
        inx
        phx
        rep     #$20
        and     #$00FF
        asl
        tax
        lda     #$0000
        sep     #$20
        jsr     (.list,x)
        bcc     .next
        rep     #$20
        txa
        sta.l   !At
        lda     #$0000
        sep     #$20
        rts
.list
        dw      DoEnd, DoWait, DoPut, DoHide, DoGo, DoLook, DoCamera, DoZoom, DoLight, DoShake
        dw      DoFlash, DoSound, DoSong, DoFadeSong, DoExplode, DoCalm, DoClear, DoTurn, DoColours
        dw      DoGlide, DoAim, DoTint, DoTiles, DoSet, DoShine, DoQuake, DoLights, DoLightsOff
        dw      DoVolume, DoLayer, DoButton

; Each command finds its data at the place below its return address. It returns the place after
; its data in X, and the carry if nothing else happens on this screen.
macro begin()
        jsr     Data
endmacro

macro finish(size)
        lda.b   #<size>
        jmp     Finish
endmacro

macro finish_screen(size)
        lda.b   #<size>
        jmp     FinishScreen
endmacro

; X becomes where the data of the command is. The command has called this, so that is deeper.
Data:
        rep     #$20
        lda     $05,s
        tax
        lda     #$0000
        sep     #$20
        rts

; A command jumps here with the size of its data in A.
FinishScreen:
        sec
        bra     Finish_both
Finish:
        clc
.both
        php
        rep     #$21
        and     #$00FF
        adc     $04,s
        tax
        plp
        rep     #$20
        pla                     ; the return address goes to where the place was
        sta     $01,s
        lda     #$0000
        sep     #$20
        rts

; Copy the data of a command to $20 and on. Y is how much.
Take:
        phy
        ldy     #$0000
.next
        lda.w   $0000,x
        sta     $0620,y
        inx
        iny
        tya
        cmp     $01,s
        bne     .next
        ply
        lda     $20             ; the number of an object
        rep     #$20
        and     #$001F
        asl
        asl
        asl
        asl
        tax
        lda     #$0000
        sep     #$20
        rts

DoEnd:
        lda     #$01
        sta.l   !Over
        %finish_screen(0)

DoWait:
        %begin()
        lda.w   $0000,x
        sta.l   !Left
        %finish_screen(1)

DoPut:                          ; object, X, Y, speed of X and Y, picture, colours
        %begin()
        ldy     #$000C
        jsr     Take
        lda     #$80
        sta.l   !Objects,x
        sta.l   !Objects+3,x
        lda     $20
        bpl     .on_screen
        jsr     FromParty
.on_screen
        rep     #$20
        lda     $21
        sta.l   !Objects+1,x
        lda     $23
        sta.l   !Objects+4,x
        lda     $25
        sta.l   !Objects+6,x
        lda     $27
        sta.l   !Objects+8,x
        lda     $29
        sta.l   !Objects+10,x
        lda     #$0000
        sep     #$20
        lda     $2B
        sta.l   !Objects+12,x
        rep     #$20
        txa
        clc
        adc     #$0010
        cmp.l   !Used
        bcc     .known
        sta.l   !Used
.known
        sep     #$20
        %finish(12)

DoHide:                         ; object
        %begin()
        ldy     #$0001
        jsr     Take
        lda     #$00
        sta.l   !Objects+10,x
        sta.l   !Objects+11,x
        %finish(1)

DoGo:                           ; object, speed of X and Y
        %begin()
        ldy     #$0005
        jsr     Take
        rep     #$20
        lda     $21
        sta.l   !Objects+6,x
        lda     $23
        sta.l   !Objects+8,x
        lda     #$0000
        sep     #$20
        %finish(5)

DoLook:                         ; object, picture, colours
        %begin()
        ldy     #$0004
        jsr     Take
        rep     #$20
        lda     $21
        sta.l   !Objects+10,x
        lda     #$0000
        sep     #$20
        lda     $23
        sta.l   !Objects+12,x
        %finish(4)

DoCamera:                       ; speed of X and Y
        %begin()
        rep     #$20
        lda.w   $0000,x
        sta.l   !CamSpeedX
        lda.w   $0002,x
        sta.l   !CamSpeedY
        lda     #$0000
        sep     #$20
        %finish(4)

DoZoom:                         ; place and speed
        %begin()
        rep     #$20
        lda.w   $0000,x
        sta.l   !ZoomNow+1
        lda.w   $0002,x
        sta.l   !ZoomSpeed
        sep     #$20
        lda     #$80
        sta.l   !ZoomNow
        %finish(4)

DoGlide:                        ; speed of the zoom
        %begin()
        rep     #$20
        lda.w   $0000,x
        sta.l   !ZoomSpeed
        lda     #$0000
        sep     #$20
        %finish(2)

DoLight:                        ; brightness, 0 to 15
        %begin()
        lda.w   $0000,x
        sta     $80
        %finish(1)

DoShake:                        ; 1 or 0
        %begin()
        lda.w   $0000,x
        sta     $E3
        %finish(1)

DoFlash:
        jsr     InGame
        jsl     !FlashColours
        inc     $C4
        jsr     InScene
        %finish(0)

DoSound:
        %begin()
        lda.w   $0000,x
        jsr     InGame
        %near(!PlaySound)
        jsr     InScene
        %finish(1)

DoSong:
        %begin()
        lda.w   $0000,x
        jsr     InGame
        %near(!PlaySong)
        jsr     InScene
        %finish(1)

DoFadeSong:
        jsr     InGame
        %near(!FadeSong)
        jsr     InScene
        %finish(0)

DoExplode:                      ; four times how many, colours, 2 for the other ones, ring
        %begin()
        lda.w   $0000,x
        sta     $0ACF
        lda.w   $0001,x
        sta     $0ACD
        lda.w   $0002,x
        sta     $0ACE
        lda.w   $0003,x
        sta     $C7
        lda     #$01
        sta.l   !Exploding
        jsr     InGame
        %near(!StartExplosions)
        jsr     InScene
        %finish(4)

DoCalm:                         ; no more new explosions
        lda     #$01
        sta     $E5
        %finish(0)

DoClear:
        lda     #$00
        sta.l   !Exploding
        %finish(0)

DoTurn:                         ; the place of the colours plus 1, or 0, and the set
        %begin()
        lda.w   $0000,x
        sta.l   !Turning
        rep     #$20
        lda.w   $0001,x
        and     #$00FF
        asl
        asl
        asl
        asl
        sta.l   !TurnFrom
        lda     #$0000
        sep     #$20
        sta.l   !Phase
        %finish(2)

DoColours:                      ; place, set
        %begin()
        lda.w   $0001,x
        sta     $20
        lda.w   $0000,x
        jsr     LoadColours
        %finish(2)

; The same as ResetSprites, but with less time for each sprite. The second half belongs to the
; characters of a map with rooms.
ClearSprites:
        ldy     #$0200
        ldx     #$001E
        lda.l   !World
        cmp     #!Room
        bne     .all
        ldy     #$0100
        ldx     #$000E
.all
        sty     $20
        rep     #$20
.high
        stz     $0500,x
        dex
        dex
        bpl     .high
        lda     #$0000
        sep     #$20
        ldx     #$0000
        lda     #$F0
.next
        sta     $0301,x
        sta     $0305,x
        sta     $0309,x
        sta     $030D,x
        sta     $0311,x
        sta     $0315,x
        sta     $0319,x
        sta     $031D,x
        sta     $0321,x
        sta     $0325,x
        sta     $0329,x
        sta     $032D,x
        sta     $0331,x
        sta     $0335,x
        sta     $0339,x
        sta     $033D,x
        rep     #$20
        txa
        clc
        adc     #$0040
        tax
        lda     #$00F0
        sep     #$20
        cpx     $20
        bne     .next
        lda     #$00
        rts

; Put together what the next screen shows.
Show:
        jsr     ClearSprites
        lda.l   !Exploding
        beq     .calm
        %near(!Explosions)
        jsr     Edges
.calm
        lda.l   !Flags
        and     #$01
        beq     .no_vehicles
        stz     $1704
        lda.l   !Zoom
        clc
        adc     #$10
        sta     $AD
        %near(!DrawVehicles)
        jsr     Vehicle
        jsr     ShowSizes
.no_vehicles
        jsr     Draw
        jsr     Turn
        jsr     Shine
        lda.l   !World
        cmp     #!Room
        beq     .no_world
        jsr     Sizes
        %near(!MoveWater)
.no_world
        rep     #$20
        lda.l   !Time
        inc
        sta.l   !Time
        lda     #$0000
        sep     #$20
        rts

; The game only knows the low byte of where an explosion is, so one beside the screen would come
; in again on the other side. This takes away what is not on the screen.
Edges:
        ldx     #$0000
.next
        lda     $0A6D,x         ; the stage, or $FC and more before it begins
        bmi     .done
        bne     .placed
        lda     $7A
        and     #$07
        bne     .placed
        lda     $0A6E,x         ; It has just begun, less than 128 pixels from there.
        sec
        sbc.l   !AimX
        sta     $20
        lda.l   !AimX
        clc
        adc     $20
        lda.l   !AimX+1
        adc     #$00
        bit     $20
        bpl     .right
        dec
.right
        sta.l   !Blasts,x
        lda     $0A6F,x
        sec
        sbc.l   !AimY
        sta     $20
        lda.l   !AimY
        clc
        adc     $20
        lda.l   !AimY+1
        adc     #$00
        bit     $20
        bpl     .below
        dec
.below
        sta.l   !Blasts+1,x
.placed
        lda.l   !Blasts,x
        ora.l   !Blasts+1,x
        bne     .look
        lda     $0A6E,x         ; Its parts are up to 16 pixels to each side.
        cmp     #$10
        bcc     .look
        cmp     #$F1
        bcs     .look
        lda     $0A6F,x
        cmp     #$E0
        bcc     .done
.look
        jsr     .parts
.done
        inx
        inx
        inx
        inx
        txa
        cmp     $0ACF
        bne     .next
        lda     #$00
        rts
.parts
        lda     $0A6E,x
        sta     $22
        lda.l   !Blasts,x
        sta     $23
        lda     $0A6F,x
        sta     $24
        lda.l   !Blasts+1,x
        sta     $25
        lda     #$01
        sta     $26             ; the bit for a part that begins left of the screen
        phx
        rep     #$20
        txa
        asl
        asl
        tay
        lsr
        lsr
        lsr
        lsr
        tax
        lda     #$0000
        sep     #$20
.part
        lda     $0301,y
        cmp     #$F0
        beq     .gone
        sec
        sbc     $24
        jsr     .far
        clc
        adc     $24
        cmp     #$00E0
        bcc     .on_line
        cmp     #$FFF1
        bcc     .hide
.on_line
        lda     #$0000
        sep     #$20
        lda     $0300,y
        sec
        sbc     $22
        jsr     .far
        clc
        adc     $22
        cmp     #$0100
        bcc     .shown
        cmp     #$FFF1
        bcc     .hide
        lda     #$0000
        sep     #$20
        lda     $0500,x
        ora     $26
        sta     $0500,x
        bra     .gone
.hide
        lda     #$0000
        sep     #$20
        lda     #$F0
        sta     $0301,y
        bra     .gone
.shown
        lda     #$0000
        sep     #$20
.gone
        asl     $26
        asl     $26
        iny
        iny
        iny
        iny
        lda     $26             ; 0 after four parts
        bne     .part
        plx
        rts
.far                            ; A becomes 16 bits, from -128 to 127.
        rep     #$20
        and     #$00FF
        cmp     #$0080
        bcc     .positive
        ora     #$FF00
.positive
        rts

; Colours 1 to 7 of a set move on by one, for water that turns.
Turn:
        lda.l   !Turning
        beq     .done
        lda.l   !Time
        inc
        and     #$03
        bne     .done
        lda.l   !Phase
        inc
        cmp     #$06
        bne     .phase
        lda     #$00
.phase
        sta.l   !Phase
        rep     #$20
        lda.l   !Turning
        dec
        and     #$0007
        asl
        asl
        asl
        asl
        asl
        tay
        lda.l   !Phase
        and     #$00FF
        asl
        sta     $20
        lda     #$0007
        sta     $22
.next
        lda.l   !TurnFrom
        clc
        adc     $20
        tax
        lda.l   !Colours+2,x
        sta     $0DDD,y
        iny
        iny
        lda     $20
        inc
        inc
        cmp     #$000E
        bne     .go_on
        lda     #$0000
.go_on
        sta     $20
        dec     $22
        bne     .next
        lda     #$0000
        sep     #$20
.done
        rts

; A picture: how many frames less 1, how often to halve the time, a pointer for each frame.
; A frame: how many parts, with bit 7 if they have 16 by 16 pixels, and for each X, Y, tile and
; look.
Draw:
        phb
        pea.w   $2020           ; the pictures and the work RAM can both be read from bank $20
        plb
        plb
        ldy     #$0000
        lda.l   !Exploding
        beq     .calm
        ldy     #$0080          ; the first 32 sprites are the explosions, and are all large
.calm
        ldx     #$0000
.object
        rep     #$20
        lda.l   !Objects+10,x
        bne     .there
        jmp     .next
.there
        phx
        sta     $24
        lda.l   !Objects+1,x
        sta     $20
        lda.l   !Objects+4,x
        sta     $22
        lda.l   !Objects+12,x
        and     #$00FF
        sta     $26             ; colours, and 0 in $27
        ldx     $24
        lda.w   $0000,x
        and     #$00FF
        beq     .one_frame
        sta     $2A
        lda.w   $0001,x
        and     #$00FF
        sta     $28
        lda.l   !Time
.halve
        dec     $28
        bmi     .halved
        lsr
        bra     .halve
.halved
        and     $2A
        asl
.one_frame
        inc
        inc
        clc
        adc     $24
        tax
        lda.w   $0000,x
        tax
        lda     $20             ; Is all of it on the screen?
        sec
        sbc     #$0010
        cmp     #$00B0
        bcs     .careful
        lda     $22
        sec
        sbc     #$0010
        cmp     #$00A0
        bcs     .careful
        sep     #$20
        lda.w   $0000,x
        bmi     .careful
        beq     .empty
        sta     $27
        inx
        cmp     #$04
        bne     .part
        jmp     .four
.part
        lda     $0301,y
        cmp     #$F0
        bne     .taken
        lda.w   $0000,x
        clc
        adc     $20
        sta     $0300,y
        lda.w   $0001,x
        clc
        adc     $22
        sta     $0301,y
        lda.w   $0002,x
        sta     $0302,y
        lda.w   $0003,x
        ora     $26
        sta     $0303,y
        inx
        inx
        inx
        inx
        dec     $27
        beq     .last
.taken
        iny
        iny
        iny
        iny
        cpy     #$0200
        bcc     .part
        bra     .full
.empty                          ; Something that blinks has no parts now.
        plx
        jmp     .next
.full
        plx
        plb
        jmp     ClearA
.last
        iny
        iny
        iny
        iny
        cpy     #$0200
        bcs     .full
        plx
        jmp     .next

; Parts that are large, or may be outside of the screen
.careful
        sep     #$20
        lda.w   $0000,x
        inx
        asl
        stz     $25
        rol     $25
        asl     $25             ; 2 for large parts
        lsr
        beq     .empty
        sta     $27
.piece
        lda     $0301,y
        cmp     #$F0
        beq     .free
        iny
        iny
        iny
        iny
        cpy     #$0200
        bcc     .piece
        bra     .full
.free
        rep     #$20
        lda.w   $0000,x
        and     #$00FF
        eor     #$0080
        sec
        sbc     #$0080
        clc
        adc     $20
        sta     $28
        clc
        adc     #$0010
        cmp     #$0110
        bcs     .outside
        lda.w   $0001,x
        and     #$00FF
        eor     #$0080
        sec
        sbc     #$0080
        clc
        adc     $22
        sta     $2A
        clc
        adc     #$0010
        cmp     #$00F0
        bcs     .outside
        sep     #$20
        lda     $28
        sta     $0300,y
        lda     $2A
        sta     $0301,y
        lda.w   $0002,x
        sta     $0302,y
        lda.w   $0003,x
        ora     $26
        sta     $0303,y
        lda     $29
        and     #$01
        ora     $25
        beq     .plain          ; These two bits are already clear.
        sta     $2E
        stz     $2F
        phx
        rep     #$20
        tya
        lsr
        lsr
        sta     $2C
        and     #$0003
        asl
        asl
        ora     $2E
        tax
        sep     #$20
        lda.w   .keep,x
        sta     $2F
        lda.w   .bits,x
        sta     $2E
        rep     #$20
        lda     $2C
        lsr
        lsr
        tax
        sep     #$20
        lda     $0500,x
        and     $2F
        ora     $2E
        sta     $0500,x
        plx
.plain
        iny
        iny
        iny
        iny
.outside
        sep     #$20
        inx
        inx
        inx
        inx
        dec     $27
        beq     .complete
        cpy     #$0200
        bcs     .no_room
        jmp     .piece
.no_room
        jmp     .full
.complete
        plx
        cpy     #$0200
        bcs     .all
.next
        rep     #$20
        txa
        clc
        adc     #$0010
        tax
        cmp.l   !Used
        bcs     .all
        jmp     .object
.all
        plb
        jmp     ClearA
.bits
        db      $00,$01,$02,$03,$00,$04,$08,$0C,$00,$10,$20,$30,$00,$40,$80,$C0
.keep
        db      $FC,$FC,$FC,$FC,$F3,$F3,$F3,$F3,$CF,$CF,$CF,$CF,$3F,$3F,$3F,$3F

; Most pictures have four parts. That goes faster if no sprite is taken by the vehicles.
.one_by_one
        jmp     .part
.four
        cpy     #$01F1
        bcs     .one_by_one
        lda.l   !Flags
        and     #$01
        bne     .one_by_one
        !Part #= 0
        while !Part < 16
        lda.w   !Part+0,x
        clc
        adc     $20
        sta     $0300+!Part,y
        lda.w   !Part+1,x
        clc
        adc     $22
        sta     $0301+!Part,y
        lda.w   !Part+2,x
        sta     $0302+!Part,y
        lda.w   !Part+3,x
        ora     $26
        sta     $0303+!Part,y
        !Part #= !Part+4
        endwhile
        rep     #$21
        tya
        adc     #$0010
        tay
        sep     #$20
        plx
        cpy     #$0200
        bcs     .all_used
        jmp     .next
.all_used
        plb
        jmp     ClearA

FirstEnd:
assert pc() <= $209000

; There was no more room, so the rest is behind the cutscenes of this bank.
org $20F600

; The header is: world, view, flags, X and Y of the camera, zoom, brightness, eight sets of colours,
; and a battle or $FFFF. X, Y and the zoom have two bytes. X is where it is, and then what follows.
ReadHeader:
        rep     #$20
        lda     $03,s
        tax
        clc
        adc     #$0014
        sta     $03,s
        lda     #$0000
        sep     #$20
        jsr     InScene
        ldy     #$0000
.header
        lda.w   $0000,x
        phx
        tyx
        sta.l   !Header,x
        plx
        inx
        iny
        cpy     #$0014
        bne     .header
        jsr     InGame
        lda     #$00
        sta.l   !Here
        lda.l   !Header+2
        and     #!FromHere
        beq     .done
        lda.l   !Header
        cmp     #!Room
        beq     .here
        lda     $1700           ; From a map with rooms, the world has to be loaded after all.
        cmp     #!Room
        beq     .done
        sta.l   !Header         ; Any world will do.
.here
        lda     #$01
        sta.l   !Here
.done
        lda     #$00
        rts

; The battle that comes first
Fight:
        rep     #$20
        lda.l   !Header+18
        cmp     #$FFFF
        beq     .peace
        sta     $1800
        lda     #$0000
        sep     #$20
        lda     $0FDB
        and     #$8F
        sta     $1802
        %near(!Battle)
        stz     $80             ; The screen is dark now, and the battle has replaced the map.
        jsl     !InitHardware
        lda.l   !Here
        beq     .peace
        lda     $1700
        cmp     #$03
        beq     .room
        jsr     LoadWorld
        bra     .there
.room
        %near(!ReloadSubMap)
        jsl     !DrawPlayer
        %near(!DrawNPCs)
.there
        cli
        lda     #$81
        sta     $4200
        lda.l   !Header+2
        bpl     .peace          ; !SongFirst
        %near(!PlayMapSong)
.peace
        rep     #$20
        lda     #$0000
        sep     #$20
        rts

; The way from the map to the cutscene
Leave:
        lda.l   !Here
        bne     .done
        lda     $80
        beq     .done
        lda.l   !Header+2
        and     #!AtOnce
        bne     .done
        lda     #$00
        %near(!FadeOut)
.done
        rts

; Load the world map of the cutscene.
GoThere:
        lda.l   !World
        sta     $1700
        rep     #$20
        lda.l   !Header+3
        sta.l   !CamX+1
        lsr
        lsr
        lsr
        lsr
        sep     #$20
        sta     $1706
        rep     #$20
        lda.l   !Header+5
        sta.l   !CamY+1
        lsr
        lsr
        lsr
        lsr
        sep     #$20
        sta     $1707
        lda.l   !World
        cmp     #$02
        bne     .large
        lda     $1706
        and     #$3F
        sta     $1706
        lda     $1707
        and     #$3F
        sta     $1707
.large
        lda     #$00
        xba
        lda     #$00
        sta.l   !OffX
        sta.l   !OffX+1
        sta.l   !OffY
        sta.l   !OffY+1
        jsr     Vehicle
        lda     $128A           ; switch $56 leaves out pictures of explosions
        pha
        and     #$BF
        sta     $128A
        jsr     LoadWorld
        pla
        sta     $128A
        lda     #$01            ; do not draw the party
        sta     $D3
        rts

; The map stays, and the camera begins at the party.
StayHere:
        lda.l   !World
        cmp     #!Room
        bne     .world
        jsl     !DrawPlayer     ; Right after a map is loaded, nobody has been drawn yet.
        %near(!DrawNPCs)
        rts
.world
        lda     #$01            ; do not draw the party
        sta     $D3
        jsr     Vehicle
        rep     #$20
        lda     $1706
        and     #$00FF
        asl
        asl
        asl
        asl
        sta.l   !CamX+1
        sec
        sbc.l   !Header+3
        sta.l   !OffX
        lda     $1707
        and     #$00FF
        asl
        asl
        asl
        asl
        sta.l   !CamY+1
        sec
        sbc.l   !Header+5
        sta.l   !OffY
        lda     #$0000
        sep     #$20
.done
        rts

; The place in $21 and $23 is right if the party is at the usual place.
FromParty:
        rep     #$20
        lda     $21
        sec
        sbc.l   !OffX
        sta     $21
        lda     $23
        sec
        sbc.l   !OffY
        sta     $23
        lda     #$0000
        sep     #$20
        rts

; Right after the wait, while the console does not draw
ChangeTiles:
        lda.l   !Layers
        beq     .same_layers
        sta     $212C
        lda     #$00
        sta.l   !Layers
.same_layers
        rep     #$20
        lda.l   !Tiles
        bne     .some
        sep     #$20
        rts
.some
        tax
        lda     #$0000
        sta.l   !Tiles
        sep     #$20
        jsr     InScene
.row
        lda.w   $0000,x         ; how to count, where, how many, and the pieces
        cmp     #$FF
        beq     .done
        sta     $2115
        ldy.w   $0001,x
        sty     $2116
        lda.w   $0003,x
        sta     $20
        lda.w   $0000,x
        inx
        inx
        inx
        inx
        asl
        bcs     .words
.byte
        lda.w   $0000,x
        sta     $2118
        inx
        dec     $20
        bne     .byte
        bra     .row
.words
        ldy.w   $0000,x
        sty     $2118
        inx
        inx
        dec     $20
        bne     .words
        bra     .row
.done
        lda     #$80
        sta     $2115
        lda     #$00
        jmp     InGame

; The colour changes between two screens. Its old strength stays until then, or else some lines
; would be without it.
Tint:
        lda.l   !Tint
        beq     .done
        lda     #$00
        sta.l   !Tint
        lda     $83
        beq     .stop
        eor     #$E0
        and     #$E0
        sta     $2132           ; nothing of the others
        lda     $83
        sta     $2132
        stz     $212D
        lda     #$83
        sta     $2131
        lda     #$00
.done
        rts
.stop
        lda     #$E0
        sta     $2132
        %near(!StopTint)
        lda     #$00
        xba
        lda     #$00
        rts

Shake:
        lda.l   !Quaking
        beq     .done
        bpl     .wild
        dec                     ; It gets weaker, and is there on every second screen.
        sta.l   !Quaking
        and     #$7F
        beq     .stop
        lsr
        bcc     .calm
        clc
        adc     $5C
        sta     $210E
        lda     $5D
        adc     #$00
        sta     $210E
.calm
        lda     #$00
        rts
.stop
        sta.l   !Quaking
        rts
.wild
        lda     #$00
        %near(!Quake)
        lda     #$00
        xba
        lda     #$00
.done
        rts

; Lights fly in circles. An angle is $10000 for a full turn, and a distance $100 for a pixel.
Lights:
        ldx     #$0000
.group
        lda.l   !Groups,x
        beq     .next
        phx
        jsr     .one
        plx
.next
        rep     #$20
        txa
        clc
        adc     #$0020
        tax
        lda     #$0000
        sep     #$20
        cpx     #$0080
        bne     .group
        rts
.one
        sta     $2D
        phb
        pea.w   $7F7F
        plb
        plb
        rep     #$20
        lda.w   !Groups+24,x
        sta     $2A
        ldy.w   !Groups+2,x
        lda.w   !Groups+4,x
        clc
        adc.w   !Groups+6,x
        sta.w   !Groups+4,x
        sta     $26
        lda.w   !Groups+8,x
        clc
        adc.w   !Groups+10,x
        sta.w   !Groups+8,x
        sta     $20
        lda.w   !Groups+12,x
        clc
        adc.w   !Groups+14,x
        sta.w   !Groups+12,x
        sta     $22
        lda.w   !Groups+16,x
        clc
        adc.w   !Groups+18,x
        sta.w   !Groups+16,x
        sta     $24
        lda.w   !Groups+20,x
        sta.w   !MiddleX
        lda.w   !Groups+22,x
        sta.w   !MiddleY
        lda     #$0000
        sep     #$20
        lda.l   !Bank
        sta     $2C
.light
        lda     [$2A]
        clc
        adc     $21
        jsr     .sine
        clc
        adc.w   !MiddleX
        sta.w   !Objects+1,y
        inc     $2A
        lda     #$0000
        sep     #$20
        lda     [$2A]
        clc
        adc     $23
        jsr     .sine
        clc
        adc.w   !MiddleY
        sta.w   !Objects+4,y
        inc     $2A
        lda     $20
        clc
        adc     $24
        sta     $20
        lda     $22
        clc
        adc     $24
        sta     $22
        tya
        clc
        adc     #$0010
        tay
        lda     #$0000
        sep     #$20
        dec     $2D
        bne     .light
        plb
        rts
.sine                           ; of the angle in A, times the distance in $27. A becomes 16 bits.
        sta     $2E
        and     #$7F
        tax
        lda.l   Sines,x
        sta.l   $004202
        lda     $27
        sta.l   $004203
        nop
        nop
        nop
        lda.l   $004217
        bit     $2E
        rep     #$20
        bmi     .other_way
        and     #$00FF
        rts
.other_way
        and     #$00FF
        eor     #$FFFF
        inc
        rts
Sines:                          ; half a circle, times 255
        db      $00,$06,$0D,$13,$19,$1F,$25,$2C,$32,$38,$3E,$44,$4A,$50,$56,$5C
        db      $62,$67,$6D,$73,$78,$7E,$83,$88,$8E,$93,$98,$9D,$A2,$A7,$AB,$B0
        db      $B4,$B9,$BD,$C1,$C5,$C9,$CD,$D0,$D4,$D7,$DB,$DE,$E1,$E4,$E7,$E9
        db      $EC,$EE,$F0,$F2,$F4,$F6,$F7,$F9,$FA,$FB,$FC,$FD,$FE,$FE,$FF,$FF
        db      $FF,$FF,$FF,$FE,$FE,$FD,$FC,$FB,$FA,$F9,$F7,$F6,$F4,$F2,$F0,$EE
        db      $EC,$E9,$E7,$E4,$E1,$DE,$DB,$D7,$D4,$D0,$CD,$C9,$C5,$C1,$BD,$B9
        db      $B4,$B0,$AB,$A7,$A2,$9D,$98,$93,$8E,$88,$83,$7E,$78,$73,$6D,$67
        db      $62,$5C,$56,$50,$4A,$44,$3E,$38,$32,$2C,$25,$1F,$19,$13,$0D,$06

; All colours one after another, as the Lunar Whale has them. (_00ce15)
Shine:
        lda.l   !Shining
        beq     .done
        rep     #$20
        dec
        and     #$0007
        asl
        asl
        asl
        asl
        asl
        tay
        lda.l   !Time
        inc
        and     #$001E          ; one color further on every second screen
        sta     $20
        lda     #$0008
        sta     $22
.next
        ldx     $20
        lda.l   !Rainbow,x
        sta     $0DDB,y
        iny
        iny
        lda     $20
        inc
        inc
        and     #$001F
        sta     $20
        dec     $22
        bne     .next
        lda     #$0000
        sep     #$20
.done
        rts

DoAim:                          ; X, Y, spread across and down, with $80 in the one across if it
        %begin()                ; depends on where the party was
        rep     #$20
        lda.w   $0000,x
        sta.l   !AimX
        lda.w   $0002,x
        sta.l   !AimY
        lda     #$0000
        sep     #$20
        lda.w   $0004,x
        bpl     .aimed
        rep     #$20
        lda.l   !AimX
        sec
        sbc.l   !OffX
        sta.l   !AimX
        lda.l   !AimY
        sec
        sbc.l   !OffY
        sta.l   !AimY
        lda     #$0000
        sep     #$20
        lda.w   $0004,x
        and     #$7F
.aimed
        sta     $0AD0
        lda.w   $0005,x
        sta     $0AD1
        lda.l   !AimX
        sta     $0AD4
        lda.l   !AimY
        sta     $0AD5
        lda     #$00
        %finish(6)

DoTint:                         ; which colours the map loses, and how much of them
        %begin()
        lda.w   $0000,x
        and     #$1F
        beq     .stop
        sta     $81             ; An event that ends the tint begins from here.
        lda.w   $0000,x
        sta     $83
        lda     #$01
        sta.l   !Tint
.done
        lda     #$00
        %finish(1)
.stop
        stz     $83
        lda     #$01
        sta.l   !Tint
        bra     .done

DoTiles:                        ; the size, and rows for ChangeTiles
        %begin()
        rep     #$20
        txa
        inc
        sta.l   !Tiles
        lda     #$0000
        sep     #$20
        lda.w   $0000,x
        inc
        jmp     Finish

DoSet:                          ; an address, the bits that stay, and what is added
        %begin()
        ldy     #$0005
        jsr     Take2
        lda     [$20]
        and     $23
        ora     $24
        sta     [$20]
        lda     #$00
        %finish(5)

DoShine:                        ; the place of the colours plus 1, or 0
        %begin()
        lda.w   $0000,x
        sta.l   !Shining
        %finish(1)

DoVolume:                       ; an order for the sound program
        %begin()
        lda.w   $0000,x
        jsr     InGame
        sta     $1E00
        jsl     !Sound
        lda     #$00
        xba
        lda     #$00
        jsr     InScene
        %finish(1)

DoLayer:                        ; how far layer 2 is from layer 1, and which layers are seen
        %begin()
        lda     #$01            ; It does not move by itself any more.
        sta     $C9
        lda.w   $0004,x
        sta.l   !Layers
        rep     #$20
        lda     $5A
        sec
        sbc.w   $0000,x
        sta     $5E
        lda     $5C
        sec
        sbc.w   $0002,x
        sta     $60
        lda     #$0000
        sep     #$20
        %finish(5)

DoButton:                       ; Everything stands still until somebody presses a button.
        jsr     InGame
.wait
        %near(!Wait)
        lda     $80
        sta     $2100
        jsr     ChangeTiles
        jsr     Tint
        lda     $02
        ora     $03
        beq     .wait
        jsr     InScene
        lda     #$00
        %finish(0)

DoQuake:                        ; 1 or 0, or $80 and how long it takes to get weaker
        %begin()
        lda.w   $0000,x
        sta.l   !Quaking
        %finish(1)

DoLights:                       ; which group, its first 24 bytes, and two angles for each light
        %begin()
        lda.w   $0000,x
        jsr     .find
        inx
        rep     #$20
        lda     #$000C
        sta     $20
.copy
        lda.w   $0000,x
        phx
        tyx
        sta.l   !Groups,x
        plx
        inx
        inx
        iny
        iny
        dec     $20
        bne     .copy
        txa
        tyx
        sta.l   !Groups,x
        lda.l   !Groups-24,x
        and     #$00FF
        asl
        clc
        adc     #$0019
        sep     #$20
        jmp     Finish
.find
        rep     #$20
        and     #$00FF
        xba
        lsr
        lsr
        lsr
        tay
        lda     #$0000
        sep     #$20
        rts

DoLightsOff:                    ; which group
        %begin()
        lda.w   $0000,x
        jsr     DoLights_find
        tyx
        lda     #$00
        sta.l   !Groups,x
        %finish(1)

Take2:
        jmp     Take

End:
        stz     $420D
        lda.l   !Flags
        and     #!Stay
        beq     .leave
        jmp     Remain
.leave
        %near(!ScreenOff)
        sei
        lda.l   !Here
        beq     .place_kept
        lda.l   !Flags
        and     #!Dark|!Black
        beq     .place_kept
        rep     #$20            ; The party goes on from where the cutscene ended.
        lda     $1706
        sta.l   !KeptPlace+6
        lda     #$0000
        sep     #$20
.place_kept
        ldx     #$0000
.page
        lda.l   !KeptPage,x
        sta     $0600,x
        lda.l   !KeptTiles,x
        sta     $0EDB,x
        lda.l   !KeptColours,x
        sta     $0DDB,x
        inx
        cpx     #$0100
        bne     .page
        ldx     #$0000
.tileset
        lda.l   !KeptTileset,x
        sta.l   $7F4800,x
        inx
        cpx     #$0400
        bne     .tileset
        ldx     #$0000
.place
        lda.l   !KeptPlace,x
        sta     $1700,x
        inx
        cpx     #$0008
        bne     .place
        lda.l   !Flags
        and     #!Dark|!Black
        beq     .back
        ; The event goes on in the dark, and loads a map itself.
        lda.l   !Here
        bne     .same_place
        lda     #$03
        sta     $1700
        stz     $1704
        stz     $AC
.same_place
        lda.l   !Flags
        and     #!Dark
        beq     .black
        lda     #$01            ; The next map gets brighter by itself. (_00f167)
        sta     $CA
.black
        stz     $80
        stz     $2100
        lda     #$81
        sta     $4200
        jmp     .finish
.back
        lda     $1700
        cmp     #$03
        beq     .map
        jsr     LoadWorld
        lda.l   !KeptPlace+5
        sta     $1705
        lda.l   !KeptPage+$AD   ; how far away the map was
        sta     $AD
        sec
        sbc     #$10
        bcc     .near
        ldx     $1704
        cpx.w   #$0006
        bne     .colours
        lsr
.colours
        xba
        lda     #$00
        xba
        jsl     !ZoomColours
.near
        %near(!ResetSprites)
        %near(!DrawVehicles)
        cli
        lda     #$81
        sta     $4200
        bra     .show
.map
        jsl     !InitHardware
        %near(!ReloadSubMap)
        %near(!ReloadNPCs)
        cli
        lda     #$81
        sta     $4200
        jsl     !DrawPlayer
        %near(!DrawNPCs)
.show
        lda.l   !Flags
        and     #$04
        beq     .quiet
        %near(!PlayMapSong)
.quiet
        lda     #$00
        %near(!FadeIn)
.finish
        lda     #$00
        xba
        lda     #$00
        jml     !Finish

; The map of the cutscene stays, and the party is where the camera is.
Remain:
        lda.l   !World
        cmp     #!Room
        beq     .own_colours
        lda     #$01            ; Objects that are still on the screen need theirs until then.
        sta.l   !Repaint
        bra     .colours
.own_colours
        jsr     TakeAway
        ldx     #$0000
.own
        lda.l   !OwnColours,x
        sta     $0DDB,x
        inx
        cpx     #$0100
        bne     .own
.colours
        lda.l   !KeptPage+$D3
        sta     $D3
        lda.l   !KeptPage+$E3
        sta     $E3
        lda.l   !KeptPage+$7A
        sta     $7A
        lda.l   !World
        cmp     #!Room
        beq     .done
        stz     $AB
        lda.l   !KeptPlace+4
        sta     $1704
        lda.l   !KeptPlace+5
        sta     $1705
        lda.l   !Zoom           ; the list of the game for how far away the map is
        sta     $B7
        clc
        adc     #$10
        sta     $AD
        lda     $1704
        cmp     #$06
        beq     .whale
        lda.l   !View
        beq     .done
        bra     .near
.whale
        lda.l   !View
        cmp     #$01
        beq     .done
.near
        lda     #$10            ; the vehicle does not have this view
        sta     $AD
        stz     $B7
        lda     #$00
        jsl     !ZoomColours
        lda     #$00
.done
        lda.l   !Flags
        and     #!Song
        beq     .quiet
        %near(!PlayMapSong)
.quiet
        lda     #$00
        xba
        lda     #$00
        jml     !Finish

; The colours of this map come back at once. What is still there and has others must not be seen
; with them.
TakeAway:
        ldx     #$0007
.set
        lda.l   !Header+10,x
        cmp     #$FF
        bne     .some
        dex
        bpl     .set
        rts
.some
        jmp     ClearSprites

; The game draws the party again, after it has taken everything else from the screen. So now it
; needs the colours that a cutscene had replaced.
DrawParty:
        lda.l   !Repaint
        cmp     #$01
        bne     .ready
        jsr     Repaint
.ready
        lda     $AD             ; as in the original
        cmp     #$10
        rtl

Repaint:
        lda     #$00
        sta.l   !Repaint
        jsl     !PartyColours
        lda     #$00
        rts

; An original cutscene begins, with its number in A. Some of those with the Giant need the colours
; that the one before has left. The others find what the game has there.
BeforeOriginal:
        pha
        cmp     #$26
        beq     .done
        cmp     #$27
        beq     .done
        cmp     #$40
        beq     .done
        jsr     BeforeAny
.done
        lda     #$00
        xba
        pla
        rts

BeforeAny:
        lda.l   !Repaint
        cmp     #$01
        bne     .done
        lda     $1700
        cmp     #!Room
        beq     .loaded         ; This map has its own colours.
        jmp     Repaint
.loaded
        lda     #$00
        sta.l   !Repaint
.done
        rts

; Straight from above, all lines are the same: $100 + 11/4 * zoom, up to 3.75 times as much. This
; does one half of the lines, as in Sizes.
Flat:
        rep     #$20
        lda.l   !ZoomTo         ; 11 quarters
        asl
        asl
        asl
        sta     $20
        lda.l   !ZoomTo
        asl
        clc
        adc.l   !ZoomTo
        adc     $20
        lsr
        lsr
        clc
        adc     #$0100
        sta     $20
        ldx     #$0000
        lda.l   !ZoomPage
        and     #$00FF
        bne     .first_list
        ldx     #$0200
.first_list
        lda.l   !ZoomPart
        and     #$00FF
        beq     .first_half
        txa
        clc
        adc     #$00E0
        tax
.first_half
        ldy     #$0070
        lda     $20
.next
        sta.l   $7F0000|!Sizes,x
        inx
        inx
        dey
        bne     .next
        jmp     Sizes_all_lines

; The number $F2 in $20 stands for the colours of the one who is seen on the map. A stays.
LeaderSet:
        pha
        lda     $20
        cmp     #$F2
        bne     .done
        jsl     !Leader
        lda     #$00
        xba
        lda     $1001,x
        and     #$1F
        tax
        lda.l   !LeaderColours,x
        sta     $20
.done
        lda     #$00
        xba
        pla
        rts
CodeEnd:
assert pc() <= $210000
