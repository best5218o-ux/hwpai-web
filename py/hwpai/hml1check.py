"""HWPML 1.x(한글 97) 원본을 옮김 코드(hml1.py)와 별개로 훑어 글·표·그리기 개체를 센다 — 검증서의 독립 대조용.

hml1.py 는 요소 나무를 만들어 2.9 꼴로 옮긴다. 변환 엔진도, 검증서의 원본 판독도 그 결과를 읽으므로 그것만으로는
「같은 코드끼리 맞춰 본 것」이다. 여기서는 나무를 만들지 않고 꼬리표를 차례로 훑기만 한다(다른 코드):
  - BODY 안의 글자 전부(빈칸 뺀 글자별 개수)
  - 표(칸이 있는 CTRLCODE) 수와 칸 수
  - 글상자·선 수, 그 밖의 그리기 개체·그림 수(옮기지 못하는 것)
read_hml 이 이 값과 옮겨 읽은 결과를 견줘, 같을 때만 「독립 대조 통과」로 적는다.
"""
from __future__ import annotations

import collections
import html
import re

_TOK = re.compile(r"<!--.*?-->|<![^>]*>|<\?.*?\?>|<(/?)([A-Za-z][A-Za-z0-9]*)[^<>]*>", re.S)


def scan(data: bytes) -> dict:
    m = re.search(rb'\bCODE\s*=\s*"?\s*([A-Za-z]+)', data[:4096])
    enc = "johab" if (m and m.group(1).upper() == b"KSSM") else "cp949"
    text = data.decode(enc, "replace")
    b0 = re.search(r"<BODY\b[^>]*>", text, re.I)
    body = text[b0.end():] if b0 else text
    b1 = re.search(r"</BODY\s*>", body, re.I)
    if b1:
        body = body[:b1.start()]
    chars = collections.Counter()
    ctl = []            # 열린 CTRLCODE 마다 [칸 수, 글상자, 선, 그 밖의 DRAW 종류, DATA 수, DRAWOBJECT 수]
    out = {"tables": 0, "cells": 0, "textboxes": 0, "lines": 0, "unsupported": 0}
    pos = 0

    def take(s):
        for ch in html.unescape(s):
            if not ch.isspace():
                chars[ch] += 1

    def close(c):
        cells, tb, ln, other, ndata, ndraw = c
        if cells:
            out["tables"] += 1
            out["cells"] += cells
        elif ndraw and (tb + ln + other) == 1 and other == 0:
            out["textboxes" if tb else "lines"] += 1
        elif ndata or ndraw:
            out["unsupported"] += 1

    for t in _TOK.finditer(body):
        if t.start() > pos:
            take(body[pos:t.start()])
        pos = t.end()
        if t.group(2) is None:
            continue
        name, end = t.group(2).upper(), bool(t.group(1))
        if name == "CTRLCODE":
            if end:
                if ctl:
                    close(ctl.pop())
            else:
                ctl.append([0, 0, 0, 0, 0, 0])
        elif ctl and not end:
            c = ctl[-1]
            if name == "CELL":
                c[0] += 1
            elif name == "DRAWTEXTBOX":
                c[1] += 1
            elif name == "DRAWLINE":
                c[2] += 1
            elif name == "DATA":
                c[4] += 1
            elif name == "DRAWOBJECT":
                c[5] += 1
            elif name.startswith("DRAW") and name not in ("DRAWHEADER", "DRAWCOMMONINFO", "DRAWROTATION"):
                c[3] += 1
    if pos < len(body):
        take(body[pos:])
    while ctl:
        close(ctl.pop())
    out["chars"] = chars
    return out


def compare(data: bytes, doc, lost: int) -> list[str]:
    """옮겨 읽은 문서(doc)와 독립으로 훑은 값이 다른 점들(없으면 빈 목록)."""
    from .render import walk_tables
    s = scan(data)
    diffs = []
    got = collections.Counter()

    def walk(blocks):
        for b in blocks:
            k = getattr(b, "kind", "")
            if k == "p":
                got.update(ch for ch in b.text if not ch.isspace())
            elif k == "table":
                got.update(ch for ch in (b.caption or "") if not ch.isspace())
                for c in b.cells:
                    walk(c.blocks)
            elif hasattr(b, "blocks"):
                walk(b.blocks)
    walk(doc.blocks)
    miss, extra = s["chars"] - got, got - s["chars"]
    if miss:
        diffs.append(f"원본에만 있는 글자 {sum(miss.values())}자(예: {''.join(list(miss)[:12])})")
    if extra:
        diffs.append(f"옮긴 쪽에만 있는 글자 {sum(extra.values())}자(예: {''.join(list(extra)[:12])})")
    tabs = list(walk_tables(doc.blocks))
    if len(tabs) != s["tables"]:
        diffs.append(f"표 수 원본 {s['tables']} / 옮김 {len(tabs)}")
    elif sum(len(t.cells) for t in tabs) != s["cells"]:
        diffs.append(f"표 칸 수 원본 {s['cells']} / 옮김 {sum(len(t.cells) for t in tabs)}")
    if s["unsupported"] != lost:
        diffs.append(f"옮기지 못한 개체 수 원본 {s['unsupported']} / 옮김 코드 보고 {lost}")
    return diffs
