"""HWPML 1.x(한글 97 시절 HML, 루트 <HWPML VER="HWPML1.1" CODE="KS">)를 HWPML 2.9 로 옮긴다.

엔진과 검증서는 HWPML 2.x 만 읽는다. 1.x 는 닫는 태그가 없는 요소(PSTYLE·TR·BOX·FONTID 등)가 섞인 SGML 꼴이고
글은 완성형(KS, EUC-KR) 또는 조합형(KSSM)이다. 근거: kldp 「HWPML 1.1」 문서(루트 VERSION/CODE, HEAD 의
INFORMATION·PAPERMARGIN·SUMMATION·FONTLIST·STYLELIST, CSTYLE SIZE 250=10pt(hunit), PSTYLE ALIGN 0~7·LMARGIN·
RMARGIN·INDENT·LSPACE(%)·PSPACE(hunit)) + 행정망 실문서 1건의 태그 목록(이름·횟수·속성 이름만, 2026-11-28).

옮기는 것: 쪽 크기·여백, 글꼴 이름(7개 언어), 글자 크기·장평·자간·색, 문단 정렬·여백·들여쓰기·줄 간격·아래 간격,
표(BOX + CELL 의 HPOSX·HPOSY·HWIDTH·HHEIGHT 로 칸 격자를 다시 짬, 선이 있는 칸은 실선), 캡션·글상자 안 글.
그림: 문서 꼬리(INFOBLOCK)에 든 그림과 문서 옆 그림 파일(특허청 전자출원 HML 꼴)을 찾아 그대로 넣는다(hml1pic).
옮기지 못하는 것(검증서가 알림): 찾지 못한 그림, 글상자·선이 아닌 그리기 개체의 모양, 진하게·밑줄 같은 글자 속성.
"""
from __future__ import annotations

import html as _html
import re
from xml.sax.saxutils import escape as _esc

_VOID = {"PSTYLE", "BOX", "TR", "MARGIN", "DATA", "DRAWHEADER", "DRAWROTATION", "TAB", "INFORMATION", "BORDER",
         "PAPERMARGIN", "BACKGROUND", "FONTID", "LINEBREAK", "BR"}
_LANG = (("KORFONT", "Hangul"), ("ENGFONT", "Latin"), ("HANJAFONT", "Hanja"), ("JAPANFONT", "Japanese"),
         ("ETCFONT", "Other"), ("SPECIALFONT", "Symbol"), ("USERFONT", "User"))
_FONTID_KEY = {"KOR": "Hangul", "ENG": "Latin", "HANJA": "Hanja", "JAPAN": "Japanese", "ETC": "Other",
               "SPECIAL": "Symbol", "USER": "User"}
_ALIGN = {"0": "Justify", "NOALIGN": "Justify", "1": "Left", "LEFT": "Left", "2": "Right", "RIGHT": "Right",
          "3": "Center", "CENTER": "Center", "4": "Justify", "WORD": "Justify", "5": "Justify", "CHAR": "Justify",
          "6": "Justify", "JUSTIFIED": "Justify", "7": "Distribute", "DISTRIBUTED": "Distribute"}
# HWP 글자 색 정수는 0x00BBGGRR
_COLOR = {"BLACK": 0x000000, "BLUE": 0xFF0000, "GREEN": 0x008000, "AQUA": 0xFFFF00, "RED": 0x0000FF,
          "PURPLE": 0x800080, "YELLOW": 0x00FFFF, "WHITE": 0xFFFFFF}
_PAPER = {"A4": (2100, 2970), "LETTER": (2159, 2794), "B5": (1820, 2570), "B4": (2570, 3640), "LEGAL": (2159, 3556),
          "A3": (2970, 4200), "80": (2159, 2794), "132": (3780, 2794)}          # 0.1mm


def is_hml1(head: bytes) -> bool:
    """머리 4KB 로 HWPML 1.x 인지 본다(2.x 의 Version="2.x" 가 없고 VER="HWPML1." 이 있음)."""
    m = re.search(rb"<HWPML\b([^>]*)>", head, re.I)
    if not m:
        return False
    a = m.group(1)
    return bool(re.search(rb'\bVER(?:SION)?\s*=\s*"?HWPML\s*1\.', a, re.I)) and not re.search(rb'\bVersion\s*=\s*"2\.', a)


class _N:
    __slots__ = ("name", "a", "kids")

    def __init__(self, name, a):
        self.name, self.a, self.kids = name, a, []

    def find(self, name):
        for k in self.kids:
            if isinstance(k, _N) and k.name == name:
                return k
        return None

    def all(self, name):
        return [k for k in self.kids if isinstance(k, _N) and k.name == name]

    def text(self):
        out = []
        for k in self.kids:
            out.append(k if isinstance(k, str) else k.text())
        return "".join(out)


_TAG = re.compile(r"<(/?)([A-Za-z][A-Za-z0-9]*)((?:\s+[^<>]*?)?)\s*(/?)>|<!--.*?-->|<![^>]*>|<\?[^>]*\?>", re.S)
_ATTR = re.compile(r'([A-Za-z_][\w.-]*)\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s"\'>]+))')


def _attrs(s):
    return {m.group(1).upper(): (m.group(2) if m.group(2) is not None else m.group(3) if m.group(3) is not None else m.group(4))
            for m in _ATTR.finditer(s or "")}


def _decode(data: bytes) -> str:
    m = re.search(rb'\bCODE\s*=\s*"?([A-Za-z]+)', data[:4096])
    code = (m.group(1).decode("ascii").upper() if m else "KS")
    enc = "johab" if code == "KSSM" else "cp949"
    return data.decode(enc, "replace")


def _tree(text: str) -> _N:
    root = _N("#root", {})
    stack = [root]
    pos = 0
    for m in _TAG.finditer(text):
        if m.start() > pos:
            stack[-1].kids.append(_html.unescape(text[pos:m.start()]))
        pos = m.end()
        if m.group(2) is None:            # 주석·선언
            continue
        close, name, attr, selfclose = m.group(1), m.group(2).upper(), m.group(3), m.group(4)
        if close:
            for i in range(len(stack) - 1, 0, -1):
                if stack[i].name == name:
                    del stack[i:]
                    break
            continue
        node = _N(name, _attrs(attr))
        stack[-1].kids.append(node)
        if not selfclose and name not in _VOID:
            stack.append(node)
    if pos < len(text):
        stack[-1].kids.append(_html.unescape(text[pos:]))
    return root


def _is_pic(a: dict) -> bool:
    """그리기(TYPE 3)가 아닌 그림 DATA 인가."""
    return str(a.get("TYPE", "")).strip() != "3"


def _int(v, d=0):
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return d


class _Conv:
    def __init__(self, root: _N, pics=None):
        self.root = root
        self.pics = pics
        self.bins = []          # 넣은 그림 [(꼴, 바이트)] — BINITEM 순번 = 차례 + 1
        self.n_pic = 0          # 실제 그림으로 넣은 수
        self.n_pic_miss = 0     # 그림 자료를 찾지 못해 자리만 둔 수
        self.fonts = {lang: [] for _t, lang in _LANG}
        self.cshapes, self.pshapes = {}, {}
        self.n_lost = 0
        self.n_draw = 0
        self.n_approx = 0      # 자리·크기(와 안의 글)만 옮기고 모양은 사각형 테두리로 둔 개체 수

    # ---- 모양 표
    def cshape(self, size=1000, ratio=100, space=0, color=0, fid=None):
        key = (size, ratio, space, color, tuple(sorted((fid or {}).items())))
        if key not in self.cshapes:
            self.cshapes[key] = len(self.cshapes)
        return self.cshapes[key]

    def pshape(self, ps: _N | None):
        a = ps.a if ps is not None else {}
        align = _ALIGN.get(str(a.get("ALIGN", "6")).upper(), "Justify")
        left = _int(a.get("LMARGIN")) * 4
        right = _int(a.get("RMARGIN")) * 4
        indent = _int(a.get("INDENT")) * 4
        ls = _int(a.get("LSPACE"), 160) or 160
        nxt = _int(a.get("PSPACE")) * 4
        prev = _int(a.get("TMARGIN")) * 4
        key = (align, left, right, indent, ls, prev, nxt)
        if key not in self.pshapes:
            self.pshapes[key] = len(self.pshapes)
        return self.pshapes[key]

    # ---- 문단
    def para(self, p: _N) -> str:
        """한 문단 → 2.9 <P>…</P>. 글상자·캡션 안 문단은 뒤따르는 문단으로 덧붙인다."""
        ps = None
        runs = []          # (charshape, xml)
        extra = []         # 뒤에 덧붙일 문단 XML

        def emit(cs, s):
            if runs and runs[-1][0] == cs and runs[-1][2]:
                runs[-1] = (cs, runs[-1][1] + s, True)
            else:
                runs.append((cs, s, True))

        def walk(n: _N, cattr):
            nonlocal ps
            for k in n.kids:
                if isinstance(k, str):
                    t = k.replace("\r", "").replace("\n", "")
                    if t:
                        emit(self.cshape(**cattr), _esc(t))
                    continue
                if k.name == "PSTYLE" and ps is None:
                    ps = k
                elif k.name == "CHAR" or k.name == "CSTYLE":
                    c = dict(cattr)
                    if "SIZE" in k.a:
                        c["size"] = max(_int(k.a["SIZE"], 250), 1) * 4
                    if "RATIO" in k.a:
                        c["ratio"] = max(50, min(200, _int(k.a["RATIO"], 100)))
                    if "SPACE" in k.a:
                        c["space"] = max(-50, min(50, _int(k.a["SPACE"])))
                    if "COLOR" in k.a:
                        v = str(k.a["COLOR"]).upper()
                        c["color"] = _COLOR.get(v, _int(v, 0))
                    f = k.find("FONTID")
                    if f is not None:
                        c["fid"] = {_FONTID_KEY[x]: _int(y) for x, y in f.a.items() if x in _FONTID_KEY}
                    walk(k, c)
                elif k.name in ("TAB",):
                    emit(self.cshape(**cattr), "<TAB/>")
                elif k.name in ("LINEBREAK", "BR"):
                    emit(self.cshape(**cattr), "<LINEBREAK/>")
                elif k.name == "CTRLCODE":
                    ctl, after = self.control(k)
                    if ctl:
                        runs.append((self.cshape(**cattr), ctl, False))
                    extra.extend(after)
                elif k.name in ("P",):
                    extra.append(self.para(k))
                else:
                    walk(k, cattr)

        walk(p, {})
        pid = self.pshape(ps)
        body = "".join(f'<TEXT CharShape="{cs}">' + (_wrap_char(x) if txt else x) + "</TEXT>" for cs, x, txt in runs) \
            or f'<TEXT CharShape="{self.cshape()}"/>'
        return f'<P ParaShape="{pid}" Style="0">{body}</P>' + "".join(extra)

    def paras(self, n: _N) -> str:
        ps = [k for k in n.kids if isinstance(k, _N) and k.name == "P"]
        if not ps:
            inner = [x for k in n.kids if isinstance(k, _N) for x in (k.all("P") or [])]
            ps = inner
        out = "".join(self.para(p) for p in ps)
        return out or f'<P ParaShape="{self.pshape(None)}" Style="0"><TEXT CharShape="{self.cshape()}"/></P>'

    # ---- 개체
    def control(self, c: _N):
        """CTRLCODE → (TEXT 안에 넣을 개체 XML, 뒤에 덧붙일 문단들)."""
        after = []
        cells = _collect(c, "CELL")
        box = _collect(c, "BOX")
        for cap in _collect(c, "CAPTION") + _collect(c, "DRAWTEXTBOX"):
            if cap.text().strip():
                after.append(self.paras(cap))
        if not cells:
            draws = _collect(c, "DRAWOBJECT")
            data = _collect(c, "DATA")
            caps = [self.paras(cap) for cap in _collect(c, "CAPTION") if cap.text().strip()]
            if draws:
                shape = self.drawing(data[0] if data else _N("DATA", {}), draws[0])
                if shape:
                    # 글상자 안 글은 도형 안(DRAWTEXT)으로 옮겼으므로 뒤에 덧붙이지 않는다(캡션만 남김)
                    return shape, caps
            elif data and _is_pic(data[0].a):
                pic = self.picture(data[0].a)
                if pic:
                    return pic, caps
            if not draws and data and _int(data[0].a.get("WIDTH")) > 0 and _int(data[0].a.get("HEIGHT")) > 0:
                # 그림 자료를 찾지 못함(문서 안에도 옆 파일에도 없음): 자리와 크기를 사각형 테두리로 옮기고 알린다
                ci = _N("DRAWCOMMONINFO", {"WIDTH": data[0].a["WIDTH"], "HEIGHT": data[0].a["HEIGHT"], "LINECOLOR": "8421504", "FACECOLOR": str(0x10000000)})
                self.n_approx += 1
                self.n_pic_miss += 1
                return self._one(data[0].a, _N("DRAWPICTURE", {}), ci, True), caps
            if data or draws:
                self.n_lost += 1
            return "", after
        return self.table(cells, box[0] if box else None), after

    # ---- 그리기 개체(글상자·선) — HWP 3.0 그림 정보(표 44)·그리기 공통 헤더(표 68·69)와 같은 값이다.
    # 엔진의 3.0 판독기가 한글 2024 정답지로 맞춘 규칙을 그대로 따른다(parser/hwp3: 기준 위치·피함·정렬·선 없음 표식).
    def drawing(self, data: _N, draw: _N) -> str:
        """글상자·선은 그대로 옮긴다. 그 밖의 개체(사각형·타원·다각형 …)와 묶음 안 개체는 하나씩 자리·크기·안의 글을
        사각형으로 옮기고(n_approx) 검증서가 「모양 확인 필요」로 알린다 — HWPML 1.x 의 이 개체들은 공개 규격·실물이 없다."""
        skip = ("DRAWHEADER", "DRAWCOMMONINFO", "DRAWROTATION")

        def leaves(n):
            out = []
            for k in n.kids:
                if isinstance(k, _N) and k.name.startswith("DRAW") and k.name not in skip:
                    inner = leaves(k) if k.name not in ("DRAWTEXTBOX", "DRAWLINE") else []
                    out.extend(inner if inner else [k])
            return out
        kinds = leaves(draw)
        out = []
        any_approx = False
        for body in kinds:
            ci = body.find("DRAWCOMMONINFO") or draw.find("DRAWCOMMONINFO")
            if ci is None:
                if _int(data.a.get("WIDTH")) > 0 and _int(data.a.get("HEIGHT")) > 0:
                    ci = _N("DRAWCOMMONINFO", {"WIDTH": data.a["WIDTH"], "HEIGHT": data.a["HEIGHT"]})
                else:
                    return ""                           # 크기를 알 수 없음 — 옮기지 못함(검증서가 알림)
            approx = body.name not in ("DRAWTEXTBOX", "DRAWLINE") or len(kinds) > 1
            any_approx = any_approx or approx
            out.append(self._one(data.a, body, ci, approx))
        if any_approx:
            self.n_approx += 1                          # 개체 묶음(CTRLCODE) 하나에 한 번 센다
        return "".join(out)

    # ---- 그림
    def picture(self, a: dict) -> str:
        """그림 자료를 찾으면 HWPML 2.9 PICTURE 로 넣는다. 못 찾으면 빈 문자열(부르는 쪽이 자리만 둔다)."""
        got = self.pics.get(a) if self.pics is not None else None
        if not got:
            return ""
        k, b, px, _where = got
        W, H = _int(a.get("WIDTH")), _int(a.get("HEIGHT"))
        W2, H2 = _int(a.get("W2")), _int(a.get("H2"))
        if W2 > 0 and H2 > 0:                       # 특허청 HML: w2·h2 는 포인트(1pt = 100 HWPUNIT)
            w, h = W2 * 100, H2 * 100
        elif px and W > 0 and H > 0 and abs(W - px[0]) <= 1 and abs(H - px[1]) <= 1:
            w, h = W * 75, H * 75                   # 화면 점(96dpi) 그대로 적은 꼴
        elif W > 0 and H > 0:
            w, h = W * 4, H * 4                     # 한글 97 hunit(1/1800인치)
        elif px:
            w, h = px[0] * 75, px[1] * 75
        else:
            return ""
        self.bins.append((k, b))
        self.n_pic += 1
        pw, ph = ((px[0] * 75, px[1] * 75) if px else (w, h))
        so, comp = self._frame(a, w, h)
        comp = comp.replace("<SHAPECOMPONENT ", f'<SHAPECOMPONENT CurHeight="{h}" CurWidth="{w}" ', 1)
        return (f'<PICTURE Reverse="false">{so}{comp}'
                f'<IMAGERECT X0="0" X1="{w}" X2="{w}" X3="0" Y0="0" Y1="0" Y2="{h}" Y3="{h}"/>'
                f'<IMAGECLIP Bottom="{h}" Left="0" Right="{w}" Top="0"/>'
                '<INSIDEMARGIN Bottom="0" Left="0" Right="0" Top="0"/>'
                f'<IMAGEDIM Height="{ph}" Width="{pw}"/>'
                f'<IMAGE Alpha="0" BinItem="{len(self.bins)}" Bright="0" Contrast="0" Effect="RealPic"/><EFFECTS/></PICTURE>')

    def _frame(self, a: dict, w: int, h: int, flow_default: int = 2):
        """개체 자리(SHAPEOBJECT)와 모양 틀(SHAPECOMPONENT). 표 44 그림 정보의 기준·피함·정렬 규칙."""
        _w = lambda v, names, d: names.get(str(v).upper(), _int(v, d)) if v is not None else d
        # 기준 위치가 적히지 않은 그림(특허청 HML 의 글 사이 그림)은 글자처럼 다룬다
        anchor = _w(a.get("ANCHOR"), {"CHAR": 0, "PARA": 1, "PARAGRAPH": 1, "PAGE": 2, "PAPER": 3},
                    0 if (a.get("ANCHOR") is None and _is_pic(a) and any(k in a for k in ("NAME", "ALIGN", "W2"))) else 1)
        tac = anchor == 0
        horz, vert = {2: ("Page", "Page"), 3: ("Paper", "Paper")}.get(anchor, ("Column", "Para"))
        flow = anchor == 1
        # 표 44 「그림 피함」 0=자리차지 1=투명 2=어울림 — HML 1.x 는 낱말로도 적는다(행정망 실물: ARRANGED)
        flow_v = _w(a.get("TXTFLOW"), {"OCCUPY": 0, "BLOCK": 0, "TRANSPARENT": 1, "ARRANGED": 2, "ARRANGE": 2}, 2)
        wrap = {0: "TopAndBottom", 1: "BehindText", 2: "Square"}.get(flow_v, "Square")
        if tac:
            wrap = "TopAndBottom"

        def align(v, names):
            v = _int(v)
            return (names[-v - 1], 0) if v in (-1, -2, -3) else (names[0], v * 4)
        ha, ho = align(a.get("XPOS"), ("Left", "Right", "Center"))
        va, vo = align(a.get("YPOS"), ("Top", "Bottom", "Center"))
        so = (f'<SHAPEOBJECT InstId="{1000 + self.n_draw}" Lock="false" NumberingType="Figure" TextWrap="{wrap}" ZOrder="{self.n_draw}">'
              f'<SIZE Height="{h}" HeightRelTo="Absolute" Protect="false" Width="{w}" WidthRelTo="Absolute"/>'
              f'<POSITION AffectLSpacing="false" AllowOverlap="{str(flow).lower()}" FlowWithText="{str(flow).lower()}" HoldAnchorAndSO="false"'
              f' HorzAlign="{ha}" HorzOffset="{ho}" HorzRelTo="{horz}" TreatAsChar="{str(tac).lower()}"'
              f' VertAlign="{va}" VertOffset="{vo}" VertRelTo="{vert}"/>'
              '<OUTSIDEMARGIN Bottom="0" Left="0" Right="0" Top="0"/></SHAPEOBJECT>')
        comp = (f'<SHAPECOMPONENT GroupLevel="0" HorzFlip="false" InstID="{2000 + self.n_draw}" OriHeight="{h}" OriWidth="{w}" VertFlip="false" XPos="0" YPos="0">'
                '<ROTATIONINFO Angle="0" CenterX="0" CenterY="0"/><RENDERINGINFO>'
                + "".join(f'<{m} E1="1.00000" E2="0.00000" E3="0.00000" E4="0.00000" E5="1.00000" E6="0.00000"/>' for m in ("TRANSMATRIX", "SCAMATRIX", "ROTMATRIX"))
                + '</RENDERINGINFO></SHAPECOMPONENT>')
        self.n_draw += 1
        return so, comp

    def _one(self, a: dict, body: _N, ci: _N, approx: bool) -> str:
        w = max(_int(ci.a.get("WIDTH")) * 4, 1)
        h = max(_int(ci.a.get("HEIGHT")) * 4, 0) or max(w // 2, 400)      # 높이가 없으면 너비의 반
        so, comp = self._frame(a, w, h)
        lc = _int(ci.a.get("LINECOLOR")) & 0xFFFFFFFF
        fc = _int(ci.a.get("FACECOLOR")) & 0xFFFFFFFF
        lw = _int(ci.a.get("LINETHICK", ci.a.get("LINEWIDTH")), 0) * 4
        no_line = lc == 0x10000000
        line = "" if no_line else f'<LINESHAPE Alpha="0" EndCap="Flat" Style="Solid" Width="{max(lw, 12)}" Color="{lc & 0xFFFFFF}"/>'
        if body.name == "DRAWLINE":
            x1, y1 = (0, h) if _int(body.a.get("FLIP", 0)) & 2 else (0, 0)
            return (f'<LINE EndX="{w}" EndY="{h - y1}" IsReverseHV="false" StartX="{x1}" StartY="{y1}">{so}<DRAWINGOBJECT>{comp}{line}</DRAWINGOBJECT></LINE>')
        # 글상자: 무색 표식(상위 바이트)이고 RGB 0 이면 흰 면(엔진 3.0 판독기와 같음)
        rgb = fc & 0xFFFFFF
        rgb = 0xFFFFFF if (fc >> 24) and rgb == 0 else rgb
        lm = _int(ci.a.get("LEFTMARGIN")) * 4
        tm = _int(ci.a.get("RIGHTMARGIN")) * 4                # 표 69: 글상자 여백 [가로, 세로]
        inner = self.paras(body)
        return (f'<RECTANGLE Ratio="0" X0="0" X1="{w}" X2="{w}" X3="0" Y0="0" Y1="0" Y2="{h}" Y3="{h}">{so}<DRAWINGOBJECT>{comp}{line}'
                f'<FILLBRUSH><WINDOWBRUSH Alpha="0" FaceColor="{rgb}" HatchColor="0"/></FILLBRUSH>'
                f'<DRAWTEXT Editable="false" LastWidth="{w}"><TEXTMARGIN Bottom="{tm}" Left="{lm}" Right="{lm}" Top="{tm}"/>'
                f'<PARALIST LineWrap="Break" LinkListID="0" LinkListIDNext="0" TextDirection="0" VertAlign="{"Center" if _int(ci.a.get("ETC")) & 16 else "Top"}">{inner}</PARALIST>'
                '</DRAWTEXT></DRAWINGOBJECT></RECTANGLE>')

    def table(self, cells, box):
        geo = []
        kipo = any("CWIDTH" in c.a for c in cells)
        for cell in cells:
            if kipo:
                # 특허청 전자출원 HML: CSTART·CWIDTH 는 1/1440인치(×5 = HWPUNIT), 행은 ROWBEGIN·ROWSPAN 차례만 적힘
                # (높이는 글에 맞춰 늘어나므로 한 행을 12pt 한 줄 높이 1800 으로 잡는다). MERGECONT 칸은 위 칸의 세로 합침이 덮는 자리라 뺀다.
                if _int(cell.a.get("MERGECONT")):
                    continue
                x, w = _int(cell.a.get("CSTART")) * 5, max(_int(cell.a.get("CWIDTH")) * 5, 1)
                r = max(_int(cell.a.get("ROWBEGIN"), 1), 1)
                y, h = (r - 1) * 1800, max(_int(cell.a.get("ROWSPAN"), 1), 1) * 1800
            else:
                x, y = _int(cell.a.get("HPOSX")) * 4, _int(cell.a.get("HPOSY")) * 4
                w, h = max(_int(cell.a.get("HWIDTH")) * 4, 1), max(_int(cell.a.get("HHEIGHT")) * 4, 1)
            geo.append((x, y, w, h, cell))

        def edges(vals):
            out = []
            for v in sorted(vals):
                if not out or abs(v - out[-1]) >= 40:
                    out.append(v)
            return out

        def idx(es, v):
            return min(range(len(es)), key=lambda i: abs(es[i] - v))
        xs = edges([g[0] for g in geo] + [g[0] + g[2] for g in geo])
        ys = edges([g[1] for g in geo] + [g[1] + g[3] for g in geo])
        nc, nr = max(len(xs) - 1, 1), max(len(ys) - 1, 1)
        rows = {}
        for x, y, w, h, cell in geo:
            c0, r0 = idx(xs, x), idx(ys, y)
            c1, r1 = max(idx(xs, x + w), c0 + 1), max(idx(ys, y + h), r0 + 1)
            line = kipo or any(_int(cell.a.get(k)) for k in ("LLINE", "RLINE", "TLINE", "BLINE"))
            rows.setdefault(r0, []).append(
                f'<CELL ColAddr="{c0}" RowAddr="{r0}" ColSpan="{c1 - c0}" RowSpan="{r1 - r0}" Width="{w}" Height="{h}"'
                f' BorderFill="{2 if line else 1}"><PARALIST>{self.paras(cell)}</PARALIST></CELL>')
        tw, th = (xs[-1] - xs[0]) if len(xs) > 1 else 0, (ys[-1] - ys[0]) if len(ys) > 1 else 0
        body = "".join("<ROW>" + "".join(v) + "</ROW>" for _k, v in sorted(rows.items()))
        return (f'<TABLE RowCount="{nr}" ColCount="{nc}" BorderFill="1"><SHAPEOBJECT TreatAsChar="true">'
                f'<SIZE Width="{tw}" Height="{th}"/><POSITION TreatAsChar="true"/></SHAPEOBJECT>{body}</TABLE>')

    # ---- 문서
    def convert(self) -> str:
        hw = self.root.find("HWPML") or self.root
        head = hw.find("HEAD") or _N("HEAD", {})
        body = hw.find("BODY") or _N("BODY", {})
        fl = head.find("FONTLIST")
        for tag, lang in _LANG:
            node = fl.find(tag) if fl is not None else None
            names = []
            if node is not None:
                for f in node.all("FONT"):
                    names.append(re.sub(r"\s+", " ", f.text()).strip() or "명조")
            self.fonts[lang] = names or ["명조"]
        info = head.find("INFORMATION")
        pw, ph = _PAPER["A4"]
        land = 0
        if info is not None:
            pw, ph = _PAPER.get(str(info.a.get("PAPER", "A4")).upper(), (pw, ph))
            if str(info.a.get("PAPER", "")).upper() == "USER":
                pw = _int(info.a.get("PAGEWID"), 0) * 10 / 72 or pw          # hunit(1800dpi) → 0.1mm 근사
                ph = _int(info.a.get("PAGELEN"), 0) * 10 / 72 or ph
            land = 1 if _int(info.a.get("LANDSCAPE")) else 0
        to_hu = lambda tenth_mm: int(round(tenth_mm * 7200 / 254))
        pm = head.find("PAPERMARGIN")
        mg = {k: _int(pm.a.get(k)) * 4 for k in ("TOP", "BOTTOM", "LEFT", "RIGHT", "HEADER", "FOOTER", "GUTTER")} if pm is not None else {}
        paras = [k for k in body.kids if isinstance(k, _N) and k.name == "P"]
        pxml = [self.para(p) for p in paras] or [f'<P ParaShape="{self.pshape(None)}" Style="0"><TEXT CharShape="{self.cshape()}"/></P>']
        secdef = (f'<SECDEF><PAGEDEF Width="{to_hu(pw)}" Height="{to_hu(ph)}" Landscape="{land}">'
                  + (f'<PAGEMARGIN Left="{mg["LEFT"]}" Right="{mg["RIGHT"]}" Top="{mg["TOP"]}" Bottom="{mg["BOTTOM"]}"'
                     f' Header="{mg["HEADER"]}" Footer="{mg["FOOTER"]}" Gutter="{mg["GUTTER"]}"/>' if mg else "")
                  + '</PAGEDEF></SECDEF>')
        pxml[0] = re.sub(r'(<TEXT CharShape="\d+")(/?)>', lambda m: m.group(1) + ">" + secdef + ("</TEXT>" if m.group(2) else ""), pxml[0], count=1)
        faces = "".join(f'<FONTFACE Count="{len(v)}" Lang="{lang}">' + "".join(
            f'<FONT Id="{i}" Name="{_esc(n, {chr(34): "&quot;"})}" Type="ttf"/>' for i, n in enumerate(v)) + "</FONTFACE>"
                        for lang, v in self.fonts.items())
        langs = ("Hangul", "Latin", "Hanja", "Japanese", "Other", "Symbol", "User")
        cs = []
        for (size, ratio, space, color, fid), i in sorted(self.cshapes.items(), key=lambda x: x[1]):
            fd = dict(fid)
            ids = " ".join(f'{l}="{min(fd.get(l, 0), max(len(self.fonts[l]) - 1, 0))}"' for l in langs)
            arr = lambda v: " ".join(f'{l}="{v}"' for l in langs)
            cs.append(f'<CHARSHAPE Id="{i}" Height="{size}" TextColor="{color}" ShadeColor="4294967295" BorderFillId="1">'
                      f'<FONTID {ids}/><RATIO {arr(ratio)}/><CHARSPACING {arr(space)}/><RELSIZE {arr(100)}/><CHAROFFSET {arr(0)}/></CHARSHAPE>')
        ps = []
        for (align, left, right, indent, ls, prev, nxt), i in sorted(self.pshapes.items(), key=lambda x: x[1]):
            ps.append(f'<PARASHAPE Id="{i}" Align="{align}"><PARAMARGIN Left="{left}" Right="{right}" Indent="{indent}"'
                      f' Prev="{prev}" Next="{nxt}" LineSpacing="{ls}" LineSpacingType="Percent"/></PARASHAPE>')
        bf = ('<BORDERFILLLIST Count="2"><BORDERFILL Id="1"/><BORDERFILL Id="2">'
              '<LEFTBORDER Type="Solid" Width="0.12mm"/><RIGHTBORDER Type="Solid" Width="0.12mm"/>'
              '<TOPBORDER Type="Solid" Width="0.12mm"/><BOTTOMBORDER Type="Solid" Width="0.12mm"/></BORDERFILL></BORDERFILLLIST>')
        binlist = store = ""
        if self.bins:
            import base64
            binlist = (f'<BINDATALIST Count="{len(self.bins)}">'
                       + "".join(f'<BINITEM BinData="{i}" Format="{k}" Type="Embedding"/>' for i, (k, _b) in enumerate(self.bins, 1))
                       + "</BINDATALIST>")
            store = ("<BINDATASTORAGE>" + "".join(
                f'<BINDATA Compress="false" Encoding="Base64" Id="{i}" Size="{len(b)}">{base64.b64encode(b).decode("ascii")}</BINDATA>'
                for i, (_k, b) in enumerate(self.bins, 1)) + "</BINDATASTORAGE>")
        title = ""
        sm = head.find("SUMMATION")
        if sm is not None and sm.find("TITLE") is not None:
            title = f'<DOCSUMMARY><TITLE>{_esc(sm.find("TITLE").text().strip())}</TITLE></DOCSUMMARY>'
        return ('<?xml version="1.0" encoding="UTF-8"?><HWPML Style="embed" SubVersion="9.0.0.0" Version="2.9">'
                f'<HEAD SecCnt="1">{title}<DOCSETTING><BEGINNUMBER Page="1"/></DOCSETTING><MAPPINGTABLE>{binlist}'
                f'<FACENAMELIST>{faces}</FACENAMELIST>{bf}<CHARSHAPELIST Count="{len(cs)}">{"".join(cs)}</CHARSHAPELIST>'
                f'<PARASHAPELIST Count="{len(ps)}">{"".join(ps)}</PARASHAPELIST>'
                '<STYLELIST Count="1"><STYLE CharShape="0" EngName="Normal" Id="0" Name="바탕글" NextStyle="0" ParaShape="0" Type="Para"/></STYLELIST>'
                f'</MAPPINGTABLE></HEAD><BODY><SECTION Id="0">{"".join(pxml)}</SECTION></BODY><TAIL>{store}</TAIL></HWPML>')


def _collect(n: _N, name: str):
    out = []
    for k in n.kids:
        if isinstance(k, _N):
            if k.name == name:
                out.append(k)
            if k.name not in ("CELL",) or name != "CELL":
                out.extend(_collect(k, name))
    return out


def _wrap_char(x: str) -> str:
    """TEXT 안의 글은 <CHAR> 로 감싸고, 개체·탭·줄바꿈은 그대로 둔다."""
    parts = re.split(r"(<TAB/>|<LINEBREAK/>)", x)
    return "".join(f"<CHAR>{p}</CHAR>" for p in parts if p)


def to_hml29(data: bytes, src: str | None = None) -> tuple[bytes, int]:
    """HWPML 1.x 바이트 → (HWPML 2.9 UTF-8 바이트, 옮기지 못한 그림·그리기 개체 수).
    src(원본 경로)를 주면 문서 옆에 둔 그림 파일도 찾아 넣는다. 꼬리(TAIL)의 그림 자료는 늘 찾는다."""
    from .hml1pic import Pictures
    pics = Pictures(data, src)
    # 문서 꼬리(</BODY> 뒤 TAIL)의 그림 바이트는 글로 풀지 않는다. 특허청 HML 의 문단 안 <tail> 은 본문이라 둔다
    eb = re.search(rb"</BODY\s*>", data, re.I)
    cut = re.compile(rb"<TAIL\b", re.I).search(data, eb.end()) if eb else None
    conv = _Conv(_tree(_decode(data[:cut.start()] if cut else data)), pics)
    xml = conv.convert()
    to_hml29.last_approx = conv.n_approx        # 자리·크기만 옮긴 개체 수(같은 스레드에서 바로 읽는다)
    to_hml29.last_pics = (conv.n_pic, conv.n_pic_miss, list(pics.misses))
    return xml.encode("utf-8"), conv.n_lost
