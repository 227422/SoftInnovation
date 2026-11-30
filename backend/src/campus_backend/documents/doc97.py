"""Word 97-2003 (.doc) 纯 Python 文本提取。

老 .doc 是 OLE 复合文档，正文不按顺序存放：真正的文字散在 WordDocument 流里，
由 Table 流中的 piece table 说明每一段文字的位置和编码。这里按 FIB → CLX →
PlcPcd 的顺序读出来，不依赖外部办公软件。

只取文字，不还原版式；表格按单元格用制表符分隔，够下游阅读和判断类别即可。
"""
from __future__ import annotations

import struct
from pathlib import Path

FIB_IDENT = 0xA5EC
# Word 97 起，FIB 里的 fcClx/lcbClx 固定在 FibRgFcLcb97 的这个位置。
FC_CLX_OFFSET = 0x01A2
FLAG_ENCRYPTED = 0x0100
FLAG_TABLE_STREAM = 0x0200
# 单个 piece 的 fc 最高两位是标志位，其余是文件内偏移。
FC_COMPRESSED = 0x40000000
FC_MASK = 0x3FFFFFFF


class NotWord97(Exception):
    """不是 Word 97-2003 二进制格式，交给其它提取方式处理。"""


def _read_fib(word: bytes) -> tuple[int, bool]:
    if len(word) < 0x01AA:
        raise NotWord97('文件过短，不是有效的 Word 文档')
    ident, _nib = struct.unpack('<HH', word[0:4])
    if ident != FIB_IDENT:
        raise NotWord97('文件头不是 Word 97-2003 格式')
    flags = struct.unpack('<H', word[0x0A:0x0C])[0]
    if flags & FLAG_ENCRYPTED:
        raise NotWord97('文档已加密，无法读取正文')
    return FC_CLX_OFFSET, bool(flags & FLAG_TABLE_STREAM)


def _pieces(word: bytes, table: bytes) -> list[tuple[int, int, int, bool]]:
    """返回 [(字符起始, 字符数, 字节偏移, 是否单字节)]。"""
    fc_clx, lcb_clx = struct.unpack('<II', word[FC_CLX_OFFSET:FC_CLX_OFFSET + 8])
    clx = table[fc_clx:fc_clx + lcb_clx]
    if not clx:
        raise NotWord97('文档缺少 piece table')
    # CLX 由若干 Prc 组成，最后一段以 0x02 标记的才是 Pcdt。
    pos = 0
    while pos < len(clx) and clx[pos] == 0x01:
        cb = struct.unpack('<H', clx[pos + 1:pos + 3])[0]
        pos += 3 + cb
    if pos >= len(clx) or clx[pos] != 0x02:
        raise NotWord97('未找到 Pcdt 结构')
    lcb = struct.unpack('<I', clx[pos + 1:pos + 5])[0]
    plc = clx[pos + 5:pos + 5 + lcb]
    if len(plc) < 16:
        raise NotWord97('piece table 不完整')
    # PlcPcd：n+1 个 CP（4 字节）+ n 个 PCD（8 字节）。
    count = (len(plc) - 4) // 12
    if count <= 0:
        raise NotWord97('piece table 为空')
    cps = [struct.unpack('<I', plc[i * 4:i * 4 + 4])[0] for i in range(count + 1)]
    base = (count + 1) * 4
    out = []
    for i in range(count):
        pcd = plc[base + i * 8:base + i * 8 + 8]
        fc_raw = struct.unpack('<I', pcd[2:6])[0]
        compressed = bool(fc_raw & FC_COMPRESSED)
        offset = fc_raw & FC_MASK
        if compressed:
            offset //= 2
        chars = cps[i + 1] - cps[i]
        out.append((cps[i], chars, offset, compressed))
    return out


def _resolve_fields(text: str) -> str:
    """去掉域指令，只留域结果（如自动编号、交叉引用显示出来的文字）。"""
    out, stack = [], []
    for ch in text:
        if ch == '\x13':
            stack.append('code')
        elif ch == '\x14':
            if stack:
                stack[-1] = 'result'
        elif ch == '\x15':
            if stack:
                stack.pop()
            elif not stack:
                continue
        else:
            if any(state == 'code' for state in stack):
                continue
            out.append(ch)
    return ''.join(out)


def _clean(text: str) -> str:
    text = _resolve_fields(text)
    text = text.replace('\x07', '\t')       # 单元格/行结束
    text = text.replace('\x0b', '\n')       # 软回车
    text = text.replace('\x0c', '\n')       # 分页
    text = text.replace('\x0e', '\n')       # 分栏
    text = text.replace('\x1e', '-')        # 不间断连字符
    text = text.replace('\x1f', '')         # 可选连字符
    text = text.replace('\x01', '')         # 内嵌对象占位
    text = text.replace('\x08', '')
    text = text.replace('\x02', '')
    text = text.replace('\x05', '')
    paragraphs = []
    for line in text.split('\r'):
        line = ''.join(ch for ch in line if ch == '\t' or ch == '\n' or ch >= ' ')
        line = line.rstrip('\t ')
        if line.strip():
            paragraphs.append(line)
    return '\n'.join(paragraphs)


def extract(path: Path) -> list[str]:
    """返回按段落切好的文字列表；不是 Word 97 时抛 NotWord97。"""
    import olefile

    if not olefile.isOleFile(str(path)):
        raise NotWord97('文件不是 OLE 复合文档')
    with olefile.OleFileIO(str(path)) as ole:
        if not ole.exists('WordDocument'):
            raise NotWord97('缺少 WordDocument 流')
        word = ole.openstream('WordDocument').read()
        fc_offset, uses_1table = _read_fib(word)
        del fc_offset
        table_name = '1Table' if uses_1table else '0Table'
        if not ole.exists(table_name):
            raise NotWord97('缺少 Table 流')
        table = ole.openstream(table_name).read()

    chunks = []
    for _cp, chars, offset, compressed in _pieces(word, table):
        if compressed:
            raw = word[offset:offset + chars]
            chunks.append(raw.decode('cp1252', errors='replace'))
        else:
            raw = word[offset:offset + chars * 2]
            chunks.append(raw.decode('utf-16-le', errors='replace'))
    body = _clean(''.join(chunks))
    return [line for line in body.split('\n') if line.strip()]
