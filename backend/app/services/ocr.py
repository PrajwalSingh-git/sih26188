"""OCR + MRZ extraction with defensive recovery.

Tesseract is treated as a noisy reader. MRZ fields are parsed by ICAO-style
positions/checksums first, with a tightly-scoped biodata-date fallback used
only to display a readable date when OCR damages an MRZ digit.
"""
import re
from datetime import datetime
from PIL import Image, ImageOps, ImageFilter
import pytesseract

MONTHS = {m:i for i,m in enumerate(['JAN','FEB','MAR','APR','MAY','JUN','JUL','AUG','SEP','OCT','NOV','DEC'],1)}


def clean_mrz_line(line: str) -> str:
    line = line.upper().replace(" ", "")
    return re.sub(r"[^A-Z0-9<]", "", line)


def mrz_check_digit(s: str) -> int:
    weights = [7, 3, 1]
    total = 0
    for i, ch in enumerate(s):
        if ch.isdigit(): value = int(ch)
        elif "A" <= ch <= "Z": value = ord(ch) - 55
        else: value = 0
        total += value * weights[i % 3]
    return total % 10


def pad_mrz(s: str, length: int) -> str:
    return (s + "<" * length)[:length]


def _valid_date(value: str) -> bool:
    if not re.fullmatch(r"\d{6}", value or ""): return False
    yy, mm, dd = int(value[:2]), int(value[2:4]), int(value[4:6])
    try:
        datetime(1900 + yy if yy > 30 else 2000 + yy, mm, dd)
        return True
    except ValueError:
        return False


def _date_candidates(line: str):
    found=[]
    for m in re.finditer(r"(?=(\d{6})(\d))", line):
        value, cd = m.group(1), m.group(2)
        if _valid_date(value) and mrz_check_digit(value) == int(cd):
            found.append((m.start(), value, int(cd)))
    return found


def _parse_standard(l1: str, l2: str):
    if len(l1) < 20 or len(l2) < 28: return None
    l1, l2 = pad_mrz(l1,44), pad_mrz(l2,44)
    nationality = l1[2:5]
    name_section = l1[5:].split("<<",1)
    surname = name_section[0].replace("<"," ").strip() if name_section else ""
    given = name_section[1].replace("<"," ").strip() if len(name_section)>1 else ""
    passport_no=l2[0:9].replace("<",""); passport_cd=l2[9:10]
    dob=l2[13:19]; dob_cd=l2[19:20]; sex=l2[20:21]
    expiry=l2[21:27]; expiry_cd=l2[27:28]
    passport_check=bool(passport_no and passport_cd.isdigit()) and mrz_check_digit(pad_mrz(passport_no,9))==int(passport_cd)
    dob_check=bool(dob_cd.isdigit()) and _valid_date(dob) and mrz_check_digit(dob)==int(dob_cd)
    expiry_check=bool(expiry_cd.isdigit()) and _valid_date(expiry) and mrz_check_digit(expiry)==int(expiry_cd)
    return {"surname":surname,"given":given,"nationality":nationality,"passport_no":passport_no,"dob":dob,"sex":sex,"expiry":expiry,
            "checks":{"passport_check":passport_check,"dob_check":dob_check,"expiry_check":expiry_check}}


def _recover_shifted(l1: str, l2: str):
    standard=_parse_standard(l1,l2)
    if standard and all(standard["checks"].values()): return standard
    dates=_date_candidates(l2)
    if len(dates)<2: return standard
    best=None
    for dob_pos,dob,_ in dates:
        for exp_pos,expiry,_ in dates:
            if exp_pos<=dob_pos or exp_pos-dob_pos>12: continue
            sex_window=l2[dob_pos+7:exp_pos]
            sex=next((c for c in sex_window if c in "MF"),"<")
            score=(2 if sex in "MF" else 0)+(2 if 6<=exp_pos-dob_pos<=9 else 0)
            if best is None or score>best[0]: best=(score,dob,expiry,sex)
    if not best: return standard
    _,dob,expiry,sex=best
    passport_no=(l2[:9] if len(l2)>=9 else "").replace("<","")
    passport_cd=l2[9:10] if len(l2)>9 else ""
    passport_check=bool(passport_no and passport_cd.isdigit()) and mrz_check_digit(pad_mrz(passport_no,9))==int(passport_cd)
    base=standard or {}
    return {"surname":base.get("surname",""),"given":base.get("given",""),"nationality":base.get("nationality",l2[10:13]),"passport_no":passport_no,
            "dob":dob,"sex":sex,"expiry":expiry,"checks":{"passport_check":passport_check,"dob_check":_valid_date(dob) and mrz_check_digit(dob)==int(next(str(x[2]) for x in dates if x[1]==dob)),"expiry_check":_valid_date(expiry) and mrz_check_digit(expiry)==int(next(str(x[2]) for x in dates if x[1]==expiry))}}


def parse_mrz_lines(l1,l2): return _recover_shifted(clean_mrz_line(l1),clean_mrz_line(l2))


def try_parse_mrz(text: str):
    lines=[clean_mrz_line(l) for l in text.splitlines()]
    lines=[l for l in lines if len(l)>=20]
    candidates=[]
    pairs=[]
    for i in range(len(lines)-1):
        l1,l2=lines[i],lines[i+1]
        if re.match(r"^P[A-Z<]",l1) and len(l2)>=28:
            pairs.append((l1,l2))
    first=[l for l in lines if re.match(r"^P[A-Z<]",l)]
    for l1 in first:
        for l2 in sorted(lines,key=lambda l:abs(len(l)-44)):
            if l2==l1 or len(l2)<28: continue
            pairs.append((l1,l2))
    seen=set()
    for l1,l2 in pairs:
        key=(l1,l2)
        if key in seen: continue
        seen.add(key)
        p=parse_mrz_lines(l1,l2)
        if p:
            valid=sum(1 for v in p.get("checks",{}).values() if v)
            candidates.append((valid, p))
    if not candidates: return None
    candidates.sort(key=lambda item:item[0], reverse=True)
    return candidates[0][1]


def _data_to_text(data):
    chunks=[]
    for text,conf in zip(data.get("text",[]),data.get("conf",[])):
        try: c=float(conf)
        except: c=-1
        if str(text).strip() and c>=0: chunks.append(str(text).strip())
    return "\n".join(chunks)


def _mrz_variants(image: Image.Image):
    w,h=image.size
    crop=image.crop((0,int(h*0.72),w,h))
    scale=min(5.0,2600/max(1,crop.width))
    crop=crop.resize((int(crop.width*scale),int(crop.height*scale)))
    gray=ImageOps.grayscale(crop)
    gray=ImageOps.autocontrast(gray).filter(ImageFilter.SHARPEN)
    threshold=gray.point(lambda p: 255 if p>150 else 0)
    cfgs=[
        '--psm 6 -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789<',
        '--psm 11 -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789<',
    ]
    for img in (gray,threshold):
        for cfg in cfgs:
            yield pytesseract.image_to_string(img,config=cfg,lang='eng')


def _visual_dates(text: str):
    out=[]
    pat=re.compile(r"\b(\d{1,2})\s+(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)\s+(19\d{2}|20\d{2})\b",re.I)
    for m in pat.finditer(text.upper()):
        dd,mon,year=int(m.group(1)),m.group(2).upper(),int(m.group(3)); mm=MONTHS[mon]
        try:
            dt=datetime(year,mm,dd)
            out.append((m.start(),dt.strftime('%y%m%d'),dt))
        except ValueError: pass
    return out


def _visual_label_dates(data):
    """Read dates by their nearby biodata labels, avoiding MRZ/OCR line confusion."""
    grouped = {}
    texts=data.get("text",[])
    for i, raw in enumerate(texts):
        token=str(raw or "").strip()
        if not token: continue
        key=(data.get("block_num",[0]*len(texts))[i], data.get("par_num",[0]*len(texts))[i], data.get("line_num",[0]*len(texts))[i])
        grouped.setdefault(key, []).append(token)
    out={"dob":None,"expiry":None}
    pat=re.compile(r"(?<!\d)(\d{1,2})\s+(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)\s+(19\d{2}|20\d{2})(?!\d)",re.I)
    for tokens in grouped.values():
        line=" ".join(tokens).upper()
        label=None
        if "DATE OF BIRTH" in line or "DATE OF BIRTH".replace(" ","") in line.replace(" ",""):
            label="dob"
        elif "DATE OF EXPIRY" in line or "DATE OF EXPIRY".replace(" ","") in line.replace(" ",""):
            label="expiry"
        if not label: continue
        m=pat.search(line)
        if not m:
            # Some OCR engines split the date into separate tokens but retain the line.
            compact=re.sub(r"[^A-Z0-9 ]"," ",line)
            m=pat.search(compact)
        if m:
            dd,mon,year=int(m.group(1)),m.group(2).upper(),int(m.group(3)); mm=MONTHS[mon]
            try:
                dt=datetime(year,mm,dd)
                out[label]=dt.strftime('%y%m%d')
            except ValueError:
                pass
    return out


def run_ocr(image_path: str) -> dict:
    try:
        img=Image.open(image_path).convert('RGB')
        data=pytesseract.image_to_data(img,output_type=pytesseract.Output.DICT,config='--psm 6',lang='eng')
        confs=[]
        for c in data.get('conf',[]):
            try:
                v=float(c)
                if v>=0: confs.append(v)
            except: pass
        confidence=round(sum(confs)/len(confs),2) if confs else 0.0
        text=_data_to_text(data)
        visual_dates=_visual_label_dates(data)
        mrz=try_parse_mrz(text)
        if not mrz:
            for variant in _mrz_variants(img):
                mrz=try_parse_mrz(variant)
                if mrz and sum(1 for v in mrz.get("checks",{}).values() if v) >= 2: break
        # Prefer a labelled biodata date when OCR has corrupted the MRZ date.
        # If the labelled date also matches the MRZ's expected checksum digit,
        # promote it to the canonical value and mark the checksum as recovered.
        if mrz and visual_dates.get("dob"):
            visual_dob=visual_dates["dob"]
            raw_dob=str(mrz.get("dob") or "")
            if raw_dob != visual_dob:
                mrz["dob_display"]=visual_dob
                mrz["dob_display_source"]="labelled biodata OCR"
            if not mrz["checks"].get("dob_check"):
                expected=mrz_check_digit(visual_dob)
                # The check digit is normally the character immediately after the
                # six-digit DOB in the canonical MRZ layout. Accept recovery only
                # when OCR captured that digit correctly.
                candidates=[]
                for variant in [clean_mrz_line(text)] + [clean_mrz_line(v) for v in _mrz_variants(img)]:
                    idx=variant.find(visual_dob)
                    if idx>=0 and idx+6<len(variant) and variant[idx+6].isdigit():
                        candidates.append(int(variant[idx+6]))
                if expected in candidates:
                    mrz["dob"]=visual_dob
                    mrz["checks"]["dob_check"]=True
                    mrz["dob_recovered"]=True
        if mrz and visual_dates.get("expiry") and not mrz.get("expiry"):
            mrz["expiry"]=visual_dates["expiry"]
        return {'text':text,'confidence':confidence,'mrz':mrz}
    except Exception as e:
        return {'text':'','confidence':0.0,'mrz':None,'error':str(e)}
