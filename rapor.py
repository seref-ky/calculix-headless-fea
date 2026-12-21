# -*- coding: utf-8 -*-
"""fem_coz.py sonuçlarından (results.json) mühendislik raporu PDF'i üretir (ReportLab, ek lisans gerekmez).

Her results.json bir sayfa: model/sınır şartları, kontur görselleri, doğrulama tablosu (varsa
analitik ve ANSYS referansı), ağ yakınsaması, denge kontrolü. Diller: en, tr.

    python rapor.py sonuc_kiris/results.json sonuc_plaka/results.json --out rapor.pdf --lang en
    python rapor.py sonuc/results.json --out rapor.pdf --lang tr --title "Statik Analiz Raporu" --client "ACME"
"""
import argparse
import json
import os
import sys
from pathlib import Path

from PIL import Image, ImageChops
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (BaseDocTemplate, Frame, KeepInFrame, PageBreak, PageTemplate, Paragraph, Spacer,
                                Table, TableStyle)
from reportlab.platypus.flowables import Image as RLImage

FONT_DIRS = [Path(p) for p in (os.environ.get("REPORT_FONT_DIR", ""), os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts"),
             "/usr/share/fonts/truetype/liberation", "/usr/share/fonts/truetype/msttcorefonts",
             "/Library/Fonts", "/System/Library/Fonts/Supplemental") if p]
INK, MUTED, RULE, ACCENT, PASS, WARN = (colors.HexColor(c) for c in ("#17202b", "#5d6877", "#d5dae1", "#1f5fbf", "#1f7a45", "#b45309"))
BAND = colors.HexColor("#f3f5f8")

T = {
    "en": dict(
        report="Structural FEA Report", bench="Verification Benchmark", case="Case", setup="Model and setup",
        material="Material", props="E / nu / density / Sy", geometry="Geometry", fixed="Fixed support",
        loads="Loads", gravity="Gravity", mesh="Mesh", solver="Solver", faces="faces", on="on (-Z)", none="none",
        total="total", pressure="pressure", results="Results", bench_tbl="Benchmark comparison",
        metric="Metric", analytical="Analytical", delta_a="Δ vs analytical", delta_n="Δ vs ANSYS",
        conv="Mesh convergence (same model, three mesh sizes)", size="h [mm]", nodes="Nodes", elems="Elements",
        checks="Checks", equilibrium="Force equilibrium (|reaction + applied| / |applied|)",
        pass_="PASS", fail="FAIL", limit="limit 0.1 %", bc="Boundary conditions", vm="von Mises stress [MPa]",
        disp="Total displacement [mm]", notes="Notes", prepared="Prepared by", date="Date", page="Page",
        clientl="Client", totload="total load", defsc="deformation scaled", legend="Blue = fixed support · Orange = loaded face · Red arrow = applied force", footer=("Linear static, small deformation, isotropic elastic. Open-source toolchain: "
                                   "FreeCAD 1.1 package (LGPL), Gmsh (GPL), CalculiX (GPL); no ANSYS licence is used. "
                                   "Results are valid for the stated assumptions and are not a certification."),
        sing=("Peak stress next to a fixed or loaded face is a numerical singularity: it keeps rising when the mesh is "
              "refined and must not be used for sizing. Displacement, reaction forces and the far-field stress are the "
              "mesh-independent quantities."),
        dconv="Max displacement changes {a:.2f} % from h={h1:g} to h={h2:g} mm and {b:.2f} % from h={h3:g} to h={h2:g} mm.",
        sconv="Global peak von Mises: {v1:.1f} → {v2:.1f} → {v3:.1f} MPa (h = {h1:g} → {h2:g} → {h3:g} mm): {verdict}.",
        sing_yes="still rising with refinement, i.e. a constraint/load singularity, not a design stress",
        sing_no="stable with refinement",
        zone="Far-field von Mises, ≥ {r:g} mm from fixed/loaded faces", away="Peak von Mises away from fixed/loaded faces",
        glob="Peak von Mises, whole model", sf="Safety factor Sy / σvm (away)", ux="Max total displacement",
        ux_t="Tip deflection incl. shear (Timoshenko)", react="Reaction force", mass="Nodes / elements",
        time="Solve time (ccx)", unit_fix="fixed (all DOF)", ref_missing="—", src="Source"),
    "tr": dict(
        report="Yapısal FEA Raporu", bench="Doğrulama Karşılaştırması", case="Vaka", setup="Model ve kurulum",
        material="Malzeme", props="E / ν / yoğunluk / Akma", geometry="Geometri", fixed="Sabit mesnet",
        loads="Yükler", gravity="Yer çekimi", mesh="Ağ", solver="Çözücü", faces="yüz", on="açık (-Z)", none="yok",
        total="toplam", pressure="basınç", results="Sonuçlar", bench_tbl="Karşılaştırma tablosu",
        metric="Büyüklük", analytical="Analitik", delta_a="Δ analitik", delta_n="Δ ANSYS",
        conv="Ağ yakınsaması (aynı model, üç ağ boyutu)", size="h [mm]", nodes="Düğüm", elems="Eleman",
        checks="Kontroller", equilibrium="Kuvvet dengesi (|tepki + yük| / |yük|)",
        pass_="GEÇTİ", fail="KALDI", limit="sınır %0,1", bc="Sınır şartları", vm="von Mises gerilmesi [MPa]",
        disp="Toplam yer değiştirme [mm]", notes="Notlar", prepared="Hazırlayan", date="Tarih", page="Sayfa",
        clientl="Müşteri", totload="toplam yük", defsc="şekil değişimi büyütme", legend="Mavi = sabit mesnet · Turuncu = yüklü yüz · Kırmızı ok = uygulanan kuvvet", footer=("Doğrusal statik, küçük şekil değişimi, izotropik elastik. Açık kaynak araç zinciri: "
                                    "FreeCAD 1.1 paketi (LGPL), Gmsh (GPL), CalculiX (GPL); ANSYS lisansı kullanılmaz. "
                                    "Sonuçlar belirtilen varsayımlar için geçerlidir; sertifikasyon değildir."),
        sing=("Sabit ya da yüklü yüzün yanındaki tepe gerilme sayısal bir tekilliktir: ağ inceldikçe artmaya devam eder, "
              "boyutlandırmada kullanılmaz. Ağdan bağımsız büyüklükler: yer değiştirme, tepki kuvveti, uzak alan gerilmesi."),
        dconv="En büyük yer değiştirme h={h1:g} → h={h2:g} mm'de %{a:.2f}, h={h3:g} → h={h2:g} mm'de %{b:.2f} değişiyor.",
        sconv="Genel tepe von Mises: {v1:.1f} → {v2:.1f} → {v3:.1f} MPa (h = {h1:g} → {h2:g} → {h3:g} mm): {verdict}.",
        sing_yes="ağ inceldikçe artıyor: mesnet/yük tekilliği, tasarım gerilmesi değil",
        sing_no="ağ inceldikçe kararlı",
        zone="Uzak alan von Mises, sabit/yüklü yüzden ≥ {r:g} mm", away="Sabit/yüklü yüz dışı tepe von Mises",
        glob="Tüm modelde tepe von Mises", sf="Emniyet katsayısı Sy / σvm (dışı)", ux="En büyük toplam yer değiştirme",
        ux_t="Uç sehimi, kayma dahil (Timoshenko)", react="Tepki kuvveti", mass="Düğüm / eleman",
        time="Çözüm süresi (ccx)", unit_fix="sabit (tüm serbestlikler)", ref_missing="—", src="Kaynak"),
}


def kayit_fontlar():
    """Arial (Windows/macOS) ya da metrik uyumlu Liberation Sans (Linux). REPORT_FONT_DIR ile klasor verilebilir."""
    takimlar = (("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf"),
                ("LiberationSans-Regular.ttf", "LiberationSans-Bold.ttf", "LiberationSans-Italic.ttf", "LiberationSans-BoldItalic.ttf"))
    for klasor in FONT_DIRS:
        for takim in takimlar:
            if all((klasor / d).exists() for d in takim):
                for ad, dosya in zip(("Body", "Body-B", "Body-I", "Body-BI"), takim):
                    pdfmetrics.registerFont(TTFont(ad, str(klasor / dosya)))
                pdfmetrics.registerFontFamily("Body", normal="Body", bold="Body-B", italic="Body-I", boldItalic="Body-BI")
                return
    raise FileNotFoundError("Arial/Liberation Sans bulunamadi. REPORT_FONT_DIR ortam degiskenini font klasorune ayarlayin.")


def stiller():
    def p(ad, **k):
        return ParagraphStyle(ad, fontName=k.pop("fontName", "Body"), textColor=k.pop("textColor", INK), **k)
    return dict(
        h1=p("h1", fontName="Body-B", fontSize=17, leading=21, spaceAfter=1),
        sub=p("sub", fontSize=9.2, leading=12.5, textColor=MUTED),
        h2=p("h2", fontName="Body-B", fontSize=9.6, leading=12, textColor=ACCENT, spaceBefore=6, spaceAfter=3),
        body=p("body", fontSize=8.2, leading=10.6, alignment=TA_LEFT),
        small=p("small", fontSize=7.2, leading=9.2, textColor=MUTED),
        cell=p("cell", fontSize=7.7, leading=9.6),
        cellb=p("cellb", fontName="Body-B", fontSize=7.7, leading=9.6),
        head=p("head", fontName="Body-B", fontSize=7.4, leading=9.2, textColor=colors.white),
    )


def kirp(yol, hedef_w, pad=14):
    """Görselin boş kenarlarını kes (beyaz/koyu zemin otomatik), PIL yoluyla; (yol, genişlik, yükseklik)."""
    im = Image.open(yol).convert("RGB")
    zemin = Image.new("RGB", im.size, im.getpixel((0, 0)))
    kutu = ImageChops.difference(im, zemin).getbbox()
    if kutu:
        x0, y0, x1, y1 = kutu
        im = im.crop((max(0, x0 - pad), max(0, y0 - pad), min(im.width, x1 + pad), min(im.height, y1 + pad)))
    gecici = Path(yol).with_name("_kirpik_" + Path(yol).name)
    im.save(gecici)
    return str(gecici), hedef_w, hedef_w * im.height / im.width


def resim(yol, w, maxh=None):
    p, w2, h2 = kirp(yol, w)
    if maxh and h2 > maxh:
        w2, h2 = w2 * maxh / h2, maxh
    return RLImage(p, width=w2, height=h2)


def sayi(v, hane=4):
    """hane anlamlı basamak, sondaki sıfırlar korunur; tam sayılar tam sayı."""
    import math
    if v is None:
        return "—"
    if isinstance(v, str):
        return v
    if isinstance(v, int):
        return "%d" % v
    a = abs(v)
    if a == 0:
        return "0"
    if a < 1e-3 or a >= 1e6:
        return "%.*e" % (hane - 1, v)
    return "%.*f" % (max(0, hane - 1 - int(math.floor(math.log10(a)))), v)


def delta(a, ref):
    if a is None or ref is None or isinstance(ref, str) or ref == 0:
        return "—"
    return "%+.2f %%" % ((a - ref) / abs(ref) * 100.0)


def deger(s, yol):
    d = s
    for k in yol.split("."):
        if d is None:
            return None
        d = d[int(k)] if isinstance(d, list) else d.get(k)
    return d


def tablo(veri, kolon, stil_ekle=(), satir_h=None):
    t = Table(veri, colWidths=kolon, rowHeights=satir_h, repeatRows=1)
    st = [("FONT", (0, 0), (-1, -1), "Body", 7.7), ("FONT", (0, 0), (-1, 0), "Body-B", 7.4),
          ("BACKGROUND", (0, 0), (-1, 0), INK), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
          ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 2.2),
          ("BOTTOMPADDING", (0, 0), (-1, -1), 2.2), ("LEFTPADDING", (0, 0), (-1, -1), 4),
          ("RIGHTPADDING", (0, 0), (-1, -1), 4), ("LINEBELOW", (0, 1), (-1, -1), 0.3, RULE),
          ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, BAND])]
    t.setStyle(TableStyle(st + list(stil_ekle)))
    return t


def vaka_sayfasi(s, dil, S, genislik):
    L = T[dil]
    a = s["main"]
    E = []
    E.append(Paragraph(s.get("title_" + dil) or s["title"], S["h1"]))
    E.append(Paragraph("%s · %s" % (s["solver"], s["date"]), S["sub"]))
    if s.get("description"):
        E.append(Paragraph(s["description"], S["body"]))
    # --- kurulum + BC görseli
    mal = s["material"]
    yuk = []
    for y in s["loads"]:
        yuz = ", ".join(str(f) for f in y["faces"])
        if "force" in y:
            yuk.append("%s %s: F = (%s) N" % (L["faces"], yuz, ", ".join("%g" % v for v in y["force"])))
        else:
            yuk.append("%s %s: %s %g MPa" % (L["faces"], yuz, L["pressure"], y["pressure"]))
    mesnet = "; ".join("%s %s: %s" % (L["faces"], ", ".join(str(f) for f in x["faces"]), L["unit_fix"]) for x in s["fixed"])
    kur = [
        [Paragraph(L["material"], S["cellb"]), Paragraph(mal["name"], S["cell"])],
        [Paragraph(L["props"], S["cellb"]), Paragraph("%g GPa / %g / %g kg/m³ / %g MPa" % (mal["E"] / 1000, mal["nu"], mal["rho"], mal["Sy"]), S["cell"])],
        [Paragraph(L["fixed"], S["cellb"]), Paragraph(mesnet, S["cell"])],
        [Paragraph(L["loads"], S["cellb"]), Paragraph("<br/>".join(yuk) or L["none"], S["cell"])],
        [Paragraph(L["gravity"], S["cellb"]), Paragraph(L["on"] if s.get("gravity") else L["none"], S["cell"])],
        [Paragraph(L["mesh"], S["cellb"]), Paragraph("%s, h = %g mm; %d %s / %d %s" % (s["element"], a["mesh_size_mm"], a["nodes"], L["nodes"].lower(), a["elements"], L["elems"].lower()), S["cell"])],
        [Paragraph(L["solver"], S["cellb"]), Paragraph("%s; %s" % (s["solver"], s["mesher"]), S["cell"])],
        [Paragraph(L["time"], S["cellb"]), Paragraph("%.1f s (mesh %.1f s)" % (a["solve_time_s"], a["mesh_time_s"]), S["cell"])],
    ]
    kt = Table(kur, colWidths=[24 * mm, 56 * mm])
    kt.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.3, RULE),
                            ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                            ("LEFTPADDING", (0, 0), (-1, -1), 2), ("RIGHTPADDING", (0, 0), (-1, -1), 3)]))
    kok = Path(s["_dir"])
    ust = Table([[resim(kok / s["images"]["bc"], 88 * mm, 50 * mm), kt]], colWidths=[genislik - 82 * mm, 82 * mm])
    ust.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    E += [Paragraph(L["setup"], S["h2"]), ust, Paragraph(L["legend"], S["small"])]
    # --- konturlar
    w2 = (genislik - 4 * mm) / 2
    kon = Table([[resim(kok / s["images"]["vonmises"], w2, 56 * mm), resim(kok / s["images"]["displacement"], w2, 56 * mm)],
                 [Paragraph("<b>%s</b> · %s ×%.3g" % (L["vm"], L["defsc"], s["deform_scale"]), S["small"]), Paragraph("<b>%s</b> · %s ×%.3g" % (L["disp"], L["defsc"], s["deform_scale"]), S["small"])]],
                colWidths=[w2 + 2 * mm, w2 + 2 * mm])
    kon.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                             ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 1)]))
    E += [Paragraph(L["results"], S["h2"]), kon]
    # --- referans tablosu
    rows = s.get("rows")
    if rows:
        veri = [[L["metric"], "CalculiX", L["analytical"], "ANSYS MAPDL", L["delta_a"], L["delta_n"]]]
        for r in rows:
            c = deger(s, r["ccx"])
            an, ns = r.get("analytical"), r.get("ansys")
            veri.append([Paragraph(r["label_" + dil] if ("label_" + dil) in r else r["label"], S["cell"]), sayi(c, r.get("digits", 4)),
                         sayi(an, r.get("digits", 4)), sayi(ns, r.get("digits", 4)),
                         delta(c, an) if r.get("delta", True) else "—", delta(c, ns) if r.get("delta", True) else "—"])
        w = genislik
        kt2 = tablo(veri, [w * 0.37, w * 0.12, w * 0.12, w * 0.14, w * 0.125, w * 0.125],
                    stil_ekle=[("ALIGN", (1, 0), (-1, -1), "RIGHT"), ("FONT", (1, 1), (1, -1), "Body-B", 7.7)])
        E += [Paragraph(L["bench_tbl"], S["h2"]), kt2]
        nots = [r["note_" + dil] if ("note_" + dil) in r else r.get("note") for r in rows]
        nots = [n for n in nots if n]
        if nots:
            E.append(Spacer(1, 2))
            E.append(Paragraph(" · ".join(nots), S["small"]))
    # --- yakınsama + kontrol
    yak = s["convergence"]
    veri = [[L["size"], L["nodes"], L["elems"], "u max [mm]", "VM away [MPa]", "VM far [MPa]", "VM peak [MPa]", "ccx [s]"]]
    for r in yak:
        z = r.get("zone")
        veri.append(["%g" % r["mesh_size_mm"], "%d" % r["nodes"], "%d" % r["elements"], "%.5g" % r["u_max_mm"],
                     "%.1f" % r["vm_max_away_mpa"], ("%.1f" % z["vm_max_mpa"]) if z else "—", "%.1f" % r["vm_max_global_mpa"],
                     "%.1f" % r["solve_time_s"]])
    w = genislik
    ct = tablo(veri, [w * 0.08, w * 0.12, w * 0.12, w * 0.16, w * 0.15, w * 0.14, w * 0.15, w * 0.08], stil_ekle=[("ALIGN", (0, 0), (-1, -1), "RIGHT")])
    E += [Paragraph(L["conv"], S["h2"]), ct]
    if len(yak) >= 3:
        k, o, i = yak[0], yak[1], yak[-1]
        uz = lambda x, y: abs(x["u_max_mm"] - y["u_max_mm"]) / y["u_max_mm"] * 100
        yuk_dev = i["vm_max_global_mpa"] > 1.05 * o["vm_max_global_mpa"]
        metin = L["dconv"].format(a=uz(k, i), b=uz(o, i), h1=k["mesh_size_mm"], h2=i["mesh_size_mm"], h3=o["mesh_size_mm"]) + " " + \
            L["sconv"].format(v1=k["vm_max_global_mpa"], v2=o["vm_max_global_mpa"], v3=i["vm_max_global_mpa"], h1=k["mesh_size_mm"],
                              h2=o["mesh_size_mm"], h3=i["mesh_size_mm"], verdict=L["sing_yes"] if yuk_dev else L["sing_no"])
        E += [Spacer(1, 2), Paragraph(metin, S["body"])]
        if yuk_dev:
            E.append(Paragraph(L["sing"], S["small"]))
    ok = a["equilibrium_error_pct"] < 0.1
    etx = "%s: <font color='%s'><b>%s</b></font> — %.2e %% (%s); %s = (%s) N, %s = (%s) N" % (
        L["equilibrium"], "#1f7a45" if ok else "#b91c1c", L["pass_"] if ok else L["fail"], a["equilibrium_error_pct"], L["limit"],
        L["totload"], ", ".join("%.3f" % v for v in a["applied_total_n"]), L["react"], ", ".join("%.3f" % v for v in a["reaction_n"]))
    E += [Paragraph(L["checks"], S["h2"]), Paragraph(etx, S["body"])]
    for n in s.get("notes", []):
        E.append(Paragraph("• " + (n[dil] if isinstance(n, dict) else n), S["small"]))
    return E


def rapor_yaz(yollar, cikti, dil="en", baslik=None, musteri=None, yazar=""):
    kayit_fontlar()
    S = stiller()
    L = T[dil]
    veriler = []
    for y in yollar:
        s = json.loads(Path(y).read_text(encoding="utf-8"))
        s["_dir"] = str(Path(y).parent)
        veriler.append(s)
    sayfa_w, sayfa_h = A4
    kenar = 14 * mm
    genislik = sayfa_w - 2 * kenar
    baslik = baslik or L["report"]

    def sayfa_cizimi(c, doc):
        c.saveState()
        c.setFillColor(INK)
        c.rect(0, sayfa_h - 9 * mm, sayfa_w, 9 * mm, stroke=0, fill=1)
        c.setFillColor(colors.white)
        c.setFont("Body-B", 8.6)
        c.drawString(kenar, sayfa_h - 6.1 * mm, baslik)
        c.setFont("Body", 8)
        sag = "%s: %s" % (L["clientl"], musteri) if musteri else L["bench"]
        c.drawRightString(sayfa_w - kenar, sayfa_h - 6.1 * mm, sag)
        c.setStrokeColor(RULE)
        c.setLineWidth(0.4)
        c.line(kenar, 13 * mm, sayfa_w - kenar, 13 * mm)
        c.setFillColor(MUTED)
        c.setFont("Body", 6.4)
        from reportlab.lib.utils import simpleSplit
        for i, satir in enumerate(simpleSplit(L["footer"], "Body", 6.4, genislik - 40 * mm)):
            c.drawString(kenar, 9.6 * mm - i * 7.4, satir)
        c.drawRightString(sayfa_w - kenar, 9.6 * mm, "%s%s %d" % (yazar + " · " if yazar else "", L["page"], doc.page))
        c.restoreState()

    doc = BaseDocTemplate(str(cikti), pagesize=A4, leftMargin=kenar, rightMargin=kenar, topMargin=14 * mm, bottomMargin=17 * mm,
                          title=baslik, author=yazar.split("·")[0].strip())
    doc.addPageTemplates([PageTemplate("p", [Frame(kenar, 17 * mm, genislik, sayfa_h - 31 * mm, id="f", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)],
                                       onPage=sayfa_cizimi)])
    akis = []
    for i, s in enumerate(veriler):
        sayfa = vaka_sayfasi(s, dil, S, genislik)
        akis.append(KeepInFrame(genislik, sayfa_h - 31 * mm, sayfa, mode="shrink"))
        if i < len(veriler) - 1:
            akis.append(PageBreak())
    doc.build(akis)
    for y in yollar:
        for g in Path(y).parent.glob("_kirpik_*.png"):
            g.unlink()
    return cikti


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="results.json -> PDF mühendislik raporu")
    ap.add_argument("results", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--lang", choices=["en", "tr"], default="en")
    ap.add_argument("--title")
    ap.add_argument("--client")
    ap.add_argument("--author", default="")
    a = ap.parse_args()
    print(rapor_yaz(a.results, a.out, a.lang, a.title, a.client, a.author))
