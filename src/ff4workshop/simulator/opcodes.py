"""The instructions of the 65816: a name and an addressing mode for each opcode."""

_TABLE = """
brk imm8|ora dxi|cop imm8|ora sr|tsb dp|ora dp|asl dp|ora dil|php -|ora immm|asl acc|phd -|tsb abs|ora abs|asl abs|ora long
bpl rel|ora diy|ora di|ora sriy|trb dp|ora dpx|asl dpx|ora dily|clc -|ora absy|inc acc|tcs -|trb abs|ora absx|asl absx|ora longx
jsr abs|and dxi|jsl long|and sr|bit dp|and dp|rol dp|and dil|plp -|and immm|rol acc|pld -|bit abs|and abs|rol abs|and long
bmi rel|and diy|and di|and sriy|bit dpx|and dpx|rol dpx|and dily|sec -|and absy|dec acc|tsc -|bit absx|and absx|rol absx|and longx
rti -|eor dxi|wdm imm8|eor sr|mvp move|eor dp|lsr dp|eor dil|pha -|eor immm|lsr acc|phk -|jmp abs|eor abs|lsr abs|eor long
bvc rel|eor diy|eor di|eor sriy|mvn move|eor dpx|lsr dpx|eor dily|cli -|eor absy|phy -|tcd -|jml long|eor absx|lsr absx|eor longx
rts -|adc dxi|per rell|adc sr|stz dp|adc dp|ror dp|adc dil|pla -|adc immm|ror acc|rtl -|jmp ind|adc abs|ror abs|adc long
bvs rel|adc diy|adc di|adc sriy|stz dpx|adc dpx|ror dpx|adc dily|sei -|adc absy|ply -|tdc -|jmp indx|adc absx|ror absx|adc longx
bra rel|sta dxi|brl rell|sta sr|sty dp|sta dp|stx dp|sta dil|dey -|bit immm|txa -|phb -|sty abs|sta abs|stx abs|sta long
bcc rel|sta diy|sta di|sta sriy|sty dpx|sta dpx|stx dpy|sta dily|tya -|sta absy|txs -|txy -|stz abs|sta absx|stz absx|sta longx
ldy immx|lda dxi|ldx immx|lda sr|ldy dp|lda dp|ldx dp|lda dil|tay -|lda immm|tax -|plb -|ldy abs|lda abs|ldx abs|lda long
bcs rel|lda diy|lda di|lda sriy|ldy dpx|lda dpx|ldx dpy|lda dily|clv -|lda absy|tsx -|tyx -|ldy absx|lda absx|ldx absy|lda longx
cpy immx|cmp dxi|rep imm8|cmp sr|cpy dp|cmp dp|dec dp|cmp dil|iny -|cmp immm|dex -|wai -|cpy abs|cmp abs|dec abs|cmp long
bne rel|cmp diy|cmp di|cmp sriy|pei dp|cmp dpx|dec dpx|cmp dily|cld -|cmp absy|phx -|stp -|jml indl|cmp absx|dec absx|cmp longx
cpx immx|sbc dxi|sep imm8|sbc sr|cpx dp|sbc dp|inc dp|sbc dil|inx -|sbc immm|nop -|xba -|cpx abs|sbc abs|inc abs|sbc long
beq rel|sbc diy|sbc di|sbc sriy|pea abs|sbc dpx|inc dpx|sbc dily|sed -|sbc absy|plx -|xce -|jsr indx|sbc absx|inc absx|sbc longx
"""
OPCODES = [tuple(cell.split()) for row in _TABLE.split("\n") if row for cell in row.split("|")]
