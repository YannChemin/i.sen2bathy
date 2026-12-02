## DESCRIPTION

*i.sen2bathy* estimates water depth from Sentinel-2 imagery with the
Stumpf log-ratio and the Lyzenga transform, among the methods compared by
Saeed et al. (2026), fitted to known depths.

The module uses the maps *{prefix}_B02*, *{prefix}_B03*, *{prefix}_B08* and
*{prefix}_SCL*, or the same names with a date as *r.in.sentinel* writes them
(*{prefix}_{date}_B02*). When none exist, or with the **-f** flag, it imports
Sentinel-2 L2A scenes of the current region between **start** and **end**
with *r.in.sentinel*, with at most **clouds** percent cloud cover and at
**resolution** metres. The radiometric offset of the L2A products is
removed, and the **-c** flag masks clouds with the scene classification.

Band values are divided by **scale** to give the reflectance R. Only water
cells are kept: class 6 of the scene classification (SCL) or, without that
map, a positive NDWI of B03 and B08.

The **method** option selects the model:

- **stumpf** (default): depth = m0 + m1 p, with
  p = ln(1000 R<sub>B02</sub>) / ln(1000 R<sub>B03</sub>);
- **lyzenga**: depth = a0 + a1 X<sub>B02</sub> + a2 X<sub>B03</sub>, with
  X = ln(R - R<sub>deep</sub>), where R<sub>deep</sub> is the reflectance of
  the darkest 2 percent of the water cells of the band;
- **hybrid**: 0.7 of the Stumpf depth plus 0.3 of the Lyzenga depth.

The coefficients are fitted by least squares to the depths in **column** of
the **calibration** points that fall on water cells with values. At least 10
such points are needed. Depths can be all positive or all negative; the
output is positive downwards. The number of points, R2, RMSE and
coefficients are printed.

Cells where R<sub>B03</sub> is below 0.015, and depths below 0 or above 25 m,
are set to null in **output**.

## NOTES

R2 and RMSE are those of the fitted points, not an independent validation,
and neighbouring points make them too good: keep part of the soundings,
from another area, to test the map. Saeed et al. (2026) could not read the
seabed beyond 11 m in turbid water.

**scale** is 10000 for maps imported by *r.in.sentinel*, and 1 for maps
already in reflectance.

The scene classification can miss bright shallow water. No sun glint, tide
or turbidity correction is made: reduce the soundings to the water level of
the scene first.

When several dates are found, the first is used, with a warning; choose
**prefix**, **start** and **end** to select another. The computational region
and the calibration map are not changed.

## EXAMPLES

```sh
g.region n=2740000 s=2730000 e=240000 w=230000 res=10
i.sen2bathy start=2026-01-01 end=2026-01-31 clouds=10 method=stumpf \
    calibration=soundings column=depth output=depth -c
r.univar map=depth
```

## REFERENCES

- Saeed et al. (2026). Satellite-derived bathymetry of Arabian Gulf ports
  under leakage-free validation. arXiv:2610.33609v1.
- Stumpf et al. (2003) and Lyzenga (1978, 1985).

## SEE ALSO

*[r.in.sentinel](r.in.sentinel.html),
[r.quantile](https://grass.osgeo.org/grass-stable/manuals/r.quantile.html),
[r.univar](https://grass.osgeo.org/grass-stable/manuals/r.univar.html)*

## AUTHORS

Yann Chemin
