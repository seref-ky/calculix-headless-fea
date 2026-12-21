# -*- coding: utf-8 -*-
"""CalculiX doğrulama paketi: kiriş + plaka. Analitik değerler formülden hesaplanır. ANSYS MAPDL referans
değerleri examples/*.json içindeki "rows" alanında hazır gelir (geçmiş bir koşudan; ANSYS burada çalıştırılmaz).
İsteğe bağlı: --ansys-ref KLASOR verilirse satırlar kiris/sonuc/sonuc.json ve plaka/sonuc/sonuc.json'dan
yeniden hesaplanır. Sonra CalculiX ile çözer, PDF üretir.

    python benchmark.py                        # çöz + rapor (en + tr)
    python benchmark.py --rapor                # yalnız raporu yeniden üret (çözüm sonuçları varsa)
    python benchmark.py --ccx /yol/ccx --calisma /kisa/ascii/yol
"""
import argparse
import json
import sys
from pathlib import Path

import fem_coz
import rapor

KOK = Path(__file__).resolve().parent
ORN = KOK / "examples"
ANS = None          # --ansys-ref ile ayarlanır


def kiris_satirlari(spec):
    a = json.loads((ANS / "kiris" / "sonuc" / "sonuc.json").read_text(encoding="utf-8"))
    E, nu, Sy = 210000.0, 0.30, 235.0
    F, L, b, h = 1000.0, 200.0, 20.0, 20.0
    I = b * h ** 3 / 12.0
    G = E / (2 * (1 + nu))
    kappa = 10 * (1 + nu) / (12 + 11 * nu)                 # Cowper, dikdörtgen kesit
    d_eb = F * L ** 3 / (3 * E * I)
    d_ti = d_eb + F * L / (kappa * G * b * h)
    s_kok = 6 * F * L / (b * h ** 2)
    s_20 = 6 * F * (L - 20.0) / (b * h ** 2)
    sf_ans = a["akma_mpa"] / a["seqv_max_mesnet_disi_mpa"]
    return [
        dict(label="Tip deflection u_max [mm] — Euler-Bernoulli", label_tr="Uç sehimi u_max [mm] — Euler-Bernoulli",
             ccx="main.u_max_mm", analytical=d_eb, ansys=a["u_max_mm"], digits=5),
        dict(label="Tip deflection u_max [mm] — Timoshenko (shear)", label_tr="Uç sehimi u_max [mm] — Timoshenko (kayma)",
             ccx="main.u_max_mm", analytical=d_ti, ansys=a["u_max_mm"], digits=5,
             note="Timoshenko shear factor κ = 10(1+ν)/(12+11ν) = %.4f (rectangle, Cowper)" % kappa,
             note_tr="Timoshenko kayma katsayısı κ = 10(1+ν)/(12+11ν) = %.4f (dikdörtgen, Cowper)" % kappa),
        dict(label="Peak σvm away from fixed/loaded faces [MPa]", label_tr="Sabit/yüklü yüz dışı tepe σvm [MPa]",
             ccx="main.vm_max_away_mpa", analytical=s_kok, ansys=a["seqv_max_mesnet_disi_mpa"], digits=4,
             note="analytical = nominal root bending stress 6FL/bh² = %.1f MPa" % s_kok,
             note_tr="analitik = kök eğilme gerilmesi 6FL/bh² = %.1f MPa" % s_kok),
        dict(label="Peak σvm, whole model [MPa]", label_tr="Tüm modelde tepe σvm [MPa]",
             ccx="main.vm_max_global_mpa", analytical=None, ansys=a["seqv_max_mpa"], digits=4,
             note="whole-model peak sits at the fixed-end corner (singularity)", note_tr="tepe, ankastre köşesinde (tekillik)"),
        dict(label="Far-field σvm, ≥ 20 mm from fixed/loaded faces [MPa]", label_tr="Uzak alan σvm, sabit/yüklü yüzden ≥ 20 mm [MPa]",
             ccx="main.zone.vm_max_mpa", analytical=s_20, ansys=None, digits=4,
             note="analytical = 6F(L−20)/bh² = %.1f MPa; ANSYS run did not record this metric (ANSYS was not re-run)" % s_20,
             note_tr="analitik = 6F(L−20)/bh² = %.1f MPa; ANSYS koşusu bu ölçütü kaydetmedi (ANSYS yeniden çalıştırılmadı)" % s_20),
        dict(label="Safety factor Sy/σvm (away from BC faces)", label_tr="Emniyet katsayısı Sy/σvm (mesnet dışı)",
             ccx="main.safety_factor_away", analytical=Sy / s_kok, ansys=sf_ans, digits=4,
             note="ANSYS value = Sy / recorded σvm away", note_tr="ANSYS değeri = Sy / kayıtlı σvm"),
        dict(label="Support reaction Fy [N]", label_tr="Mesnet tepkisi Fy [N]", ccx="main.reaction_n.1", analytical=F,
             ansys=a["tepki_n"][1], digits=7),
        dict(label="Equilibrium error [%]", label_tr="Denge hatası [%]", ccx="main.equilibrium_error_pct", analytical=None,
             ansys=a["denge_hatasi"] * 100.0, digits=3, delta=False),
        dict(label="Nodes", label_tr="Düğüm sayısı", ccx="main.nodes", analytical=None, ansys=a["dugum"], digits=6),
        dict(label="Elements (10-node tet)", label_tr="Eleman sayısı (10 düğümlü tet)", ccx="main.elements", analytical=None,
             ansys=a["eleman"], digits=6),
    ]


def plaka_satirlari(spec):
    a = json.loads((ANS / "plaka" / "sonuc" / "sonuc.json").read_text(encoding="utf-8"))
    rho, g = 7850.0, 9.81
    agirlik = a["hacim_mm3"] * 1e-9 * rho * g                # CAD hacminden ağırlık (N)
    sf_ans = a["akma_mpa"] / a["seqv_max_mesnet_disi_mpa"]
    return [
        dict(label="Max total displacement [mm]", label_tr="En büyük toplam yer değiştirme [mm]", ccx="main.u_max_mm",
             analytical=None, ansys=a["u_max_mm"], digits=5),
        dict(label="Peak σvm, whole model [MPa]", label_tr="Tüm modelde tepe σvm [MPa]", ccx="main.vm_max_global_mpa",
             analytical=None, ansys=a["seqv_max_mpa"], digits=4,
             note="peak at the bolt-hole rim next to the fixed face (constraint singularity)",
             note_tr="tepe, sabit yüzün yanındaki delik kenarında (mesnet tekilliği)"),
        dict(label="Peak σvm away from fixed/loaded faces [MPa]", label_tr="Sabit/yüklü yüz dışı tepe σvm [MPa]",
             ccx="main.vm_max_away_mpa", analytical=None, ansys=a["seqv_max_mesnet_disi_mpa"], digits=4,
             note="same exclusion rule in both solvers; the peak lands on different nodes next to the constrained rim",
             note_tr="iki çözücüde aynı dışlama kuralı; tepe, mesnet kenarı yanında farklı düğümlere düşüyor"),
        dict(label="Far-field σvm, ≥ 10 mm from fixed/loaded faces [MPa]", label_tr="Uzak alan σvm, sabit/yüklü yüzden ≥ 10 mm [MPa]",
             ccx="main.zone.vm_max_mpa", analytical=None, ansys=None, digits=4),
        dict(label="Safety factor Sy/σvm (away from BC faces)", label_tr="Emniyet katsayısı Sy/σvm (mesnet dışı)",
             ccx="main.safety_factor_away", analytical=None, ansys=sf_ans, digits=4),
        dict(label="Support reaction Fz [N]", label_tr="Mesnet tepkisi Fz [N]", ccx="main.reaction_n.2",
             analytical=5000.0 + agirlik, ansys=a["tepki_n"][2], digits=7,
             note="analytical = 5000 N + ρ·V_CAD·g = %.4f N (no closed-form stress solution exists for this geometry)" % (5000.0 + agirlik),
             note_tr="analitik = 5000 N + ρ·V_CAD·g = %.4f N (bu geometri için kapalı form gerilme çözümü yok)" % (5000.0 + agirlik)),
        dict(label="Equilibrium error [%]", label_tr="Denge hatası [%]", ccx="main.equilibrium_error_pct", analytical=None,
             ansys=a["denge_hatasi"] * 100.0, digits=3, delta=False),
        dict(label="Nodes", label_tr="Düğüm sayısı", ccx="main.nodes", analytical=None, ansys=a["dugum"], digits=6),
        dict(label="Elements (10-node tet)", label_tr="Eleman sayısı (10 düğümlü tet)", ccx="main.elements", analytical=None,
             ansys=a["eleman"], digits=6),
    ]


def main():
    global ANS
    ap = argparse.ArgumentParser(description="CalculiX doğrulama karşılaştırması (kiriş + plaka)")
    ap.add_argument("--rapor", action="store_true", help="yalnız raporu yeniden üret")
    ap.add_argument("--ansys-ref", help="isteğe bağlı: ANSYS sonuc.json klasörü (kiris/sonuc/sonuc.json, plaka/sonuc/sonuc.json)")
    ap.add_argument("--ccx", help="ccx yolu (varsayılan: FEM_CCX, PATH, FREECAD_BIN)")
    ap.add_argument("--calisma", help="ASCII çalışma kökü (varsayılan: FEM_CALISMA ya da temp)")
    a = ap.parse_args()
    sadece_rapor = a.rapor
    if a.ansys_ref:
        ANS = Path(a.ansys_ref)
    if a.ccx:
        fem_coz.CCX = Path(a.ccx)
    if a.calisma:
        fem_coz.CALISMA_KOK = Path(a.calisma)
    sonuclar = []
    for ad, fn in (("kiris", kiris_satirlari), ("plaka", plaka_satirlari)):
        yol = ORN / (ad + ".json")
        spec = json.loads(yol.read_text(encoding="utf-8"))
        if ANS is not None:
            spec["rows"] = fn(spec)
            yol.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
        if not sadece_rapor:
            s = fem_coz.is_coz(yol)
            fem_coz.ozet(s)
        sonuclar.append(str(ORN / spec["output"] / "results.json"))
    # results.json'a referans satırlarını (rows) ve TR başlığını ekle, sonra raporu yaz
    for yol_s, ad in zip(sonuclar, ("kiris", "plaka")):
        spec = json.loads((ORN / (ad + ".json")).read_text(encoding="utf-8"))
        s = json.loads(Path(yol_s).read_text(encoding="utf-8"))
        s["rows"] = spec.get("rows", [])
        if spec.get("title_tr"):
            s["title_tr"] = spec["title_tr"]
        Path(yol_s).write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")
    pdf_en = ORN / "CalculiX_Benchmark_Report.pdf"
    pdf_tr = ORN / "CalculiX_Benchmark_Report_TR.pdf"
    rapor.rapor_yaz(sonuclar, pdf_en, "en", "CalculiX Verification Benchmark · Gmsh/CalculiX pipeline")
    rapor.rapor_yaz(sonuclar, pdf_tr, "tr", "CalculiX Doğrulama Karşılaştırması · Gmsh/CalculiX hattı")
    print("PDF:", pdf_en.name, pdf_tr.name)


if __name__ == "__main__":
    main()
