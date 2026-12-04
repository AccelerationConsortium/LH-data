"""
Assemble the manuscript figures at 300 dpi (16 cm wide) from the panel scripts.

Usage (from the package root):
    python figure_code/assemble_manuscript_figures.py <output folder> [Figure 2 PNG]

The panel scripts are run first, so the figures always reflect the CSV files
under data/. Figure 2 is artwork, not data: it is copied (flattened onto white)
only when its PNG is given. Figures 1, 4 and 5 receive the titles and axis labels
that the panel scripts leave out; Figures 3-5 receive panel letters. Figure 6 is
the combined script output. Figure 7 is the combined script run with the panel A
title used in the manuscript. Panel pixels are placed without resampling
(Figure 4 A-D is scaled once to the 16 cm canvas).
"""
import os, shutil, subprocess, sys, tempfile
import numpy as np
from PIL import Image
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

CODE = os.path.dirname(os.path.abspath(__file__))
PREP = os.path.dirname(CODE)
OUT = sys.argv[1]
FIG2 = sys.argv[2] if len(sys.argv) > 2 else None
PN = os.path.join(CODE, "panels")
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(CODE, "shared"))
from figure_style import setup_style  # noqa: E402

W, DPI, TITLE_PT, LETTER_PT, TS = 1890, 300, 7.0, 10.0, 62
FIG7_PANEL_A_TITLE = "Cross-volume validation (N9, 50 µL)"
os.makedirs(OUT, exist_ok=True)
ENV = dict(os.environ, MPLBACKEND="Agg", PYTHONDONTWRITEBYTECODE="1")

# Regenerate every panel from the data tables.
for root, _dirs, files in sorted(os.walk(PN)):
    if "generate_figure.py" in files:
        subprocess.run([sys.executable, os.path.join(root, "generate_figure.py")], cwd=PREP, check=True, env=ENV, capture_output=True)

load = lambda rel: Image.open(os.path.join(PN, rel)).convert("RGB")


def axes_span(img):
    """x-range of the longest dark horizontal run (the bottom spine of the main axes)."""
    a = np.asarray(img.convert("L")) < 90
    best = (0, 0, 0)
    for y in range(a.shape[0]):
        xs = np.flatnonzero(a[y])
        if xs.size > best[0]:
            brk = np.flatnonzero(np.diff(xs) > 1)
            st, en = np.r_[0, brk + 1], np.r_[brk, xs.size - 1]
            j = np.argmax(en - st)
            if en[j] - st[j] + 1 > best[0]:
                best = (en[j] - st[j] + 1, xs[st[j]], xs[en[j]])
    return best[1], best[2]


def compose(name, H, items, texts):
    setup_style()
    plt.rcParams["savefig.bbox"] = None
    fig = plt.figure(figsize=(W / DPI, H / DPI), dpi=DPI)
    fig.patch.set_facecolor("white")
    for img, x, y in items:
        fig.figimage(np.asarray(img), xo=x, yo=H - y - img.size[1], origin="upper", zorder=1)
    for t in texts:
        fig.text(t["x"] / W, 1 - t["y"] / H, t["s"], fontsize=t.get("pt", TITLE_PT), fontweight=t.get("w", "normal"),
                 ha=t.get("ha", "center"), va=t.get("va", "center"), rotation=t.get("rot", 0), zorder=5)
    path = os.path.join(OUT, name)
    fig.savefig(path, dpi=DPI, bbox_inches=None, pad_inches=0)
    plt.close(fig)
    assert Image.open(path).size == (W, H)


title = lambda s, x, y: dict(s=s, x=x, y=y, w="bold", va="bottom")
letter = lambda s, x, y: dict(s=s, x=x, y=y, pt=LETTER_PT, w="bold", ha="left", va="top")

# Figure 1
f1 = load("Figure_01/vendor_liquid_class_model/output/vendor_liquid_class_model.png")
H1 = f1.size[1]
g = np.asarray(f1.convert("L"))
xs_solid = int(np.argmax((g < 110).sum(axis=0)[int(.7 * f1.size[0]):]) + .7 * f1.size[0])
mid = g[int(.2 * H1):int(.8 * H1), int(.45 * f1.size[0]):int(.65 * f1.size[0])]
xs_dash = int(np.argmax((mid < 140).sum(axis=0)) + .45 * f1.size[0])
y_axis = int(np.flatnonzero((g[:, 320:1800] < 60).sum(axis=1) > 1200).max())
sx = axes_span(f1)
compose("fig1_vendor_liquid_classes.png", H1, [(f1, 0, 0)], [
    dict(s="Viscosity (mPa·s)", x=sum(sx) / 2, y=H1 - 30),
    dict(s="Liquid Category", x=30, y=(45 + y_axis) / 2, rot=90),
    dict(s="Vendor-default envelope", x=xs_dash - 24, y=y_axis - 12, pt=6.5, rot=90, va="bottom"),
    dict(s="Practical pipetting limit", x=xs_solid - 24, y=y_axis - 12, pt=6.5, rot=90, va="bottom"),
    dict(s="Impractical liquid handling", x=(xs_solid + sx[1]) / 2 + 70, y=y_axis - 12, pt=6.5, rot=90, va="bottom")])

# Figure 2
if FIG2:
    u = Image.open(FIG2).convert("RGBA")
    bg = Image.new("RGBA", u.size, (255, 255, 255, 255))
    bg.alpha_composite(u)
    bg.convert("RGB").save(os.path.join(OUT, "fig2_measurement_workflow.png"), dpi=(DPI, DPI), optimize=True)

# Figure 3
ad = load("Figure_03/water_default_vs_optimized/output/water_default_vs_optimized_combined.png")
ef = load("Figure_03/water_shap_accuracy_compare/output/water_shap_accuracy_compare.png")
gg = load("Figure_03/water_best_so_far/output/water_best_so_far.png")
x_ad = (W - ad.size[0]) // 2
y2 = ad.size[1] + 36
x_ef = (W - ef.size[0] - gg.size[0]) // 2
compose("fig3_water_baseline.png", y2 + ef.size[1] + 6, [(ad, x_ad, 0), (ef, x_ef, y2), (gg, x_ef + ef.size[0], y2)], [
    letter("A", 6, 4), letter("B", W // 2 + 6, 4), letter("C", 6, ad.size[1] // 2 + 4), letter("D", W // 2 + 6, ad.size[1] // 2 + 4),
    letter("E", 6, y2 + 2), letter("F", x_ef + ef.size[0] // 2 - 30, y2 + 2), letter("G", x_ef + ef.size[0] + 2, y2 + 2)])

# Figure 4
pc = load("Figure_04/liquid_performance/output/liquid_performance_combined.png")
pc = pc.resize((W, round(pc.size[1] * W / pc.size[0])), Image.LANCZOS)
rad = load("Figure_04/optimal_parameters_radar/output/optimal_parameters_radar.png")
white = (np.asarray(pc.convert("L")) > 250).all(axis=1)
band = [y for y in range(int(.35 * pc.size[1]), int(.65 * pc.size[1])) if white[y]]
ysplit = (band[0] + band[-1]) // 2
top, bot = pc.crop((0, 0, W, ysplit)), pc.crop((0, ysplit, W, pc.size[1]))
first = lambda im: int(np.flatnonzero((np.asarray(im.convert("L")) < 250).any(axis=1)).min())
bot = bot.crop((0, max(0, first(bot) - first(top)), W, bot.size[1]))
quad = lambda im, left: im.crop((0, 0, W // 2, im.size[1])) if left else im.crop((W // 2, 0, W, im.size[1]))
qc = lambda im, left: sum(axes_span(quad(im, left))) / 2 + (0 if left else W // 2)
y_bot = TS + top.size[1] + TS
y_rad = y_bot + bot.size[1] + 40
compose("fig4_liquid_regimes.png", y_rad + rad.size[1], [(top, 0, TS), (bot, 0, y_bot), (rad, (W - rad.size[0]) // 2, y_rad)], [
    title("Absolute percentage deviation (N9, 50 µL)", qc(top, True), TS - 8), title("Absolute percentage deviation (STARlet, 100 µL)", qc(top, False), TS - 8),
    title("Cycle time (N9, 50 µL)", qc(bot, True), y_bot - 8), title("Cycle time (STARlet, 100 µL)", qc(bot, False), y_bot - 8),
    letter("A", 6, 6), letter("B", W // 2 + 6, 6), letter("C", 6, y_bot - TS + 6), letter("D", W // 2 + 6, y_bot - TS + 6), letter("E", 6, y_rad + 4)])

# Figure 5
pa = load("Figure_05/glycerol_best_so_far/output/glycerol_best_so_far.png")
pb = load("Figure_05/glycerol_apd_vs_cv/output/glycerol_apd_vs_cv.png")
pcx = load("Figure_05/glycerol_multi_objective_pareto/output/glycerol_multi_objective_pareto.png")
xa = (W - pa.size[0]) // 2
gap = (W - pb.size[0] - pcx.size[0]) // 3
xb, xc = gap, 2 * gap + pb.size[0]
yb = TS + pa.size[1] + TS + 10
compose("fig5_glycerol_feasible_region.png", yb + max(pb.size[1], pcx.size[1]) + 6, [(pa, xa, TS), (pb, xb, yb), (pcx, xc, yb)], [
    title("Glycerol best-so-far APD by condition (N9, 50 µL)", xa + sum(axes_span(pa)) / 2, TS - 8),
    title("Glycerol APD vs CV (N9, 50 µL)", xb + sum(axes_span(pb)) / 2, yb - 8),
    title("Glycerol APD vs cycle-time pareto front (N9, 50 µL)", xc + sum(axes_span(pcx)) / 2, yb - 8),
    letter("A", 6, 6), letter("B", 6, yb - TS + 6), letter("C", xc - 20, yb - TS + 6)])

# Figure 6
shutil.copyfile(os.path.join(PN, "Figure_06/figure_06_combined/output/figure_06_combined.png"), os.path.join(OUT, "fig6_targeted_search_tools.png"))

# Figure 7 (combined script run in a temporary copy with the manuscript's panel A title)
tmp = tempfile.mkdtemp(prefix="fig7_", dir=os.path.abspath(OUT))
copy = os.path.join(tmp, "prep")
for part in ("data", "figure_code"):
    shutil.copytree(os.path.join(PREP, part), os.path.join(copy, part), ignore=shutil.ignore_patterns("__pycache__", "output"))
script = os.path.join(copy, "figure_code", "panels", "Figure_07", "figure_07_combined", "generate_figure.py")
src = open(script, encoding="utf-8").read()
old = 'PANEL_A_TITLE = "Cross-volume validation (N9, 25–100 µL)"'
assert src.count(old) == 1
open(script, "w", encoding="utf-8", newline="").write(src.replace(old, f'PANEL_A_TITLE = "{FIG7_PANEL_A_TITLE}"'))
subprocess.run([sys.executable, script], cwd=copy, check=True, env=ENV, capture_output=True)
shutil.copyfile(os.path.join(copy, "figure_code", "panels", "Figure_07", "figure_07_combined", "output", "figure_07_combined.png"), os.path.join(OUT, "fig7_cross_volume_validation.png"))
shutil.rmtree(tmp, ignore_errors=True)
print("wrote", sorted(f for f in os.listdir(OUT) if f.endswith(".png")))
