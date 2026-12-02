#!/usr/bin/env python3
############################################################################
#
# MODULE:    i.sen2bathy
# AUTHOR(S): Based on Saeed et al. (arXiv:2610.33609v1) "Satellite-derived bathymetry..."
# PURPOSE:   Sentinel-2 derived bathymetry using Stumpf/Lyzenga methods with r.in.sentinel
# COPYRIGHT: (C) 2026 by the GRASS Development Team
#
#            This program is free software under the GNU General Public
#            License (>=v2). Read the file COPYING that comes with GRASS
#            for details.
#
#############################################################################

# %module
# % description: Generates satellite-derived bathymetry from Sentinel-2 imagery using Stumpf and Lyzenga methods (Saeed et al. 2026).
# % keyword: imagery
# % keyword: bathymetry
# % keyword: Sentinel-2
# % keyword: satellite
# %end

# %option
# % key: start
# % type: string
# % required: yes
# % description: Start date (YYYY-MM-DD)
# % guisection: Time
# %end

# %option
# % key: end
# % type: string
# % required: yes
# % description: End date (YYYY-MM-DD)
# % guisection: Time
# %end

# %option
# % key: clouds
# % type: integer
# % required: no
# % answer: 20
# % description: Maximum cloud cover percentage
# % guisection: Filter
# %end

# %option
# % key: method
# % type: string
# % required: no
# % options: stumpf,lyzenga,hybrid
# % answer: stumpf
# % description: Bathymetry method
# % guisection: Method
# %end

# %option G_OPT_V_INPUT
# % key: calibration
# % description: Vector points map with known depths for calibration
# % guisection: Calibration
# %end

# %option G_OPT_DB_COLUMN
# % key: column
# % required: yes
# % description: Numeric column with depth values, all positive or all negative downwards
# % guisection: Calibration
# %end

# %option G_OPT_R_OUTPUT
# % description: Output bathymetry raster name
# % guisection: Output
# %end

# %option
# % key: prefix
# % type: string
# % required: no
# % answer: s2bathy
# % description: Prefix for temporary/imported raster maps
# % guisection: Output
# %end

# %option
# % key: resolution
# % type: integer
# % required: no
# % answer: 10
# % description: Output resolution in meters
# % guisection: Config
# %end

# %option
# % key: scale
# % type: double
# % required: no
# % answer: 10000
# % label: Divisor from band values to reflectance
# % description: 10000 for maps imported by r.in.sentinel, 1 for maps already in reflectance
# % guisection: Config
# %end

# %flag
# % key: c
# % description: Use cloud masking
# % guisection: Filter
# %end

# %flag
# % key: f
# % description: Force re-download/import even if data exists
# % guisection: Config
# %end

import atexit
import os
import re
import sys

import grass.script as gs

# Reflectance below which B03 is treated as optically deep.
MIN_B03 = 0.015
# Depths kept in the output, in metres.
MAX_DEPTH = 25.0
# Scene classification code of water in Sentinel-2 L2A.
SCL_WATER = 6
# Fewest usable calibration points for a fit.
MIN_POINTS = 10
# Weight of the Stumpf depth in the hybrid method.
STUMPF_WEIGHT = 0.7
DEEP_PERCENTILE = 2

TMP = []


def cleanup():
    """Remove the temporary maps of this run."""
    if TMP:
        gs.run_command(
            "g.remove",
            type="raster",
            name=",".join(TMP),
            flags="f",
            quiet=True,
            errors="ignore",
        )


def tmp_map(name):
    """Register and return the name of a temporary raster map."""
    full = "tmp_sen2bathy_{}_{}".format(os.getpid(), name)
    TMP.append(full)
    return full


def find_bands(prefix):
    """Band maps per date, from maps named prefix_B02 or prefix_date_B02.

    :return: dictionary of date (empty for undated maps) to {band: map}
    """
    dates = {}
    pattern = re.compile(re.escape(prefix) + r"(?:_(.+))?_(B02|B03|B08|SCL)$")
    for maps in gs.list_grouped("raster").values():
        for name in maps:
            match = pattern.match(name)
            if match:
                dates.setdefault(match.group(1) or "", {})[match.group(2)] = name
    return {d: b for d, b in dates.items() if "B02" in b and "B03" in b}


def import_bands(options, flags):
    """Download and import the scenes with r.in.sentinel."""
    gs.message(
        _("Importing Sentinel-2 L2A data with r.in.sentinel ({} to {})...").format(
            options["start"], options["end"]
        )
    )
    try:
        gs.run_command(
            "r.in.sentinel",
            start=options["start"],
            end=options["end"],
            collection="sentinel-2-l2a",
            bands="B02,B03,B04,B08,SCL",
            resolution=options["resolution"],
            clouds=options["clouds"],
            output=options["prefix"],
            flags="oc" if flags["c"] else "o",
            overwrite=bool(flags["f"]),
        )
    except Exception as error:
        gs.fatal(_("Import with r.in.sentinel failed: {}").format(error))


def water_mask(bands):
    """Map of 1 over water and null elsewhere."""
    mask = tmp_map("water")
    if "SCL" in bands:
        expression = "if({} == {}, 1, null())".format(bands["SCL"], SCL_WATER)
    elif "B08" in bands:
        gs.warning(_("No SCL map: water is taken where NDWI (B03, B08) is positive"))
        expression = "if({g} > {n}, 1, null())".format(g=bands["B03"], n=bands["B08"])
    else:
        gs.fatal(_("No SCL or B08 map: the water mask cannot be made"))
    gs.mapcalc("{} = {}".format(mask, expression), quiet=True)
    return mask


def is_empty(name):
    """True when a raster map has no cell with a value in the region."""
    return int(gs.parse_command("r.univar", map=name, flags="g").get("n", 0)) == 0


def reflectance(band, mask, scale, name):
    """Reflectance of a band over water."""
    out = tmp_map(name)
    gs.mapcalc(
        "{} = if(isnull({}), null(), {} / {})".format(out, mask, band, float(scale)),
        quiet=True,
    )
    return out


def deep_water(band):
    """Reflectance of the darkest 2 percent of the water cells."""
    line = gs.read_command(
        "r.quantile", input=band, percentiles=DEEP_PERCENTILE, quiet=True
    ).splitlines()[-1]
    return float(line.split(":")[2])


def stumpf_features(rho):
    """Map of the Stumpf ratio ln(1000 B02) / ln(1000 B03)."""
    ratio = tmp_map("ratio")
    gs.mapcalc(
        "{o} = if({b} > 0.001 && {g} > 0.001, "
        "log(1000.0 * {b}) / log(1000.0 * {g}), null())".format(
            o=ratio, b=rho["B02"], g=rho["B03"]
        ),
        quiet=True,
    )
    return [ratio]


def lyzenga_features(rho):
    """Maps of ln(R - R_deep) for B02 and B03."""
    features = []
    for band in ("B02", "B03"):
        deep = deep_water(rho[band])
        gs.verbose(_("Deep-water reflectance of {}: {:.4f}").format(band, deep))
        out = tmp_map("x_" + band.lower())
        gs.mapcalc(
            "{o} = if({r} > {d}, log({r} - {d}), null())".format(
                o=out, r=rho[band], d=deep
            ),
            quiet=True,
        )
        features.append(out)
    return features


def read_depths(calibration, column):
    """Known depths, positive downwards, by category."""
    depths = {}
    table = gs.read_command(
        "v.db.select", map=calibration, columns="cat,{}".format(column), flags="c"
    )
    for line in table.splitlines():
        cat, _sep, value = line.partition("|")
        if value.strip():
            try:
                depths[int(cat)] = float(value)
            except ValueError:
                gs.fatal(_("Column <{}> is not numeric").format(column))
    if any(v > 0 for v in depths.values()) and any(v < 0 for v in depths.values()):
        gs.fatal(
            _("Column <{}> has positive and negative depths: use one sign").format(
                column
            )
        )
    return {cat: abs(v) for cat, v in depths.items()}


def fit(features, calibration, depths):
    """Least-squares fit of depth on the features at the calibration points.

    :return: intercept followed by one coefficient per feature
    """
    import numpy as np

    rows, known = [], []
    table = gs.read_command(
        "r.what", map=",".join(features), points=calibration, flags="v", quiet=True
    )
    for line in table.splitlines():
        fields = line.split("|")
        cat, values = int(fields[0]), fields[-len(features) :]
        if cat in depths and "*" not in values:
            rows.append([1.0] + [float(v) for v in values])
            known.append(depths[cat])
    if len(known) < MIN_POINTS:
        gs.fatal(
            _(
                "Only {} calibration points have a depth and fall on usable water "
                "cells; at least {} are needed"
            ).format(len(known), MIN_POINTS)
        )
    a, d = np.array(rows), np.array(known)
    coefficients, _res, rank, _sv = np.linalg.lstsq(a, d, rcond=None)
    if rank < a.shape[1]:
        gs.fatal(_("Calibration points do not vary enough to fit the depth model"))
    error = d - a @ coefficients
    rmse = float(np.sqrt(np.mean(error**2)))
    spread = float(np.sum((d - d.mean()) ** 2))
    r2 = 1.0 - float(np.sum(error**2)) / spread if spread > 0 else float("nan")
    gs.message(
        _("Fit on {} points: R2 = {:.3f}, RMSE = {:.2f} m, coefficients {}").format(
            len(known), r2, rmse, ", ".join("{:.4f}".format(c) for c in coefficients)
        )
    )
    return [float(c) for c in coefficients]


def model(features, coefficients):
    """Map algebra expression of a fitted linear model."""
    terms = ["({!r})".format(coefficients[0])]
    terms += ["({!r}) * {}".format(c, f) for c, f in zip(coefficients[1:], features)]
    return "(" + " + ".join(terms) + ")"


def main():
    options, flags = gs.parser()
    method = options["method"]
    scale = float(options["scale"])
    if scale <= 0:
        gs.fatal(_("scale must be positive"))
    depths = read_depths(options["calibration"], options["column"])

    dates = {} if flags["f"] else find_bands(options["prefix"])
    if not dates:
        import_bands(options, flags)
        dates = find_bands(options["prefix"])
    if not dates:
        gs.fatal(_("No B02 and B03 maps with prefix <{}>").format(options["prefix"]))
    date = sorted(dates)[0]
    if len(dates) > 1:
        gs.warning(
            _("{} dates found, using the first: {}").format(len(dates), date or "-")
        )
    bands = dates[date]

    # The module works on the grid of the bands without touching the region.
    gs.use_temp_region()
    gs.run_command("g.region", raster=bands["B03"])

    mask = water_mask(bands)
    if is_empty(mask):
        gs.fatal(_("No water cell in the scene"))
    rho = {b: reflectance(bands[b], mask, scale, b.lower()) for b in ("B02", "B03")}

    models = []
    if method in ("stumpf", "hybrid"):
        gs.message(_("Fitting the Stumpf ratio..."))
        features = stumpf_features(rho)
        models.append(model(features, fit(features, options["calibration"], depths)))
    if method in ("lyzenga", "hybrid"):
        gs.message(_("Fitting the Lyzenga transform..."))
        features = lyzenga_features(rho)
        models.append(model(features, fit(features, options["calibration"], depths)))
    depth = models[0]
    if method == "hybrid":
        depth = "({} * {} + {} * {})".format(
            STUMPF_WEIGHT, models[0], 1.0 - STUMPF_WEIGHT, models[1]
        )

    raw = tmp_map("depth")
    gs.mapcalc("{} = {}".format(raw, depth), quiet=True)
    gs.mapcalc(
        "{o} = if({g} < {low} || {d} < 0 || {d} > {high}, null(), {d})".format(
            o=options["output"], g=rho["B03"], d=raw, low=MIN_B03, high=MAX_DEPTH
        ),
        quiet=True,
    )
    if is_empty(options["output"]):
        gs.warning(
            _("<{}> has no valid depth: check scale and the fit").format(
                options["output"]
            )
        )
    gs.run_command("r.colors", map=options["output"], color="elevation", quiet=True)
    gs.run_command(
        "r.support",
        map=options["output"],
        title="Satellite-derived bathymetry ({})".format(method),
        units="m",
        quiet=True,
    )
    gs.raster_history(options["output"])
    return 0


if __name__ == "__main__":
    atexit.register(cleanup)
    sys.exit(main())
