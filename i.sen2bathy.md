## DESCRIPTION

*i.sen2bathy* estimates water depth from Sentinel-2 imagery with the
Stumpf log-ratio and the Lyzenga transform, after the methods compared by
Saeed et al. (2026).

The module looks for the maps *{prefix}_B02*, *{prefix}_B03* and
*{prefix}_B04*. If one is missing, or with the **-f** flag, it imports
Sentinel-2 L2A scenes of the current region between **start** and **end**
with *r.in.sentinel*, with at most **clouds** percent cloud cover and at
**resolution** metres. The radiometric offset of the L2A products is
removed, and the **-c** flag masks clouds with the scene classification.

The **method** option selects the model, where R is the value of a band map
and ln the natural logarithm:

- **stumpf** (default): the ratio p = ln(1000 R<sub>B02</sub>) /
  ln(1000 R<sub>B03</sub>), and depth = 15 (p - 2), or
  -10 + 20 (p - 2.5) when **calibration** and **column** are given;
- **lyzenga**: X = ln(R<sub>B03</sub> - 0.008), and depth = -40 + 25 X, or
  -50 + 30 X when **calibration** and **column** are given;
- **hybrid**: 0.7 of the uncalibrated Stumpf depth plus 0.3 of the
  uncalibrated Lyzenga depth.

Cells where R<sub>B03</sub> is below 0.015, and depths below 0 or above 25,
are set to null in **output**.

## NOTES

The coefficients are fixed. **calibration** and **column** only switch to
another fixed pair of coefficients: no regression on the known depths is
done. With the **stumpf** method the calibration map must already have a
numeric column *{prefix}_p23_val*, which the module fills with the ratio.

The fixed coefficients do not match the usual range of the band values. On
synthetic maps of 0.02 to 0.10 reflectance, all three methods gave an
entirely null **output**; with the same values scaled by 10000, as
*r.in.sentinel* imports them, **stumpf** and **lyzenga** were still entirely
null. Check the output with *r.univar*, and calibrate against measured
depths before using it.

The deep-water reflectances are fixed at 0.01 (B02) and 0.008 (B03). The
water mask computed from the scene classification is not applied to
**output**. No sun glint, tide or turbidity correction is made.

The computational region is set to the B03 map and stays so after the
module ends. *r.in.sentinel* names its maps with the date of the scene; when
several dates are imported, the first matching map of each band is used.

## EXAMPLES

```sh
g.region n=25.4 s=25.2 e=55.4 w=55.2 res=0.0001
i.sen2bathy start=2026-01-01 end=2026-01-31 clouds=10 method=stumpf \
    output=depth -c
r.univar map=depth
```

## REFERENCES

- Saeed et al. (2026). Satellite-derived bathymetry of Arabian Gulf ports
  under leakage-free validation. arXiv:2610.33609v1.
- Stumpf et al. (2003) and Lyzenga (1978, 1985), as cited there.

## SEE ALSO

*[r.in.sentinel](r.in.sentinel.html),
[r.mapcalc](https://grass.osgeo.org/grass-stable/manuals/r.mapcalc.html),
[r.univar](https://grass.osgeo.org/grass-stable/manuals/r.univar.html)*

## AUTHORS

Yann Chemin
