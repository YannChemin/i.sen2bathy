"""Tests of i.sen2bathy on synthetic maps with a known depth model."""

import os
import sys
from pathlib import Path

import pytest

import grass.script as gs

SCRIPT = str(Path(__file__).resolve().parent.parent / "i.sen2bathy.py")


@pytest.fixture
def env(tmp_path):
    """Maps over 100 x 100 cells: depth 1-10 m, land in the last 20 columns."""
    gs.create_project(tmp_path / "test", epsg="32639")
    with gs.setup.init(tmp_path / "test", env=os.environ.copy()) as session:
        e = session.env
        run = lambda *a, **k: gs.run_command(*a, env=e, quiet=True, **k)  # noqa: E731
        calc = lambda expr: gs.mapcalc(expr, env=e, quiet=True)  # noqa: E731
        run("g.region", n=1000, s=0, e=1000, w=0, res=10)
        calc("truth = 1.0 + 9.0 * row() / 100.0")
        # B03 in reflectance varies by column; B02 follows from depth = 40 (p - 1) + 2.
        calc("rho3 = 0.03 + 0.05 * col() / 100.0")
        calc("rho2 = exp(log(1000.0 * rho3) * (1.0 + (truth - 2.0) / 40.0)) / 1000.0")
        calc("s2bathy_B03 = rho3 * 10000.0")
        calc("s2bathy_B02 = rho2 * 10000.0")
        calc("s2bathy_SCL = if(col() > 80, 5, 6)")
        points = [
            f"{x}|{y}|{1.0 + 9.0 * (100 - int(y // 10)) / 100.0}"
            for x in (55, 255, 455, 655)
            for y in (55, 205, 355, 505, 655, 805, 955)
        ]
        # One point on land with a false depth: the mask must leave it out.
        points.append("905|505|99")
        (tmp_path / "p.txt").write_text("\n".join(points) + "\n")
        run(
            "v.in.ascii",
            input=str(tmp_path / "p.txt"),
            output="pts",
            columns="x double, y double, depth double",
        )
        yield e


def module(env, **options):
    flags = {"start": "2026-01-01", "end": "2026-01-31", "calibration": "pts"}
    flags.update({"column": "depth", "output": "d"})
    flags.update(options)
    command = [sys.executable, SCRIPT] + [f"{k}={v}" for k, v in flags.items()]
    return gs.Popen(command, env=env, stdout=gs.PIPE, stderr=gs.PIPE, text=True)


def finish(process):
    _out, err = process.communicate()
    return process.returncode, err


def stats(env, expression):
    gs.mapcalc(f"check = {expression}", env=env, quiet=True, overwrite=True)
    return gs.parse_command("r.univar", map="check", flags="g", env=env)


def test_stumpf_recovers_depth(env):
    code, err = finish(module(env))
    assert code == 0, err
    result = stats(env, "abs(d - truth)")
    assert int(result["n"]) == 8000
    assert float(result["max"]) < 0.01


def test_land_is_null(env):
    code, err = finish(module(env))
    assert code == 0, err
    assert int(stats(env, "if(col() > 80, d, null())").get("n", 0)) == 0


@pytest.mark.parametrize("method", ["lyzenga", "hybrid"])
def test_other_methods_fit(env, method):
    code, err = finish(module(env, method=method))
    assert code == 0, err
    assert int(stats(env, "d")["n"]) > 5000
    assert float(stats(env, "abs(d - truth)")["mean"]) < 1.5


def test_negative_depths(env):
    gs.run_command(
        "v.db.update", map="pts", column="depth", query_column="-depth", env=env
    )
    code, err = finish(module(env))
    assert code == 0, err
    assert float(stats(env, "abs(d - truth)")["max"]) < 0.01


def test_scale_one(env):
    for band in ("B02", "B03"):
        gs.mapcalc(f"r_{band} = s2bathy_{band} / 10000.0", env=env, quiet=True)
    gs.mapcalc("r_SCL = s2bathy_SCL", env=env, quiet=True)
    code, err = finish(module(env, prefix="r", scale=1))
    assert code == 0, err
    assert float(stats(env, "abs(d - truth)")["max"]) < 0.01


def test_region_unchanged_and_no_leftovers(env):
    gs.run_command("g.region", n=500, s=0, e=500, w=0, res=20, env=env)
    before = gs.read_command("g.region", flags="g", env=env)
    code, err = finish(module(env))
    assert code == 0, err
    assert gs.read_command("g.region", flags="g", env=env) == before
    assert "tmp_sen2bathy" not in gs.read_command("g.list", type="raster", env=env)
    columns = gs.read_command("v.info", flags="c", map="pts", env=env)
    assert "p23" not in columns


def test_too_few_points_is_fatal(env):
    gs.run_command(
        "v.extract", input="pts", output="few", cats="1-5", env=env, quiet=True
    )
    code, err = finish(module(env, calibration="few"))
    assert code != 0
    assert "calibration points" in err


def test_no_mask_band_is_fatal(env):
    gs.run_command(
        "g.remove", type="raster", name="s2bathy_SCL", flags="f", env=env, quiet=True
    )
    code, err = finish(module(env))
    assert code != 0
    assert "water mask" in err


def test_output_is_not_overwritten(env):
    assert finish(module(env))[0] == 0
    assert finish(module(env))[0] != 0
