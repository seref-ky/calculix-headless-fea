# -*- coding: utf-8 -*-
"""Ticari lisans gerektirmeyen başsız FEA hattı: STEP -> gmsh tet10 -> CalculiX (ccx) -> sonuç + kontur.

Lisanslar: gmsh (GPL), CalculiX (GPL), FreeCAD paketi (LGPL), pyvista/VTK (MIT/BSD). ANSYS kullanılmaz.
Birimler (tutarlı): mm, N, MPa, t/mm³. Yer çekimi 9810 mm/s².

Kullanım:
    python fem_coz.py is.json                 # çöz, çıktı: is.json'daki "output" ya da is.json yanında "sonuc"
    python fem_coz.py is.json --yuzler        # yalnız ağla ve yüz kimlik tablosunu bas (yüz seçmek için)
    python fem_coz.py is.json --cikti klasor

İş tanımı (JSON): bkz. README.md. Çözüm sonunda <cikti>/results.json yazılır; rapor.py bunu okur.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

def _bul_ccx(acik=None):
    """ccx yolu: --ccx bayragi > FEM_CCX > PATH (shutil.which) > FREECAD_BIN (FreeCAD'in bin klasoru)."""
    adaylar = [acik, os.environ.get("FEM_CCX")]
    for ad in adaylar:
        if ad:
            return Path(ad)
    for ad in ("ccx", "ccx.exe", "ccx_static", "ccx_2.22"):
        yol = shutil.which(ad)
        if yol:
            return Path(yol)
    fc = os.environ.get("FREECAD_BIN")
    if fc:
        for ad in ("ccx.exe", "ccx"):
            if (Path(fc) / ad).exists():
                return Path(fc) / ad
    raise FileNotFoundError("CalculiX (ccx) bulunamadi. --ccx YOL, FEM_CCX, FREECAD_BIN ya da PATH'e ekleyin.")


CCX = None                                                   # ilk cozumde _bul_ccx() ile doldurulur
# ASCII yol onerilir: ccx emoji/Turkce karakterli yollari sevmez. --calisma ya da FEM_CALISMA ile degistirin.
CALISMA_KOK = Path(os.environ.get("FEM_CALISMA", str(Path(tempfile.gettempdir()) / "fem_calisma")))
GMSH_TET10_CCX = [0, 1, 2, 3, 4, 5, 6, 7, 9, 8]   # gmsh -> ccx C3D10 (= VTK) düğüm sırası

# Yerlesik kucuk malzeme tablosu (E MPa, rho kg/m3, Sy MPa). Digerleri icin sozluk verin.
MALZEMELER = {
    "S235": dict(name="S235JR (EN 10025-2)", E=210000.0, nu=0.30, rho=7850.0, Sy=235.0),
    "S355": dict(name="S355J2 (EN 10025-2)", E=210000.0, nu=0.30, rho=7850.0, Sy=355.0),
    "6061-T6": dict(name="6061-T6", E=68900.0, nu=0.33, rho=2700.0, Sy=276.0),
}


# --------------------------------------------------------------------------- malzeme
def malzeme_coz(m):
    """str (yerlesik tablodan) ya da dict: name, E (MPa), nu, rho (kg/m³), Sy (MPa)."""
    if isinstance(m, dict):
        for k in ("E", "nu", "rho", "Sy"):
            if k not in m:
                raise ValueError("material içinde '%s' yok" % k)
        return dict(name=m.get("name", "custom"), E=float(m["E"]), nu=float(m["nu"]),
                    rho=float(m["rho"]), Sy=float(m["Sy"]))
    anahtar = str(m).strip().upper().replace("JR", "")
    for ad, k in MALZEMELER.items():
        if ad.upper() == anahtar or ad.upper() == str(m).strip().upper():
            return dict(k)
    raise ValueError("Bilinmeyen malzeme '%s' (yerlesik: %s); material'i sozluk olarak ver"
                     % (m, ", ".join(MALZEMELER)))


# --------------------------------------------------------------------------- ağ
def ag_olustur(is_tanimi, boyut, min_boyut=None, egrilik=12, baz=None):
    """STEP ya da ilkel gövdeyi gmsh ile ikinci derece tetrahedronla ağla.

    Döner: (dugum (N,3), tet (M,10; ccx sırası, 0 tabanlı), yuzler, bilgi).
    yuzler: STEP yüzü başına dict(id, tip, alan, merkez, normal, bbox, dugum, agirlik, ucgen).
    """
    import gmsh
    gmsh.initialize()
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.option.setString("Geometry.OCCTargetUnit", "MM")
        gmsh.model.add("parca")
        if "step" in is_tanimi:
            adim = Path(is_tanimi["step"])
            if not adim.is_absolute() and baz:
                adim = (Path(baz) / adim).resolve()
            gmsh.model.occ.importShapes(str(adim))
        else:
            p = is_tanimi["primitive"]
            if p["type"] == "box":
                gmsh.model.occ.addBox(0, 0, 0, *p["size"])
            elif p["type"] == "cylinder":
                gmsh.model.occ.addCylinder(0, 0, 0, 0, 0, p["height"], p["radius"])
            else:
                raise ValueError("primitive.type: box | cylinder")
        gmsh.model.occ.synchronize()
        hacimler = gmsh.model.getEntities(3)
        if not hacimler:
            raise ValueError("Geometride katı gövde yok (yüzey/tel model?)")
        if len(hacimler) > 1:       # çok gövde: ortak yüzlerden birleştir (yapışık arayüz, temas yok)
            gmsh.model.occ.fragment(hacimler[:1], hacimler[1:])
            gmsh.model.occ.synchronize()
            hacimler = gmsh.model.getEntities(3)
        cad_hacim = sum(gmsh.model.occ.getMass(3, t) for _, t in hacimler)

        gmsh.option.setNumber("Mesh.MeshSizeMax", boyut)
        gmsh.option.setNumber("Mesh.MeshSizeMin", min_boyut or boyut / 4)
        gmsh.option.setNumber("Mesh.MeshSizeFromCurvature", egrilik)
        gmsh.option.setNumber("Mesh.ElementOrder", 2)
        gmsh.option.setNumber("Mesh.SecondOrderLinear", 0)   # ara düğümler gerçek geometri üstünde
        gmsh.model.mesh.generate(3)

        etiket, xyz, _ = gmsh.model.mesh.getNodes()
        sira = np.argsort(etiket)
        etiket, xyz = etiket[sira], xyz.reshape(-1, 3)[sira]
        indeks = lambda t: np.searchsorted(etiket, t)
        _, en = gmsh.model.mesh.getElementsByType(11)        # 11 = 10 düğümlü tetra
        tet = indeks(en).reshape(-1, 10)[:, GMSH_TET10_CCX]
        kul = np.unique(tet)                                  # geometri noktası artıklarını at
        yeni = np.full(len(etiket), -1)
        yeni[kul] = np.arange(len(kul))
        dugum, tet = xyz[kul], yeni[tet]

        # tetra yönelimi: negatif Jacobian ccx'te hata verir; ters olanın 1-2 köşesini çevir
        a, b, c, d = (dugum[tet[:, i]] for i in range(4))
        hacim6 = np.einsum("ij,ij->i", np.cross(b - a, c - a), d - a)
        ters = hacim6 < 0
        if ters.any():
            tet[ters] = tet[ters][:, [0, 2, 1, 3, 6, 5, 4, 7, 9, 8]]

        yuzler = []
        for _, tag in gmsh.model.getEntities(2):
            tipler, _, dugumler = gmsh.model.mesh.getElements(2, tag)
            ucgen = [yeni[indeks(dd)].reshape(-1, 6) for t, dd in zip(tipler, dugumler) if t == 9]
            if not ucgen:
                continue
            u = np.vstack(ucgen)                              # köşe 0-2, ara düğüm 3 (0-1), 4 (1-2), 5 (2-0)
            alan_u = 0.5 * np.linalg.norm(np.cross(dugum[u[:, 1]] - dugum[u[:, 0]],
                                                    dugum[u[:, 2]] - dugum[u[:, 0]]), axis=1)
            dg, ters_i = np.unique(u, return_inverse=True)
            w = np.zeros(len(dg))                              # düzgün yük payı: köşe 0, ara düğüm A/3
            np.add.at(w, ters_i.reshape(u.shape)[:, 3:].ravel(), np.repeat(alan_u / 3, 3))
            merkez = np.array(gmsh.model.occ.getCenterOfMass(2, tag))
            yuzler.append(dict(
                id=int(tag), tip=gmsh.model.getType(2, tag), alan=float(gmsh.model.occ.getMass(2, tag)),
                merkez=merkez.round(3).tolist(),
                normal=_dis_normal(gmsh, tag, merkez, [t for _, t in hacimler]),
                bbox=np.round(gmsh.model.getBoundingBox(2, tag), 3).tolist(),
                dugum=dg, agirlik=w / w.sum(), ucgen=u, ucgen_alan=alan_u))
        bilgi = dict(cad_hacim_mm3=float(cad_hacim), dugum=int(len(dugum)), eleman=int(len(tet)),
                     govde=len(hacimler), bbox=[float(v) for v in
                                                  (dugum.min(0).tolist() + dugum.max(0).tolist())])
        # bbox sırası (xmin,ymin,zmin,xmax,ymax,zmax); yuz_sec için gmsh sırası (xmin..zmax) ile aynı
        return dugum, tet, yuzler, bilgi
    finally:
        gmsh.finalize()


def _dis_normal(gmsh, tag, merkez, hacim_etiketleri):
    if gmsh.model.getType(2, tag) != "Plane":
        return None
    (u0, v0), (u1, v1) = np.array(gmsh.model.getParametrizationBounds(2, tag)).T
    n = np.array(gmsh.model.getNormal(tag, [(u0 + u1) / 2, (v0 + v1) / 2]))
    n /= np.linalg.norm(n)
    adim = 1e-3 * max(1.0, float(np.abs(merkez).max()))
    icerde = any(gmsh.model.isInside(3, h, (merkez + adim * n).tolist()) for h in hacim_etiketleri)
    return ((-n if icerde else n).round(4) + 0.0).tolist()


def yuz_sec(yuzler, bilgi, secim):
    """'x_min'/'y_max'... anahtarı, kimlik ya da karışık liste -> yüz kayıtları."""
    if not isinstance(secim, (list, tuple)):
        secim = [secim]
    bul = {y["id"]: y for y in yuzler}
    out = []
    for s in secim:
        if isinstance(s, str):
            eksen, uc = "xyz".index(s[0].lower()), s[2:].lower()
            hedef = bilgi["bbox"][eksen + 3 * (uc == "max")]
            tol = 1e-3 * max(1.0, abs(hedef))
            es = [y for y in yuzler if abs(y["bbox"][eksen] - hedef) < tol and abs(y["bbox"][eksen + 3] - hedef) < tol]
            if not es:
                raise ValueError("'%s' konumunda düz yüz yok" % s)
            out += es
        elif int(s) in bul:
            out.append(bul[int(s)])
        else:
            raise ValueError("yüz kimliği yok: %s" % s)
    return out


def yuz_tablosu(yuzler):
    satir = ["| id | tip | alan mm² | merkez (x, y, z) | dış normal |", "|---|---|---|---|---|"]
    for y in sorted(yuzler, key=lambda y: -y["alan"]):
        n = "-" if y["normal"] is None else "(%g, %g, %g)" % tuple(y["normal"])
        satir.append("| %d | %s | %.1f | (%g, %g, %g) | %s |" % (y["id"], y["tip"], y["alan"], *y["merkez"], n))
    return "\n".join(satir)


# --------------------------------------------------------------------------- yükler
def yukler_hazirla(is_tanimi, dugum, tet, yuzler, bilgi):
    """Sabit düğüm kümesi, düğüm kuvvetleri {düğüm: [fx,fy,fz]}, yük/mesnet yüzü düğümleri (tekillik filtresi)."""
    sabit = set()
    for s in is_tanimi.get("fixed", []):
        for y in yuz_sec(yuzler, bilgi, s["faces"]):
            sabit.update(y["dugum"].tolist())
    kuvvet = {}
    uygulanan = np.zeros(3)
    kenar = set(sabit)

    def ekle(n, f):
        v = kuvvet.setdefault(int(n), np.zeros(3))
        v += f

    for s in is_tanimi.get("loads", []):
        yz = yuz_sec(yuzler, bilgi, s["faces"])
        for y in yz:
            kenar.update(y["dugum"].tolist())
        if "force" in s:                                      # toplam kuvvet, yüzlere alan oranında yayılır
            F = np.array(s["force"], dtype=float)
            alan = sum(y["alan"] for y in yz)
            for y in yz:
                for n, w in zip(y["dugum"], y["agirlik"]):
                    ekle(n, F * w * y["alan"] / alan)
            uygulanan += F
        elif "pressure" in s:                                 # +p yüze bastırır (içe doğru)
            p = float(s["pressure"])
            for y in yz:
                for u, au in zip(y["ucgen"], y["ucgen_alan"]):
                    n = _ucgen_dis_normal(dugum, tet, u)
                    f = -p * n * au / 3.0
                    for k in u[3:]:
                        ekle(k, f)
                        uygulanan += f
        else:
            raise ValueError("loads girdisinde force ya da pressure olmalı")
    return sabit, kuvvet, kenar, uygulanan


_tet_komsu_cache = {}


def _ucgen_dis_normal(dugum, tet, u):
    """Sınır üçgeninin dışa bakan birim normali (bitişik tetranın karşı köşesinden uzağa)."""
    anahtar = id(tet)
    if anahtar not in _tet_komsu_cache:
        _tet_komsu_cache.clear()
        harita = {}
        for e in tet[:, :4]:
            for i in range(4):
                yz = tuple(sorted(np.delete(e, i).tolist()))
                harita[yz] = int(e[i])
        _tet_komsu_cache[anahtar] = harita
    karsi = _tet_komsu_cache[anahtar][tuple(sorted(u[:3].tolist()))]
    a, b, c = dugum[u[0]], dugum[u[1]], dugum[u[2]]
    n = np.cross(b - a, c - a)
    n /= np.linalg.norm(n)
    if np.dot(n, dugum[karsi] - a) > 0:                      # içeri bakıyorsa çevir
        n = -n
    return n


# --------------------------------------------------------------------------- ccx
def inp_yaz(yol, ad, dugum, tet, mal, sabit, kuvvet, yercekimi):
    def kume(f, adi, idler):
        f.write("*NSET, NSET=%s\n" % adi)
        idler = sorted(idler)
        for i in range(0, len(idler), 16):
            f.write(", ".join(str(n + 1) for n in idler[i:i + 16]) + "\n")

    with open(yol, "w", encoding="ascii") as f:
        f.write("** %s: fem_coz.py (mm, N, MPa, t/mm3)\n*NODE, NSET=NALL\n" % ad)
        for i, p in enumerate(dugum):
            f.write("%d, %.9g, %.9g, %.9g\n" % (i + 1, *p))
        f.write("*ELEMENT, TYPE=C3D10, ELSET=EALL\n")
        for i, e in enumerate(tet):
            f.write("%d, %s\n" % (i + 1, ", ".join(str(n + 1) for n in e[:8])))   # satır 1: 8 düğüm
            f.write(", ".join(str(n + 1) for n in e[8:]) + "\n")                   # satır 2: kalan 2
        f.write("*MATERIAL, NAME=MAT\n*ELASTIC\n%.9g, %.9g\n*DENSITY\n%.9g\n"
                % (mal["E"], mal["nu"], mal["rho"] * 1e-12))
        f.write("*SOLID SECTION, ELSET=EALL, MATERIAL=MAT\n")
        kume(f, "FIX", sabit)
        f.write("*STEP\n*STATIC\n*BOUNDARY\nFIX, 1, 3, 0.\n")
        if kuvvet:
            f.write("*CLOAD\n")
            for n, v in sorted(kuvvet.items()):
                for d in range(3):
                    if v[d] != 0.0:
                        f.write("%d, %d, %.9g\n" % (n + 1, d + 1, v[d]))
        if yercekimi is not None:
            f.write("*DLOAD\nEALL, GRAV, 9810., %g, %g, %g\n" % tuple(yercekimi))
        f.write("*NODE FILE\nU, S\n")
        f.write("*NODE PRINT, NSET=FIX, TOTALS=ONLY\nRF\n")
        f.write("*EL PRINT, ELSET=EALL, TOTALS=ONLY\nEVOL\n*END STEP\n")


def ccx_calistir(calisma, jobname, cekirdek):
    env = dict(os.environ, OMP_NUM_THREADS=str(cekirdek), CCX_NPROC_EQUATION_SOLVER=str(cekirdek))
    t0 = time.time()
    p = subprocess.run([str(CCX or _bul_ccx()), "-i", jobname], cwd=str(calisma), env=env,
                       capture_output=True, text=True, timeout=3600)
    sure = time.time() - t0
    (Path(calisma) / (jobname + ".log")).write_text(p.stdout + p.stderr, encoding="utf-8", errors="replace")
    if p.returncode != 0 or not (Path(calisma) / (jobname + ".frd")).exists():
        raise RuntimeError("ccx hata verdi (kod %s). Günlük: %s\n%s" % (p.returncode, Path(calisma) / (jobname + ".log"),
                                                                       (p.stdout + p.stderr)[-1500:]))
    return sure


_SAYI = re.compile(r"[-+]?\d+\.\d+E[-+]\d+|[-+]?\d+\.\d+[-+]\d+")


def frd_oku(yol, n_dugum):
    """ASCII .frd -> (u (N,3), tensör (N,6): SXX SYY SZZ SXY SYZ SZX). Sabit genişlik: I10 + 12 karakterlik değerler."""
    u = np.full((n_dugum, 3), np.nan)
    s = np.full((n_dugum, 6), np.nan)
    blok = None
    with open(yol, "r", encoding="ascii", errors="replace") as f:
        for satir in f:
            if satir.startswith(" -4"):
                ad = satir.split()[1]
                blok = {"DISP": u, "STRESS": s}.get(ad)
                continue
            if satir.startswith(" -3"):
                blok = None
                continue
            if blok is None:
                continue
            if satir.startswith(" -1"):
                dugum = int(satir[3:13]) - 1
                kalan = satir[13:].rstrip("\n")
                v = [float(kalan[i:i + 12]) for i in range(0, len(kalan), 12) if kalan[i:i + 12].strip()]
                blok[dugum, :len(v)] = v[:blok.shape[1]]
            elif satir.startswith(" -2"):            # devam satırı (6'dan çok bileşen): yalnız 6 bileşen var
                pass
    if np.isnan(u).any() or np.isnan(s).any():
        raise RuntimeError("frd okuma: eksik düğüm değeri (u:%d, s:%d)" % (np.isnan(u).any(1).sum(), np.isnan(s).any(1).sum()))
    return u, s


def von_mises(t):
    sxx, syy, szz, sxy, syz, szx = t.T
    return np.sqrt(0.5 * ((sxx - syy) ** 2 + (syy - szz) ** 2 + (szz - sxx) ** 2) + 3 * (sxy ** 2 + syz ** 2 + szx ** 2))


def dat_oku(yol):
    """Toplam tepki kuvveti (N, 3) ve toplam hacim (mm³)."""
    metin = Path(yol).read_text(encoding="ascii", errors="replace").splitlines()
    tepki = hacim = None
    for i, satir in enumerate(metin):
        d = satir.lower()
        if "total force" in d:
            v = [float(x) for x in metin[i + 2].split()[:3]] if metin[i + 1].strip() == "" else [float(x) for x in metin[i + 1].split()[:3]]
            tepki = np.array(v)
        if "total" in d and "volume" in d or "evol" in d:
            for j in range(i + 1, min(i + 4, len(metin))):
                esl = metin[j].split()
                if esl and re.match(r"[-+]?\d", esl[0]):
                    try:
                        hacim = float(esl[-1])
                        break
                    except ValueError:
                        pass
    return tepki, hacim


# --------------------------------------------------------------------------- bir çözüm
def coz_bir(is_tanimi, boyut, mal, baz, calisma_ad, cekirdek=4, saklanacak=None, yuzleri_bas=False):
    t0 = time.time()
    m = is_tanimi.get("mesh", {})
    dugum, tet, yuzler, bilgi = ag_olustur(is_tanimi, boyut, m.get("min_size"), m.get("curvature", 12), baz)
    t_ag = time.time() - t0
    if yuzleri_bas:
        return dict(yuzler=yuzler, bilgi=bilgi)
    sabit, kuvvet, kenar, uygulanan = yukler_hazirla(is_tanimi, dugum, tet, yuzler, bilgi)
    if not sabit:
        raise ValueError("fixed boş: mesnetsiz model rijit hareket eder")
    yc = is_tanimi.get("gravity")
    yon = None
    if yc:
        yon = [0, 0, -1] if yc is True else {"-X": [-1, 0, 0], "X": [1, 0, 0], "-Y": [0, -1, 0], "Y": [0, 1, 0],
                                              "-Z": [0, 0, -1], "Z": [0, 0, 1]}[yc.upper()]
    calisma = CALISMA_KOK / calisma_ad
    shutil.rmtree(calisma, ignore_errors=True)
    calisma.mkdir(parents=True)
    inp_yaz(calisma / "job.inp", is_tanimi.get("name", "job"), dugum, tet, mal, sabit, kuvvet, yon)
    t_coz = ccx_calistir(calisma, "job", cekirdek)
    u, tensor = frd_oku(calisma / "job.frd", len(dugum))
    vm = von_mises(tensor)
    tepki_ham, mesh_hacim = dat_oku(calisma / "job.dat")
    if mesh_hacim is None:
        raise RuntimeError("job.dat içinde toplam hacim okunamadı")
    agirlik = np.zeros(3)
    if yon:
        agirlik = np.array(yon) * 9810.0 * mesh_hacim * mal["rho"] * 1e-12
    toplam = uygulanan + agirlik
    denge = float(np.linalg.norm(tepki_ham + toplam) / max(np.linalg.norm(toplam), 1e-12))
    unorm = np.linalg.norm(u, axis=1)
    ic = np.ones(len(dugum), bool)
    ic[list(kenar)] = False
    i_ic = int(np.flatnonzero(ic)[np.argmax(vm[ic])])
    i_vm = int(np.argmax(vm))
    # mesnet/yük yüzü düğümlerinden en az R mm uzaktaki bölgede en büyük VM (tekillikten bağımsız ölçüt)
    rz = float(is_tanimi.get("stress_exclude_mm", 0.0))
    bolge = None
    if rz > 0:
        from scipy.spatial import cKDTree
        yakin = cKDTree(dugum[sorted(kenar)]).query(dugum)[0] >= rz
        if yakin.any():
            i_b = int(np.flatnonzero(yakin)[np.argmax(vm[yakin])])
            bolge = dict(radius_mm=rz, vm_max_mpa=float(vm[i_b]), at=dugum[i_b].round(3).tolist(),
                         nodes=int(yakin.sum()))
    r = dict(
        zone=bolge, mesh_size_mm=boyut, nodes=int(len(dugum)), elements=int(len(tet)), element_type="C3D10",
        volume_mesh_mm3=mesh_hacim, volume_cad_mm3=bilgi["cad_hacim_mm3"],
        u_max_mm=float(unorm.max()), u_max_at=dugum[int(np.argmax(unorm))].round(3).tolist(),
        u_components_min_mm=u.min(0).round(6).tolist(), u_components_max_mm=u.max(0).round(6).tolist(),
        vm_max_global_mpa=float(vm[i_vm]), vm_max_global_at=dugum[i_vm].round(3).tolist(),
        vm_max_away_mpa=float(vm[i_ic]), vm_max_away_at=dugum[i_ic].round(3).tolist(),
        Sy_mpa=mal["Sy"], safety_factor_away=round(mal["Sy"] / float(vm[i_ic]), 3),
        safety_factor_global=round(mal["Sy"] / float(vm[i_vm]), 3),
        applied_external_n=uygulanan.round(4).tolist(), applied_gravity_n=agirlik.round(4).tolist(),
        applied_total_n=toplam.round(4).tolist(), reaction_n=tepki_ham.round(4).tolist(),
        equilibrium_error=denge, equilibrium_error_pct=denge * 100.0,
        mesh_time_s=round(t_ag, 2), solve_time_s=round(t_coz, 2),
    )
    if saklanacak is not None:
        saklanacak.update(dugum=dugum, tet=tet, u=u, vm=vm, yuzler=yuzler, bilgi=bilgi, kenar=kenar,
                          sabit=sabit, calisma=calisma)
    return r


# --------------------------------------------------------------------------- görsel
def gorseller(veri, is_tanimi, cikti, mal, stil="light"):
    import pyvista as pv
    pv.OFF_SCREEN = True
    dugum, tet, u, vm = veri["dugum"], veri["tet"], veri["u"], veri["vm"]
    g = pv.UnstructuredGrid({pv.CellType.QUADRATIC_TETRA: tet}, dugum)
    g.point_data["u"] = u
    g.point_data["Von Mises (MPa)"] = vm
    g.point_data["Displacement (mm)"] = np.linalg.norm(u, axis=1)
    umax = float(np.linalg.norm(u, axis=1).max()) or 1.0
    boy = float(np.linalg.norm(np.ptp(dugum, axis=0)))
    olcek = is_tanimi.get("plot", {}).get("deform_scale") or 0.06 * boy / umax
    d = g.warp_by_vector("u", factor=olcek)
    yuzey = d.extract_surface(algorithm="dataset_surface")
    koyu = stil == "dark"
    zemin, yazi = ("#10141a", "#e8ecf1") if koyu else ("white", "#1c2430")
    kenar = g.extract_surface(algorithm="dataset_surface").extract_feature_edges(feature_angle=35)
    # gerilme üst sınırı: tekillik tepesini renk ölçeğine bindirmemek için isteğe bağlı kırp
    vmax = is_tanimi.get("plot", {}).get("vm_clim")
    out = {}
    for ad, png, cmap in (("Von Mises (MPa)", "contour_vonmises.png", "turbo"),
                          ("Displacement (mm)", "contour_displacement.png", "viridis")):
        pl = pv.Plotter(off_screen=True, window_size=(1700, 1000))
        pl.set_background(zemin)
        pl.add_mesh(kenar, color="#8a94a3", opacity=0.45, line_width=1)
        sba = dict(title=" ", color=yazi, fmt="%.3g", n_labels=6, vertical=False, width=0.62, height=0.08,
                   position_x=0.19, position_y=0.03, title_font_size=26, label_font_size=22)
        kw = dict(clim=[0, vmax]) if (vmax and ad.startswith("Von")) else {}
        pl.add_mesh(yuzey, scalars=ad, cmap=cmap, show_edges=False, scalar_bar_args=sba, smooth_shading=True, **kw)
        pl.view_isometric()
        pl.camera.zoom(1.35)
        pl.screenshot(str(Path(cikti) / png))
        pl.close()
        out[ad] = png
    # model görünümü: sabit yüzler mavi, yük yüzleri turuncu, yük oku
    pl = pv.Plotter(off_screen=True, window_size=(1700, 1000))
    pl.set_background(zemin)
    pl.add_mesh(g.extract_surface(algorithm="dataset_surface"), color="#c9d1db" if not koyu else "#3b4656", show_edges=False, smooth_shading=True)
    pl.add_mesh(kenar, color="#4b5565", line_width=1.2)
    boxbb = np.ptp(dugum, axis=0)
    ok = 0.28 * float(boxbb.max())

    def yuz_mesh(faces):
        u3 = np.vstack([y["ucgen"][:, :3] for y in faces])
        return pv.PolyData(dugum, np.hstack([np.full((len(u3), 1), 3), u3]).ravel())

    sab = [y for s in is_tanimi.get("fixed", []) for y in yuz_sec(veri["yuzler"], veri["bilgi"], s["faces"])]
    import vtk
    vtk.vtkMapper.SetResolveCoincidentTopologyToPolygonOffset()   # BC yüzü gri yüzeyle çakışık: z-çatışmasını önle

    def kaplama(mesh, renk):
        act = pl.add_mesh(mesh, color=renk, show_edges=False)
        act.mapper.SetRelativeCoincidentTopologyPolygonOffsetParameters(-2.0, -2.0)

    if sab:
        kaplama(yuz_mesh(sab), "#2f6fd6")
    for s in is_tanimi.get("loads", []):
        yz = yuz_sec(veri["yuzler"], veri["bilgi"], s["faces"])
        kaplama(yuz_mesh(yz), "#e8801a")
        if "force" in s:
            F = np.array(s["force"], float)
            alan = sum(y["alan"] for y in yz)
            c = sum(np.array(y["merkez"]) * y["alan"] for y in yz) / alan
            dirv = F / np.linalg.norm(F)
            pl.add_mesh(pv.Arrow(start=c - dirv * ok, direction=dirv, scale=ok, tip_length=0.3,
                                 tip_radius=0.08, shaft_radius=0.035), color="#d4421a")
    pl.view_isometric()
    pl.camera.zoom(1.3)
    pl.screenshot(str(Path(cikti) / "model_bc.png"))
    pl.close()
    out["bc"] = "model_bc.png"
    return olcek


# --------------------------------------------------------------------------- ana akış
def is_coz(is_yolu, cikti=None, yuzleri_bas=False, cekirdek=4, stil="light", yakinsama=True):
    is_yolu = Path(is_yolu).resolve()
    t = json.loads(is_yolu.read_text(encoding="utf-8"))
    baz = is_yolu.parent
    ad = t.get("name") or is_yolu.stem
    cikti = Path(cikti or (baz / t.get("output", "sonuc"))).resolve()
    cikti.mkdir(parents=True, exist_ok=True)
    mal = malzeme_coz(t["material"])
    boyut = float(t["mesh"]["size"])
    guvenli = "".join(c if c.isascii() and (c.isalnum() or c in "-_") else "_" for c in ad)
    if yuzleri_bas:
        v = coz_bir(t, boyut, mal, baz, guvenli, yuzleri_bas=True)
        print(yuz_tablosu(v["yuzler"]))
        return v
    veri = {}
    ana = coz_bir(t, boyut, mal, baz, guvenli, cekirdek, saklanacak=veri)
    yak = []
    if yakinsama:
        for b in t["mesh"].get("convergence", []):
            yak.append(coz_bir(t, float(b), mal, baz, guvenli + "_c%g" % b, cekirdek))
    olcek = gorseller(veri, t, cikti, mal, stil)
    for dosya in ("job.inp", "job.dat", "job.log"):
        shutil.copy2(veri["calisma"] / dosya, cikti / ("ccx_" + dosya))
    shutil.copy2(veri["calisma"] / "job.frd", cikti / "ccx_job.frd")
    sonuc = dict(name=ad, title=t.get("title", ad), title_tr=t.get("title_tr"), description=t.get("description", ""),
                 solver="CalculiX ccx 2.22 (GPL)", mesher="Gmsh %s (GPL)" % _gmsh_surum(), element="C3D10 quadratic tetra",
                 material=mal, fixed=t.get("fixed", []), loads=t.get("loads", []), gravity=t.get("gravity"),
                 step=str(t.get("step", t.get("primitive", ""))), main=ana, convergence=sorted(yak + [ana], key=lambda r: -r["mesh_size_mm"]),
                 rows=t.get("rows", []), notes=t.get("notes", []), deform_scale=olcek,
                 date=time.strftime("%Y-%m-%d %H:%M"), images=dict(vonmises="contour_vonmises.png",
                                                                    displacement="contour_displacement.png", bc="model_bc.png"))
    (cikti / "results.json").write_text(json.dumps(sonuc, ensure_ascii=False, indent=2), encoding="utf-8")
    (cikti / "faces.md").write_text(yuz_tablosu(veri["yuzler"]) + "\n", encoding="utf-8")
    return sonuc


def _gmsh_surum():
    import gmsh
    return gmsh.__version__


def ozet(s):
    a = s["main"]
    print("%s | %d dugum, %d eleman | u_max %.5g mm | VM(mesnet disi) %.2f MPa | VM(global) %.2f MPa | SF %.2f | "
          "denge %.2e %% | mesh %.1f s, ccx %.1f s" % (
              s["name"], a["nodes"], a["elements"], a["u_max_mm"], a["vm_max_away_mpa"], a["vm_max_global_mpa"],
              a["safety_factor_away"], a["equilibrium_error_pct"], a["mesh_time_s"], a["solve_time_s"]))
    for r in s["convergence"]:
        print("   h=%-4g %7d dugum  u=%.5g mm  VM_away=%.2f MPa  VM_glob=%.2f MPa  ccx %.1f s" % (
            r["mesh_size_mm"], r["nodes"], r["u_max_mm"], r["vm_max_away_mpa"], r["vm_max_global_mpa"], r["solve_time_s"]))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Gmsh + CalculiX tabanlı ticari lisanssız başsız FEA")
    ap.add_argument("is_json")
    ap.add_argument("--cikti")
    ap.add_argument("--yuzler", action="store_true", help="yalnız yüz kimlik tablosunu bas")
    ap.add_argument("--cekirdek", type=int, default=4)
    ap.add_argument("--stil", choices=["light", "dark"], default="light")
    ap.add_argument("--yakinsamasiz", action="store_true")
    ap.add_argument("--ccx", help="ccx calistirilabilir dosyasinin yolu (varsayilan: FEM_CCX, PATH, FREECAD_BIN)")
    ap.add_argument("--calisma", help="ccx/gmsh gecici calisma koku (ASCII yol; varsayilan: FEM_CALISMA ya da temp)")
    a = ap.parse_args()
    if a.ccx:
        CCX = Path(a.ccx)
    if a.calisma:
        CALISMA_KOK = Path(a.calisma)
    sonuc = is_coz(a.is_json, a.cikti, a.yuzler, a.cekirdek, a.stil, not a.yakinsamasiz)
    if not a.yuzler:
        ozet(sonuc)
