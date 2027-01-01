; New graphics in the third megabyte. Only in the ROM if the project has some.
; Assemble with: uv run python tools/assemble_patches.py
;
; Bank  Holds
; $40   $8000 properties of tiles, $C000 colours of maps, both for 64 numbers
;       $E000 the original tileset that each tileset acts like, $E040 the same for colours
;       $E080 how each own sprite moves, $E0C0 its colours, or $FF for those of the map
;       $E100 the own battle background of each map, or 0
;       $E280 all battle backgrounds: their layouts, $E300 their other colours, $E320 how
;       dark they get, $E800 colours
;       $F000 the colours of weapons and magic, for 128 numbers
; $41   Own battle backgrounds, with 40 pieces each
; $42   Own pictures of weapons, with 8 pieces each
; $43   $8000 code, $C000 the second half of the colours of maps
; $44   Own tilesets, in 16 banks: two in each, at $8000 and $C000
;       pieces $2400 bytes, tiles $400, moving pieces $600
;
; $54   Own sprites of characters, in 2 banks: 32 in each, with 768 bytes
; $56   Own pictures of magic, in 4 banks: 10 in each, with 128 pieces
;
; Banks from $40 on do not show the hardware. Code that has its data bank there cannot
; write to it, so everything here reads with long addresses.
;
; The same places are listed in rom/graphics.py. The tests compare them.

lorom

!Tileset = $0FDD
!Colours = $0FE0
!FirstOwn = 32
!Properties = $408000
!Palettes = $40C000
!Halves = $43C000
!ActsLike = $40E000
!ColoursLike = $40E040
!OwnBank = $44
!SpriteMoves = $40E080
!SpriteColours = $40E0C0
!SpriteBank = $54
!FirstSprite = 128
!Rooms = $40E100
!Layouts = $40E280
!OtherColours = $40E300
!Darken = $40E320
!BackdropColours = $40E800
!BackdropBank = $41
!FirstBackdrop = 17
!Backdrop = $1802
!MapFlags = $0FDB
!EffectColours = $40F000
!WeaponBank = $42
!MagicBank = $56
!FirstEffect = 32               ; the first own picture of a weapon, and of magic
!Tiles = $2400                  ; within an own tileset, after the pieces
!Moving = $2800
!Water = 67*24                  ; the pieces that flow

; Properties of tiles, and colours. Only the place changes. The original takes the second half
; of each row from the next set of colours, so here every set has one of its own.
org $00841A : lda.l !Properties,x
org $15C209 : lda.l !Palettes+$10,x
org $15C210 : lda.l !Halves+$10,x

org $008428
        jsl     LoadTiles
        bra     AfterTiles
org $00844C
AfterTiles:

org $008840
        jml     LoadWater
org $008844
OldWater:
org $008875
AfterWater:

; What water and lights do depends on the tileset.
org $008876 : jsr ActsLikeNear
org $00FD31
ActsLikeNear:
        jsl     ActsLike
        rts
org $15C420 : jsr ActsLikeFar
org $15C456 : jsr ActsLikeFar
org $15CBD3
ActsLikeFar:
        jsl     ActsLike
        rts
ColoursLikeFar:
        jsl     ColoursLike
        rts
org $15C4A0 : jsr ColoursLikeFar

; LoadBGGfx
org $15B088
        jml     LoadPieces
org $15B08D
OldPieces:
org $15B0BE
OldDeepPieces:
org $15B0D8
SendDeepPieces:
org $15B114
ClearPieces:
org $15B143
SendPieces:

; LoadBGAnimGfx
org $15CB07
        jml     LoadMoving
org $15CB0B
OldMoving:

; LoadSpriteGfx
org $00C0D3
        jml     LoadSprite
org $00C0D7
FirstSprites:
org $00C0E0
OtherSprites:
org $00C132
SendSprite:                             ; jsl Tfr3bppGfx, then rts

; InitNPCs: how a character moves, and its colours
org $00BEEA
        jml     SpriteMoves
org $00BEEE
OldMoves:
org $00BF09
SetMoves:
org $00BF2A
        jml     SpriteColours
org $00BF2E
OldColours:
org $00BF43
SetColours:

; Battle backgrounds. Of 32 numbers, the original has 17.
org $01E8C6 : lda.l !Layouts+3,x
org $01E8CC : lda.l !Layouts+2,x
org $01E8D5 : lda.l !Layouts,x
org $01E8E1 : lda.l !Layouts+1,x
org $03F77D : lda.l !OtherColours,x
org $03F7A7 : lda.l !BackdropColours,x
org $03F7AE : lda.l !BackdropColours+$10,x
org $02F241 : lda.l !Darken,x
org $02F285 : lda.l !Darken,x

; LoadBattleBGGfx
org $0291E0
        jml     LoadBackdrop
org $0291EA
OldBackdrop:
org $0291F0
AfterBackdrop:

; The colours of weapons and magic. Of 128 numbers, the original has 64.
org $01EDC7 : lda.l !EffectColours,x
org $0290CB : lda.l !EffectColours,x
org $029194 : lda.l !EffectColours,x
org $02D8AA : lda.l !EffectColours,x
org $02F54C : lda.l !EffectColours,x
org $02F569 : lda.l !EffectColours,x
org $03F546 : lda.l !EffectColours+$50,x

; LoadWeaponGfx
org $02D96D
        jml     LoadWeapon
org $02D973
OldWeapon:
org $02D99D
SendWeapon:                             ; jsr TfrWeaponGfx, plx, rts

; LoadMagicGfx
org $02FE11
        jml     LoadMagic
org $02FE17
OldMagic:
org $02FEE1
SendMagic:

; ExecBattle, which every battle goes through
org $00874B
        jsl     RoomBackdrop
        nop

org $438000
; The tileset that the one of the map acts like, in A. The flags are as after loading it.
ActsLike:
        phx
        lda     #$00
        xba
        lda     !Tileset
        tax
        lda.l   !ActsLike,x
        plx
        cmp     #$00
        rtl

; The original colours that those of the map come from, in A.
ColoursLike:
        phx
        lda     #$00
        xba
        lda     !Colours
        tax
        lda.l   !ColoursLike,x
        plx
        rtl

; The bank of an own tileset in A and its address in X. The carry is set if it is not one.
Own:
        lda     !Tileset
        cmp     #!FirstOwn
        bcc     .no
        sbc     #!FirstOwn
        lsr
        ldx.w   #$8000
        bcc     .first
        ldx.w   #$C000
.first
        clc
        adc     #!OwnBank
        clc
        rtl
.no
        sec
        rtl

; The words of the tiles, to $7F:4800.
LoadTiles:
        jsl     Own
        bcs     .old
        sta     $3E
        rep     #$20
        txa
        clc
        adc.w   #!Tiles
        sta     $3C
        lda.w   #$0000
        sep     #$20
        bra     .copy
.old
        lda     #$14
        sta     $3E
        lda     !Tileset
        asl     #2
        clc
        adc     #$9E
        sta     $3D
        stz     $3C
.copy
        lda     #$7F
        pha
        plb
        ldy.w   #$0000
.next
        lda     [$3C],y
        sta     $4800,y
        iny
        cpy.w   #$0400
        bne     .next
        lda     #$00
        pha
        plb
        rtl

LoadPieces:
        jsl     Own
        bcs     .old
        sta     $3E
        stx     $3C
        jsl     ActsLike
        beq     .deep
        cmp     #$0F
        beq     .deep
        jsl     ClearPieces
        stz     $420B
        ldx     $3C
        stx     $4302
        lda     $3E
        sta     $4304
        jsl     SendPieces
        rtl
.old
        lda     !Tileset
        beq     .old_deep
        jml     OldPieces               ; it looks for the other one with 15 colours itself
.old_deep
        jml     OldDeepPieces
.deep                                   ; the bank is wanted in $3C and the address in $3D
        lda     $3E
        pha
        ldx     $3C
        stx     $3D
        pla
        sta     $3C
        ldx.w   #$0000
        stx     $47
        ldx.w   #$2400
        stx     $45
        jml     SendDeepPieces

; The moving pieces, to $7F:5000, with 4 bits for each colour.
LoadMoving:
        jsl     Own
        bcs     .old
        sta     $3E
        rep     #$20
        txa
        clc
        adc.w   #!Moving
        sta     $3C
        lda.w   #$0000
        sep     #$20
        ldx.w   #$5000
        ldy.w   #$0040                  ; pieces
        jsr     Unpack
        rtl
.old
        lda     #$00
        xba
        lda     !Tileset
        tax
        jml     OldMoving

; The pieces that flow, to $7F:5800. The game sends all of these to the screen again and again.
LoadWater:
        jsl     ActsLike
        cmp     #$0E
        bne     .old
        jsl     Own
        bcs     .old
        sta     $3E
        rep     #$20
        txa
        clc
        adc.w   #!Water
        sta     $3C
        lda.w   #$0000
        sep     #$20
        ldx.w   #$5800
        ldy.w   #$0008
        jsr     Unpack
        jml     AfterWater
.old
        lda     #$7F
        pha
        plb
        jml     OldWater

; Y pieces from [$3C] to X in bank $7F.
Unpack:
        lda     #$7F
        pha
        plb
        rep     #$20
.piece
        phy
        ldy.w   #$0000
.two
        lda     [$3C],y
        sta     $0000,x
        inx     #2
        iny     #2
        cpy.w   #$0010
        bne     .two
.one
        lda     [$3C],y
        and.w   #$00FF
        sta     $0000,x
        inx     #2
        iny
        cpy.w   #$0018
        bne     .one
        lda     $3C
        clc
        adc.w   #$0018
        sta     $3C
        ply
        dey
        bne     .piece
        lda.w   #$0000
        sep     #$20
        lda     #$00
        pha
        plb
        rts

; The sprite in A for the character in $AE. All 32 pieces are loaded, as for the original ones.
LoadSprite:
        cmp     #!FirstSprite
        bcs     .own
        cmp     #$11
        bcs     .other
        jml     FirstSprites
.other
        jml     OtherSprites
.own
        sbc     #!FirstSprite
        pha
        lsr     #5
        clc
        adc     #!SpriteBank
        sta     $49
        pla
        and     #$1F
        sta     $4B
        asl
        clc
        adc     $4B                     ; 3 pages for each
        clc
        adc     #$80
        sta     $4B
        stz     $4A
        lda     $AE
        asl
        clc
        adc     #$42
        sta     $4D
        stz     $4C
        ldx.w   #$0200
        stx     $4E
        jml     SendSprite

; 0 walks in four directions. The others have one direction. The sprite is in $06.
SpriteMoves:
        lda     $06
        cmp     #!FirstSprite
        bcs     .own
        cmp     #$2E
        jml     OldMoves
.own
        tax
        lda.l   !SpriteMoves-!FirstSprite,x
        jml     SetMoves

SpriteColours:
        lda     $06
        cmp     #!FirstSprite
        bcs     .own
        cmp     #$0E
        jml     OldColours
.own
        phx                             ; the game still needs it for the colours of the map
        tax
        lda.l   !SpriteColours-!FirstSprite,x
        plx
        cmp     #$FF
        beq     .map
        jml     SetColours
.map
        jml     OldColours              ; the carry is set, so it takes those of the map

; A map with an own battle background has it on all of its tiles. Whether battles are magnetic
; and whether the other colours are used stays. The flags are as after comparing $1700 with 3.
RoomBackdrop:
        lda     $1700
        cmp     #$03
        bne     .done
        lda     !Backdrop
        cmp     #$10                    ; the final battle
        beq     .kept
        phx
        lda     $1701
        beq     .low
        lda     #$01
.low
        xba
        lda     $1702
        tax
        lda     #$00
        xba
        lda.l   !Rooms,x
        beq     .none
        pha
        lda     !MapFlags
        and     #$40
        lsr
        ora     $01,s
        sta     $01,s
        lda     !Backdrop
        and     #$80
        ora     $01,s
        sta     !Backdrop
        pla
.none
        plx
.kept
        lda     $1700
        cmp     #$03
.done
        rtl

; The number of the background times 2 is in X, and A has 16 bits. Sends 40 pieces to $4010.
LoadBackdrop:
        cpx.w   #!FirstBackdrop*2
        bcs     .own
        lda.l   $16FDB4,x
        tax
        lda.w   #$0000
        sep     #$20
        lda     #$1C
        jml     OldBackdrop
.own
        rep     #$20
        txa
        sec
        sbc.w   #!FirstBackdrop*2
        xba                             ; times 512
        asl
        adc.w   #$8000
        ldy     $02
        phy
        ldy     $04
        phy
        sta     $02
        ldy.w   #!BackdropBank
        sty     $04
        lda.w   #$4010
        sta.l   $002116
.piece
        ldy.w   #$0000
.two
        lda     [$02],y
        sta.l   $002118
        iny     #2
        cpy.w   #$0010
        bne     .two
.one
        lda     [$02],y
        and.w   #$00FF
        sta.l   $002118
        iny
        cpy.w   #$0018
        bne     .one
        lda     $02
        clc
        adc.w   #$0018
        sta     $02
        dec     $00
        bne     .piece
        ply
        sty     $04
        ply
        sty     $02
        lda.w   #$0000
        sep     #$20
        jml     AfterBackdrop

; The picture of a weapon in A. All 8 pieces are sent, as for the original ones.
LoadWeapon:
        phx
        cmp     #!FirstEffect
        bcs     .own
        tax
        lda.l   $16FB6D,x
        jml     OldWeapon
.own
        sbc     #!FirstEffect
        rep     #$20
        and.w   #$00FF
        asl     #6
        sta     $26
        asl
        adc     $26                     ; times 192
        adc.w   #$8000
        sta     $F0B5
        lda.w   #$0000
        sep     #$20
        ldx.w   #$1800
        stx     $F0B7
        lda     #!WeaponBank
        sta     $F0B9
        lda     #$08
        sta     $F0BA
        sta     $F0BB
        jml     SendWeapon

; The picture of magic in A. The original puts its 128 pieces together from a list, and own ones
; are stored as they are shown. Each gets a fourth bit here.
LoadMagic:
        cmp     #!FirstEffect
        bcs     .own
        ldy.w   #$0080
        sty     $F469
        jml     OldMagic
.own
        sbc     #!FirstEffect
        ldy.w   #$1000
        sty     $F46B
        ldy.w   #!MagicBank
        sty     $02
.bank
        cmp     #$0A
        bcc     .found
        sbc     #$0A
        inc     $02
        bra     .bank
.found
        rep     #$20
        and.w   #$00FF
        xba                             ; times 3072
        asl     #2
        sta     $00
        asl
        adc     $00
        adc.w   #$8000
        sta     $00
        ldx.w   #$DBE6
        lda.w   #$0080
        sta     $04
.piece
        ldy.w   #$0000
.two
        lda     [$00],y
        sta     $0000,x
        inx     #2
        iny     #2
        cpy.w   #$0010
        bne     .two
.one
        lda     [$00],y
        and.w   #$00FF
        sta     $0000,x
        inx     #2
        iny
        cpy.w   #$0018
        bne     .one
        lda     $00
        clc
        adc.w   #$0018
        sta     $00
        dec     $04
        bne     .piece
        jml     SendMagic               ; it sets A to 8 bits again
